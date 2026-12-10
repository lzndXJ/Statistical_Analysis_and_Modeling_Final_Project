import { execFile } from "node:child_process";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { groups, parseCsv, sources } from "./data.mjs";

const dayMs = 86400000;
const worker = fileURLToPath(new URL("predict.py", import.meta.url));

export function validateDate(date) {
  if (typeof date !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(date) ||
      date < "2026-06-01" || !Number.isFinite(Date.parse(date)) ||
      new Date(date).toISOString().slice(0, 10) !== date) {
    throw new Error("目标日须为 2026-06-01 或之后的有效日期。");
  }
  return date;
}

const shifted = (date, offset) => new Date(Date.parse(date) + offset * dayMs).toISOString().slice(0, 10);

export async function loadPredictionInputs() {
  const [counts, calendar, forecasts] = await Promise.all([
    new URL("../../data/passenger_daily.csv", import.meta.url), sources.holidays, sources.weather,
  ].map(async (file) => parseCsv(await readFile(file, "utf8"))));
  const history = new Map(counts.map((row) => [
    `${row.date}|${row.control_point}|${row.direction}`, Number(row.passengers),
  ]));
  const calendars = new Map(calendar.map((row) => [row.date, row]));
  const weather = new Map(forecasts.map((row) => [row.date, row.forecast_psr || null]));
  const holiday = (date) => {
    const row = calendars.get(date);
    return row ? Number(row.hk_holiday === "1" || row.mainland_holiday === "1") : null;
  };
  return (date) => {
    validateDate(date);
    const row = calendars.get(date);
    const dates = Array.from({ length: 7 }, (_, index) => shifted(date, -index - 2));
    return {
      date, dates,
      flags: {
        hk_holiday: row ? Number(row.hk_holiday) : null,
        mainland_holiday: row ? Number(row.mainland_holiday) : null,
        mainland_makeup_workday: row ? Number(row.mainland_makeup_workday) : null,
        previousHoliday: holiday(shifted(date, -1)),
        nextHoliday: holiday(shifted(date, 1)),
      },
      rain: weather.get(date) ?? null,
      history: Object.fromEntries(groups.map(({ key }) => [
        key, dates.map((day) => history.get(`${day}|${key}`) ?? null),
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
  return new Promise((resolve, reject) => {
    const child = execFile(python, ["-X", "utf8", worker], {
      windowsHide: true, timeout: 45000, maxBuffer: 1024 * 1024,
      env: { ...process.env, PYTHONIOENCODING: "utf-8" },
    }, (error, stdout, stderr) => {
      if (error) {
        console.error(stderr || error.message);
        reject(new Error("模型运行失败，请检查 Python 及 requirements.txt 依赖和仓库数据。"));
        return;
      }
      try { resolve(JSON.parse(stdout)); }
      catch { reject(new Error("模型未返回有效结果。")); }
    });
    child.stdin.on("error", () => { /* execFile reports worker startup failures. */ });
    child.stdin.end(JSON.stringify(payload), "utf8");
  });
}
