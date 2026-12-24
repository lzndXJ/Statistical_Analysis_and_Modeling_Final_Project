import assert from "node:assert/strict";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { loadDashboard, sources } from "./data.mjs";
import { loadPredictionInputs, runPrediction, validateDate } from "./prediction.mjs";
import { createPrototypeServer } from "./server.mjs";

const python = process.env.PREDICTION_PYTHON || "python";
const getInputs = loadPredictionInputs();
const sampleDate = "2026-06-18";
const departure = "Lo Wu|departure";
const find = (output, key) => output.rows.find((row) => row.group === key);

test("归档窗口按自然日从 D−2 排到 D−8，未知标记和人次不填零", async () => {
  const inputs = await getInputs;
  const sample = inputs(sampleDate);
  assert.deepEqual(sample.dates, ["2026-06-16", "2026-06-15", "2026-06-14",
    "2026-06-13", "2026-06-12", "2026-06-11", "2026-06-10"]);
  assert.equal(Object.values(sample.history).flat().filter(Number.isFinite).length, 42);
  assert.equal(sample.rain, "High");
  assert.equal(sample.flags.nextHoliday, 1);
  assert.equal(inputs("2026-10-31").flags.nextHoliday, 0);
  assert.equal(inputs("2026-11-01").flags.nextHoliday, null);
  const future = inputs("2026-12-08");
  assert.ok(Object.values(future.history).flat().every((value) => value === null));
  assert.ok(Object.values(future.flags).every((value) => value === null));
  assert.equal(future.rain, null);
  for (const value of ["2026-05-31", "2026-06-31", "2026-11-31", "2026-6-1", null]) {
    assert.throws(() => validateDate(value));
  }
});

test("153 天的原始归档输入运行两套模型，逐一核对 918 个日期和方向", { timeout: 150000 }, async (t) => {
  const inputs = await getInputs;
  const { days, threshold } = await loadDashboard();
  const outputs = await runPrediction(days.map(({ date }) => inputs(date)), python);
  assert.equal(outputs.length, 153, outputs.error);
  const expected = new Map(days.flatMap((day) => day.rows.map((row) => [day.date + "|" + row.group, row])));
  assert.equal(expected.size, 918);
  let maxPassengers = 0;
  let maxProbability = 0;
  for (const output of outputs) {
    assert.equal(output.threshold, threshold);
    assert.equal(output.regressionModel, "星期交互降雨回归");
    assert.equal(output.classificationModel, "误差分布概率模型");
    assert.equal(output.rows.length, 6);
    for (const row of output.rows) {
      const key = output.date + "|" + row.group;
      const saved = expected.get(key);
      assert.ok(saved, key);
      expected.delete(key);
      assert.deepEqual(Object.keys(row).sort(), ["alert", "group", "highLine", "predicted", "probability"]);
      const countDiff = Math.abs(row.predicted - saved.predicted);
      const riskDiff = Math.abs(row.probability - saved.probability);
      assert.ok(countDiff < 1e-6, key + " 人次差 " + countDiff);
      assert.ok(riskDiff < 1e-10, key + " 概率差 " + riskDiff);
      maxPassengers = Math.max(maxPassengers, countDiff);
      maxProbability = Math.max(maxProbability, riskDiff);
      assert.equal(row.highLine, saved.highLine, key);
      assert.equal(row.alert, saved.alert, key);
    }
  }
  assert.equal(expected.size, 0);
  t.diagnostic(`918 条预计人次最大绝对差 ${maxPassengers}，概率最大绝对差 ${maxProbability}，人数线与预警均一致。`);
});

