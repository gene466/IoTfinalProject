import { points, route, Robot, free, dist } from "./nav.mjs";
import assert from "node:assert/strict";
function run(r, b) {
  for (let i = 0; i < 3000 && r.path.length; i++) {
    r.step(0.02);
    const p = r.p;
    if (Number.isInteger(p.f)) assert(free(p.f, p.x, p.z), JSON.stringify(p));
  }
  assert.equal(r.phase, "arrived");
  assert(dist(r.p, b) < 1e-6);
  assert.equal(r.p.f, b.f);
}
let n = 0;
for (let a of points)
  for (let b of points) {
    if (a === b) continue;
    let r = new Robot(a);
    r.go(b);
    run(r, b);
    n++;
  }
console.log(n, "directed pairs passed");
for (let i = 0; i < 100; i++) {
  let r = new Robot();
  r.go(points[10]);
  for (let k = 0; k < i * 10; k++) r.step(0.02);
  if (i % 2 && r.undo()) run(r, r.goal);
  let b = points[i % 14];
  r.go(b, true);
  run(r, b);
}
console.log("100 reroutes passed");
