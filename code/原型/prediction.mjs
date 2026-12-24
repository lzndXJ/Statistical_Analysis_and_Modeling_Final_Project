import { execFile } from "node:child_process";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { firstDay, forecastLevel, groups, indexRows, parseCsv, sources } from "./data.mjs";

const dayMs = 86400000;
const worker = fileURLToPath(new URL("predict.py", import.meta.url));

export function validateDate(date) {
  if (typeof date !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(date) ||
      date < firstDay || !Number.isFinite(Date.parse(date)) ||
      new Date(date).toISOString().slice(0, 10) !== date) {
    throw new Error(`目标日须为 ${firstDay} 或之后的有效日期。`);
  }
  return date;
}

const shifted = (date, offset) => new Date(Date.parse(date) + offset * dayMs).toISOString().slice(0, 10);

export async function loadPredictionInputs() {
  const [counts, calendar, forecasts] = await Promise.all([
    new URL("../../data/passenger_daily.csv", import.meta.url), sources.holidays, sources.weather,
  ].map(async (file) => parseCsv(await readFile(file, "utf8"))));
  const history = indexRows(counts, (row) => `${row.date}|${row.control_point}|${row.direction}`);
  const calendars = indexRows(calendar, (row) => row.date);
  const weather = indexRows(forecasts, (row) => row.date);
  const binary = (value) => value === "0" || value === "1" ? Number(value) : null;
  const holiday = (date) => {
    const row = calendars.get(date);
    if (!row) return null;
    const values = [binary(row.hk_holiday), binary(row.mainland_holiday)];
    return values.includes(1) ? 1 : values.includes(null) ? null : 0;
  };
  const passengers = (date, key) => {
    const value = history.get(`${date}|${key}`)?.passengers;
    if (!value?.trim()) return null;
    if (!Number.isSafeInteger(Number(value)) || Number(value) < 0) {
      throw new Error(`${date} ${key} 历史人次无效。`);
    }
    return Number(value);
  };
  return (date) => {
    validateDate(date);
    const row = calendars.get(date);
    const dates = Array.from({ length: 7 }, (_, index) => shifted(date, -index - 2));
    return {
      date, dates,
      flags: {
        hk_holiday: binary(row?.hk_holiday),
        mainland_holiday: binary(row?.mainland_holiday),
        mainland_makeup_workday: binary(row?.mainland_makeup_workday),
        previousHoliday: holiday(shifted(date, -1)),
        nextHoliday: holiday(shifted(date, 1)),
      },
      rain: weather.has(date) ? forecastLevel(weather.get(date)) : null,
      history: Object.fromEntries(groups.map(({ key }) => [
        key, dates.map((day) => passengers(day, key)),
      ])),
    };
  };
}

export async function readPredictionRequest(request) {
  let size = 0;
  const chunks = [];
  for await (const chunk of request) {
    size += chunk.length;
    if (size > 32768) throw new Error("预测输入过大。");
    chunks.push(chunk);
  }
  try {
    const value = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    validateDate(value?.date);
    return value;
  } catch {
    throw new Error("请提供完整且有效的预测输入。");
  }
}

export function runPrediction(payload, python) {
  // 批量模式只供本地验收。HTTP 入口在 readPredictionRequest 中要求单个目标日。
  const batch = Array.isArray(payload);
  return new Promise((resolve, reject) => {
    const args = ["-B", "-X", "utf8", worker];
    if (batch) args.push("--batch");
    const child = execFile(python, args, {
      windowsHide: true, timeout: batch ? 120000 : 45000, maxBuffer: 1024 * 1024,
      env: { ...process.env, PYTHONIOENCODING: "utf-8" },
    }, (error, stdout, stderr) => {
      if (error) {
        console.error(stderr || error.message);
        reject(new Error("模型运行失败。请确认服务使用 Python 3.13、已安装根目录 requirements.txt，并核对数据与参数版本。"));
        return;
      }
      try { resolve(JSON.parse(stdout)); }
      catch { reject(new Error("模型未返回有效结果。")); }
    });
    child.stdin.on("error", () => { /* execFile reports worker startup failures. */ });
    child.stdin.end(JSON.stringify(payload), "utf8");
  });
}
