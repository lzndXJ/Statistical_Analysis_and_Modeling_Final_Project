import assert from "node:assert/strict";
import test from "node:test";
import { loadDashboard } from "./data.mjs";
import { loadPredictionInputs, runPrediction, validateDate } from "./prediction.mjs";

const python = process.env.PREDICTION_PYTHON || "python";
const getInputs = loadPredictionInputs();

test("archived inputs provide D−2 through D−8 and allow filling unknown future data", async () => {
  const inputs = await getInputs;
  const sample = inputs("2026-10-04");
  assert.deepEqual(sample.dates, ["2026-10-02", "2026-10-01", "2026-09-30",
    "2026-09-29", "2026-09-28", "2026-09-27", "2026-09-26"]);
  assert.equal(Object.values(sample.history).flat().filter(Number.isFinite).length, 42);
  const future = inputs("2026-12-08");
  assert.ok(Object.values(future.history).flat().every((value) => value === null));
  assert.ok(Object.values(future.flags).every((value) => value === null));
  assert.throws(() => validateDate("2026-02-30"));
});

test("runtime inference matches acceptance example and changes for user-entered conditions", { timeout: 90000 }, async () => {
  const inputs = await getInputs;
  const sample = inputs("2026-10-04");
  const observed = await runPrediction(sample, python);
  assert.equal(observed.rows.length, 6, observed.error);
  const { days } = await loadDashboard();
  const expected = days.find((day) => day.date === sample.date).rows;
  for (let i = 0; i < 6; i++) {
    const row = observed.rows[i];
    assert.equal(row.group, expected[i].group);
    assert.ok(Math.abs(row.predicted - expected[i].predicted) < 1e-6);
    assert.ok(Math.abs(row.probability - expected[i].probability) < 1e-10);
    assert.equal(row.alert, expected[i].alert);
    assert.equal(row.highLine, expected[i].highLine);
    assert.ok(!Object.hasOwn(row, "actual"));
  }
  assert.equal(observed.rows.filter((row) => row.alert).length, 3);
  const scenario = {
    ...sample, date: "2026-12-08", rain: null,
    flags: Object.fromEntries(Object.keys(sample.flags).map((key) => [key, 0])),
    history: Object.fromEntries(Object.entries(sample.history).map(([key, counts]) => [key, counts.map((count) => Math.round(count * 0.65))])),
  };
  const modified = await runPrediction(scenario, python);
  assert.equal(modified.date, scenario.date);
  assert.equal(modified.rows.length, 6, modified.error);
  assert.ok(modified.rows.every((row, i) => row.predicted < observed.rows[i].predicted));
  assert.ok(modified.rows.some((row, i) => row.probability !== observed.rows[i].probability));
  scenario.history[observed.rows[0].group][0] = null;
  const invalid = await runPrediction(scenario, python);
  assert.match(invalid.error, /非负整数/);
});
