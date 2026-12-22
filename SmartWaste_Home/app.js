import { setup } from "./scene.js";
import {
  Robot,
  points,
  home,
  bins,
  outdoor,
  find,
  free,
  dist,
} from "./nav.mjs";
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
let flash = "",
  until = 0;
function notify(s, time = 2000) {
  flash = s;
  until = performance.now() + time;
}
let view;
try {
  view = setup();
} catch (e) {
  $("msg").hidden = false;
  text("msg", "3D 啟動失敗，請開啟瀏覽器硬體加速並重新載入。");
  throw e;
}
let bot = new Robot(),
  queue = [bins[2]],
  stage = "idle",
  paused = false,
  gear = false,
  picking = false,
  tab = 0,
  load = 0,
  dwell = 0,
  loc = home,
  logs = [],
  lastKey = "",
  tick = performance.now(),
  preview = null;
const hosted = document.documentElement.hasAttribute("data-server");
let live = hosted,
  remote = null,
  disconnected = false;
const name = (p) => (p.id === "out" ? p.name : p.f + 1 + "F · " + p.name);
const busy = () => !["idle", "done", "stopped"].includes(stage);
function log(s) {
  logs.unshift(new Date().toTimeString().slice(0, 8) + "　" + s);
  logs.length = Math.min(logs.length, 9);
}
function stops() {
  let a = [...queue];
  if (!live && $("auto").checked && a.length && a.at(-1).index != null)
    a.push(outdoor);
  return a;
}
function head() {
  return busy() ? bot.goal : queue[0];
}
function depart(p, back = false) {
  until = 0;
  try {
    bot.go(p, back);
  } catch (e) {
    notify(e.message);
    return false;
  }
  stage = "drive";
  paused = gear = picking = false;
  view.auto();
  log((back ? "倒車前往 " : "前往 ") + name(p));
  return true;
}
function select(p) {
  if (live || !p) return;
  if (!free(p.f, p.x, p.z)) {
    notify("請選擇走道或空地，避開牆壁與家具");
    return;
  }
  if (busy() || gear || picking || stage === "stopped") {
    if (depart(p, gear)) {
      queue = $("auto").checked && p.index != null ? [outdoor] : [];
    }
  } else {
    if (stage === "done") stage = "idle";
    let i = queue.findIndex((a) => a.id === p.id);
    if (i >= 0) queue.splice(i, 1);
    else queue.push(p);
  }
}
function reset() {
  loc = find($("start").value);
  bot = new Robot(loc);
  stage = "idle";
  paused = gear = picking = false;
  load = 0;
  logs = [];
  queue = [];
  tab = loc.f;
  view.select(-1);
  notify("已移至" + name(loc), 900);
}
$("start").innerHTML = points
  .map((p) => '<option value="' + p.id + '">' + name(p) + "</option>")
  .join("");
