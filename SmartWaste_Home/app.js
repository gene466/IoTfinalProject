import { setup } from "./scene.js";
import { Robot, home, outdoor, find } from "./nav.mjs";
const $ = (id) => document.getElementById(id),
  all = (s) => [...document.querySelectorAll(s)];
const icons = {
  map: "M2 6l7-3 6 3 7-3v15l-7 3-6-3-7 3zM9 3v15M15 6v15",
  home: "M2 11 12 3l10 8M5 9v12h14V9M10 21v-7h4v7",
  top: "M3 3h18v18H3zM3 12h18M12 3v18",
  focus:
    "M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
  expand: "M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6",
  reset: "M3 4v6h6M3 10a9 9 0 1 1 2 8",
  help: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2l-2 2v1m0 3v.1",
  play: "M6 4v16l13-8z",
  pause: "M8 5v14M16 5v14",
  pin: "M5 10a7 7 0 1 1 14 0c0 4-7 12-7 12S5 14 5 10zm9 0a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  back: "M11 6 4 12l7 6m9-12-7 6 7 6",
};
const icon = (k) =>
  '<svg viewBox="0 0 24 24"><path d="' +
  icons[k] +
  '" ' +
  (k === "play" ? 'fill="currentColor"' : "") +
  "/></svg>";
all("[data-icon]").forEach((e) =>
  e.insertAdjacentHTML("afterbegin", icon(e.dataset.icon)),
);
$("info").onclick = () => $("help").showModal();
function text(id, s) {
  if ($(id).textContent !== s) $(id).textContent = s;
}
let view;
try {
  view = setup();
} catch (e) {
  $("msg").hidden = false;
  text("msg", "3D 啟動失敗，請開啟瀏覽器硬體加速並重新載入。");
  throw e;
}
const hosted = document.documentElement.hasAttribute("data-server");
$("openLive").hidden = hosted;
let bot = new Robot(), stage = "idle", remote = null, disconnected = false;
let lastKey = "";
const name = (p) => (p.id === "out" ? p.name : p.f + 1 + "F · " + p.name);
const statuses = {
  idle: "待命中",
  done: "任務完成",
  stopped: "已停車",
  wait: "等待倒桶",
  dumped: "倒桶完成",
  failed: "任務失敗",
  unload: "草坪垃圾桶卸貨",
  settle: "定位完成",
  move: "行駛中",
  turn: "轉向中",
  reverse: "倒車中",
  lift: "搭梯中",
  arrived: "已抵達",
};
function update() {
  const active = !["idle", "done", "failed"].includes(stage);
  const goal = active ? bot.goal : null;
  const path = goal ? [goal] : [];
  if (["drive", "wait", "settle", "dumped"].includes(stage)) path.push(outdoor);
  for (const room of remote?.pending || []) path.push(find(room), outdoor);
  const load = ["back", "dumped", "unload"].includes(stage) ? 1 : 0;
  const online = remote?.online && !disconnected;
  const label = statuses[stage] || statuses[bot.phase] || "行駛中";
  text("speed", (online ? bot.speed : 0).toFixed(2));
  text("distance", bot.dist.toFixed(2));
  text("load", load + " 袋");
  text("battery", online ? "電量　" + remote.battery_level.toFixed(1) + "%" +
    (remote.charging ? " · 充電中" : "") : "電量　—");
  text("status", disconnected ? "資料中斷" : label);
  const msg = disconnected ? "模擬器連線中斷" :
    stage === "failed" ? "任務停止，請查看紀錄" :
    stage === "wait" ? "已定位 · 等待實體垃圾桶回報" :
    stage === "dumped" ? "倒桶完成 · 準備送往戶外" :
    stage === "done" ? "清運完成" :
    bot.phase === "lift" ? "升降梯　" + (bot.p.f + 1).toFixed(1) + " F" : "";
  $("msg").hidden = !msg;
  text("msg", msg);
  view.render(bot, goal?.id, path, false, load);
  const key = [stage, online, remote?.task, label, path.map(p=>p.id), remote?.log?.at(-1)].join("|");
  if (lastKey === key) return;
  lastKey = key;
  text("mode", !hosted || remote?.live === false ? "地圖預覽" : online ? "AWS IoT 已連線" : "MQTT 未連線");
  $("mode").classList.toggle("warn", hosted && !online);
  text("liveDesc", remote?.task ? remote.target + " · " + remote.task.slice(0,14) + "…" :
    online ? "等待 App 派車" : "請啟動 live.bat 並從 App 派車");
  text("location", stage === "failed" ? "已停止" : goal ? "目標　" + name(goal) :
    "目前位置　" + name(remote?.origin === "out" ? outdoor : home));
  $("queue").replaceChildren();
  path.forEach((p, i) => {
    let e = document.createElement("div");
    e.className = "stop";
    e.innerHTML =
      "<b>" +
      (i + 1) +
      "</b>" +
      p.name +
      "<small>" +
      (p.id === "out" ? "戶外" : p.f + 1 + "F") +
      "</small>";
    $("queue").append(e);
  });
  text("count", path.length + " 站");
  if (!path.length) text("queue", "尚無待辦站點");
  text("events", remote?.log?.slice(-5).reverse().join("\n") || "地圖就緒 · 3 層樓，12 個室內桶");
}
function loop() {
  update();
  requestAnimationFrame(loop);
}
async function poll() {
  try {
    let data = await (
      await fetch("/state", {
        cache: "no-store",
        signal: AbortSignal.timeout(2200),
      })
    ).json();
    disconnected = false;
    if (!data.live) { remote = data; return; }
    if (data.task && remote?.task !== data.task) view.auto();
    remote = data;
    stage = data.phase;
    bot = data.frame || new Robot(data.origin === "out" ? outdoor : home);
  } catch {
    disconnected = true;
  }
  setTimeout(poll, 75);
}
if (hosted) poll();
requestAnimationFrame(loop);
