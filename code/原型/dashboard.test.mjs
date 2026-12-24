import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { once } from "node:events";
import test from "node:test";
import { buildDashboard, loadDashboard, parseCsv, sources } from "./data.mjs";
import { createPrototypeServer } from "./server.mjs";
import { drawFigure } from "./figures.mjs";

const dashboard = loadDashboard();
const total = (rows, predicate) => rows.filter(predicate).length;
const outcomes = (rows) => [
  total(rows, (r) => r.alert && r.actualHigh), total(rows, (r) => r.alert && !r.actualHigh),
  total(rows, (r) => !r.alert && r.actualHigh), total(rows, (r) => !r.alert && !r.actualHigh),
];

test("CSV 兼容 BOM、引号、逗号与 Windows 换行", () => {
  assert.deepEqual(parseCsv('\uFEFFa,b\r\n"甲,乙","一""二"\r\n3,4'), [
    { a: "甲,乙", b: '一"二' }, { a: "3", b: "4" },
  ]);
  assert.throws(() => parseCsv("a,a\n1,2"), /表头/);
});

test("153 天覆盖六个方向，按未取整的逐日结果复核总体指标", async () => {
  const { days, groups, threshold } = await dashboard;
  assert.equal(days.length, 153);
  assert.equal(days[0].date, "2026-06-01");
  assert.equal(days.at(-1).date, "2026-10-31");
  assert.equal(threshold, 0.08854934592112562);
  for (const day of days) {
    assert.deepEqual(day.rows.map((r) => r.group), groups.map((g) => g.key));
    assert.deepEqual(day.rows.map((r) => r.highLine), [105348, 104626, 93448, 90852, 65089, 62684]);
  }
  const rows = days.flatMap((day) => day.rows);
  assert.equal(rows.length, 918);
  const [tp, fp, fn, tn] = outcomes(rows);
  assert.deepEqual([tp, fp, fn, tn], [340, 111, 13, 454]);
  assert.equal(tp + fp, 451);
  assert.equal((5 * tp / (5 * tp + 4 * fn + fp)).toFixed(4), "0.9125");
  assert.equal((100 * tp / (tp + fp)).toFixed(2), "75.39");
  assert.equal((100 * tp / (tp + fn)).toFixed(2), "96.32");
  const mae = rows.reduce((sum, r) => sum + Math.abs(r.predicted - r.actual), 0) / rows.length;
  const rmse = Math.sqrt(rows.reduce((sum, r) => sum + (r.predicted - r.actual) ** 2, 0) / rows.length);
  assert.equal(mae.toFixed(2), "9971.78");
  assert.equal(rmse.toFixed(2), "12954.22");
});

test("交接说明 5.2 的七个目标日，包含两种无预警情况", async () => {
  const { days } = await dashboard;
  const rows = (date) => days.find((day) => day.date === "2026-" + date).rows;
  for (const [date, counts] of [
    ["06-01", [0, 1, 0, 5]], ["06-02", [0, 0, 0, 6]], ["06-18", [3, 0, 0, 3]],
    ["07-26", [0, 6, 0, 0]], ["08-05", [0, 0, 2, 4]], ["10-04", [6, 0, 0, 0]], ["10-31", [6, 0, 0, 0]],
  ]) {
    assert.deepEqual(outcomes(rows(date)), counts, date);
  }
  const [only] = rows("06-01").filter((row) => row.alert);
  assert.equal(only.group, "Shenzhen Bay|arrival");
  assert.equal((only.probability * 100).toFixed(2), "35.93");
  assert.ok(rows("06-18").every((row) => row.alert === row.group.endsWith("|departure")));
  const departure = rows("06-18").find((row) => row.group === "Lo Wu|departure");
  assert.equal(Math.round(departure.predicted), 96975);
  assert.equal(departure.actual, 126942);
  assert.equal(Math.round(departure.actual - departure.predicted), 29967);
  assert.equal((departure.probability * 100).toFixed(2), "33.88");
  assert.deepEqual(rows("08-05").filter((row) => row.actualHigh).map((row) => row.group),
    ["Shenzhen Bay|arrival", "Shenzhen Bay|departure"]);
  const [inbound, outbound] = rows("10-04");
  assert.equal((inbound.probability * 100).toFixed(2), "94.90");
  assert.equal((outbound.probability * 100).toFixed(2), "37.68");
  assert.equal(outbound.actual, 108189);
});

test("按模型标识和场景取指标，节前工作日出境仅有回归结果", async () => {
  const { comparisons } = await dashboard;
  assert.equal(comparisons.length, 17);
  for (const { key, regression, classification } of comparisons) {
    assert.equal(regression.length, 5);
    assert.deepEqual(regression.filter((m) => m.final).map((m) => m.id), ["linear_weekday_rain_corrected"]);
    if (key === "preholiday_departure") {
      assert.deepEqual(classification, []);
      assert.equal(regression[0].count, 12);
      assert.equal(regression[0].days, 4);
      assert.deepEqual(regression.slice(-2).map((m) => Math.round(m.mae)), [22241, 9414]);
    } else {
      assert.deepEqual(classification.map((m) => m.name), ["朴素贝叶斯", "逻辑回归", "贝叶斯网络", "误差分布概率模型"]);
      assert.deepEqual(classification.filter((m) => m.final).map((m) => m.id), ["误差分布概率模型"]);
      assert.equal(new Set(classification.map((m) => m.threshold)).size, 4);
    }
    assert.equal(new Set([...regression, ...classification].map((m) => m.count)).size, 1);
    assert.equal(new Set([...regression, ...classification].map((m) => m.days)).size, 1);
  }
  const overall = comparisons.find((item) => item.key === "overall");
  assert.deepEqual(overall.regression.slice(-2).map((m) => m.mae.toFixed(2)), ["10139.46", "9971.78"]);
  const final = overall.classification.find((m) => m.final);
  assert.deepEqual([final.f1, final.f2, final.roc_auc].map((v) => v.toFixed(4)), ["0.8458", "0.9125", "0.9547"]);
  const network = overall.classification.find((m) => m.name === "贝叶斯网络");
  assert.deepEqual([network.fn - final.fn, final.fp - network.fp], [44, 38]);
});

