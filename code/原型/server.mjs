import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";
import { loadDashboard, sources } from "./data.mjs";
import { drawFigure } from "./figures.mjs";
import { loadPredictionInputs, readPredictionRequest, runPrediction } from "./prediction.mjs";

const publicDir = new URL("public/", import.meta.url);
const figures = new URL("../../figures/", import.meta.url);
const assets = new Map([
  ["/", [new URL("index.html", publicDir), "text/html; charset=utf-8"]],
  ["/styles.css", [new URL("styles.css", publicDir), "text/css; charset=utf-8"]],
  ["/app.mjs", [new URL("app.mjs", publicDir), "text/javascript; charset=utf-8"]],
  ["/predict-ui.mjs", [new URL("predict-ui.mjs", publicDir), "text/javascript; charset=utf-8"]],
  ["/figures/regression-total", [new URL("11_回归测试误差.png", figures), "image/png"]],
  ["/figures/regression-scenarios", [new URL("12_分场景回归误差.png", figures), "image/png"]],
  ["/figures/alert-total", [new URL("13_分类测试表现.png", figures), "image/png"]],
  ["/figures/alert-scenarios", [new URL("14_分场景预警精确率.png", figures), "image/png"]],
  ["/figures/daily-trends", [new URL("01_逐日客流.png", figures), "image/png"]],
  ["/figures/calendar-comparison", [new URL("04_日期类别与客流.png", figures), "image/png"]],
  ["/sources/daily.csv", [sources.daily, "text/csv; charset=utf-8"]],
  ["/sources/regression.csv", [sources.regression, "text/csv; charset=utf-8"]],
  ["/sources/classification.csv", [sources.classification, "text/csv; charset=utf-8"]],
]);

export async function createPrototypeServer(python = process.env.PREDICTION_PYTHON || "python") {
  const data = await loadDashboard();
  const dashboard = JSON.stringify(data);
  const predictionInputs = await loadPredictionInputs();
  const sendJson = (response, status, body) => {
    response.writeHead(status, { "Content-Type": "application/json; charset=utf-8" });
    response.end(JSON.stringify(body));
  };
  return createServer(async (request, response) => {
    response.setHeader("X-Content-Type-Options", "nosniff");
    response.setHeader("Cache-Control", "no-store");
    let url;
    try { url = new URL(request.url, "http://127.0.0.1"); }
    catch { response.writeHead(400).end(); return; }
    if (url.pathname === "/api/predict-inputs" && request.method === "GET") {
      try {
        sendJson(response, 200, predictionInputs(url.searchParams.get("date")));
      } catch (error) {
        sendJson(response, 400, { error: error.message });
      }
      return;
    }
    if (url.pathname === "/api/predict" && request.method === "POST") {
      if (request.headers["content-type"]?.split(";")[0].trim().toLowerCase() !== "application/json") {
        sendJson(response, 415, { error: "请用 application/json 提交预测输入。" });
        return;
      }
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
      const [file, mediaType] = asset;
      let type = mediaType;
      let content;
      try {
        content = await readFile(file);
      } catch (error) {
        if (error.code !== "ENOENT" || type !== "image/png") throw error;
        content = Buffer.from(await drawFigure(path, data.comparisons));
        type = "image/svg+xml; charset=utf-8";
      }
      if (type.startsWith("text/csv")) {
        response.setHeader("Content-Disposition", "attachment; filename*=UTF-8''" + file.pathname.split("/").at(-1));
      }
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
}

async function start() {
  const { values } = parseArgs({ options: { port: { type: "string", default: "8787" }, python: { type: "string" } } });
  const port = Number(values.port);
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error("--port 必须为 1 至 65535 的整数");
  const server = await createPrototypeServer(values.python);
  server.on("error", (error) => {
    console.error(`启动失败：${error.message}`);
    process.exitCode = 1;
  });
  server.listen(port, "127.0.0.1", () => console.log(`客流预测与预警系统已启动：http://127.0.0.1:${port}`));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  start().catch((error) => {
    console.error(`启动失败：${error.message}`);
    process.exitCode = 1;
  });
}
