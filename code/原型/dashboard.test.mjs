import assert from "node:assert/strict";
import test from "node:test";
import { loadDashboard, parseCsv } from "./data.mjs";

const dashboard = loadDashboard();

test("CSV reader preserves BOM-aware headers and quoted fields across Windows checkouts", () => {
  assert.deepEqual(parseCsv('\uFEFFa,b\r\n"甲,乙","一""二"\r\n3,4'), [
    { a: "甲,乙", b: '一"二' }, { a: "3", b: "4" },
  ]);
});

test("daily results cover all six directions, with the frozen label and alert threshold", async () => {
  const { days, groups, threshold } = await dashboard;
  assert.equal(days.length, 153);
  assert.equal(days[0].date, "2026-06-01");
  assert.equal(days.at(-1).date, "2026-10-31");
  assert.equal(threshold, 0.39990297413365616);
  const groupKeys = groups.map((group) => group.key);
  for (const day of days) assert.deepEqual(day.rows.map((row) => row.group), groupKeys);
  const rows = days.flatMap((day) => day.rows);
  assert.equal(rows.length, 918);
  assert.equal(rows.filter((row) => row.actualHigh).length, 353);
  assert.equal(rows.filter((row) => row.alert).length, 283);
  const hits = rows.filter((row) => row.alert && row.actualHigh).length;
  assert.equal(hits, 259);
  assert.equal(rows.filter((row) => row.alert && !row.actualHigh).length, 24);
  assert.equal(rows.filter((row) => !row.alert && row.actualHigh).length, 94);
  const mae = rows.reduce((sum, row) => sum + Math.abs(row.predicted - row.actual), 0) / rows.length;
  const rmse = Math.sqrt(rows.reduce((sum, row) => sum + (row.predicted - row.actual) ** 2, 0) / rows.length);
  assert.equal(mae.toFixed(2), "10139.46");
  assert.equal(rmse.toFixed(2), "13195.93");
});

test("both tasks use the matching test-period group and preserve the four-model order", async () => {
  const { comparisons } = await dashboard;
  assert.equal(comparisons.length, 16);
  for (const { regression, classification } of comparisons) {
    assert.equal(regression.length, 4);
    assert.equal(classification.length, 4);
    assert.deepEqual(regression.map((model) => model.final), [false, false, false, true]);
    assert.deepEqual(classification.map((model) => model.final), [false, false, false, true]);
    assert.equal(new Set([...regression, ...classification].map((model) => model.count)).size, 1);
    assert.equal(new Set([...regression, ...classification].map((model) => model.days)).size, 1);
  }
  const overall = comparisons.find((view) => view.key === "overall");
  assert.equal(overall.regression[3].mae.toFixed(2), "10139.46");
  assert.equal(overall.classification[3].f2.toFixed(4), "0.7640");
  const holiday = comparisons.find((view) => view.key === "either_holiday");
  assert.deepEqual(holiday.classification.map((model) => model.tp), [41, 47, 36, 39]);
  assert.equal(holiday.classification[3].n_actual_high, 64);
  assert.equal(holiday.classification[3].count, 90);
});

test("demonstration cases include a holiday low estimate, false alarm and missed alert", async () => {
  const { days } = await dashboard;
  const find = (date, group) => days.find((day) => day.date === date).rows.find((row) => row.group === group);
  const holiday = find("2026-10-19", "Shenzhen Bay|arrival");
  assert.equal(holiday.actual, 140103);
  assert.equal(holiday.predicted.toFixed(2), "74698.38");
  assert.ok(holiday.alert && holiday.actualHigh);
  const falseAlarm = find("2026-07-26", "Shenzhen Bay|arrival");
  assert.equal((falseAlarm.probability * 100).toFixed(2), "99.41");
  assert.ok(falseAlarm.alert && !falseAlarm.actualHigh);
  const missed = find("2026-08-17", "Lo Wu|arrival");
  assert.equal((missed.probability * 100).toFixed(2), "1.16");
  assert.ok(!missed.alert && missed.actualHigh);
});
test("handoff example and a date without alerts retain all six directions", async () => {
  const { days } = await dashboard;
  const day = days.find((entry) => entry.date === "2026-10-04");
  assert.equal(day.rows.length, 6);
  assert.deepEqual(day.rows.filter((row) => row.alert).map((row) => row.group), [
    "Lo Wu|arrival", "Lok Ma Chau Spur Line|arrival", "Shenzhen Bay|arrival",
  ]);
  const [arrival, departure] = day.rows;
  assert.equal(Math.round(arrival.predicted), 131519);
  assert.equal((arrival.probability * 100).toFixed(2), "79.23");
  assert.equal(arrival.actual, 131454);
  assert.equal(arrival.highLine, 105348);
  assert.ok(arrival.actualHigh && arrival.alert);
  assert.equal(departure.actual, 108189);
  assert.equal(departure.highLine, 104626);
  assert.ok(departure.actualHigh && !departure.alert);
  const noAlert = days.find((day) => day.rows.every((row) => !row.alert));
  assert.equal(noAlert.date, "2026-06-01");
  assert.equal(noAlert.rows.length, 6);
});