test("重复、缺失、预报越界和逐日判定矛盾均可定位；表行顺序不影响模型选择", async () => {
  const tables = Object.fromEntries(await Promise.all(Object.entries(sources).map(async ([key, file]) =>
    [key, parseCsv(await readFile(file, "utf8"))])));
  const [original, ...rest] = tables.daily;
  const altered = (row) => buildDashboard({ ...tables, daily: [row, ...rest] });
  assert.throws(() => buildDashboard({ ...tables, daily: rest }), /2026-06-01.*罗湖入境/);
  assert.throws(() => buildDashboard({ ...tables, daily: [original, ...tables.daily] }), /重复.*2026-06-01.*Lo Wu.*arrival/);
  for (const change of [{ alert: "True" }, { actual_high: "0" }, { predicted_passengers: "" },
    { min_high_passengers: "105349" }, { probability: "0.09" }, { alert_threshold: "0.0885" }]) {
    assert.throws(() => altered({ ...original, ...change }), /2026-06-01.*罗湖入境/);
  }
  const changed = altered({ ...original, probability: "0.08854" });
  assert.equal(changed.days[0].rows[0].alert, false);
  const same = altered({ ...original, probability: original.alert_threshold, alert: "True" });
  assert.equal(same.days[0].rows[0].alert, true);
  const weather = tables.weather.map((row) => row.date !== original.date ? row :
    { ...row, forecast_archived_at_hkt: "2026-05-31T18:01:00+08:00" });
  assert.throws(() => buildDashboard({ ...tables, weather }), /2026-06-01.*预报/);
  tables.regression.reverse();
  tables.classification.reverse();
  assert.deepEqual(buildDashboard(tables), await dashboard);
});

test("提交包可根据本地 CSV 绘制六张图，指标与逐日数据一致", async () => {
  const { comparisons } = await dashboard;
  const checks = {
    "daily-trends": /28 天移动平均/,
    "calendar-comparison": /中位数/,
    "regression-total": /9,972/,
    "regression-scenarios": /7,591/,
    "alert-total": /0\.9125/,
    "alert-scenarios": /预警精确率/,
  };
  for (const [route, pattern] of Object.entries(checks)) {
    const svg = await drawFigure("/figures/" + route, comparisons);
    assert.match(svg, /^<svg/);
    assert.match(svg, pattern);
    assert.doesNotMatch(svg, /NaN|undefined|Infinity/);
  }
});

test("离线服务可读取六张图和三张原表，拒绝无效日期与异常请求", async (t) => {
  const server = await createPrototypeServer();
  t.after(() => server.close());
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const base = "http://127.0.0.1:" + server.address().port;
  const result = await fetch(base + "/api/dashboard");
  assert.deepEqual(await result.json(), await dashboard);
  const expected = {
    "figures/daily-trends": "figures/01_逐日客流.png",
    "figures/calendar-comparison": "figures/04_日期类别与客流.png",
    "figures/regression-total": "figures/11_回归测试误差.png",
    "figures/regression-scenarios": "figures/12_分场景回归误差.png",
    "figures/alert-total": "figures/13_分类测试表现.png",
    "figures/alert-scenarios": "figures/14_分场景预警精确率.png",
    "sources/daily.csv": "data/results/模型评估/测试期逐日结果.csv",
    "sources/regression.csv": "data/results/模型评估/回归测试指标.csv",
    "sources/classification.csv": "data/results/模型评估/分类测试指标.csv",
  };
  for (const [route, file] of Object.entries(expected)) {
    const response = await fetch(base + "/" + route);
    assert.equal(response.status, 200, route);
    let original;
    try {
      original = await readFile(new URL("../../" + file, import.meta.url));
    } catch (error) {
      if (error.code !== "ENOENT" || !file.endsWith(".png")) throw error;
      assert.match(response.headers.get("Content-Type"), /^image\/svg\+xml/);
      original = Buffer.from(await drawFigure(route, (await dashboard).comparisons));
    }
    assert.ok(Buffer.from(await response.arrayBuffer()).equals(original), route);
    if (file.endsWith(".csv")) {
      const disposition = decodeURIComponent(response.headers.get("Content-Disposition"));
      assert.ok(disposition.endsWith(file.split("/").at(-1)), file);
    }
  }
  const inputs = await fetch(base + "/api/predict-inputs?date=2026-06-18");
  assert.equal((await inputs.json()).flags.nextHoliday, 1);
  assert.equal((await fetch(base + "/api/predict-inputs?date=2026-06-31")).status, 400);
  assert.equal((await fetch(base + "/sources/unknown.csv")).status, 404);
  for (const body of ["{", "[]", "x".repeat(32769)]) {
    const response = await fetch(base + "/api/predict", {
      method: "POST", headers: { "Content-Type": "application/json" }, body,
    });
    assert.equal(response.status, 400);
  }
});
