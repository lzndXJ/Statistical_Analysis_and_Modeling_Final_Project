import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { parseArgs } from "node:util";
import { loadDashboard, sources } from "./data.mjs";
import { loadPredictionInputs, readPredictionRequest, runPrediction } from "./prediction.mjs";

const publicDir = new URL("public/", import.meta.url);
const figures = new URL("../../docs/figures/", import.meta.url);
const assets = new Map([
  ["/", [new URL("index.html", publicDir), "text/html; charset=utf-8"]],
  ["/styles.css", [new URL("styles.css", publicDir), "text/css; charset=utf-8"]],
  ["/app.mjs", [new URL("app.mjs", publicDir), "text/javascript; charset=utf-8"]],
  ["/predict-ui.mjs", [new URL("predict-ui.mjs", publicDir), "text/javascript; charset=utf-8"]],
  ["/figures/regression-total", [new URL("回归模型/测试期/测试期回归四方案MAE对照图.png", figures), "image/png"]],
  ["/figures/regression-scenarios", [new URL("回归模型/测试期/测试期四方案分日期误差点图.png", figures), "image/png"]],
  ["/figures/alert-total", [new URL("分类模型/测试期/测试期分类四方案F2对照图.png", figures), "image/png"]],
  ["/figures/alert-scenarios", [new URL("分类模型/测试期/测试期不同场景高客流报中率点图.png", figures), "image/png"]],
  ["/figures/daily-trends", [
    new URL("../../docs/探索分析/图表/daily_trends_scatter.png", import.meta.url), "image/png",
  ]],
  ["/figures/calendar-comparison", [new URL("../../docs/探索分析/图表/calendar_comparison_report.png", import.meta.url), "image/png"]],
  ["/sources/daily.csv", [sources.daily, "text/csv; charset=utf-8"]],
  ["/sources/regression.csv", [sources.regression, "text/csv; charset=utf-8"]],
  ["/sources/classification.csv", [sources.classification, "text/csv; charset=utf-8"]],
]);

try {
  const { values } = parseArgs({ options: { port: { type: "string", default: "8787" }, python: { type: "string", default: "python" } } });
  const port = Number(values.port);
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error("--port 必须为 1 至 65535 的整数");
  const dashboard = JSON.stringify(await loadDashboard());
  const predictionInputs = await loadPredictionInputs();
  const python = values.python;
  const sendJson = (response, status, body) => {
    response.writeHead(status, { "Content-Type": "application/json; charset=utf-8" });
    response.end(JSON.stringify(body));
  };
  const server = createServer(async (request, response) => {
    response.setHeader("X-Content-Type-Options", "nosniff");
    response.setHeader("Cache-Control", "no-store");
    const url = new URL(request.url, "http://127.0.0.1");
    if (url.pathname === "/api/predict-inputs" && request.method === "GET") {
      try {
        sendJson(response, 200, predictionInputs(url.searchParams.get("date")));
      } catch (error) {
        sendJson(response, 400, { error: error.message });
      }
      return;
    }
    if (url.pathname === "/api/predict" && request.method === "POST") {
      let payload;
      try { payload = await readPredictionRequest(request); }
      catch (error) { sendJson(response, 400, { error: error.message }); return; }
      try {
        const result = await runPrediction(payload, python);
        sendJson(response, result.error ? 400 : 200, result);
      } catch (error) {
        sendJson(response, 500, { error: error.message });
      }
      return;
    }
    if (!["GET", "HEAD"].includes(request.method)) {
      response.writeHead(405, { Allow: "GET, HEAD" }).end();
      return;
    }
    const path = request.url.split("?", 1)[0];
    if (path === "/api/dashboard") {
      response.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
      response.end(request.method === "HEAD" ? undefined : dashboard);
      return;
    }
    const asset = assets.get(path);
    if (!asset) {
      response.writeHead(404).end();
      return;
    }
    try {
      const [file, type] = asset;
      const content = await readFile(file);
      response.writeHead(200, {
        "Content-Type": type,
        "Content-Length": content.length,
      });
      response.end(request.method === "HEAD" ? undefined : content);
    } catch (error) {
      console.error(error.message);
      response.writeHead(500).end("无法读取仓库文件");
    }
  });
  server.on("error", (error) => {
    console.error(`启动失败：${error.message}`);
    process.exitCode = 1;
  });
  server.listen(port, "127.0.0.1", () => console.log(`客流预测与预警系统已启动：http://127.0.0.1:${port}`));
} catch (error) {
  console.error(`启动失败：${error.message}`);
  process.exitCode = 1;
}
