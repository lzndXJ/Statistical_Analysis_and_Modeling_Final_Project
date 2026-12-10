import { readFile } from "node:fs/promises";

export const ports = [
  ["Lo Wu", "罗湖"],
  ["Lok Ma Chau Spur Line", "落马洲支线"],
  ["Shenzhen Bay", "深圳湾"],
];

export const directions = [
  ["arrival", "入境"],
  ["departure", "出境"],
];

export const groups = ports.flatMap(([port, label]) => directions.map(([direction, text]) => ({
  key: `${port}|${direction}`, port, direction, label, directionLabel: text,
})));

const evaluations = new URL("../../docs/最终评估/", import.meta.url);
const dayMs = 86_400_000;
const firstDay = "2026-06-01";
const lastDay = "2026-10-31";

export const sources = {
  daily: new URL("测试期逐日结果.csv", evaluations),
  regression: new URL("回归测试指标.csv", evaluations),
  classification: new URL("分类四方案最终对照/四方案分组指标.csv", evaluations),
  holidays: new URL("../../data/holidays.csv", import.meta.url),
  weather: new URL("../../data/weather_daily.csv", import.meta.url),
};

const scopes = [
  ["overall", "全部记录", "总体"],
  ["ordinary_weekday", "普通工作日", "普通工作日"],
  ["ordinary_weekend", "普通周末", "普通周末"],
  ["either_holiday", "两地至少一地放假", "两地至少一地放假"],
  ["hk_holiday", "香港公众假期", "香港公众假期"],
  ["mainland_holiday", "内地放假", "内地放假"],
  ["both_holidays", "两地同时放假", "两地同时放假"],
  ["mainland_makeup_workday", "内地补班", "内地补班"],
  ["weekend", "周末", "全部周末"],
  ["psr_medium_high_or_high", "显著降雨预报中高或高", "显著降雨预报中高或高"],
];

const regressionSchemes = ["linear_history", "linear_holiday", "linear_rain", "linear_weekday_rain"];
const classificationSchemes = ["朴素贝叶斯", "逻辑回归", "客流引导融合", "误差分布贝叶斯"];

export function parseCsv(text) {
  // The handoff contains BOM-prefixed CSVs and quoted values with commas.
  const lines = [];
  let fields = [];
  let field = "";
  let quoted = false;
  const input = text.replace(/^\uFEFF/, "");
  for (let i = 0; i < input.length; i++) {
    const char = input[i];
    if (quoted && char === '"' && input[i + 1] === '"') {
      field += '"';
      i++;
    } else if (char === '"') {
      quoted = !quoted;
    } else if (!quoted && (char === "," || char === "\n")) {
      fields.push(field);
      field = "";
      if (char === "\n") {
        if (fields.length > 1 || fields[0]) lines.push(fields);
        fields = [];
      }
    } else if (quoted || char !== "\r") {
      field += char;
    }
  }
  if (quoted) throw new Error("CSV 存在未闭合的引号");
  if (field || fields.length) lines.push([...fields, field]);
  const [header, ...rows] = lines;
  if (!header || new Set(header).size !== header.length) throw new Error("CSV 表头缺失或重复");
  return rows.map((row, index) => {
    if (row.length !== header.length) throw new Error(`CSV 第 ${index + 2} 行列数不一致`);
    return Object.fromEntries(header.map((key, column) => [key, row[column]]));
  });
}

function numeric(value, name) {
  if (!value?.trim() || !Number.isFinite(Number(value))) throw new Error(`${name} 缺失或无效`);
  return Number(value);
}

function flag(value, name) {
  if (value !== "True" && value !== "False") throw new Error(`${name} 不是布尔值`);
  return value === "True";
}

function indexRows(rows, keyFor) {
  const result = new Map();
  for (const row of rows) {
    const key = keyFor(row);
    if (result.has(key)) throw new Error(`交接表主键重复：${key}`);
    result.set(key, row);
  }
  return result;
}

const groupKey = (row) => `${row.control_point}|${row.direction}`;

