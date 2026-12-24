import { demoDate, rainLabels, risk, setupPrediction } from "./predict-ui.mjs";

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
    "2026-06-18": {label: "节前出境", group: "Lo Wu|departure"},
    "2026-07-26": {label: "台风日高估", group: "Lo Wu|arrival"},
    "2026-10-19": {label: "假期低估", group: "Shenzhen Bay|arrival"},
  },
  classification: {
    "2026-06-18": {label: "出境命中", group: "Lo Wu|departure"},
    "2026-07-26": {label: "六方向误报", group: "Shenzhen Bay|arrival"},
    "2026-08-05": {label: "深圳湾漏报", group: "Shenzhen Bay|departure"},
    "2026-10-04": {label: "六方向命中", group: "Lo Wu|departure"},
  },
};

const schemeNotes = {
  linear_history: "以历史客流、口岸方向和星期估计人次",
  linear_holiday: "加入两地假期和内地补班",
  linear_rain: "再加入次日显著降雨预报",
  linear_weekday_rain_corrected: "加入方向与星期的交互项，另比较节前修正前后",
  朴素贝叶斯: "假设给定客流类别后，各特征相互独立",
  逻辑回归: "用特征的线性组合估计达线的对数几率",
  贝叶斯网络: "用条件概率表示历史客流、日历等变量的依赖关系",
  误差分布概率模型: "按方向和日期类型，用相对客流的误差分布估计达线概率",
};

const modelFigures = {
  regression: [
    ["/figures/regression-total", "四种回归方案与节前修正的测试误差"],
    ["/figures/regression-scenarios", "分场景回归误差"],
  ],
  classification: [
    ["/figures/alert-total", "预警四方案 F₂、误报和漏报"],
    ["/figures/alert-scenarios", "分场景预警精确率"],
  ],
};

let data;
let dateIndex;
let view;
let groupKey;
let scope;
let task;
let trendDateIndex;
let prediction;

function writeUrl() {
  const params = new URLSearchParams({
    view, date: view === "predict" ? $("#predict-date").value : data.days[dateIndex].date, group: groupKey, task, scope,
  });
  if (view === "predict") params.set("mode", $("#predict").dataset.mode || "replay");
  history.replaceState(null, "", `?${params}`);
}

