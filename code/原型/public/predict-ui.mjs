const $ = (selector) => document.querySelector(selector);
const integer = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 0 });
const percent = new Intl.NumberFormat("zh-CN", { style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const n = (value) => integer.format(value);
export const risk = (value) => value > 0 && value < 0.00005 ? "低于 0.01%" :
  value < 1 && value >= 0.99995 ? "高于 99.99%" : percent.format(value);
export const demoDate = "2026-06-18";
export const rainLabels = {Low: "低", "Medium Low": "中低", Medium: "中", "Medium High": "中高", High: "高"};
const flagNames = {
  hk_holiday: "香港公众假期", mainland_holiday: "内地假期", mainland_makeup_workday: "内地补班",
  previousHoliday: "前一天放假", nextHoliday: "后一天放假",
};
const flags = Object.keys(flagNames);
const dayMs = 86400000;
const cutoff = (date) => new Date(Date.parse(date) - dayMs).toISOString().slice(0, 10) + " 18:00";

const proportion = (value, scale) => Math.max(0, Math.min(100, value / scale * 100));
const volumeScale = (values) => Math.max(50000, Math.ceil(Math.max(...values) / 50000) * 50000);

function axis(scale) {
  return [0, scale / 2, scale].map((value) =>
    `<span>${value === 0 ? "0" : new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 1 }).format(value / 10000) + " 万"}</span>`).join("");
}

function bulletBar(value, threshold, scale, style) {
  return `<span class="bullet-track" aria-hidden="true">
    <span class="bullet-fill ${style}" style="width:${proportion(value, scale)}%"></span>
    <span class="bullet-limit" style="left:${proportion(threshold, scale)}%"></span>
  </span>`;
}

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "请求失败，请稍后重试。");
  return result;
}