test("情景按本次日历、降雨和历史推理，恢复归档后完全复现", async () => {
  const inputs = await getInputs;
  const calendar = await readFile(sources.holidays);
  const sample = inputs(sampleDate);
  const withFlags = (changes) => ({ ...sample, flags: { ...sample.flags, ...changes } });
  const lower = structuredClone(sample);
  lower.history[departure][0] -= 15000;
  const weekend = inputs("2026-06-13");
  const makeup = withFlags({ mainland_makeup_workday: 1 });
  const outputs = await runPrediction([
    sample, { ...sample, rain: "Medium" }, { ...sample, rain: null },
    withFlags({ nextHoliday: 0 }), withFlags({ previousHoliday: 1 }),
    lower, { ...sample, date: "2026-12-08", rain: null },
    weekend, { ...weekend, flags: { ...weekend.flags, nextHoliday: 1 } },
    makeup, { ...makeup, flags: { ...makeup.flags, nextHoliday: 0 } },
    withFlags({ hk_holiday: 1 }), withFlags({ hk_holiday: 1, nextHoliday: 0 }),
    { ...sample, rain: "Medium High" }, { ...sample, rain: "Medium Low" }, { ...sample, rain: "Low" },
    inputs(sampleDate),
  ], python);
  assert.equal(outputs.length, 17, outputs.error);
  const [original, medium, missing, noEve, afterHoliday, changed, future, sat, satEve,
    work, workWithoutEve, holiday, holidayWithoutEve, mediumHigh, mediumLow, low, restored] = outputs;
  assert.equal(original.cutoff, "2026-06-17 18:00 HKT");
  for (const [output, count, percent] of [
    [original, 96975, "33.88"], [medium, 102188, "62.06"], [missing, 101233, "58.36"],
  ]) {
    const row = find(output, departure);
    assert.equal(Math.round(row.predicted), count);
    assert.equal((row.probability * 100).toFixed(2), percent);
  }
  assert.deepEqual(mediumHigh, original);
  assert.deepEqual(mediumLow, medium);
  assert.deepEqual(low, medium);
  assert.equal(Math.round(find(noEve, departure).predicted), 78069);
  assert.equal(find(noEve, departure).alert, false);
  for (const row of original.rows) {
    const delta = row.predicted - find(noEve, row.group).predicted;
    assert.equal(Math.round(delta), row.group.endsWith("|arrival") ? 0 : 18906);
    assert.equal(row.predicted, find(afterHoliday, row.group).predicted);
  }
  assert.notEqual(find(afterHoliday, departure).probability, find(original, departure).probability);
  assert.notEqual(find(changed, departure).predicted, find(original, departure).predicted);
  assert.notEqual(find(changed, departure).probability, find(original, departure).probability);
  assert.deepEqual(find(changed, "Lo Wu|arrival"), find(original, "Lo Wu|arrival"));
  // 周末和补班不触发回归修正，但分类仍使用节前标记。假期当日不属于节前。
  for (const [a, b] of [[sat, satEve], [work, workWithoutEve]]) {
    assert.equal(find(a, departure).predicted, find(b, departure).predicted);
    assert.notEqual(find(a, departure).probability, find(b, departure).probability);
  }
  assert.deepEqual(holiday, holidayWithoutEve);
  assert.equal(future.rows.length, 6);
  assert.equal(future.cutoff, "2026-12-07 18:00 HKT");
  assert.ok(future.rows.every((row) => !("actual" in row) && !("actualHigh" in row)));
  assert.deepEqual(restored, original);
  assert.deepEqual(await readFile(sources.holidays), calendar);
});

test("内地放假与补班同日返回 HTTP 400，香港公众假期可与内地补班并存", async (t) => {
  const server = await createPrototypeServer(python);
  t.after(() => server.close());
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const url = `http://127.0.0.1:${server.address().port}/api/predict`;
  const sample = (await getInputs)(sampleDate);
  for (const [hk_holiday, mainland_holiday, mainland_makeup_workday, status] of [
    [0, 1, 1, 400],
    [0, 1, 0, 200],
    [0, 0, 1, 200],
    [1, 0, 1, 200],
  ]) {
    const flags = { ...sample.flags, hk_holiday, mainland_holiday, mainland_makeup_workday };
    const response = await fetch(url, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...sample, flags }),
    });
    const result = await response.json();
    assert.equal(response.status, status, JSON.stringify(flags));
    if (status === 400) {
      assert.match(result.error, /内地假期.*内地补班/);
      assert.ok(!("rows" in result));
    } else {
      assert.equal(result.rows.length, 6);
    }
  }
});

test("缺少客流、未知假期或非法预报均拒绝推理", async () => {
  const sample = (await getInputs)(sampleDate);
  const badCounts = structuredClone(sample);
  badCounts.history[departure][0] = null;
  const badCalendar = { ...sample, flags: { ...sample.flags, previousHoliday: null } };
  const badRain = { ...sample, rain: "Unknown" };
  for (const [payload, message] of [[badCounts, /非负整数/], [badCalendar, /假期信息/], [badRain, /预报/]]) {
    assert.match((await runPrediction(payload, python)).error, message);
  }
});