function showView(next) {
  if (next === "predict" && view && view !== next) prediction.syncReplayDate(data.days[dateIndex].date);
  if (view === "predict" && next !== view) prediction.resetVerification();
  view = next;
  const isModel = next === "daily" || next === "models";
  $("#daily-heading").hidden = !isModel;
  $("#model-summary").hidden = !isModel;
  $("#task-navigation").hidden = !isModel;
  $(".overview").hidden = next !== "daily" || task !== "regression";
  for (const button of $$("button[data-task]")) {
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
  if (regression) {
    const before = overall.find((model) => model.id === "linear_weekday_rain");
    const subset = data.comparisons.find((item) => item.key === "preholiday_departure").regression;
    const after = subset.find((model) => model.final);
    const base = subset.find((model) => model.id === "linear_weekday_rain");
    $("#model-rationale").textContent = `节前修正使总体 MAE 从 ${d(before.mae)} 降到 ${d(final.mae)} 人次。涉及的 ${after.days} 天共 ${after.count} 条出境记录，MAE 从 ${n(base.mae)} 降到 ${n(after.mae)} 人次，样本仍较少。`;
  } else {
    const network = overall.find((model) => model.id === "贝叶斯网络");
    $("#model-rationale").textContent = `验证期按 F₂ 选定门槛。测试期与贝叶斯网络相比，定版模型少漏报 ${network.fn - final.fn} 条，多误报 ${final.fp - network.fp} 条。值班人员需要核查更多提示。`;
  }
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

function caseNote(day) {
  const example = cases[task][day.date];
  if (!example) return "";
  const group = data.groups.find((item) => item.key === example.group);
  const row = day.rows.find((item) => item.group === group.key);
  const name = group.label + group.directionLabel;
  if (task === "regression") {
    const diff = row.actual - row.predicted;
    return `${name}预计 ${d(row.predicted)} 人次，实测 ${n(row.actual)} 人次，${diff > 0 ? "低估" : "高估"} ${d(Math.abs(diff))} 人次。`;
  }
  return `${name}达线概率 ${risk(row.probability)}，预警门槛约 ${p(data.threshold)}。实测 ${n(row.actual)} 人次，P80 人数线 ${n(row.highLine)} 人次，判为${outcome(row)[0]}。`;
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
  $("#rain").textContent = `次日显著降雨概率：${rainLabels[day.rain] ?? "暂无记录"}`;
  $("#case-buttons").innerHTML = Object.entries(cases[task]).map(([date, item]) =>
    `<button type="button" data-case="${date}" aria-pressed="${date === day.date}">${item.label}</button>`).join("");
  const predictedTotal = day.rows.reduce((sum, row) => sum + row.predicted, 0);
  const actualTotal = day.rows.reduce((sum, row) => sum + row.actual, 0);
  const counts = (predicate) => day.rows.filter(predicate).length;
  const values = regression ? [
    ["预计客流合计", predictedTotal, "人次"],
    ["实测客流合计", actualTotal, "人次"],
    ["实测 − 预计", actualTotal - predictedTotal, "人次"],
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
    ? "差值为实测减预计，正数表示低估。相对误差以实测为分母。"
    : "出入境以香港为参照。选择一个方向查看概率趋势。";
  const headers = regression ? ["预计人次", "实测人次", "误差", "相对误差"] :
    ["实测人次", "P80 人数线", "高客流概率", "模型预警", "回测判定"];
  $("#daily-header").innerHTML = `<tr><th scope="col">口岸 / 方向</th>${headers.map((label) => `<th scope="col">${label}</th>`).join("")}</tr>`;
  $("#daily-rows").innerHTML = day.rows.map((row, index) => {
    const group = data.groups[index];
    const [label, style] = outcome(row);
    const selected = row.group === groupKey;
    const error = row.actual - row.predicted;
    const cells = regression ? [
      ["预计人次", n(row.predicted), ` title="${d(row.predicted)} 人次"`],
      ["实测人次", n(row.actual)], ["误差", (error > 0 ? "+" : "") + n(error)],
      ["相对误差", row.actual ? p(error / row.actual) : "—"],
    ] : [
      ["实测人次", n(row.actual)], ["P80 人数线", n(row.highLine)], ["高客流概率", risk(row.probability)],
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
  $("#case-note").textContent = caseNote(day);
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
  const choices = data.comparisons.filter((item) => item[task].length);
  const selected = choices.find((item) => item.key === scope) ?? choices.find((item) => item.key === "overall");
  scope = selected.key;
  if ($("#scope").dataset.optionsFor !== task) {
    $("#scope").dataset.optionsFor = task;
    $("#scope").innerHTML = choices.map((item) =>
      `<option value="${clean(item.key)}">${clean(item.label)}</option>`).join("");
  }
  $("#scope").value = scope;
  const models = selected[task];
  const regression = task === "regression";
  const overall = scope === "overall";
  const metric = regression ? "mae" : overall ? "f2" : "precision";
  const format = regression ? d : overall ? fixed : p;
  const scale = regression ? Math.max(4000, Math.ceil(Math.max(...models.map((model) => model.mae)) / 4000) * 4000) : 1;
  const first = models[0];
  const final = models.find((model) => model.final);
  $("#model-title").textContent = regression ? "回归方案对照" : "高客流预警方案对照";
  $("#model-sample").textContent = `${selected.label} · ${n(first.days)} 天 / ${n(first.count)} 条`;
  $("#metric-note").textContent = regression
    ? "MAE 越低，平均偏差越小。末两行使用同一套回归参数，分别给出节前修正前后的误差。"
    : "精确率 = 命中数 ÷ 预警数，召回率 = 命中数 ÷ 实际高客流数。F₂ 对召回率赋予更高权重。";
  const metricName = regression ? "MAE" : overall ? "F₂" : "精确率";
  $("#metric-chart-title").textContent = regression ? "平均绝对误差（人次）" : overall ? "F₂ 得分" : "场景精确率";
  const measured = models.filter((model) => Number.isFinite(model[metric]));
  const bestValue = measured.length ? (regression ? Math.min(...measured.map((model) => model[metric])) :
    Math.max(...measured.map((model) => model[metric]))) : null;
  const leaders = measured.filter((model) => model[metric] === bestValue);
  const leaderNames = leaders.map((model) => model.name).join("、");
  const finalValue = format(final[metric]);
  const before = models.find((model) => model.id === "linear_weekday_rain");
  const difference = regression ? before.mae - final.mae : 0;
  const change = Math.abs(difference) < 0.005 ? "MAE 无变化" :
    `MAE ${difference > 0 ? "降低" : "增加"} ${d(Math.abs(difference))} 人次`;
  const headline = bestValue == null ? "当前分组无法计算" + metricName :
    `${leaderNames}的 ${metricName} ${regression ? "最低" : "最高"}（${format(bestValue)}）`;
  const detail = regression
    ? `节前修正后${change}。定版 MAE ${finalValue} 人次，RMSE ${d(final.rmse)} 人次。`
    : `定版预警 ${n(final.n_alerts)} 条，命中 ${n(final.tp)} 条，误报 ${n(final.fp)} 条，漏报 ${n(final.fn)} 条，正确未预警 ${n(final.tn)} 条。`;
  $("#model-detail").innerHTML = `<strong>${clean(selected.label)} · ${clean(headline)}</strong><span>${detail}</span>`;

  $("#scheme-description").innerHTML = models.filter((model) => model.id !== "linear_weekday_rain").map((model) =>
    `<div><strong>${modelName(model)}</strong><span>${schemeNotes[model.id]}</span></div>`).join("");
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
      ["误报", "fp", n], ["漏报", "fn", n], ["召回率", "recall", p],
      ["精确率", "precision", p], ["F₁", "f1", fixed], ["F₂", "f2", fixed], ["ROC-AUC", "roc_auc", fixed]];
  $(".metrics-table").classList.toggle("wide", !regression);
  $("#metric-header").innerHTML = `<tr><th scope="col">模型</th>${columns.map(([title]) => `<th scope="col">${title}</th>`).join("")}</tr>`;
  $("#metric-body").innerHTML = models.map((model) => `<tr class="${model.final ? "is-final" : ""}">
    <th scope="row">${modelName(model)}</th>${columns.map(([label, field, formatValue]) =>
      `<td data-label="${label}">${formatValue(model[field])}</td>`).join("")}</tr>`).join("");
  $("#metric-foot").textContent = (regression
    ? "误差按未取整人次计算。其他条件相同时，显著降雨预报由中变为高，预计客流约减少 5,213 人次。"
    : "各模型使用各自在验证期确定的门槛。“—”表示分组指标无定义。") + "场景可能重叠，样本数不可相加。";
  const download = $("#metrics-download");
  download.href = regression ? "/sources/regression.csv" : "/sources/classification.csv";
  download.download = regression ? "回归测试指标.csv" : "分类测试指标.csv";
  download.textContent = `下载全部场景的${regression ? "回归" : "分类"}测试指标 CSV`;
  if ($("#model-figures").dataset.figuresFor !== task) {
    $("#model-figures").dataset.figuresFor = task;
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
    : `<span><i class="key probability-line"></i>达线概率</span><span><i class="key limit"></i>门槛 ${p(data.threshold)}</span>
       <span class="hit-key">● 命中</span><span class="false-key">▲ 误报</span><span class="miss-key">◆ 漏报</span>`;
  $("#trend-chart").setAttribute("aria-label", regression
    ? `${title}，${inspectedDate} 实测 ${n(inspected.actual)} 人次，预计 ${n(inspected.predicted)} 人次`
    : `${title}，${inspectedDate} 高客流概率 ${risk(inspected.probability)}，${outcome(inspected)[0]}`);
  const dateInput = $("#trend-date");
  dateInput.min = days[0].date;
  dateInput.max = days.at(-1).date;
  dateInput.value = inspectedDate;
  $("#trend-date-error").hidden = true;
  $("#trend-prev-day").disabled = inspectedIndex === 0;
  $("#trend-next-day").disabled = inspectedIndex === rows.length - 1;
  const detail = regression
    ? [["实测", n(inspected.actual)], ["预计", n(inspected.predicted)], ["实测 − 预计", n(inspected.actual - inspected.predicted)]]
    : [["达线概率", risk(inspected.probability)], ["实际高客流", inspected.actualHigh ? "是" : "否"], ["回测判定", outcome(inspected)[0]]];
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
    ctx.strokeStyle = "#fff";
    ctx.lineWidth = 1;
    rows.forEach((row, index) => {
      if (!row.alert && !row.actualHigh) return;
      const cx = x(index);
      const cy = y(row.probability);
      const r = index === inspectedIndex ? 6 : 4.5;
      ctx.beginPath();
      if (row.alert && row.actualHigh) {
        ctx.fillStyle = "#206b5d";
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
      } else if (row.alert) {
        ctx.fillStyle = "#ae5a0d";
        ctx.moveTo(cx, cy - r);
        ctx.lineTo(cx + r, cy + r);
        ctx.lineTo(cx - r, cy + r);
      } else {
        ctx.fillStyle = "#a83736";
        ctx.moveTo(cx, cy - r);
        ctx.lineTo(cx + r, cy);
        ctx.lineTo(cx, cy + r);
        ctx.lineTo(cx - r, cy);
      }
      ctx.closePath();
      ctx.fill();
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
  const initialDate = params.get("date") || demoDate;
  dateIndex = data.days.findIndex((day) => day.date === initialDate);
  if (dateIndex < 0) dateIndex = data.days.findIndex((day) => day.date === demoDate);
  trendDateIndex = dateIndex;
  task = params.get("task") === "classification" ? "classification" : "regression";
  groupKey = data.groups.find((item) => item.key === params.get("group"))?.key ||
    cases[task][data.days[dateIndex].date]?.group || data.groups[0].key;
  scope = data.comparisons.find((item) => item.key === params.get("scope") && item[task].length)?.key || "overall";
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
  $("#scope").addEventListener("change", (event) => {
    scope = event.target.value;
    renderModels();
    writeUrl();
  });
  for (const button of $$("button[data-task]")) {
    button.addEventListener("click", () => {
      task = button.dataset.task;
      scope = "overall";
      showView("models");
    });
  }
  for (const button of $$("[data-view]")) button.addEventListener("click", () => showView(button.dataset.view));
  $(".brand").addEventListener("click", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    showView("predict");
  });
  prediction = setupPrediction(data, initialDate, params.get("mode"), (replayIndex) => {
    if (view !== "predict") return;
    if (replayIndex !== undefined) {
      dateIndex = trendDateIndex = replayIndex;
      groupKey = cases[task][data.days[replayIndex].date]?.group ?? groupKey;
    }
    writeUrl();
  });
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