export function setupPrediction(data, initialDate, initialMode, onSelectionChange) {
  const date = $("#predict-date");
  const form = $("#predict-form");
  const fields = $("#predict-fields");
  const details = $("#history-details");
  const status = $("#predict-status");
  const error = $("#predict-error");
  const mainlandFlags = [$("[data-flag=mainland_holiday]"), $("[data-flag=mainland_makeup_workday]")];
  const labels = new Map(data.groups.map((group) => [group.key, group.label + group.directionLabel]));
  let requestVersion = 0;
  let archive;
  let hasDraft = false;
  let result;
  let changes = [];
  let mode = "replay";
  const archiveScale = volumeScale(data.days.flatMap((day) =>
    day.rows.flatMap((row) => [row.predicted, row.highLine])));

  const firstDate = data.days[0].date;
  const lastDate = data.days.at(-1).date;
  const byDate = new Map(data.days.map((day) => [day.date, day]));
  const noAlertDate = data.days.find((day) => day.rows.every((row) => !row.alert))?.date;
  let lastReplayDate = byDate.has(initialDate) ? initialDate : demoDate;
  $("#replay-coverage").textContent = `测试期 ${firstDate} 至 ${lastDate} · ${data.days.length} 天`;
  $("#replay-no-alert").disabled = !noAlertDate;
  $("#replay-no-alert").title = noAlertDate || "";
  if (noAlertDate) $("#replay-no-alert").dataset.replay = noAlertDate;
  const shortcuts = document.querySelectorAll("[data-replay]");

  for (const flag of flags) {
    const select = form.querySelector(`[data-flag="${flag}"]`);
    select.innerHTML = '<option value="">请选择</option><option value="0">否</option><option value="1">是</option>';
  }

  function showError(message) {
    error.textContent = message;
    error.hidden = !message;
  }

  function validateCalendar() {
    const conflict = mainlandFlags.every((field) => field.value === "1");
    for (const field of mainlandFlags) field.setAttribute("aria-invalid", String(conflict));
    showError(conflict ? "内地假期和内地补班不能同时为“是”，请将其中一项改为“否”。" : "");
    if (conflict) status.textContent = "";
    return !conflict;
  }

  function resetVerification() {
    $("#actual-verification").hidden = true;
    $("#verification-rows").replaceChildren();
    $("#verification-summary").replaceChildren();
    $("#verification-note").textContent = "";
    $("#verification-finding").textContent = "";
    $("#verification-title").textContent = "事后核对";
    $("#check-actual").setAttribute("aria-expanded", "false");
    $("#check-actual").textContent = "事后核对实测客流";
  }

  function hideResult() {
    result = undefined;
    $("#prediction-result").hidden = true;
    $("#check-actual").hidden = true;
    resetVerification();
  }

  function dateError(message = "") {
    $("#replay-date-error").textContent = message;
    $("#replay-date-error").hidden = !message;
  }

  function selectReplay(value) {
    if (!byDate.has(value)) {
      date.value = lastReplayDate;
      dateError(`请选择 ${firstDate} 至 ${lastDate} 的日期。`);
      return;
    }
    lastReplayDate = value;
    date.value = value;
    dateError();
    const day = byDate.get(value);
    const index = data.days.indexOf(day);
    $("#replay-prev").disabled = index === 0;
    $("#replay-next").disabled = index === data.days.length - 1;
    for (const button of shortcuts) button.setAttribute("aria-pressed", String(value === button.dataset.replay));
    const predictionTime = cutoff(value);
    $("#predict-cutoff").textContent = predictionTime;
    $("#replay-calendar").textContent = day.labels.join(" / ");
    $("#replay-rain").textContent = "次日显著降雨预报：" + (rainLabels[day.rain] ?? "无预报");
    changes = [];
    const { regression, classification } = data.comparisons.find((item) => item.key === "overall");
    renderResult({
      date: value, cutoff: predictionTime + " HKT", threshold: data.threshold,
      regressionModel: regression.find((item) => item.final).name,
      classificationModel: classification.find((item) => item.final).name,
      rows: day.rows.map(({ group, predicted, highLine, probability, alert }) => ({ group, predicted, highLine, probability, alert })),
    });
    onSelectionChange(index);
  }

  function setMode(next) {
    mode = next;
    const replay = mode === "replay";
    ++requestVersion;
    date.disabled = false;
    $("#predict").dataset.mode = mode;
    $("#predict-fields").hidden = replay;
    $("#predict-fields").disabled = true;
    $("#replay-prev").hidden = !replay;
    $("#replay-next").hidden = !replay;
    $("#replay-context").hidden = !replay;
    $("#replay-cases").hidden = !replay;
    $("#replay-coverage").hidden = !replay;
    $("#reload-inputs").hidden = replay;
    $("#predict-time-label").textContent = "模拟预测时点（香港时间）";
    $("#prediction-intro").textContent = replay
      ? "入境、出境均以香港为参照。预计人次用于判断工作量，达线概率用于决定是否预警。"
      : "修改历史客流、日历或降雨预报，分别运行回归与分类模型。模拟情景不计入正式回测。";
    for (const button of document.querySelectorAll("[data-prediction-mode]")) {
      button.setAttribute("aria-pressed", String(button.dataset.predictionMode === mode));
    }
    if (replay) {
      date.max = lastDate;
      selectReplay(lastReplayDate);
    } else {
      date.removeAttribute("max");
      dateError();
      if (hasDraft) {
        // 回放只借用日期控件，情景表单里仍保留着尚未提交的输入。
        hideResult();
        date.value = archive.date;
        $("#predict-cutoff").textContent = cutoff(date.value);
        fields.disabled = false;
        $("#reload-inputs").disabled = false;
        if (validateCalendar()) status.textContent = "已保留上次未提交的输入。";
      } else {
        if (!date.validity.valid) date.value = lastReplayDate;
        loadInputs();
      }
      onSelectionChange();
    }
  }

  function historyCount() {
    const inputs = [...form.querySelectorAll("[data-history]")];
    const count = inputs.filter((input) => input.value !== "" && input.validity.valid).length;
    $("#history-progress").textContent = `${count} / 42 项`;
    return count;
  }

  function fillInputs(input) {
    archive = input;
    $("#history-header").innerHTML = "<tr><th scope='col'>口岸 / 方向</th>" +
      input.dates.map((day, index) => `<th scope="col">D−${index + 2}<small>${day.slice(5)}</small></th>`).join("") + "</tr>";
    $("#history-rows").innerHTML = data.groups.map(({key, label, directionLabel}) => `
      <tr><th scope="row">${label} <span class="direction">${directionLabel}</span></th>
      ${input.history[key].map((value, index) => `<td><input type="number" data-history="${key}" data-lag="${index}"
        aria-label="${label}${directionLabel} ${input.dates[index]} 客流人次" min="0" max="9007199254740991"
        step="1" inputmode="numeric" placeholder="人次" required value="${value ?? ""}"></td>`).join("")}</tr>`).join("");
    for (const flag of flags) form.querySelector(`[data-flag="${flag}"]`).value = input.flags[flag] ?? "";
    $("#predict-rain").value = input.rain ?? "";
    const count = historyCount();
    const complete = count === 42 && flags.every((flag) => input.flags[flag] != null);
    details.open = count !== 42;
    status.textContent = complete ? "已载入归档输入，可直接运行。" : "请补充空缺的历史客流和假期信息。";
    validateCalendar();
  }

  async function loadInputs() {
    const version = ++requestVersion;
    hideResult();
    archive = undefined;
    hasDraft = false;
    changes = [];
    dateError();
    showError("");
    fields.disabled = true;
    $("#reload-inputs").disabled = true;
    const value = date.value;
    if (!date.validity.valid) {
      $("#predict-cutoff").textContent = "—";
      status.textContent = "请填写有效的目标日期。";
      dateError("请选择 2026-06-01 或之后的日期。");
      $("#reload-inputs").disabled = false;
      return;
    }
    $("#predict-cutoff").textContent = cutoff(value);
    status.textContent = "正在读取目标日的输入…";
    try {
      const input = await requestJson(`/api/predict-inputs?date=${encodeURIComponent(value)}`);
      if (version !== requestVersion) return;
      fillInputs(input);
      fields.disabled = false;
    } catch (err) {
      if (version !== requestVersion) return;
      showError(err.message);
      // The status and error are inside the fieldset, but remain readable while disabled.
      status.textContent = "可重新读取数据。";
    } finally {
      if (version === requestVersion) $("#reload-inputs").disabled = false;
    }
  }

  function getPayload() {
    const history = Object.fromEntries(data.groups.map(({key}) => [key, []]));
    for (const input of form.querySelectorAll("[data-history]")) {
      history[input.dataset.history][Number(input.dataset.lag)] = input.valueAsNumber;
    }
    return {
      date: date.value,
      flags: Object.fromEntries(flags.map((flag) => {
        const value = form.querySelector(`[data-flag="${flag}"]`).value;
        return [flag, value === "" ? null : Number(value)];
      })),
      rain: $("#predict-rain").value || null,
      history,
    };
  }

  function changedInputs(payload) {
    const diff = [];
    const yesNo = (value) => value == null ? "待填" : value ? "是" : "否";
    if (archive.rain !== payload.rain) {
      diff.push(`降雨预报 ${rainLabels[archive.rain] ?? "无预报"} → ${rainLabels[payload.rain] ?? "无预报"}`);
    }
    for (const flag of flags) {
      if (archive.flags[flag] !== payload.flags[flag]) {
        diff.push(`${flagNames[flag]} ${yesNo(archive.flags[flag])} → ${yesNo(payload.flags[flag])}`);
      }
    }
    for (const { key } of data.groups) {
      const count = archive.history[key].filter((value, i) => value !== payload.history[key][i]).length;
      if (count) diff.push(`${labels.get(key)}历史客流 ${count} 项`);
    }
    return diff;
  }

  function renderResult(output) {
    result = output;
    $("#prediction-title").textContent = output.date + (mode === "replay" ? " · 次日预测" :
      changes.length ? " · 模拟情景" : " · 归档输入复算");
    $("#scenario-changes").hidden = !changes.length;
    $("#scenario-changes").textContent = changes.length ? changes.join("，") + "。不计入正式回测。" : "";
    const priorities = output.rows.filter((row) => row.alert).sort((a, b) => b.probability - a.probability);
    const busiest = output.rows.reduce((a, b) => a.predicted >= b.predicted ? a : b);
    $("#prediction-period").textContent = `${labels.get(busiest.group)}预计客流最多，约 ${n(busiest.predicted)} 人次。` +
      (priorities.length ? `${labels.get(priorities[0].group)}达线概率最高（${risk(priorities[0].probability)}）。` : "");
    $("#forecast-total").textContent = n(output.rows.reduce((sum, row) => sum + row.predicted, 0));
    $("#forecast-alerts").textContent = priorities.length;
    $("#forecast-priorities").replaceChildren();
    if (!priorities.length) $("#forecast-priorities").textContent = "六个方向均未达到预警门槛";
    for (const row of priorities) {
      const item = document.createElement("span");
      item.textContent = labels.get(row.group) + " " + risk(row.probability);
      $("#forecast-priorities").append(item);
    }
    $("#forecast-alert-scale").innerHTML = output.rows.map((row) =>
      `<i class="${row.alert ? "is-warning" : ""}"></i>`).join("");
    const scale = volumeScale([archiveScale, ...output.rows.flatMap((row) => [row.predicted, row.highLine])]);
    $("#volume-axis").innerHTML = axis(scale);
    $("#forecast-threshold-legend").textContent = risk(output.threshold);
    $("#forecast-rows").innerHTML = output.rows.map((row, index) => `
      <tr class="${row.alert ? "priority-row" : ""} ${index !== 0 && index % 2 === 0 ? "port-start" : ""}">
        <th scope="row">${labels.get(row.group)}</th>
        <td class="volume-cell" data-label="预计客流（人次）">
          <div class="chart-reading"><strong>${n(row.predicted)}</strong><small title="该方向高客流人数线">P80 ${n(row.highLine)}</small></div>
          ${bulletBar(row.predicted, row.highLine, scale, "volume")}
        </td>
        <td class="risk-cell" data-label="达线概率">
          <div class="chart-reading"><strong class="${row.alert ? "high-risk" : ""}">${risk(row.probability)}</strong></div>
          ${bulletBar(row.probability, output.threshold, 1, row.alert ? "warning" : "normal")}
        </td>
        <td class="status-cell" data-label="预警状态"><span class="forecast-status ${row.alert ? "warning-label" : "result-label"}"><i aria-hidden="true"></i>${row.alert ? "发出预警" : "未预警"}</span></td>
      </tr>`).join("");

    $("#forecast-models").textContent = `${output.regressionModel}估计人次。${output.classificationModel}独立估计达线概率，即使预计人次低于 P80 也可能预警。人员与通道安排由值班人员结合现场信息决定。`;
    $("#forecast-models").title = String(output.threshold);
    $("#check-actual").hidden = !byDate.has(output.date);
    resetVerification();
    $("#prediction-result").hidden = false;
  }

  async function predict(event) {
    event.preventDefault();
    if (mode !== "inference" || fields.disabled || archive?.date !== date.value) return;
    hideResult();
    if (!validateCalendar()) {
      mainlandFlags[0].focus();
      return;
    }
    const payload = getPayload();
    changes = changedInputs(payload);
    const version = ++requestVersion;
    date.disabled = true;
    $("#reload-inputs").disabled = true;
    fields.disabled = true;
    status.textContent = "正在运行定版回归及分类模型…";
    try {
      const output = await requestJson("/api/predict", {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload),
      });
      if (version !== requestVersion) return;
      renderResult(output);
      hasDraft = false;
      status.textContent = changes.length ? "模拟情景已计算，归档结果保持不变。" : "已用归档输入复算。";
      if ($("#prediction-title").getBoundingClientRect().top > innerHeight * 0.6) {
        $("#prediction-title").scrollIntoView({block: "start"});
      }
    } catch (err) {
      if (version !== requestVersion) return;
      showError(err.message);
      status.textContent = "请检查输入及模型服务后重试。";
      error.scrollIntoView({ block: "nearest" });
    } finally {
      if (version === requestVersion) {
        date.disabled = false;
        fields.disabled = false;
        $("#reload-inputs").disabled = false;
      }
    }
  }

  function verify() {
    if (!result) return;
    const section = $("#actual-verification");
    const button = $("#check-actual");
    if (!section.hidden) {
      resetVerification();
      button.focus({preventScroll: true});
      $("#prediction-title").scrollIntoView({block: "start"});
      return;
    }
    const day = byDate.get(result.date);
    if (!day) return;
    $("#verification-title").textContent = result.date + (changes.length ? " · 模拟情景核对" : " · 事后核对");
    const note = changes.length ? "模拟情景与实测的差异仅供比较，不计入正式回测。" :
      result.date === "2026-07-26" ? "当天最高为九号风球，此信息仅用于事后解释。" : "";
    $("#verification-note").textContent = `实测达到本方向 P80 人数线即为高客流。达线概率达到约 ${risk(result.threshold)} 时预警。差值为实测减预计，正数表示低估。${note}`;
    const counts = new Map([["命中", 0], ["误报", 0], ["漏报", 0], ["正确未预警", 0]]);
    const actualByGroup = new Map(day.rows.map((row) => [row.group, row.actual]));
    const largest = result.rows.reduce((a, b) =>
      Math.abs(actualByGroup.get(a.group) - a.predicted) >= Math.abs(actualByGroup.get(b.group) - b.predicted) ? a : b);
    const gap = actualByGroup.get(largest.group) - Math.round(largest.predicted);
    const missed = result.rows.filter((row) => !row.alert && actualByGroup.get(row.group) >= row.highLine);
    const reached = day.rows.filter((row) => row.actualHigh).length;
    const finding = missed.length
      ? `${missed.map((row) => labels.get(row.group)).join("、")}实际达线，但未发出预警。`
      : reached ? `${reached} 个实际达线方向均已预警。` : "六个方向的实测客流都未达到人数线。";
    $("#verification-finding").textContent = finding + (gap
      ? `人次偏差最大的是${labels.get(largest.group)}，${gap > 0 ? "低估" : "高估"} ${n(Math.abs(gap))} 人次。` : "");
    const scale = volumeScale([archiveScale, ...result.rows.flatMap((row) => [row.predicted, row.highLine, actualByGroup.get(row.group)])]);
    $("#verify-axis").innerHTML = axis(scale);
    $("#verification-rows").innerHTML = result.rows.map((row, index) => {
      const actual = actualByGroup.get(row.group);
      const high = actual >= row.highLine;
      const [label, style] = row.alert ? (high ? ["命中", "hit"] : ["误报", "false-alarm"])
        : (high ? ["漏报", "miss"] : ["正确未预警", ""]);
      counts.set(label, counts.get(label) + 1);
      const error = actual - Math.round(row.predicted);
      return `<tr class="${index !== 0 && index % 2 === 0 ? "port-start" : ""}">
        <th scope="row">${labels.get(row.group)}</th>
        <td class="verify-volume-cell" data-label="预计与实测客流">
          <div class="verify-reading"><small>预计</small><strong>${n(row.predicted)}</strong>${bulletBar(row.predicted, row.highLine, scale, "volume")}</div>
          <div class="verify-reading"><small>实测</small><strong>${n(actual)}</strong>${bulletBar(actual, row.highLine, scale, "observed")}</div>
          <small class="verify-limit">P80 人数线 ${n(row.highLine)}</small>
        </td>
        <td data-label="实测 − 预计"><span class="verify-error">${error > 0 ? "+" : ""}${n(error)}</span></td>
        <td data-label="模型预警">${row.alert ? "是" : "否"}</td>
        <td data-label="实测达线">${high ? "达线" : "未达线"}</td>
        <td data-label="预警判定"><span class="outcome-label result-label ${style}">${label}</span></td>
      </tr>`;
    }).join("");
    $("#verification-summary").innerHTML = [...counts].map(([label, count], index) =>
      `<div class="verification-stat ${["hit", "false-alarm", "miss", "correct"][index]}"><span>${label}</span> <strong>${count}</strong> <small>条</small></div>`).join("");

    section.hidden = false;
    button.setAttribute("aria-expanded", "true");
    button.textContent = "收起实测核对";
    section.scrollIntoView({block: "start"});
  }

  form.addEventListener("submit", predict);
  form.addEventListener("invalid", (event) => {
    if (event.target.hasAttribute("data-history")) details.open = true;
  }, true);
  form.addEventListener("input", (event) => {
    if (mode !== "inference" || event.target === date) return;
    hideResult();
    hasDraft = true;
    historyCount();
    if (validateCalendar()) status.textContent = "输入已修改，可重新计算。";
  });
  date.addEventListener("change", () => {
    if (mode === "replay") selectReplay(date.value);
    else {
      loadInputs();
      onSelectionChange();
    }
  });
  for (const [selector, shift] of [["#replay-prev", -1], ["#replay-next", 1]]) {
    $(selector).addEventListener("click", () => {
      const adjacent = data.days[data.days.findIndex((day) => day.date === lastReplayDate) + shift];
      if (adjacent) selectReplay(adjacent.date);
    });
  }
  for (const button of shortcuts) button.addEventListener("click", () => selectReplay(button.dataset.replay));
  for (const button of document.querySelectorAll("[data-prediction-mode]")) {
    button.addEventListener("click", () => {
      if (button.dataset.predictionMode !== mode) setMode(button.dataset.predictionMode);
    });
  }
  $("#reload-inputs").addEventListener("click", loadInputs);
  $("#check-actual").addEventListener("click", verify);
  $("#close-actual").addEventListener("click", verify);
  date.value = initialDate;
  setMode(initialMode === "inference" ? "inference" : "replay");
  return {
    resetVerification,
    syncReplayDate(value) {
      lastReplayDate = value;
      if (mode === "replay") selectReplay(value);
    },
  };
}
