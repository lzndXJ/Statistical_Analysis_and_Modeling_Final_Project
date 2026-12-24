// 提交包只有 code 和 data。缺少报告 PNG 时，用相同的本地观测和指标绘制矢量图。
import { readFile } from "node:fs/promises";
import { groups, parseCsv, indexRows, passengerFile } from "./data.mjs";

const teal = "#08766f", blue = "#447da3", grey = "#506477", gold = "#b05e22";
const line = (x, y, x2, y2, color = "#d8e3ea", width = 1) =>
  `<line x1="${x}" y1="${y}" x2="${x2}" y2="${y2}" stroke="${color}" stroke-width="${width}"/>`;
function label(x, y, value, size = 16, anchor = "start", color = grey) {
  const text = String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  return `<text x="${x}" y="${y}" text-anchor="${anchor}" font-size="${size}" fill="${color}">${text}</text>`;
}
function chart(title, note, body) {
  return `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="640" viewBox="0 0 1200 640"
    font-family="Microsoft YaHei, Noto Sans CJK SC, sans-serif"><rect width="1200" height="640" fill="white"/>
    ${label(36, 43, title, 28, "start", "#152f45")}${label(36, 78, note, 18)}${body}</svg>`;
}

async function trafficPanels(trends) {
  const file = trends ? passengerFile : new URL("../../data/results/探索分析/日期类别客流统计.csv", import.meta.url);
  const table = parseCsv(await readFile(file, "utf8"));
  const categories = ["ordinary_weekday", "ordinary_weekend", "hk_holiday", "mainland_holiday", "mainland_makeup_workday"];
  const panels = groups.map(({ port, direction, label: name, directionLabel }, i) => {
    const data = table.filter(r => r.control_point === port && r.direction === direction);
    if (trends) data.sort((a, b) => a.date.localeCompare(b.date));
    const limit = Math.ceil(Math.max(...data.map(r => Number(trends ? r.passengers : r.max_passengers))) / 40000) * 4;
    const y = count => +(180 - 180 * count / (limit * 10000)).toFixed(2);
    let panel = label(160, -14, name + directionLabel, 19, "middle", "#19384f");
    for (let n = 0; n <= 4; n++) {
      panel += line(0, 180 - n * 45, 318, 180 - n * 45) + label(-9, 185 - n * 45, limit * n / 4, 14, "end");
    }
    if (trends) {
      let sum = 0, points = "";
      panel += '<g fill="#4f83a5" opacity=".48">';
      data.forEach((r, j) => {
        const x = (318 * j / (data.length - 1)).toFixed(2);
        panel += `<circle cx="${x}" cy="${y(r.passengers)}" r="1.35"/>`;
        sum += Number(r.passengers);
        if (j >= 28) sum -= Number(data[j - 28].passengers);
        if (j >= 27) points += `${x},${y(sum / 28)} `;
      });
      panel += `</g><polyline points="${points}" stroke="${teal}" fill="none" stroke-width="2"/>`;
      for (const j of [0, Math.floor(data.length / 2), data.length - 1]) {
        panel += label(318 * j / (data.length - 1), 204, data[j].date.slice(0, 7), 14, "middle");
      }
    } else {
      const indexed = indexRows(data, r => r.calendar_group);
      categories.forEach((key, j) => {
        const row = indexed.get(key), x = 32 + j * 63;
        const top = y(row.q3_passengers), bottom = y(row.q1_passengers), mid = y(row.median_passengers);
        panel += line(x, y(row.min_passengers), x, y(row.max_passengers), grey);
        panel += `<rect x="${x - 17}" y="${top}" width="34" height="${bottom - top}" fill="#c5deeb" stroke="${blue}"/>`;
        panel += line(x - 17, mid, x + 17, mid, teal, 3);
        panel += label(x, 204, ["工作日", "周末", "香港假期", "内地假期", "补班"][j], 14, "middle");
      });
    }
    return `<g transform="translate(${59 + 393 * Math.floor(i / 2)} ${133 + 262 * (i % 2)})">${panel}</g>`;
  });
  return chart(trends ? "三个口岸六个方向的逐日实测客流" : "日期类别与实际客流分布",
    trends ? "单位为万人次。散点为每日客流，实线为含当日的 28 天移动平均。" :
      "单位为万人次。箱体表示中间 50% 的观测，横线为中位数，竖线表示最小值至最大值。工作日与周末均为普通日。", panels.join(""));
}

function performance(route, comparisons) {
  const regression = route.startsWith("regression"), overall = route.endsWith("total");
  const task = regression ? "regression" : "classification";
  const byKey = indexRows(comparisons, row => row.key);
  const models = byKey.get("overall")[task];
  const scopes = ["ordinary_weekday", "ordinary_weekend", "either_holiday", "mainland_makeup_workday", "psr_medium_high_or_high"];
  const titles = overall ? (regression ? ["MAE（人次）", "RMSE（人次）"] : ["F₂ 分数", "误报（条）", "漏报（条）"]) :
    ["普通工作日", "普通周末", "至少一地放假", "内地补班", "预报中高或高"];
  const fields = regression ? ["mae", "rmse"] : ["f2", "fp", "fn"];
  const width = 844 / titles.length;
  let body = "";
  models.forEach((model, i) => {
    const y = 180 + i * 93;
    body += label(34, y + 9, model.name, 18, "start", model.final ? teal : grey);
    body += line(34, y + 46, 1166, y + 46);
  });
  titles.forEach((title, j) => {
    const key = overall ? fields[j] : regression ? "mae" : "precision";
    const rows = overall ? models : byKey.get(scopes[j])[task];
    const max = ["precision", "f2"].includes(key) ? 1 : Math.max(1, ...rows.map(r => r[key]));
    const x = 331 + j * width;
    body += label(x, 127, title, 18);
    rows.forEach((row, i) => {
      const v = row[key], y = 180 + i * 93;
      const text = v == null ? "—" : key === "precision" ? (100 * v).toFixed(2) + "%" :
        key === "f2" ? v.toFixed(4) : Math.round(v).toLocaleString("en-US");
      body += label(x, y, text, 19, "start", "#19384f");
      body += line(x, y + 17, x + width - 30, y + 17, "#ecf1f4", 10);
      if (v != null) body += line(x, y + 17, x + (width - 30) * v / max, y + 17, key === "fn" ? gold : row.final ? teal : blue, 10);
    });
  });
  const title = overall ? (regression ? "测试期的客流预测误差" : "测试期的预警表现") :
    regression ? "分场景平均绝对误差（人次）" : "分场景预警精确率";
  return chart(title, "绿色标记最终方案。条形长度在各列内比较。" + (overall ? "" : "各日期分组允许重叠，内地补班样本较少。"), body);
}

export function drawFigure(path, comparisons) {
  const route = path.split("/").at(-1);
  if (route === "daily-trends" || route === "calendar-comparison") return trafficPanels(route === "daily-trends");
  return performance(route, comparisons);
}
