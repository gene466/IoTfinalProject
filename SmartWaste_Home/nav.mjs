// x,z metres on each floor. All geometry is authored here, including furniture footprints.
export const H = 3.15,
  lift = { x: 0, z: -3.6 },
  home = { x: 0, z: 3.4, f: 0, id: "base", name: "玄關充電站", yaw: 0 };
export const outdoor = {
  x: 2.4,
  z: 7.6,
  f: 0,
  id: "out",
  name: "戶外大垃圾桶",
  yaw: Math.PI / 2,
};
export const rooms = [],
  bins = [],
  obstacles = [[], [], []],
  walls = [],
  furniture = [];
const types = [
  ["廚房", "kitchen"],
  ["餐廳", "dinner"],
  ["客廳", "living"],
  ["書房", "study"],
  ["主臥室", "bed"],
  ["兒童房", "kids"],
  ["休閒室", "living"],
  ["浴室", "bath"],
  ["工作室", "study"],
  ["客房", "bed"],
  ["健身房", "gym"],
  ["閱讀室", "library"],
];
const add = (f, x, z, w, d) => obstacles[f].push({ x, z, w, d });
for (let f = 0; f < 3; f++) {
  function wall(x, z, w, d, kind) {
    walls.push({ x, z, w, d, kind, f });
    add(f, x, z, w, d);
  }
  wall(0, -4.6, 12.2, 0.16, "back");
  if (f) wall(0, 4.6, 12.2, 0.16, "front");
  for (let k of [-1, 1]) {
    wall(k * 6, 0, 0.16, 9.2, "side");
    if (!f) wall(k * 3.5, 4.6, 5, 0.16, "front");
    wall(k * 3.6, 0, 4.8, 0.14, "inner");
    wall(k * 1.2, 0, 0.14, 1.4, "inner");
    for (let j of [-1, 1]) wall(k * 1.2, 3.4 * j, 0.14, 2.4, "inner");
    wall(k * 0.91, -3.62, 0.12, 1.86, "lift");
  }
  for (let i = 0; i < 4; i++) {
    const k = i % 2 ? 1 : -1,
      j = i < 2 ? -1 : 1,
      index = f * 4 + i;
    const [name, type] = types[index];
    const room = {
      name,
      k,
      j,
      type,
      f,
      x: k * 3.6,
      z: j * 2.3,
      id: "b" + (index + 1),
      index,
    };
    rooms.push(room);
    bins.push({
      ...room,
      x: k * 2.8,
      z: j * 1.2,
      yaw: j === 1 ? 0 : Math.PI,
      bx: k * 2.8,
      bz: j * 0.43,
    });
    add(f, k * 2.8, j * 0.43, 0.44, 0.46);
    function item(kind, x, z, w, d) {
      const obj = { kind, x: k * x, z: j * z, w, d, f, k, j, index };
      furniture.push(obj);
      add(f, obj.x, obj.z, w, d);
    }
    if (type === "kitchen") {
      item("counter", 3.65, 4, 4.3, 0.88);
      item("fridge", 5.38, 2.85, 0.91, 1.15);
      item("island", 3.3, 2.45, 2.18, 0.85);
    }
    if (type === "dinner") {
      item("table", 3.83, 2.88, 2.75, 2.27);
      item("cabinet", 5.5, 1.13, 0.62, 1.72);
    }
    if (type === "living") {
      item("sofa", 5.17, 2.43, 1.24, 3.13);
      item("coffee", 3.5, 2.64, 1.11, 1.62);
      item("tv", 1.72, 3.36, 0.54, 1.91);
    }
    if (type === "study" || type === "library") {
      item("shelf", 5.52, 2.48, 0.62, 3.6);
      item(type === "study" ? "desk" : "lounge", 3.42, 3.21, 2.58, 1.86);
    }
    if (type === "bed" || type === "kids") {
      item(type, 4.06, 3.02, 2.27, 2.78);
      item("night", 2.45, 3.94, 0.7, 0.74);
      item("shelf", 5.57, 1.8, 0.54, 2.72);
    }
    if (type === "bath") {
      item("bath", 4.98, 2.91, 1.45, 2.78);
      item("vanity", 2.88, 3.98, 2.38, 0.85);
    }
    if (type === "gym") {
      item("run", 4.86, 2.58, 1.26, 2.77);
      item("bench", 2.65, 3.06, 1.08, 1.85);
    }
    item(
      "plant",
      type === "dinner" ? 1.82 : 4.26,
      type === "dinner" ? 3.94 : 0.55,
      0.48,
      0.48,
    );
  }
}
add(0, 3.26, 7.6, 0.81, 0.86);
export const points = [home, ...bins, outdoor];
export const find = (id) => points.find((p) => p.id === id);
export const dist = (a, b) => Math.hypot(a.x - b.x, a.z - b.z);
export function free(f, x, z) {
  if (!Number.isInteger(f) || f < 0 || f > 2) return false;
  if (!(
    (Math.abs(x) < 6 && Math.abs(z) < 4.6) ||
    (!f &&
      ((Math.abs(x) <= 0.7 && z > 4.2 && z <= 8.05) ||
        (x >= 0 && x <= 2.55 && Math.abs(z - 7.6) <= 0.5)))
  ))
    return false;
  return !obstacles[f].some(
    (o) =>
      Math.hypot(
        Math.max(0, Math.abs(o.x - x) - o.w / 2),
        Math.max(0, Math.abs(o.z - z) - o.d / 2),
      ) < 0.38,
  );
}
function clear(a, b) {
  let n = Math.ceil(dist(a, b) / 0.012);
  for (let i = 0; i <= n; i++) {
    let t = n ? i / n : 0;
    if (!free(a.f, a.x + (b.x - a.x) * t, a.z + (b.z - a.z) * t)) return false;
  }
  return true;
}
// 20 cm occupancy cells, eight-connected A*, collision-checked shortcutting
export function planar(a, b) {
  if (!free(a.f, a.x, a.z) || !free(b.f, b.x, b.z))
    throw Error("目標太靠近家具或牆面");
  if (clear(a, b)) return [b];
  const f = a.f,
    open = [],
    cost = new Map(),
    closed = new Set();
  function offer(p, prev) {
    let id = Math.round(p.x * 5) + Math.round(p.z * 5) * 100,
      g = (prev?.g ?? 0) + dist(prev || a, p);
    if (closed.has(id) || cost.get(id) <= g || !clear(prev || a, p)) return;
    cost.set(id, g);
    open.push({ ...p, g, id, prev, score: g + dist(p, b) });
  }
  for (let i = -1; i <= 1; i++)
    for (let j = -1; j <= 1; j++)
      offer({
        x: (Math.round(a.x * 5) + i) / 5,
        z: (Math.round(a.z * 5) + j) / 5,
        f,
      });
  while (open.length) {
    let bi = 0;
    for (let i = 1; i < open.length; i++)
      if (open[i].score < open[bi].score) bi = i;
    const p = open.splice(bi, 1)[0];
    if (closed.has(p.id)) continue;
    closed.add(p.id);
    if (dist(p, b) < 0.38 && clear(p, b)) {
      const chain = [b];
      for (let k = p; k; k = k.prev) chain.unshift({ x: k.x, z: k.z, f });
      let path = [],
        prev = a;
      while (chain.length) {
        let i = chain.length - 1;
        while (i > 0 && !clear(prev, chain[i])) i--;
        prev = chain[i];
        path.push(prev);
        chain.splice(0, i + 1);
      }
      return path;
    }
    for (let i = -1; i <= 1; i++)
      for (let j = -1; j <= 1; j++)
        offer(
          {
            x: (Math.round(p.x * 5) + i) / 5,
            z: (Math.round(p.z * 5) + j) / 5,
            f,
          },
          p,
        );
  }
  throw Error("找不到可通行路線");
}
export function route(a, b) {
  if (a.f === b.f) return planar(a, b);
  const entry = { ...lift, f: a.f },
    exit = { ...lift, f: b.f };
  return [...planar(a, entry), exit, ...planar(exit, b)];
}
const wrap = (a) => Math.atan2(Math.sin(a), Math.cos(a));
export class Robot {
  constructor(p = home) {
    this.p = { x: p.x, z: p.z, f: p.f, yaw: p.yaw ?? 0 };
    this.path = [];
    this.goal = null;
    this.dist = 0;
    this.roll = 0;
    this.speed = 0;
    this.phase = "idle";
    this.reverse = false;
    this.trail = [];
    this.history = [];
  }
  go(goal, reverse = false) {
    const current = this.p;
    const isLift = !Number.isInteger(current.f);
    const origin = isLift ? { ...lift, f: this.path[0].f } : current;
    const path = route(origin, goal);
    this.path = isLift ? [origin, ...path] : path;
    this.reverse = reverse;
    this.goal = goal;
    this.phase = "move";
    this.speed = 0;
    this.history = [];
  }
  // Back along the actual polyline, stopping at the lift rather than reversing between floors.
  undo(m = 1.5) {
    if (!this.history.length || !Number.isInteger(this.p.f)) return false;
    const path = [];
    let last = this.p;
    for (const p of [...this.history].reverse()) {
      if (p.f !== last.f) break;
      let len = dist(p, last);
      if (len < 0.001) continue;
      let t = Math.min(1, m / len);
      const next = {
        x: last.x + (p.x - last.x) * t,
        z: last.z + (p.z - last.z) * t,
        f: p.f,
      };
      // Merge only collinear samples so backtracking keeps every turn.
      const before = path.length > 1 ? path.at(-2) : this.p;
      if (
        path.length &&
        Math.abs(dist(before, last) + dist(last, next) - dist(before, next)) <
          1e-8
      )
        path.pop();
      path.push(next);
      last = next;
      m -= len;
      if (m <= 0) break;
    }
    if (!path.length) return false;
    this.path = path;
    this.goal = { ...last, id: "undo", name: "後退暫停點" };
    this.reverse = true;
    this.phase = "move";
    this.history = [];
    return true;
  }
  turn(yaw, dt) {
    const err = wrap(yaw - this.p.yaw);
    if (Math.abs(err) <= 3.7 * dt) {
      this.p.yaw = yaw;
      return true;
    }
    this.p.yaw = wrap(this.p.yaw + Math.sign(err) * 3.7 * dt);
    this.speed = 0;
    this.phase = "turn";
    return false;
  }
  step(dt) {
    if (!this.path.length) return;
    let p = this.p,
      q = this.path[0];
    if (q.f !== p.f) {
      const d = q.f - p.f;
      p.f += Math.sign(d) * Math.min(Math.abs(d), dt * 0.54);
      this.phase = "lift";
      this.speed = 0;
      if (Math.abs(q.f - p.f) < 1e-6) {
        p.f = q.f;
        this.path.shift();
        this.history = [];
      }
      return;
    }
    let len = dist(p, q);
    if (len > 0.00001) {
      let yaw = Math.atan2(q.x - p.x, p.z - q.z) + (this.reverse ? Math.PI : 0);
      if (!this.turn(yaw, dt)) return;
      this.phase = this.reverse ? "reverse" : "move";
      const v = Math.min(
        1.35,
        Math.abs(this.speed) + dt * 2.6,
        Math.sqrt(4 * len),
      );
      const ds = Math.min(len, dt * v);
      this.speed = (this.reverse ? -1 : 1) * v;
      if (!this.history.length || dist(this.history.at(-1), p) > 0.06)
        this.history.push({ ...p });
      this.dist += ds;
      this.roll += this.reverse ? -ds : ds;
      p.x += ((q.x - p.x) * ds) / len;
      p.z += ((q.z - p.z) * ds) / len;
      if (ds < len) return;
    }
    p.x = q.x;
    p.z = q.z;
    this.speed = 0;
    if (
      this.path.length === 1 &&
      Number.isFinite(this.goal.yaw) &&
      !this.turn(this.goal.yaw, dt)
    )
      return;
    this.history.push({ ...p });
    this.path.shift();
    if (!this.path.length) this.phase = "arrived";
  }
  snapshot() {
    return {
      p: this.p,
      phase: this.phase,
      dist: this.dist,
      speed: this.speed,
      roll: this.roll,
      path: this.path,
      goal: this.goal,
    };
  }
}