function comparators(regressionRows, classificationRows) {
  const views = [
    ...scopes.map(([key, classification, label]) => ({
      key, label, regression: key, classification, group: "|",
    })),
    ...groups.map((group) => ({
      key: group.key, label: group.label + group.directionLabel,
      regression: "port_direction", classification: "口岸方向", group: group.key,
    })),
  ];
  const regression = indexRows(regressionRows, (row) => `${row.scope}:${groupKey(row)}:${row.model}`);
  const classification = indexRows(classificationRows.filter((row) => row.period === "测试期"),
    (row) => `${row.scope}:${groupKey(row)}:${row.scheme}`);
  return views.map((view) => {
    const regressionModels = regressionSchemes.map((scheme, index) => {
      const row = regression.get(`${view.regression}:${view.group}:${scheme}`);
      if (!row) throw new Error(`回归指标缺少 ${view.label} / ${scheme}`);
      return {
        name: row.scheme, final: index === 3,
        days: numeric(row.n_days, "天数"), count: numeric(row.n_rows, "记录数"),
        mae: numeric(row.mae, "MAE"), rmse: numeric(row.rmse, "RMSE"),
      };
    });
    const alertModels = classificationSchemes.map((scheme, index) => {
      const row = classification.get(`${view.classification}:${view.group}:${scheme}`);
      if (!row) throw new Error(`预警指标缺少 ${view.label} / ${scheme}`);
      const counts = Object.fromEntries(["tp", "fp", "fn", "tn", "n_alerts", "n_actual_high"]
        .map((field) => [field, numeric(row[field], field)]));
      const metrics = Object.fromEntries(["recall", "precision", "f2", "roc_auc"]
        .map((field) => [field, row[field]?.trim() ? numeric(row[field], field) : null]));
      return {
        name: index < 2 ? `原始${row.scheme}` : row.scheme, final: index === 3,
        days: numeric(row.n_days, "天数"), count: numeric(row.n_rows, "记录数"),
        threshold: numeric(row.alert_threshold, "概率门槛"), ...counts, ...metrics,
      };
    });
    return { key: view.key, label: view.label, regression: regressionModels, classification: alertModels };
  });
}

export async function loadDashboard() {
  const [daily, regression, classification, holidays, weather] = await Promise.all(
    ["daily", "regression", "classification", "holidays", "weather"]
      .map(async (key) => parseCsv(await readFile(sources[key], "utf8"))),
  );
  const byDay = indexRows(daily, (row) => `${row.date}|${groupKey(row)}`);
  const calendar = indexRows(holidays, (row) => row.date);
  const forecasts = indexRows(weather, (row) => row.date);
  const comparisons = comparators(regression, classification);
  const threshold = comparisons[0].classification.find((model) => model.final).threshold;
  const days = [];
  for (let at = Date.parse(firstDay); at <= Date.parse(lastDay); at += dayMs) {
    const date = new Date(at).toISOString().slice(0, 10);
    const info = calendar.get(date);
    const forecast = forecasts.get(date);
    if (!info || !forecast) throw new Error(`${date} 缺少日历或天气记录`);
    const rows = groups.map((group) => {
      const row = byDay.get(`${date}|${group.key}`);
      if (!row) throw new Error(`${date} 缺少 ${group.label}${group.directionLabel} 的结果`);
      const actual = numeric(row.actual_passengers, "实测客流");
      const predicted = numeric(row.predicted_passengers, "预计客流");
      const highLine = numeric(row.min_high_passengers, "P80 人数线");
      const probability = numeric(row.probability, "高客流概率");
      const actualHigh = flag(row.actual_high, "实际高客流");
      const alert = flag(row.alert, "预警");
      if (!Number.isInteger(actual) || actual < 0 || predicted < 0 || !Number.isInteger(highLine) ||
          highLine < 1 || probability < 0 || probability > 1 ||
          numeric(row.alert_threshold, "概率门槛") !== threshold ||
          actualHigh !== (actual >= highLine) || alert !== (probability >= threshold)) {
        throw new Error(`${date} ${group.label}${group.directionLabel} 的交接字段不一致`);
      }
      return { group: group.key, actual, predicted, highLine, probability, actualHigh, alert };
    });
    const labels = [];
    if (info.is_weekend === "1") labels.push("周末");
    if (info.hk_holiday === "1") labels.push(`香港 · ${info.hk_holiday_name}`);
    if (info.mainland_holiday === "1") labels.push(`内地 · ${info.mainland_holiday_name}`);
    if (info.mainland_makeup_workday === "1") labels.push(`内地补班 · ${info.mainland_makeup_workday_for}`);
    days.push({
      date, rows, labels: labels.length ? labels : ["普通工作日"],
      rain: forecast.forecast_psr,
    });
  }
  if (byDay.size !== days.length * groups.length) throw new Error("逐日预测结果包含测试期或六个方向以外的记录");
  return { days, groups, comparisons, threshold };
}
