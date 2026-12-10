import { setupPrediction } from "./predict-ui.mjs";

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const integer = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 0 });
const decimal = new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat("zh-CN", { style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const n = (value) => value == null ? "—" : integer.format(value);
const d = (value) => value == null ? "—" : decimal.format(value);
const p = (value) => value == null ? "—" : percent.format(value);
const fixed = (value) => value == null ? "—" : value.toFixed(4);
const clean = (value) => String(value).replace(/[&<>"']/g,
  (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));

const cases = {
  regression: {
    "2026-10-19": {label: "假期低估", group: "Shenzhen Bay|arrival", note: "重阳节补假。深圳湾入境实测 140,103 人次，预计 74,698.38 人次，低估 65,404.62 人次。"},
    "2026-07-26": {label: "台风日高估", group: "Lo Wu|arrival", note: "台风当天，罗湖入境预计 128,167.62 人次，实测 58,556 人次，高估 69,611.62 人次。当天最高热带气旋警告信号为九号，预测时点为三号。"},
  },
  classification: {
    "2026-10-19": {label: "假期命中", group: "Shenzhen Bay|arrival", note: "重阳节补假，深圳湾入境实测 140,103 人次，高于 P80 人数线 65,089。模型发出预警，判定为命中。"},
    "2026-07-26": {label: "台风日误报", group: "Shenzhen Bay|arrival", note: "深圳湾入境高客流概率为 99.41%，实测 52,115 人次低于人数线。结果为误报。"},
    "2026-08-17": {label: "低概率漏报", group: "Lo Wu|arrival", note: "罗湖入境高客流概率为 1.16%，实测 108,481 人次达到 P80 人数线，结果未发预警。"},
  },
};

const schemeNotes = {
  regression: [
    "历史客流、口岸方向与星期", "加入两地假期和内地补班",
    "再加入显著降雨预报", "再加入口岸方向与星期的交互项",
  ],
  classification: [
    "按类别特征估计高客流概率", "逻辑回归估计高客流概率",
    "客流回归与逻辑回归概率融合", "历史误差分布与贝叶斯概率融合",
  ],
};

const modelFigures = {
  regression: [
    ["/figures/regression-total", "回归四方案总体 MAE"],
    ["/figures/regression-scenarios", "回归四方案分日期 MAE"],
  ],
  classification: [
    ["/figures/alert-total", "预警四方案 F₂、误报和漏报"],
    ["/figures/alert-scenarios", "不同场景预警报中率"],
  ],
};

const rainfall = {
  Low: "低", "Medium Low": "中低", Medium: "中等", "Medium High": "中高", High: "高",
};

let data;
let dateIndex;
let view;
let groupKey;
let scope;
let task;
let trendDateIndex;

function writeUrl() {
  const params = new URLSearchParams({
    view, date: view === "predict" ? $("#predict-date").value : data.days[dateIndex].date, group: groupKey, task, scope,
  });
  if (view === "predict") params.set("mode", $("#predict").dataset.mode || "replay");
  history.replaceState(null, "", `?${params}`);
}

function showView(next) {
  view = next;
  const isModel = next === "daily" || next === "models";
  $("#daily-heading").hidden = !isModel;
  $("#model-summary").hidden = !isModel;
  $("#task-navigation").hidden = !isModel;
  $(".overview").hidden = next !== "daily" || task !== "regression";
  for (const button of $$("[data-task]")) {
    if (isModel && button.dataset.task === task) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  for (const panel of $$(".view")) panel.hidden = panel.id !== next;
  for (const button of $$("[data-view]")) {
    if (button.dataset.view === next) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  if (next === "daily") {
    renderDaily();
    renderOverview();
    renderTrend();
  }
  if (next === "models") renderModels();
  if (isModel) renderSummary();
  writeUrl();
}

function renderSummary() {
  const regression = task === "regression";
  const overall = data.comparisons.find((item) => item.key === "overall")[task];
  const final = overall.find((model) => model.final);
  $("#daily-heading-title").textContent = regression ? "回归模型 · 次日客流预测" : "分类模型 · 高客流预警";
  $("#selected-model").textContent = final.name;
  const values = regression
    ? [["MAE", d(final.mae) + " 人次"], ["RMSE", d(final.rmse) + " 人次"]]
    : [["F₂", fixed(final.f2)], ["召回率", p(final.recall)], ["精确率", p(final.precision)], ["误报 / 漏报", n(final.fp) + " / " + n(final.fn)]];
  $("#overall-metrics").innerHTML = values.map(([label, value]) => `<div><span>${label}</span><strong>${value}</strong></div>`).join("");
  $("#model-rationale").textContent = regression
    ? "四方案的定版模型依据验证期 MAE 选出，在固定测试期的总体 MAE 和 RMSE 也最低。"
    : "按验证期 F₂ 选型，定版在固定测试期 F₂ 最高。客流引导融合的 ROC-AUC 最高。";
}

function selectDay(index) {
  dateIndex = index;
  trendDateIndex = index;
  renderDaily();
  renderOverview();
  writeUrl();
}

function outcome(row) {
  if (row.alert) return row.actualHigh ? ["命中", "hit"] : ["误报", "false-alarm"];
  return row.actualHigh ? ["漏报", "miss"] : ["正确未预警", ""];
}

function renderDaily() {
  const day = data.days[dateIndex];
  const regression = task === "regression";
  $("#target-date").value = day.date;
  $("#date-error").hidden = true;
  $("#prev-day").disabled = dateIndex === 0;
  $("#next-day").disabled = dateIndex === data.days.length - 1;
  $("#calendar-label").textContent = day.labels.join(" / ");
  const previousDay = new Date(Date.parse(day.date) - 86_400_000).toISOString().slice(0, 10);
  $("#cutoff").textContent = `模拟预测时点 ${previousDay} 18:00 HKT`;
  $("#rain").textContent = `次日显著降雨概率：${rainfall[day.rain] ?? "暂无记录"}`;
  $("#case-buttons").innerHTML = Object.entries(cases[task]).map(([date, item]) =>
    `<button type="button" data-case="${date}" aria-pressed="${date === day.date}">${item.label}</button>`).join("");
  const predictedTotal = day.rows.reduce((sum, row) => sum + row.predicted, 0);
  const actualTotal = day.rows.reduce((sum, row) => sum + row.actual, 0);
  const counts = (predicate) => day.rows.filter(predicate).length;
  const values = regression ? [
    ["预计客流合计", predictedTotal, "人次"],
    ["实测客流合计", actualTotal, "人次"],
    ["合计误差", predictedTotal - actualTotal, "人次"],
    ["当日 MAE", day.rows.reduce((sum, row) => sum + Math.abs(row.predicted - row.actual), 0) / day.rows.length, "人次"],
  ] : [
    ["发出预警", counts((row) => row.alert), "/ 6 个方向"],
    ["实际高客流", counts((row) => row.actualHigh), "/ 6 个方向"],
    ["误报", counts((row) => row.alert && !row.actualHigh), "条"],
    ["漏报", counts((row) => !row.alert && row.actualHigh), "条"],
  ];
  $("#day-kpis").innerHTML = values.map(([title, value, unit]) => (
    `<div class="kpi"><p>${title}</p><strong>${n(value)}</strong><small>${unit}</small></div>`
  )).join("");

  $("#threshold-display").hidden = regression;
  $("#daily-note").textContent = regression
    ? "误差为预计减实测，相对误差以实测为分母。选择一个方向查看趋势。"
    : "出入境以香港为参照。选择一个方向查看概率趋势。";
  const headers = regression ? ["预计人次", "实测人次", "误差", "相对误差"] :
    ["实测人次", "P80 人数线", "高客流概率", "模型预警", "回测判定"];
  $("#daily-header").innerHTML = `<tr><th scope="col">口岸 / 方向</th>${headers.map((label) => `<th scope="col">${label}</th>`).join("")}</tr>`;
  $("#daily-rows").innerHTML = day.rows.map((row, index) => {
    const group = data.groups[index];
    const [label, style] = outcome(row);
    const selected = row.group === groupKey;
    const error = row.predicted - row.actual;
    const cells = regression ? [
      ["预计人次", n(row.predicted), ` title="${d(row.predicted)} 人次"`],
      ["实测人次", n(row.actual)], ["误差", (error > 0 ? "+" : "") + n(error)],
      ["相对误差", row.actual ? p(error / row.actual) : "—"],
    ] : [
      ["实测人次", n(row.actual)], ["P80 人数线", n(row.highLine)], ["高客流概率", p(row.probability)],
      ["模型预警", `<span class="result-label ${row.alert ? "alert-yes" : ""}">${row.alert ? "发出预警" : "未预警"}</span>`],
      ["回测判定", `<span class="result-label ${style}">${label}</span>`],
    ];
    return `<tr class="${selected ? "selected" : ""}">
      <th scope="row"><button type="button" class="group-button" data-group="${clean(row.group)}"
        aria-label="查看${clean(group.label + group.directionLabel)}趋势" aria-pressed="${selected}">
        <span>${clean(group.label)}</span><span class="direction">${clean(group.directionLabel)}</span></button></th>
      ${cells.map(([label, content, attributes = ""]) => `<td data-label="${label}"${attributes}>${content}</td>`).join("")}
    </tr>`;
  }).join("");
  $("#case-note").hidden = !cases[task][day.date];
  $("#case-note").textContent = cases[task][day.date]?.note ?? "";
  $("#trend-group").value = groupKey;
  renderTrend();
}

function selectGroup(next) {
  groupKey = next;
  trendDateIndex = dateIndex;
  $("#trend-group").value = next;
  for (const button of $$("[data-group]")) {
    const selected = button.dataset.group === next;
    button.setAttribute("aria-pressed", String(selected));
    button.closest("tr").classList.toggle("selected", selected);
  }
  renderTrend();
  writeUrl();
}

function modelName(model) {
  return clean(model.name) + (model.final ? '<span class="final-tag">（定版）</span>' : "");
}

function renderModels() {
  const selected = data.comparisons.find((item) => item.key === scope);
  const models = selected[task];
  const regression = task === "regression";
  const overall = scope === "overall";
  const metric = regression ? "mae" : overall ? "f2" : "recall";
  const format = regression ? d : overall ? fixed : p;
  const scale = regression ? Math.max(4000, Math.ceil(Math.max(...models.map((model) => model.mae)) / 4000) * 4000) : 1;
  const first = models[0];
  const final = models.find((model) => model.final);
  $("#model-title").textContent = regression ? "回归方案对照" : "高客流预警方案对照";
  $("#model-sample").textContent = `${selected.label} · ${n(first.days)} 天 / ${n(first.count)} 条`;
  $("#metric-note").textContent = regression ? "平均绝对误差（MAE），越低越好。" : overall ?
    "F₂ 越高越好，计算时比精确率更重视召回率。" : "报中率（召回率）= 命中数 ÷ 实际高客流记录数。";
  const metricName = regression ? "MAE" : overall ? "F₂" : "报中率";
  $("#metric-chart-title").textContent = regression ? "平均绝对误差（人次）" : overall ? "F₂ 得分" : "场景报中率";
  const measured = models.filter((model) => Number.isFinite(model[metric]));
  const bestValue = measured.length ? (regression ? Math.min(...measured.map((model) => model[metric])) :
    Math.max(...measured.map((model) => model[metric]))) : null;
  const leaders = measured.filter((model) => model[metric] === bestValue);
  const leaderNames = leaders.map((model) => model.name).join("、");
  const finalValue = format(final[metric]);
  $("#model-detail").innerHTML = `<strong>${clean(selected.label)} · ${bestValue == null ? "指标不可计算" :
    clean(leaderNames) + "的" + metricName + (regression ? "最低" : "最高") + "（" + format(bestValue) + "）"}</strong>
    <span>定版 ${metricName} ${finalValue}${regression ? " 人次" : ""}${regression
      ? " · RMSE " + d(final.rmse) + " 人次" : " · 实际高客流 " + n(final.n_actual_high) + " 条 · 命中 " + n(final.tp) + " 条 · 误报 " + n(final.fp) + " 条 · 漏报 " + n(final.fn) + " 条"}</span>`;

  $("#scheme-description").innerHTML = models.map((model, index) => `<div><strong>${modelName(model)}</strong><span>${schemeNotes[task][index]}</span></div>`).join("");
  const barRows = models.map((model) => `<div class="bar-row ${model.final ? "is-final" : ""} ${leaders.includes(model) ? "scene-leader" : ""}">
    <span>${modelName(model)}${leaders.includes(model) ? '<small class="leader-label">场景最优</small>' : ""}</span><div class="bar-track" aria-hidden="true"><span style="width:${(model[metric] ?? 0) / scale * 100}%"></span></div>
    <span class="measure">${format(model[metric])}</span></div>`).join("");
  const marks = [0, 0.25, 0.5, 0.75, 1].map((fraction) => {
    const label = regression ? n(fraction * scale) : overall ? String(fraction) : `${fraction * 100}%`;
    return `<span>${label}</span>`;
  }).join("");
  $("#bars").innerHTML = barRows + `<div class="bar-row bar-axis" aria-hidden="true"><div class="axis-labels">${marks}</div></div>`;

  const breakdown = $("#alert-breakdown");
  breakdown.hidden = regression;
  if (!regression) {
    const highCount = first.n_actual_high;
    breakdown.innerHTML = `<h3>实际高客流中的命中与漏报</h3>
      <div class="breakdown-legend"><span><i class="legend-sample observed"></i>命中</span><span><i class="legend-sample missed"></i>漏报</span><span>${n(highCount)} 条实际高客流</span></div>
      ${models.map((model) => `<div class="breakdown-row ${model.final ? "is-final" : ""}">
        <div><span>${clean(model.name)}</span><small>误报 ${n(model.fp)} 条</small></div>
        <div class="breakdown-track" aria-label="命中 ${model.tp} 条，漏报 ${model.fn} 条"><span class="hit-part" style="width:${highCount ? model.tp / highCount * 100 : 0}%"></span><span class="miss-part" style="width:${highCount ? model.fn / highCount * 100 : 0}%"></span></div>
        <div class="breakdown-values"><span>命中 ${n(model.tp)}</span><span>漏报 ${n(model.fn)}</span></div>
      </div>`).join("")}`;
  }

  const columns = regression
    ? [["记录数", "count", n], ["MAE（人次）", "mae", d], ["RMSE（人次）", "rmse", d]]
    : [["概率门槛", "threshold", p], ["预警", "n_alerts", n], ["命中", "tp", n],
      ["误报", "fp", n], ["漏报", "fn", n], ["报中率", "recall", p],
      ["精确率", "precision", p], ["F₂", "f2", fixed], ["ROC-AUC", "roc_auc", fixed]];
  $(".metrics-table").classList.toggle("wide", !regression);
  $("#metric-header").innerHTML = `<tr><th scope="col">模型</th>${columns.map(([title]) => `<th scope="col">${title}</th>`).join("")}</tr>`;
  $("#metric-body").innerHTML = models.map((model) => `<tr class="${model.final ? "is-final" : ""}">
    <th scope="row">${modelName(model)}</th>${columns.map(([, field, formatValue]) => `<td>${formatValue(model[field])}</td>`).join("")}</tr>`).join("");
  $("#metric-foot").textContent = regression
    ? "误差以未取整的预测人次计算。场景可以交叠，分场景样本量不能相加。"
    : "各模型使用验证期锁定的概率门槛。— 表示分组指标不可计算。场景可以交叠。";
  if ($("#model-figures").dataset.task !== task) {
    $("#model-figures").dataset.task = task;
    $("#model-figures").innerHTML = modelFigures[task].map(([link, label]) =>
      `<a href="${link}" target="_blank" rel="noopener"><img src="${link}" loading="lazy" alt="${label}">${label} ↗</a>`).join("");
  }
}

function canvasContext(canvas) {
  const { width, height } = canvas.getBoundingClientRect();
  if (!width || !height) return null;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  return { ctx, width, height };
}

function line(ctx, values, x, y) {
  ctx.beginPath();
  values.forEach((value, i) => i === 0 ? ctx.moveTo(x(i), y(value)) : ctx.lineTo(x(i), y(value)));
}

function renderOverview() {
  const chart = canvasContext($("#overview-chart"));
  if (!chart) return;
  const { ctx, width, height } = chart;
  const totals = data.days.map((day) => day.rows.reduce((sum, row) => sum + row.actual, 0));
  const range = Math.max(1, Math.max(...totals) - Math.min(...totals));
  const min = Math.min(...totals) - range * 0.14;
  const x = (index) => 5 + index / (totals.length - 1) * (width - 10);
  const y = (value) => 4 + (1 - (value - min) / (range * 1.24)) * (height - 8);
  const selected = $("#overview-date");
  selected.dateTime = data.days[dateIndex].date;
  selected.textContent = `所选 ${selected.dateTime.slice(5).replace("-", "/")}`;
  for (const fraction of [0.25, 0.5, 0.75]) {
    ctx.fillStyle = "#ecefed";
    ctx.fillRect(0, height * fraction, width, 1);
  }
  line(ctx, totals, x, y);
  ctx.strokeStyle = "#42796f";
  ctx.lineWidth = 1.6;
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(x(dateIndex), 0);
  ctx.lineTo(x(dateIndex), height);
  ctx.strokeStyle = "#8b9f99";
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.beginPath();
  ctx.arc(x(dateIndex), y(totals[dateIndex]), 4, 0, Math.PI * 2);
  ctx.fillStyle = "#206b5d";
  ctx.fill();
}

const trendRadius = 14;
const chartLeft = 43;
const chartRight = 14;

function renderTrend() {
  if ($("#daily").hidden) return;
  const chart = canvasContext($("#trend-chart"));
  if (!chart) return;
  const { ctx, width, height } = chart;
  const group = data.groups.findIndex((item) => item.key === groupKey);
  const start = Math.max(0, dateIndex - trendRadius);
  const days = data.days.slice(start, dateIndex + trendRadius + 1);
  const rows = days.map((day) => day.rows[group]);
  const regression = task === "regression";
  const actual = rows.map((row) => row.actual);
  const predicted = rows.map((row) => row.predicted);
  const probabilities = rows.map((row) => row.probability);
  const thresholds = rows.map(() => data.threshold);
  const inspectedIndex = trendDateIndex - start;
  const inspected = rows[inspectedIndex];
  const inspectedDate = days[inspectedIndex].date;
  const max = regression ? Math.max(40000, Math.ceil(Math.max(...actual, ...predicted) / 40_000) * 40_000) : 1;
  const left = chartLeft;
  const right = width - chartRight;
  const top = 16;
  const bottom = height - 23;
  const x = (index) => left + index / (rows.length - 1) * (right - left);
  const y = (value) => bottom - (value / max) * (bottom - top);
  const title = data.groups[group].label + data.groups[group].directionLabel;
  $("#trend-title").textContent = regression ? "客流趋势" : "高客流概率趋势";
  $("#trend-period").textContent = `${title} · ${days[0].date.slice(5)} 至 ${days.at(-1).date.slice(5)}${regression ? " · 人次" : ""}`;
  $("#trend-legend").innerHTML = regression
    ? '<span><i class="key actual"></i>实测</span><span><i class="key predicted"></i>预计</span>'
    : '<span><i class="key probability-line"></i>高客流概率</span><span><i class="key limit"></i>预警门槛</span><span><i class="key dot"></i>实际高客流</span>';
  $("#trend-chart").setAttribute("aria-label", regression
    ? `${title}，${inspectedDate} 实测 ${n(inspected.actual)} 人次，预计 ${n(inspected.predicted)} 人次`
    : `${title}，${inspectedDate} 高客流概率 ${p(inspected.probability)}，${outcome(inspected)[0]}`);
  const dateInput = $("#trend-date");
  dateInput.min = days[0].date;
  dateInput.max = days.at(-1).date;
  dateInput.value = inspectedDate;
  $("#trend-date-error").hidden = true;
  $("#trend-prev-day").disabled = inspectedIndex === 0;
  $("#trend-next-day").disabled = inspectedIndex === rows.length - 1;
  const detail = regression
    ? [["实测", n(inspected.actual)], ["预计", n(inspected.predicted)], ["误差", n(inspected.predicted - inspected.actual)]]
    : [["概率", p(inspected.probability)], ["实际高客流", inspected.actualHigh ? "是" : "否"], ["回测判定", outcome(inspected)[0]]];
  $("#trend-detail").innerHTML = `<dl>${detail.map(([label, value]) => `<div><dt>${label}</dt><dd>${value}</dd></div>`).join("")}</dl>`;
  $("#use-trend-date").disabled = trendDateIndex === dateIndex;
  ctx.font = "11px 'Microsoft YaHei', sans-serif";
  ctx.fillStyle = "#516763";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let i = 0; i <= 4; i++) {
    const value = i * max / 4;
    ctx.fillText(regression ? (value ? `${value / 10000} 万` : "0") : `${value * 100}%`, left - 7, y(value));
    ctx.beginPath();
    ctx.moveTo(left, y(value));
    ctx.lineTo(right, y(value));
    ctx.strokeStyle = "#e3ebef";
    ctx.stroke();
  }
  ctx.fillStyle = "#0b73671a";
  ctx.fillRect(x(inspectedIndex) - 2, top, 4, bottom - top);
  const seriesList = regression ? [[predicted, "#335fa5", [5, 4]], [actual, "#206b5d", []]] :
    [[thresholds, "#667888", [2, 4]], [probabilities, "#335fa5", []]];
  for (const [series, color, dash] of seriesList) {
    ctx.setLineDash(dash);
    line(ctx, series, x, y);
    ctx.lineWidth = 2;
    ctx.strokeStyle = color;
    ctx.stroke();
    if (series !== thresholds) {
      ctx.beginPath();
      ctx.arc(x(inspectedIndex), y(series[inspectedIndex]), 3.5, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
    }
  }
  ctx.setLineDash([]);
  if (!regression) {
    ctx.strokeStyle = "#206b5d";
    ctx.lineWidth = 1.5;
    rows.forEach((row, index) => {
      if (!row.actualHigh) return;
      ctx.beginPath();
      ctx.arc(x(index), y(row.probability), 4.5, 0, Math.PI * 2);
      ctx.stroke();
    });
  }
  const ticks = new Set([0, Math.floor((rows.length - 1) / 2), rows.length - 1]);
  ctx.fillStyle = "#516763";
  ctx.textAlign = "center";
  for (const tick of ticks) ctx.fillText(days[tick].date.slice(5).replace("-", "/"), Math.min(x(tick), width - 18), height - 9);
}

function selectTrendDay(index) {
  trendDateIndex = index;
  renderTrend();
}

async function init() {
  const response = await fetch("/api/dashboard");
  if (!response.ok) throw new Error(`数据服务返回 ${response.status}`);
  data = await response.json();
  const params = new URLSearchParams(location.search);
  const initialDate = params.get("date") || "2026-10-19";
  dateIndex = Math.max(0, data.days.findIndex((day) => day.date === initialDate));
  trendDateIndex = dateIndex;
  task = params.get("task") === "classification" ? "classification" : "regression";
  groupKey = data.groups.find((item) => item.key === params.get("group"))?.key ||
    cases[task][data.days[dateIndex].date]?.group || data.groups[0].key;
  scope = data.comparisons.find((item) => item.key === params.get("scope"))?.key || "overall";
  $("#coverage").textContent = `${data.days[0].date} — ${data.days.at(-1).date}`;
  $("#day-count").textContent = `${n(data.days.length)} 天`;
  $("#row-count").textContent = `${n(data.days.length * data.groups.length)} 条记录`;
  $("#daily-threshold").textContent = p(data.threshold);
  $("#daily-threshold").title = String(data.threshold);
  $("#full-threshold").textContent = `${data.threshold}（约 ${p(data.threshold)}）`;
  const dateInput = $("#target-date");
  dateInput.min = data.days[0].date;
  dateInput.max = data.days.at(-1).date;
  dateInput.addEventListener("change", () => {
    const index = data.days.findIndex((day) => day.date === dateInput.value);
    if (index >= 0) selectDay(index);
    else {
      dateInput.value = data.days[dateIndex].date;
      $("#date-error").textContent = `请选择 ${dateInput.min} 至 ${dateInput.max} 之间的日期。`;
      $("#date-error").hidden = false;
    }
  });
  $("#prev-day").addEventListener("click", () => selectDay(dateIndex - 1));
  $("#next-day").addEventListener("click", () => selectDay(dateIndex + 1));
  $("#case-buttons").addEventListener("click", (event) => {
    const button = event.target.closest("[data-case]");
    if (!button) return;
    const date = button.dataset.case;
    groupKey = cases[task][date].group;
    selectDay(data.days.findIndex((day) => day.date === date));
  });
  $("#daily-rows").addEventListener("click", (event) => {
    const button = event.target.closest("[data-group]");
    if (button) {
      selectGroup(button.dataset.group);
      if (!matchMedia("(min-width: 1100px)").matches) $("#trend-title").scrollIntoView({ block: "center" });
    }
  });
  $("#trend-group").innerHTML = data.groups.map(({ key, label, directionLabel }) =>
    `<option value="${clean(key)}">${clean(label + directionLabel)}</option>`).join("");
  $("#trend-group").addEventListener("change", (event) => selectGroup(event.target.value));
  $("#trend-prev-day").addEventListener("click", () => selectTrendDay(trendDateIndex - 1));
  $("#trend-next-day").addEventListener("click", () => selectTrendDay(trendDateIndex + 1));
  $("#trend-date").addEventListener("change", (event) => {
    const input = event.target;
    const index = data.days.findIndex((day) => day.date === input.value);
    if (index >= 0 && input.validity.valid) {
      selectTrendDay(index);
      return;
    }
    input.value = data.days[trendDateIndex].date;
    const error = $("#trend-date-error");
    error.textContent = `请选择 ${input.min} 至 ${input.max} 之间的日期。`;
    error.hidden = false;
  });
  $("#use-trend-date").addEventListener("click", () => {
    selectDay(trendDateIndex);
    $("#target-date").focus({ preventScroll: true });
    $("#target-date").scrollIntoView({ block: "nearest" });
  });
  $("#scope").innerHTML = data.comparisons.map((item) =>
    `<option value="${clean(item.key)}">${clean(item.label)}</option>`).join("");
  $("#scope").value = scope;
  $("#scope").addEventListener("change", (event) => {
    scope = event.target.value;
    renderModels();
    writeUrl();
  });
  for (const button of $$("[data-task]")) {
    button.addEventListener("click", () => {
      task = button.dataset.task;
      scope = "overall";
      $("#scope").value = scope;
      showView("models");
    });
  }
  for (const button of $$("[data-view]")) button.addEventListener("click", () => showView(button.dataset.view));
  setupPrediction(data, params.get("date") || "2026-10-04", params.get("mode"), () => { if (view === "predict") writeUrl(); });
  const initialView = ["daily", "models", "sources", "predict"].includes(params.get("view")) ? params.get("view") : "predict";
  showView(initialView);
  $("#load-state").hidden = true;
  const observer = new ResizeObserver(() => {
    renderOverview();
    renderTrend();
  });
  observer.observe($("#overview-chart"));
  observer.observe($("#trend-chart"));
}

init().catch((error) => {
  $("#load-state").textContent = `无法载入回测结果。请确认本地原型服务仍在运行，然后刷新页面。${error.message}`;
});