$("start").onchange = reset;
$("reset").onclick = reset;
$("play").onclick = () => {
  if (live) return;
  if (busy()) {
    paused = !paused;
    log(paused ? "暫停行駛" : "繼續行駛");
    view.auto();
    return;
  }
  let list = stops();
  if (!list.length) return;
  if (depart(list[0], gear)) queue = list.slice(1);
};
$("auto").onchange = () => {
  if (!busy() || bot.goal?.index == null) return;
  if (!$("auto").checked && queue.at(-1)?.id === "out") queue.pop();
  else if ($("auto").checked && queue.at(-1)?.id !== "out") queue.push(outdoor);
};
$("undo").onclick = () => {
  if (!bot.undo()) {
    notify("目前沒有同樓層的可倒退路段");
    return;
  }
  queue = [];
  stage = "drive";
  paused = gear = picking = false;
  view.auto();
  log("沿原路後退");
};
$("reverse").onclick = () => {
  gear = !gear;
  if (gear) notify("請點選倒車目的地");
};
$("pick").onclick = () => {
  picking = !picking;
  if (picking) notify("點選地圖上的空地");
};
all("#tabs button").forEach(
  (e, i) =>
    (e.onclick = () => {
      tab = i;
      view.select(i === 3 ? 0 : i);
    }),
);
all("[data-point]").forEach(
  (e) => (e.onclick = () => select(find(e.dataset.point))),
);
let down = null;
$("view").addEventListener(
  "pointerdown",
  (e) => (down = [e.clientX, e.clientY]),
);
$("view").addEventListener("pointerup", (e) => {
  if (
    live ||
    !down ||
    (!picking && !gear) ||
    Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5
  )
    return;
  let p = view.point(e);
  if (p) select(p);
  else notify("請先切回室內視角");
});
function step(dt) {
  if (paused || !busy()) return;
  if (stage === "drive") {
    bot.step(dt);
    if (bot.phase === "arrived") {
      loc = bot.goal;
      log("抵達 " + name(loc));
      if (loc.id === "undo" || loc.id === "spot") {
        stage = "stopped";
        return;
      }
      stage = "service";
      dwell = loc.id === "base" ? 0.4 : 1.75;
    }
  } else if (stage === "service" && (dwell -= dt) <= 0) {
    if (loc.id === "out") {
      load = 0;
      log("戶外大桶卸貨完成");
    }
    if (loc.index != null) {
      load++;
      log(loc.name + " 倒桶完成");
    }
    if (queue.length) depart(queue.shift());
    else {
      stage = "done";
      log("任務完成");
    }
  }
}
const statuses = {
  idle: "待命中",
  done: "任務完成",
  stopped: "已停車",
  wait: "等待倒桶",
  dumped: "倒桶完成",
  failed: "任務失敗",
  unload: "戶外卸貨",
  settle: "定位完成",
  move: "行駛中",
  turn: "轉向中",
  reverse: "倒車中",
  lift: "搭梯中",
  arrived: "已抵達",
};
function update() {
  let s = bot,
    goal = head(),
    current = s.p;
  let label = paused
    ? "已暫停"
    : stage === "service"
      ? loc.id === "out"
        ? "戶外卸貨"
        : "靠站中"
      : statuses[stage] || statuses[s.phase] || "行駛中";
  text("speed", (paused ? 0 : s.speed).toFixed(2));
  text("distance", s.dist.toFixed(2));
  text("load", load + " 袋");
  text("status", label);
  const msg = disconnected
    ? "模擬器連線中斷"
    : performance.now() < until
      ? flash
      : s.phase === "lift"
        ? "升降梯　" + (current.f + 1).toFixed(1) + " F"
        : stage === "wait"
          ? "已定位 · 等待實體垃圾桶回報"
          : stage === "dumped"
            ? "倒桶完成 · 準備送往戶外"
            : stage === "failed"
              ? "任務停止，請查看紀錄"
              : stage === "service"
                ? loc.id === "out"
                  ? "正在卸貨至戶外大桶"
                  : loc.name + " · 模擬倒桶中"
                : stage === "done" && !queue.length
                  ? "清運完成"
                  : "";
  $("msg").hidden = !msg;
  text("msg", msg);
  let path = busy() ? [s.goal, ...queue].filter(Boolean) : stops();
  view.render(s, goal?.id, path, picking, load);
  const key = [
    stage,
    tab,
    paused,
    gear,
    picking,
    live,
    remote?.online,
    label,
    goal?.id,
    goal?.x,
    goal?.z,
    loc.id,
    Math.round(current.f),
    queue.map((p) => p.id),
    $("auto").checked,
    logs[0],
    logs.length,
  ].join("|");
  if (lastKey === key) return;
  lastKey = key;
  $("local").hidden = $("actions").hidden = live;
  $("liveDesc").hidden = !live;
  all("[data-point]").forEach((e) => (e.disabled = live));
  text(
    "mode",
    live ? (remote?.online ? "AWS IoT 已連線" : "MQTT 未連線") : "本機模擬",
  );
  $("mode").classList.toggle("warn", live && !remote?.online);
  text(
    "liveDesc",
    remote?.task
      ? remote.target + " · " + remote.task.slice(0, 14) + "…"
      : "等待 App 派車",
  );
  text(
    "location",
    busy() && goal ? "目標　" + name(goal) : "目前位置　" + name(loc),
  );
  $("start").disabled = busy();
  $("view").style.cursor = picking || gear ? "crosshair" : "grab";
  $("reverse").classList.toggle("sel", gear);
  $("pick").classList.toggle("sel", picking);
  all("#tabs button").forEach((e, i) => e.classList.toggle("sel", i === tab));
  $("targets").replaceChildren();
  for (let p of tab === 3 ? [outdoor, home] : bins.filter((b) => b.f === tab)) {
    let e = document.createElement("button");
    e.dataset.target = p.id;
    e.classList.toggle("sel", path.includes(p));
    e.innerHTML =
      "<b>" +
      (p.index != null
        ? String(p.index + 1).padStart(2, "0")
        : p.id === "out"
          ? "♻︎"
          : "⌂") +
      "</b>" +
      p.name;
    e.onclick = () => select(p);
    $("targets").append(e);
  }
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
    if (!live && (!busy() || i)) {
      let btn = document.createElement("button");
      btn.textContent = "×";
      btn.title = "移除此站";
      btn.onclick = () => {
        let idx = i - (busy() ? 1 : 0);
        if (idx >= queue.length || (p.id === "out" && i === path.length - 1))
          $("auto").checked = false;
        queue.splice(idx, 1);
      };
      e.append(btn);
    }
    $("queue").append(e);
  });
  text("count", path.length + " 站");
  if (!path.length) text("queue", live ? "尚無待辦站點" : "請選擇目的地");
  $("play").innerHTML =
    icon(busy() && !paused ? "pause" : "play") +
    (busy() ? (paused ? "繼續行駛" : "暫停行駛") : "開始清運");
  $("play").disabled = !busy() && !path.length;
  text(
    "hints",
    gear
      ? "點選房間或地面，車尾會朝新目的地行駛。"
      : picking
        ? "在畫面上點選可通行的空地，車子將停在該處。"
        : busy()
          ? "點選其他房間即可從目前位置改道，取代後續站點。"
          : "依序選取房間安排路線。行駛途中可改道或倒退。",
  );
  text(
    "events",
    logs.slice(0, 5).join("\n") || "地圖就緒 · 3 層樓，12 個室內桶",
  );
}
function loop(now) {
  let dt = Math.min((now - tick) / 1000, 0.4) * Number($("rate").value);
  tick = now;
  if (!live)
    while (dt > 0) {
      step(Math.min(dt, 0.02));
      dt -= 0.02;
    }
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
    live = data.live;
    if (!live) return;
    if (data.task && remote?.task !== data.task) view.auto();
    remote = data;
    logs = [...data.log].reverse();
    stage = data.phase;
    bot = data.frame || new Robot(data.origin === "out" ? outdoor : home);
    loc = stage === "done" || data.origin === "out" ? outdoor : home;
    queue = ["drive", "wait", "settle", "dumped"].includes(stage)
      ? [outdoor]
      : [];
    load = ["back", "dumped", "unload"].includes(stage) ? 1 : 0;
  } catch {
    disconnected = true;
  }
  setTimeout(poll, 75);
}
if (hosted) poll();
requestAnimationFrame(loop);
