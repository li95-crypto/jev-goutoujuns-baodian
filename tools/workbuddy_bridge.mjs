#!/usr/bin/env node
// 本机 WorkBuddy 模型桥（仅监听 127.0.0.1，随机端口 + 每次启动随机 token）。
// 复用本机 dsh-connect-workbuddy 插件导出的凭据库 / 上游客户端 / loopback shim，
// 让 jev整合 在没有官方 API key 的情况下，用你本机已登录的 WorkBuddy 账号模型做实测。
//
// 用法：
//   node tools/workbuddy_bridge.mjs [--region cn|global] [--info <path>] [--default-model hy4flash-free]
// 连接信息写到 %TEMP%\jev-workbuddy-bridge.json（或 --info / JEV_WORKBUDDY_BRIDGE 指定），
// 不包含在源码、日志或 config.json 中；退出时删除。
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import process from "node:process";
import { pathToFileURL } from "node:url";

function argOf(name, fallback) {
  const i = process.argv.indexOf(name);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : fallback;
}

const region = argOf("--region", process.env.WORKBUDDY_BRIDGE_REGION || "cn");
const infoPath = argOf("--info", process.env.JEV_WORKBUDDY_BRIDGE
  || path.join(os.tmpdir(), "jev-workbuddy-bridge.json"));
const defaultModelArg = argOf("--default-model", process.env.JEV_WORKBUDDY_DEFAULT_MODEL || "");
const dshHome = process.env.DSH_HOME || "I:/dshshujuk/dsh";
const pluginCandidates = [
  process.env.JEV_WORKBUDDY_PLUGIN,
  "I:/dshshujuk/dsh/profiles/desktop/node_modules/dsh-connect-workbuddy/lib/index.js",
  path.join(dshHome, "profiles", "desktop", "node_modules", "dsh-connect-workbuddy", "lib", "index.js"),
].filter(Boolean);
const entry = pluginCandidates.find((candidate) => fs.existsSync(candidate));
if (!entry) {
  console.error("找不到 dsh-connect-workbuddy 插件入口；请设置 JEV_WORKBUDDY_PLUGIN 指向 lib/index.js");
  process.exit(2);
}
if (!process.env.DSH_HOME) process.env.DSH_HOME = dshHome;

const plugin = await import(pathToFileURL(entry).href);
const client = new plugin.WorkBuddyUpstreamClient(
  (message) => console.error("[workbuddy]", String(message).slice(0, 240)),
  {}, {},
);
const store = new plugin.WorkBuddyCredentialStore({
  region,
  refresh: (credential) => client.refreshToken(credential),
});
const status = await store.status().catch(() => ({ state: "signed-out" }));
if (status.state !== "signed-in") {
  console.error(`WorkBuddy 区域 ${region} 未登录（请先在 WorkBuddy 桌面端或 dsh-connect-workbuddy 中登录）`);
  process.exit(3);
}
const catalog = new plugin.WorkBuddyCatalog(region);
const shim = plugin.createWorkBuddyShim({
  store,
  client,
  catalog,
  logger: { warn: (...args) => console.error("[workbuddy-shim]", ...args.map((x) => String(x).slice(0, 240))) },
  sessionConversationId: () => false,
});
await shim.ready;
const models = catalog.current().map((model) => model.id);
const defaultModel = defaultModelArg
  || (models.includes("deepseek-v4.1-flash") ? "deepseek-v4.1-flash" : (models[0] || "hy4flash-free"));
const info = {
  pid: process.pid,
  base_url: shim.baseUrl(),
  token: shim.token(),
  region,
  models,
  default_model: defaultModel,
  created_at: new Date().toISOString(),
};
fs.mkdirSync(path.dirname(infoPath), { recursive: true });
fs.writeFileSync(infoPath, JSON.stringify(info, null, 2), { encoding: "utf8", mode: 0o600 });
fs.chmodSync(infoPath, 0o600);
console.log(JSON.stringify({ ready: true, region, base_url: info.base_url, models, default_model: defaultModel, info_path: infoPath }));

let closing = false;
async function shutdown() {
  if (closing) return;
  closing = true;
  try {
    const current = JSON.parse(fs.readFileSync(infoPath, "utf8"));
    if (current.pid === process.pid) fs.unlinkSync(infoPath);
  } catch {}
  try { await shim.close(); } catch {}
  process.exit(0);
}
process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
// 回环 shim 的监听句柄会让事件循环保持运行；不依赖 stdin（后台启动时 stdin 可能已关闭）。
