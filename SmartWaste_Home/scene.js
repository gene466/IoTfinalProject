import * as T from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
const $ = (id) => document.getElementById(id),
  pi = Math.PI;
const bg = 0xe9eae6,
  black = 0x212529,
  gold = 0xd79c3d,
  steel = 0xbec6c8;
const materials = new Map();
function material(color) {
  if (color.isMaterial) return color;
  if (!materials.has(color))
    materials.set(
      color,
      new T.MeshStandardMaterial({
        color,
        roughness: 0.54,
        metalness: [gold, steel].includes(color) ? 0.38 : 0.06,
      }),
    );
  return materials.get(color);
}
function put(parent, obj, x = 0, y = 0, z = 0) {
  obj.position.set(x, y, z);
  parent.add(obj);
  return obj;
}
const group = (p, ...pos) => put(p, new T.Group(), ...pos);
function mesh(p, geo, col, ...pos) {
  const m = put(p, new T.Mesh(geo, material(col)), ...pos);
  m.castShadow = m.receiveShadow = true;
  return m;
}
function box(p, col, x, y, z, w, h, d, r = 0) {
  return mesh(
    p,
    r ? new RoundedBoxGeometry(w, h, d, 2, r) : new T.BoxGeometry(w, h, d),
    col,
    x,
    y,
    z,
  );
}
function cyl(p, col, x, y, z, r, h, axis = "y", n = 32) {
  const m = mesh(p, new T.CylinderGeometry(r, r, h, n), col, x, y, z);
  if (axis === "x") m.rotation.z = pi / 2;
  if (axis === "z") m.rotation.x = pi / 2;
  return m;
}
function wire(p, col, pts, r = 0.0013) {
  return mesh(
    p,
    new T.TubeGeometry(
      new T.CatmullRomCurve3(pts.map((a) => new T.Vector3(...a))),
      36,
      r,
      6,
      false,
    ),
    col,
  );
}
function texture(n, fn) {
  const c = document.createElement("canvas");
  c.width = c.height = n;
  fn(c.getContext("2d"), n);
  const tex = new T.CanvasTexture(c);
  tex.colorSpace = T.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}
const ao = new T.MeshBasicMaterial({
  map: texture(128, (c, n) => {
    let g = c.createRadialGradient(64, 64, 0, 64, 64, 64);
    g.addColorStop(0, "#1c201ccc");
    g.addColorStop(0.56, "#23262267");
    g.addColorStop(1, "#2220");
    c.fillStyle = g;
    c.fillRect(0, 0, n, n);
  }),
  transparent: true,
  depthWrite: false,
});
function shade(p, w, d, x, z) {
  const s = put(p, new T.Mesh(new T.PlaneGeometry(w, d), ao), x, 0.002, z);
  s.rotation.x = -pi / 2;
}
const wheels = [];
function rover(p) {
  const g = group(p);
  shade(g, 0.255, 0.43, 0, -0.077);
  box(g, black, 0, 0.037, -0.066, 0.103, 0.012, 0.244, 0.005);
  box(g, 0x374048, 0, 0.048, -0.08, 0.094, 0.012, 0.184, 0.004);
  box(g, black, 0, 0.039, -0.197, 0.059, 0.013, 0.06);
  box(g, 0x171b20, 0, 0.033, -0.213, 0.184, 0.018, 0.038, 0.009);
  for (let side of [-1, 1]) {
    for (let z of [0, -0.16]) {
      const front = z < 0,
        x = side * 0.079,
        color = front ? 0xd63425 : 0xffb113;
      const hub = group(g, x, 0.036, z),
        wheel = group(hub);
      wheels.push({ hub, wheel, front });
      cyl(g, steel, x * 0.72, 0.036, z, 0.007, 0.037, "x");
      cyl(wheel, 0x181b20, 0, 0, 0, 0.034, 0.031, "x");
      const treads = new T.InstancedMesh(
        new T.BoxGeometry(0.0095, 0.0032, 0.0044),
        material(0x282a2b),
        96,
      );
      const temp = new T.Object3D();
      for (let i = 0; i < 96; i++) {
        let j = (i % 3) - 1,
          a = (((i / 3) | 0) * pi) / 16 + 0.05 * Math.abs(j);
        temp.position.set(j * 0.0102, 0.034 * Math.cos(a), 0.034 * Math.sin(a));
        temp.rotation.set(a, j * 0.27, 0);
        temp.updateMatrix();
        treads.setMatrixAt(i, temp.matrix);
      }
      wheel.add(treads);
      cyl(wheel, 0x373535, side * 0.015, 0, 0, 0.026, 0.002, "x");
      mesh(
        wheel,
        new T.TorusGeometry(0.025, 0.0019, 8, 40),
        color,
        side * 0.017,
        0,
        0,
      ).rotation.y = pi / 2;
      for (let i = 0; i < 10; i++) {
        const spoke = group(wheel, side * 0.017, 0, 0);
        spoke.rotation.x = (i * pi) / 5;
        box(spoke, color, 0, 0.014, 0.001, 0.0035, 0.022, 0.003).rotation.x =
          0.15;
      }
      cyl(wheel, color, side * 0.019, 0, 0, 0.007, 0.005, "x");
      cyl(wheel, steel, side * 0.022, 0, 0, 0.003, 0.002, "x", 6);
    }
    cyl(g, gold, side * 0.041, 0.112, -0.211, 0.0026, 0.15, "y", 8);
    cyl(g, gold, side * 0.041, 0.19, -0.211, 0.0015, 0.01);
    for (let z of [-0.145, -0.075])
      cyl(g, gold, side * 0.031, 0.073, z, 0.0026, 0.045);
  }
  box(g, 0x127454, 0, 0.086, -0.111, 0.076, 0.004, 0.089);
  box(g, 0x102831, 0, 0.098, -0.122, 0.072, 0.004, 0.062);
  for (let i = 0; i < 11; i++)
    box(g, black, -0.019 + i * 0.0028, 0.106, -0.128, 0.0014, 0.014, 0.025);
  for (let x of [-0.024, 0, 0.024])
    box(g, steel, x, 0.096, -0.078, 0.018, 0.017, 0.02, 0.001);
  for (let j = 0; j < 18; j++)
    box(g, gold, 0.03, 0.103, -0.148 + j * 0.003, 0.003, 0.008, 0.0015);
  box(g, 0x12161a, 0, 0.069, 0.006, 0.075, 0.023, 0.084, 0.004);
  for (let x of [-0.022, 0, 0.022]) {
    cyl(g, 0x098aec, x, 0.083, 0.006, 0.0104, 0.074, "z");
    cyl(g, steel, x, 0.083, 0.044, 0.007, 0.003, "z");
  }
  const glass = new T.MeshStandardMaterial({
    color: 0xd4ebf3,
    transparent: true,
    opacity: 0.54,
  });
  box(g, glass, 0, 0.113, -0.204, 0.065, 0.039, 0.025, 0.003);
  for (let h of [0.097, 0.129]) cyl(g, gold, 0, h, -0.211, 0.002, 0.085, "x");
  box(g, 0x13614c, 0, 0.116, -0.217, 0.03, 0.026, 0.003);
  cyl(g, black, 0, 0.116, -0.223, 0.009, 0.012, "z");
  cyl(g, 0x344f62, 0, 0.116, -0.23, 0.005, 0.003, "z");
  for (let i = 0; i < 13; i++) {
    const x = (i - 6) * 0.00145;
    wire(
      g,
      i % 4 === 0 ? 0x8a9da9 : 0xe5eced,
      [
        [x, 0.116, -0.21],
        [x, 0.126, -0.104],
        [x, 0.166, -0.042],
        [x, 0.151, -0.018],
        [x, 0.106, -0.099],
      ],
      0.00091,
    );
  }
  for (let [i, col] of [0xcd251c, 0xf68c29, 0x17191a, 0xb52924].entries()) {
    let x = i % 2 ? 0.046 : -0.046;
    wire(g, col, [
      [x * 0.53, 0.084, 0.036],
      [x, 0.08, 0.005],
      [x * 1.35, 0.029 + i * 0.004, -0.074],
      [x * 1.2, 0.063, -0.115],
      [x * 0.64, 0.104, -0.112 + i * 0.009],
    ]);
  }
  return g;
}
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import {
  rooms,
  bins,
  walls,
  furniture,
  home,
  H,
  points,
  free,
  dist,
} from "./nav.mjs";
const cream = 0xfff3da,
  white = 0xfffcf3,
  oak = 0xbd8051,
  walnut = 0x885636,
  blue = 0x477380,
  green = 0x429676,
  coral = 0xe27554,
  navy = 0x304856,
  yellow = 0xf0b749;
const palette = [
  green,
  coral,
  blue,
  yellow,
  0x678eb4,
  0xca7680,
  0x749b6b,
  0x71b7ba,
  0x40736f,
  0xc7935c,
  0x718295,
  0x9c735f,
];
function ball(g, color, x, y, z, w, h = w, d = w) {
  const b = mesh(g, new T.SphereGeometry(1, 12, 9), color, x, y, z);
  b.scale.set(w, h, d);
  return b;
}
function bake(g) {
  g.updateWorldMatrix(true, true);
  const groups = new Map(),
    inv = g.matrixWorld.clone().invert();
  g.traverse((m) => {
    if (!m.isMesh) return;
    let list = groups.get(m.material) || [];
    let geo = m.geometry.index ? m.geometry.toNonIndexed() : m.geometry.clone();
    geo.applyMatrix4(new T.Matrix4().multiplyMatrices(inv, m.matrixWorld));
    list.push(geo);
    groups.set(m.material, list);
  });
  g.clear();
  for (let [mat, list] of groups) {
    const m = mesh(g, mergeGeometries(list), mat);
    if (mat.transparent) m.castShadow = false;
  }
}
function plant(g, x, z, scale = 1) {
  const a = group(g, x, 0, z);
  a.scale.setScalar(scale);
  mesh(a, new T.CylinderGeometry(0.22, 0.145, 0.35, 16), 0xc37554, 0, 0.18, 0);
  cyl(a, walnut, 0, 0.36, 0, 0.19, 0.025);
  for (let i = 0; i < 8; i++) {
    const leaf = group(a);
    leaf.rotation.y = i * 2.4;
    ball(
      leaf,
      [0x468458, 0x82ae60, 0x317155][i % 3],
      0.12,
      0.58 + i * 0.022,
      0,
      0.103,
      0.31,
      0.074,
    ).rotation.z = -0.95 + i * 0.105;
  }
}
function legs(g, w, d, h) {
  for (let i of [-1, 1])
    for (let j of [-1, 1])
      box(g, walnut, (i * w) / 2, h / 2, (j * d) / 2, 0.07, h, 0.07);
}
function furnishing(p, o) {
  const { x, z, w, d, kind, k, j, index } = o,
    g = group(p, x, 0.014, z),
    c = palette[index];
  g.scale.set(k, 1, j);
  const B = (...args) => box(g, ...args);
  shade(g, w * 1.48, d * 1.46, 0, 0);
  if (kind === "plant") {
    plant(g, 0, 0, 0.84);
    return;
  }
  if (kind === "counter" || kind === "island" || kind === "vanity") {
    B(kind === "island" ? blue : 0x92b1a0, 0, 0.45, 0, w - 0.08, 0.9, d - 0.06);
    B(white, 0, 0.94, 0, w, 0.085, d, 0.024);
    for (let i = 0; i < Math.floor(w / 0.66); i++) {
      let xx = -w / 2 + 0.36 + i * 0.66;
      B(cream, xx, 0.49, -d / 2, 0.6, 0.74, 0.025);
      B(gold, xx, 0.73, -d / 2 - 0.03, 0.21, 0.038, 0.04);
    }
    if (kind === "counter" || kind === "vanity") {
      B(steel, 0, 0.99, 0, 0.69, 0.026, 0.46, 0.02);
      B(0x708995, 0, 1, 0, 0.56, 0.021, 0.34);
      wire(
        g,
        steel,
        [
          [0, 1, 0.29],
          [0, 1.29, 0.29],
          [0, 1.33, 0.1],
          [0, 1.21, 0.07],
        ],
        0.026,
      );
      if (kind === "counter") {
        B(black, 1.24, 1, 0, 0.95, 0.03, 0.64);
        for (let x of [0.99, 1.48]) cyl(g, 0x526065, x, 1.025, 0, 0.18, 0.02);
      }
    } else {
      ball(g, coral, 0.34, 1.08, 0, 0.12);
      ball(g, yellow, 0.16, 1.08, 0, 0.115);
      B(oak, 0.25, 1, 0, 0.64, 0.04, 0.45, 0.02);
    }
  } else if (kind === "fridge") {
    B(0xc0d1d3, 0, 0.99, 0, w, 1.98, d, 0.048);
    B(navy, 0, 1.36, 0, w + 0.01, 0.034, d + 0.01);
    B(steel, -w / 2 - 0.045, 1.13, 0.32, 0.07, 0.67, 0.055);
  } else if (kind === "table") {
    legs(g, 1.93, 0.84, 0.75);
    B(oak, 0, 0.76, 0, 2.2, 0.115, 1.11, 0.05);
    for (let x of [-0.71, 0, 0.71])
      for (let a of [-1, 1]) {
        B(0x497977, x, 0.44, a * 0.81, 0.53, 0.17, 0.55, 0.06);
        B(0x497977, x, 0.74, a * 1.04, 0.53, 0.66, 0.087, 0.043);
        for (let s of [-1, 1])
          B(walnut, x + s * 0.18, 0.23, a * 0.84, 0.069, 0.43, 0.36);
        cyl(g, white, x, 0.839, a * 0.32, 0.186, 0.027);
      }
    cyl(g, cream, 0, 0.96, 0, 0.105, 0.29);
    ball(g, green, 0, 1.19, 0, 0.17);
  } else if (kind === "sofa" || kind === "lounge") {
    if (kind === "lounge") {
      g.rotation.y = pi / 2;
      g.scale.multiplyScalar(0.72);
    }
    B(c, 0, 0.29, 0, 1.15, 0.43, 3.04, 0.097);
    B(c, 0.45, 0.63, 0, 0.31, 0.96, 3.02, 0.13);
    for (let a of [-1, 1]) B(c, 0, 0.51, a * 1.43, 1.2, 0.68, 0.26, 0.1);
    for (let a = -1; a <= 1; a++) {
      B(c, -0.1, 0.57, a * 0.86, 0.92, 0.23, 0.83, 0.088);
      B(c, 0.252, 0.88, a * 0.86, 0.28, 0.68, 0.84, 0.1).rotation.z = -0.12;
      if (a)
        B(
          a === 1 ? yellow : cream,
          -0.02,
          0.889,
          a * 0.91,
          0.224,
          0.47,
          0.49,
          0.084,
        ).rotation.z = -0.26;
    }
  } else if (kind === "coffee" || kind === "bench") {
    legs(g, 0.69, 1.21, 0.36);
    B(kind === "bench" ? navy : oak, 0, 0.415, 0, 0.96, 0.13, 1.5, 0.065);
    B(cream, 0.1, 0.51, 0.21, 0.48, 0.052, 0.42);
    B(c, 0.12, 0.55, 0.26, 0.46, 0.043, 0.37).rotation.y = 0.13;
  } else if (kind === "tv" || kind === "cabinet") {
    B(oak, 0, 0.31, 0, w, 0.58, d, 0.04);
    for (let a of [-1, 0, 1])
      B(cream, w / 2, 0.31, 0.55 * a, 0.03, 0.43, 0.497);
    if (kind === "tv") {
      B(black, 0, 1.24, 0, 0.085, 1.08, 1.79, 0.03);
      B(navy, 0.05, 1.24, 0, 0.014, 0.98, 1.69);
    }
  } else if (kind === "desk") {
    legs(g, 2, 0.64, 0.75);
    B(oak, 0, 0.78, 0.38, 2.38, 0.093, 0.86, 0.038);
    B(navy, 0, 1.24, 0.56, 1.04, 0.63, 0.072, 0.031);
    B(0x609aa5, 0, 1.24, 0.516, 0.95, 0.53, 0.013);
    B(black, 0, 0.88, 0.56, 0.08, 0.19, 0.08);
    B(cream, 0, 0.85, 0.12, 0.79, 0.045, 0.25);
    cyl(g, black, 0, 0.23, -0.52, 0.071, 0.46);
    B(c, 0, 0.48, -0.52, 0.67, 0.15, 0.68, 0.063);
    B(c, 0, 0.8, -0.79, 0.66, 0.79, 0.12, 0.06);
  } else if (kind === "shelf") {
    B(walnut, 0.235, 0.88, 0, 0.08, 1.76, d);
    for (let a of [-1, 1]) B(oak, 0, 0.88, a * (d / 2 - 0.04), w, 1.76, 0.077);
    for (let a = 0; a < 5; a++) {
      B(oak, 0, 0.042 + a * 0.43, 0, w, 0.07, d);
      if (a < 4)
        for (let i = 0; i < Math.floor(d / 0.149) - 2; i++) {
          if ((i + a) % 9 === 2) continue;
          const h = 0.21 + (i % 4) * 0.036;
          B(
            [cream, c, coral, green, yellow, navy][(i + a) % 6],
            0,
            0.084 + h / 2 + a * 0.43,
            0.2 - d / 2 + i * 0.147,
            0.36,
            h,
            0.117,
          );
        }
    }
  } else if (kind === "bed" || kind === "kids") {
    B(oak, 0, 0.29, 0, w, 0.49, d, 0.065);
    B(walnut, 0, 0.72, 1.31, w, 1.29, 0.13, 0.057);
    B(white, 0, 0.57, 0, w - 0.05, 0.28, d - 0.09, 0.1);
    B(c, 0, 0.742, -0.42, w, 0.2, 1.85, 0.091);
    B(cream, 0, 0.855, -0.83, w, 0.056, 0.39, 0.027);
    for (let a of [-1, 1])
      B(white, a * 0.531, 0.81, 0.87, 0.92, 0.21, 0.58, 0.088);
    if (kind === "kids")
      for (let a of [-1, 1]) ball(g, yellow, a * 0.32, 0.88, 0.061, 0.143);
  } else if (kind === "night") {
    B(oak, 0, 0.31, 0, w, 0.61, d, 0.03);
    cyl(g, gold, 0, 0.81, 0, 0.044, 0.4);
    mesh(g, new T.CylinderGeometry(0.16, 0.25, 0.31), cream, 0, 1, 0);
  } else if (kind === "bath") {
    B(white, 0, 0.32, 0, w, 0.64, d, 0.217);
    B(0x76c5cf, 0, 0.647, 0, w - 0.27, 0.04, d - 0.36, 0.018);
    B(white, 0, 0.7, 1.05, 1.1, 0.11, 0.28, 0.05);
  } else if (kind === "run") {
    B(0x383f48, 0, 0.16, 0, w, 0.24, d, 0.06);
    B(0x69707a, 0, 0.3, 0, 0.94, 0.06, d - 0.17);
    for (let a of [-1, 1]) B(navy, 0.55 * a, 0.83, 0.95, 0.07, 1.39, 0.08);
    B(black, 0, 1.46, 0.94, 1.16, 0.39, 0.19, 0.04);
  }
}
function wood() {
  const t = texture(512, (c, n) => {
    let seed = 73;
    const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    for (let y = 0; y < 512; y += 32)
      for (let x = -128 * ((y / 32) % 2); x < 512; x += 256) {
        c.fillStyle = ["#e3bc91", "#deb78c", "#dbb68d", "#e1bc96", "#d8ac81"][
          Math.floor(random() * 5)
        ];
        c.fillRect(x, y, 256, 32);
        c.fillStyle = "#76442121";
        c.fillRect(x, y, 256, 1);
        c.fillRect(x, y, 1, 32);
        for (let i = 0; i < 48; i++) {
          c.fillStyle = random() > 0.5 ? "#ffebc817" : "#8b512414";
          c.fillRect(x + random() * 130, y + random() * 32, random() * 126, 1);
        }
      }
  });
  t.wrapS = t.wrapT = T.RepeatWrapping;
  t.repeat.set(3, 2);
  return new T.MeshStandardMaterial({ map: t });
}
const woodmat = wood();
function smallbin(g, b) {
  const p = group(g, b.bx, 0, b.bz);
  shade(p, 0.81, 0.88, 0, 0);
  p.rotation.y = b.j > 0 ? pi : 0;
  box(p, white, 0, 0.32, 0, 0.435, 0.615, 0.447, 0.055);
  box(p, 0x133e3b, 0, 0.596, 0, 0.457, 0.082, 0.467, 0.028);
  box(p, 0x159678, 0, 0.666, 0, 0.46, 0.08, 0.478, 0.032);
  box(p, 0x142f30, 0, 0.714, 0, 0.15, 0.024, 0.068, 0.01);
  box(p, 0x08d59b, 0, 0.594, 0.237, 0.166, 0.033, 0.012);
}
function floor(scene, f) {
  const p = group(scene, 0, H * f, 0),
    shell = group(p),
    cut = group(p);
  box(shell, 0xefe6d5, 0, -0.14, 0, 12.24, 0.25, 9.42);
  box(shell, woodmat, 0, -0.013, 0, 12, 0.026, 9.18);
  for (let w of walls.filter((a) => a.f === f)) {
    let { kind, x, z, w: width, d } = w,
      inside = kind === "inner",
      high =
        kind === "back"
          ? 2.65
          : kind === "lift"
            ? 1.75
            : kind === "front"
              ? 0.25
              : inside
                ? 0.67
                : 0.88;
    let color = kind === "lift" ? navy : inside ? 0xf5edde : 0xfaf4e9;
    box(shell, color, x, high / 2, z, width, high, d);
    box(
      shell,
      inside ? 0xc9ac8e : 0xe1d6c0,
      x,
      high,
      z,
      width + 0.038,
      0.055,
      d + 0.038,
    );
    box(shell, 0xb98f69, x, 0.075, z, width + 0.025, 0.145, d + 0.025);
    if (!inside && kind !== "lift") {
      box(cut, 0xd7e4df, x, (H + high) / 2, z, width, H - high, d);
      if (kind !== "back") {
        for (let a = 0.3; a < 3; a += 0.234)
          if (a > high)
            box(cut, 0xcbd8d4, x, a, z, width + 0.023, 0.023, d + 0.023);
      }
    }
  }
  for (let k of [-1, 1]) {
    windowPane(shell, k * 3.7, 1.61, -4.479, 2.39, 1.45);
    windowPane(cut, k * 3.87, 1.64, 4.71, 2.16, 1.56);
    for (let a of [-1, 1]) {
      const panel = group(cut, k * 6.13, 1.69, 2.55 * a);
      panel.rotation.y = (k * pi) / 2;
      windowPane(panel, 0, 0, 0, 1.87, 1.43);
      box(cut, blue, k * 3.87 + a * 1.43, 1.64, 4.745, 0.52, 1.7, 0.08);
      for (let l = 0; l < 8; l++)
        box(
          cut,
          navy,
          k * 3.87 + a * 1.43,
          1 + l * 0.184,
          4.806,
          0.432,
          0.033,
          0.035,
        );
    }
    if (!f) {
      box(cut, cream, 0, 2.89, 5.23, 3.55, 0.23, 1.43);
      box(cut, navy, 0, 3.06, 5.25, 3.74, 0.16, 1.55);
      box(cut, cream, k * 1.47, 1.45, 5.82, 0.21, 2.9, 0.22);
      box(cut, white, k * 1.47, 0.33, 5.82, 0.33, 0.66, 0.33);
    }
    if (!f) box(cut, navy, k * 1.05, 1.39, 4.71, 0.14, 2.78, 0.17);
  }
  if (f) windowPane(cut, 0, 1.63, 4.71, 1.38, 1.42);
  else {
    box(cut, 0x427a74, 0, 1.32, 4.6, 1.97, 2.64, 0.13);
    windowPane(cut, 0, 1.82, 4.72, 1.22, 0.85);
    ball(cut, gold, 0.65, 1.04, 4.73, 0.09);
  }
  box(shell, navy, 0, 1.18, -4.425, 1.78, 2.36, 0.15);
  for (let k of [-1, 1])
    box(shell, 0x96abb2, k * 0.4, 1.06, -4.336, 0.771, 2.09, 0.09);
  box(shell, 0x33d5a2, 0, 2.23, -4.33, 0.43, 0.087, 0.055);
  box(shell, 0x8099a0, 0, 0.016, -3.55, 1.73, 0.03, 1.76);
  for (let r of rooms.filter((a) => a.f === f)) {
    if (r.type === "bath" || r.type === "kitchen")
      box(
        shell,
        r.type === "bath" ? 0xbcd5d2 : 0xd7d1bb,
        r.x,
        0.004,
        r.z,
        4.64,
        0.008,
        4.44,
      );
    else {
      const x = r.k * 3.77,
        z = r.j * 2.76;
      box(
        shell,
        [0xc18b62, 0x81a7a0, 0xe1b781, 0xb78067][r.index % 4],
        x,
        0.009,
        z,
        3.41,
        0.016,
        2.84,
      );
      box(shell, cream, x, 0.019, z, 3.22, 0.007, 2.65);
      box(
        shell,
        [0xc18b62, 0x81a7a0, 0xe1b781, 0xb78067][r.index % 4],
        x,
        0.025,
        z,
        3.12,
        0.006,
        2.55,
      );
      for (let a of [-1, 1])
        for (let b of [-1, 1])
          box(
            shell,
            cream,
            x + 1.36 * a,
            0.031,
            z + b * 1.08,
            0.144,
            0.006,
            0.144,
          ).rotation.y = 0.785;
    }
    smallbin(shell, bins[r.index]);
  }
  for (let o of furniture.filter((a) => a.f === f)) furnishing(shell, o);
  bake(shell);
  bake(cut);
  return { p, cut };
}
function windowPane(g, x, y, z, w, h) {
  box(g, 0x90c5d5, x, y, z, w, 0.99 * h, 0.062);
  for (let a of [-1, 0, 1]) {
    box(g, white, x + (w * a) / 2, y, z, 0.086, h + 0.08, 0.111);
    box(g, white, x, y + (h * a) / 2, z, w + 0.15, 0.084, 0.112);
  }
  box(g, cream, x, y - h / 2 - 0.064, z, w + 0.29, 0.12, 0.25);
}
function yard(scene) {
  const g = group(scene);
  box(g, 0x99b874, 0, -0.38, 1.85, 17.6, 0.57, 15.69, 0.22);
  for (let i = 0; i < 16; i++)
    box(
      g,
      i % 2 ? 0x98c16c : 0x9fc974,
      -8.25 + i * 1.1,
      -0.071,
      1.8,
      1.101,
      0.083,
      15.45,
    );
  box(g, 0x717e85, 0, -0.193, 10.46, 17.56, 0.21, 1.64);
  for (let i = -7; i <= 7; i += 2)
    box(g, white, i, -0.077, 10.76, 0.94, 0.018, 0.058);
  for (let i = -8; i <= 8; i++)
    box(g, 0xd6d2c7, i, -0.041, 9.1, 0.994, 0.093, 1.2, 0.014);
  for (let i = 0; i < 5; i++)
    box(g, 0xe0d5c0, 0, -0.026, 5.077 + i * 0.77, 2.09, 0.06, 0.755, 0.018);
  box(g, 0xe6d9c5, 2.49, -0.026, 7.62, 2.87, 0.06, 1.75, 0.015);
  for (let k of [-1, 1]) {
    for (let i = 0; i < 33; i++) {
      const z = -5.6 + i * 0.418;
      box(g, white, k * 8.37, 0.452, z, 0.115, 0.942, 0.314, 0.028);
    }
    for (let y of [0.28, 0.72])
      box(g, cream, k * 8.35, y, 1, 0.13, 0.12, 13.55);
    for (let i = 0; i < 12; i++) {
      let x = (1.59 + i * 0.397) * k;
      ball(
        g,
        [0x48774c, 0x5c9455, 0x739e4a][i % 3],
        x,
        0.29,
        5.18,
        0.405,
        0.36 + (i % 3) * 0.079,
        0.47,
      );
      for (let j = 0; j < 3; j++)
        ball(
          g,
          [0xf5b3a4, 0xfff4d8, 0xffb945][i % 3],
          x + 0.112 * j,
          0.565 + 0.065 * j,
          5.42 - 0.09 * j,
          0.087,
        );
    }
  }
  for (let [x, z, s] of [
    [-6.84, 5.91, 1.01],
    [6.94, 4.63, 0.89],
    [7.21, -3.33, 1.15],
    [-7.3, -3.42, 0.8],
  ]) {
    const t = group(g, x, 0, z);
    t.scale.setScalar(s);
    shade(t, 4.4, 4.3, 0, 0);
    cyl(t, 0x86512e, 0, 1, 0, 0.19, 2.13, "y", 9);
    for (let i = 0; i < 6; i++) {
      const m = mesh(
        t,
        new T.DodecahedronGeometry(1, 1),
        [0x538c42, 0x72a345, 0x79b452, 0x488f51, 0x8bb94d, 0x6cac4f][i],
        Math.sin(i * 2.4) * 0.69,
        1.94 + i * 0.236,
        Math.cos(i * 2.4) * 0.61,
      );
      m.scale.set(0.94, 1.095, 0.98);
    }
  }
  for (let i = 0; i < 78; i++) {
    let x = 1.63 + ((i * 79) % 67) * 0.092,
      z = 5.89 + ((i * 23) % 71) * 0.033;
    if (i % 2) x = -x;
    if (x > 0 && x < 4.3 && z > 6.53) continue;
    for (let a of [-1, 1])
      ball(
        g,
        0x63914a,
        x + a * 0.05,
        0.031,
        z,
        0.038,
        0.131,
        0.038,
      ).rotation.z = -a * 0.47;
  }
  const m = group(g, -3.38, 0, 8.01);
  box(m, white, 0, 0.51, 0, 0.135, 1.06, 0.135);
  box(m, navy, 0, 1.11, 0, 0.39, 0.4, 0.705, 0.109);
  box(m, coral, 0.219, 1.31, 0, 0.039, 0.39, 0.065);
  box(m, coral, 0.219, 1.48, 0.09, 0.039, 0.13, 0.24);
  const b = group(g, 3.26, 0, 7.6);
  shade(b, 1.42, 1.52, 0, 0);
  box(b, 0x11604d, 0, 0.639, 0, 0.78, 1.095, 0.83, 0.067);
  box(b, 0x213d3e, 0, 1.192, 0, 0.88, 0.13, 0.91, 0.035);
  box(b, 0x288065, 0, 1.287, 0, 0.87, 0.082, 0.912, 0.03);
  for (let k of [-1, 1]) {
    cyl(b, black, k * 0.374, 0.131, -0.261, 0.145, 0.107, "x");
    box(b, 0x094b3e, k * 0.302, 0.659, 0.421, 0.04, 0.9, 0.056);
  }
  const logo = texture(128, (c) => {
    c.textAlign = "center";
    c.fillStyle = "white";
    c.font = "bold 92px sans-serif";
    c.fillText("♻︎", 64, 98);
  });
  put(
    b,
    new T.Mesh(
      new T.PlaneGeometry(0.53, 0.53),
      new T.MeshBasicMaterial({ map: logo, transparent: true }),
    ),
    0,
    0.77,
    0.424,
  );
  bake(g);
  return g;
}
function roof(scene) {
  const g = group(scene, 0, H * 3, 0);
  for (let k of [-1, 1]) {
    box(g, 0x415568, 0, 1.12, k * 2.53, 12.94, 0.23, 5.67).rotation.x =
      k * 0.436;
    for (let i = -6; i <= 6; i++)
      box(g, navy, i, 1.248, k * 2.53, 0.045, 0.045, 5.67).rotation.x =
        k * 0.436;
    const tri = new T.Shape();
    tri.moveTo(-4.89, 0);
    tri.lineTo(4.89, 0);
    tri.lineTo(0, 2.35);
    tri.closePath();
    mesh(
      g,
      new T.ExtrudeGeometry(tri, { depth: 0.14, bevelEnabled: false }),
      cream,
      k * 6,
      0,
      0,
    ).rotation.y = pi / 2;
  }
  box(g, 0xa35b48, -3, 1.84, -2, 0.83, 3.5, 0.82);
  box(g, cream, -3, 3.58, -2, 1, 0.2, 1);
  bake(g);
  return g;
}
export function setup() {
  const host = $("area"),
    canvas = $("view"),
    renderer = new T.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFSoftShadowMap;
  const scene = new T.Scene();
  scene.background = new T.Color(0xe4ecec);
  scene.add(new T.HemisphereLight(0xfffcf4, 0xd9e0f0, 1.99));
  const sun = put(scene, new T.DirectionalLight(0xffefdc, 2.11), -7, 18, 10);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, {
    left: -15,
    right: 15,
    top: 16,
    bottom: -16,
    near: 0.05,
    far: 47,
  });
  sun.shadow.bias = -0.00023;
  sun.shadow.normalBias = 0.013;
  const yardG = yard(scene),
    levels = [0, 1, 2].map((f) => floor(scene, f)),
    cap = roof(scene);
  const bot = group(scene),
    body = rover(bot);
  const parcel = group(bot, 0, 0.194, 0.144);
  box(parcel, 0xe7a340, 0, 0.043, 0, 0.283, 0.098, 0.21, 0.022);
  ball(parcel, navy, 0, 0.14, 0, 0.115, 0.12, 0.092);
  mesh(
    parcel,
    new T.CylinderGeometry(0.063, 0.024, 0.062, 7),
    navy,
    0,
    0.279,
    0,
  );
  const shaft = group(scene, 0, 0, -3.6);
  for (let side of [-1, 1]) {
    box(shaft, navy, 0.92 * side, 3.6, -0.68, 0.11, 8.2, 0.12);
    box(shaft, steel, 0.83 * side, 3.6, -0.58, 0.064, 8.2, 0.072);
  }
  for (let i = 0; i < 3; i++) {
    box(shaft, 0xc7d9d7, 0, i * H - 0.122, -1.57, 4.4, 0.235, 1.69, 0.04);
    box(shaft, navy, 0, i * H + 1.14, -2.05, 2.47, 2.38, 0.23);
    for (let k of [-1, 1])
      box(shaft, 0x88aaa9, k * 0.48, i * H + 1.047, -1.88, 0.923, 2.08, 0.16);
    const title = texture(128, (c) => {
      c.fillStyle = "#f7fffa";
      c.font = "bold 74px Arial";
      c.textAlign = "center";
      c.fillText(i + 1 + "F", 64, 88);
    });
    put(
      shaft,
      new T.Mesh(
        new T.PlaneGeometry(0.94, 0.94),
        new T.MeshBasicMaterial({ map: title, transparent: true }),
      ),
      0,
      i * H + 1.47,
      -1.79,
    );
  }
  bake(shaft);
  body.scale.setScalar(2.05);
  body.position.z = 0.16;
  const ring = mesh(
    bot,
    new T.RingGeometry(0.399, 0.45, 54),
    new T.MeshBasicMaterial({ color: 0x008b71, side: T.DoubleSide }),
    0,
    0.051,
    0,
  );
  ring.rotation.x = -pi / 2;
  ring.castShadow = false;
  const cab = group(scene, 0, 0, -3.6);
  box(cab, 0x31bcad, 0, 0.047, 0, 1.59, 0.08, 1.54);
  const camera = new T.OrthographicCamera(-10, 10, 10, -10, 0.05, 145);
  const orbit = new OrbitControls(camera, canvas);
  orbit.enableDamping = true;
  orbit.maxPolarAngle = 1.49;
  orbit.maxZoom = 12;
  orbit.minZoom = 0.42;
  const trail = group(scene),
    stroke = new T.MeshBasicMaterial({ color: 0x02876f });
  const start = group(scene, 0, 0, 3.4);
  box(start, navy, 0, 0.021, 0, 0.92, 0.04, 0.88, 0.018);
  for (let k of [-1, 1])
    box(start, 0x46ddac, k * 0.372, 0.046, 0, 0.052, 0.014, 0.67);
  const tags = points.map((pt) => {
    const tag = document.createElement("button");
    tag.className = "tag";
    tag.dataset.point = pt.id;
    tag.innerHTML =
      "<b>" +
      (pt.index != null
        ? String(pt.index + 1).padStart(2, "0")
        : pt.id === "base"
          ? "⌂"
          : "♻︎") +
      "</b><span>" +
      pt.name +
      "</span>";
    host.append(tag);
    return { pt, tag };
  });
  let mode = "map",
    manual = -1,
    dirty = true,
    current = 0,
    full = false,
    prev = "",
    watch = true,
    prevTarget = new T.Vector3();
  function resize() {
    const w = host.clientWidth,
      h = host.clientHeight,
      ratio = w / h;
    let half =
      mode === "follow"
        ? Math.max(2.95, 3.95 / ratio)
        : full
          ? Math.max(13.95, 12.85 / ratio)
          : mode === "top"
            ? Math.max(current ? 6.33 : 10.22, 9.95 / ratio)
            : Math.max(
                current ? 7.83 : 10.29,
                (current ? 8.82 : 11.74) / ratio,
              );
    Object.assign(camera, {
      left: -half * ratio,
      right: half * ratio,
      top: half,
      bottom: -half,
    });
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
    dirty = true;
  }
  function focus(p) {
    return mode === "follow"
      ? new T.Vector3(p.x, p.f * H + 0.25, p.z)
      : full
        ? new T.Vector3(0, 4, 1.75)
        : new T.Vector3(0, current * H + 0.38, current ? 0 : 2.33);
  }
  let pose = home;
  function orient() {
    const t = focus(pose);
    prevTarget.copy(t);
    orbit.target.copy(t);
    camera.zoom = 1;
    camera.position
      .copy(t)
      .add(
        mode === "top"
          ? new T.Vector3(0, 42, 0.01)
          : full
            ? new T.Vector3(21, 17, 36)
            : mode === "follow"
              ? new T.Vector3(12, 24, 17)
              : new T.Vector3(11, 36, 26),
      );
    orbit.update();
    resize();
  }
  function setMode(m) {
    mode = m;
    full = m === "house";
    manual = -1;
    current = Math.round(pose.f);
    orient();
    dirty = true;
  }
  function select(f) {
    if (full || mode === "follow") {
      full = false;
      mode = "map";
    }
    manual = f;
    current = f < 0 ? Math.round(pose.f) : f;
    orient();
    dirty = true;
  }
  new ResizeObserver(resize).observe(host);
  orbit.addEventListener("change", () => (dirty = true));
  orbit.enablePan = true;
  for (const e of document.querySelectorAll("[data-mode]"))
    e.onclick = () => setMode(e.dataset.mode);
  for (const e of document.querySelectorAll("[data-floor]"))
    e.onclick = () => select(+e.dataset.floor);
  $("zoomIn").onclick = () => {
    camera.zoom = Math.min(12, camera.zoom * 1.24);
    camera.updateProjectionMatrix();
    dirty = true;
  };
  $("zoomOut").onclick = () => {
    camera.zoom = Math.max(0.42, camera.zoom / 1.24);
    camera.updateProjectionMatrix();
    dirty = true;
  };
  $("fit").onclick = () => setMode("map");
  $("expand").onclick = () =>
    document.fullscreenElement
      ? document.exitFullscreen()
      : host.requestFullscreen();
  orient();
  const ray = new T.Raycaster();
  function point(event) {
    const rect = canvas.getBoundingClientRect();
    ray.setFromCamera(
      {
        x: ((event.clientX - rect.left) / rect.width) * 2 - 1,
        y: 1 - ((event.clientY - rect.top) / rect.height) * 2,
      },
      camera,
    );
    let v = ray.ray.intersectPlane(
      new T.Plane(new T.Vector3(0, 1, 0), -current * H),
      new T.Vector3(),
    );
    if (!v || full || shaft.visible) return null;
    return {
      x: v.x,
      z: v.z,
      f: current,
      name: current + 1 + "F 自訂位置",
      id: "spot",
    };
  }
  const shaftCam = new T.OrthographicCamera(-7, 7, 7, -7, 0.05, 100);
  shaftCam.position.set(6, 7.5, 12);
  shaftCam.lookAt(0, 3.8, -3.6);
  function render(s, chosen, upcoming, hide, load) {
    pose = s.p;
    const lifting =
      !full && manual < 0 && s.phase === "lift" && !Number.isInteger(pose.f);
    shaft.visible = lifting;
    parcel.visible = load > 0;
    const f = manual < 0 ? Math.round(pose.f) : manual;
    if (f !== current) {
      current = f;
      resize();
      dirty = true;
    }
    const t = focus(pose),
      delta = t.clone().sub(prevTarget);
    camera.position.add(delta);
    orbit.target.add(delta);
    prevTarget.copy(t);
    orbit.update();
    const key = [
      load,
      pose.x,
      pose.z,
      pose.yaw,
      pose.f,
      manual,
      mode,
      chosen,
      upcoming.map((b) => b.id).join(),
      hide,
      s.path.length,
      s.goal?.id,
      s.goal?.x,
      s.goal?.z,
      s.phase,
      host.clientWidth,
      host.clientHeight,
    ].join("|");
    if (!dirty && prev === key) return;
    dirty = false;
    prev = key;
    for (let e of document.querySelectorAll("[data-mode]"))
      e.classList.toggle("sel", e.dataset.mode === mode);
    for (let e of document.querySelectorAll("[data-floor]"))
      e.classList.toggle("sel", !full && +e.dataset.floor === manual);
    $("floorName").textContent = full ? "整棟住宅" : current + 1 + "F";
    for (let [i, l] of levels.entries()) {
      l.p.visible = !lifting && (full || i === current);
      l.cut.visible = full;
    }
    yardG.visible = start.visible = !lifting && (full || current === 0);
    cap.visible = full;
    bot.visible = !full && current === Math.round(pose.f);
    bot.position.set(pose.x, pose.f * H + 0.053, pose.z);
    bot.rotation.y = -pose.yaw;
    cab.visible = bot.visible && s.phase === "lift";
    cab.position.y = pose.f * H;
    wheels.forEach(({ wheel }) => (wheel.rotation.x = -s.roll / 0.074));
    for (let m of trail.children) m.geometry.dispose();
    trail.clear();
    const path = [pose, ...s.path];
    if (!full && !hide)
      for (let i = 1; i < path.length; i++) {
        const a = path[i - 1],
          b = path[i];
        if (a.f !== current || b.f !== current) continue;
        const n = dist(a, b);
        if (n < 0.02) continue;
        const m = box(
          trail,
          stroke,
          (a.x + b.x) / 2,
          a.f * H + 0.066,
          (a.z + b.z) / 2,
          0.078,
          0.022,
          n,
        );
        m.rotation.y = Math.atan2(b.x - a.x, b.z - a.z);
        m.castShadow = false;
      }
    camera.updateMatrixWorld();
    for (let { pt, tag } of tags) {
      let chosenNow = chosen === pt.id;
      const v = new T.Vector3(
        pt.bx ?? (pt.id === "out" ? 3.26 : pt.x),
        pt.f * H +
          (pt.bx ? (pt.j < 0 ? 1.43 : 0.76) : pt.id === "out" ? 1.56 : 0.15),
        pt.bz ?? pt.z,
      ).project(camera);
      tag.hidden =
        lifting ||
        full ||
        pt.f !== current ||
        Math.abs(v.x) > 0.935 ||
        Math.abs(v.y) > 0.92 ||
        hide ||
        (mode === "follow" && !chosenNow);
      tag.classList.toggle("active", chosenNow);
      tag.classList.toggle(
        "queued",
        upcoming.some((p) => p.id === pt.id),
      );
      let xx = (v.x + 1) * host.clientWidth * 0.5,
        yy = (1 - v.y) * host.clientHeight * 0.5;
      if (pt.bx && pt.j > 0) {
        xx += pt.k * Math.min(57, host.clientWidth * 0.08);
        yy += 11;
      }
      if (pt.id === "base") yy += 14;
      if (!tag.hidden && bot.visible) {
        const bp = new T.Vector3(pose.x, pose.f * H + 0.23, pose.z).project(
          camera,
        );
        if (
          Math.abs(xx - (bp.x + 1) * host.clientWidth * 0.5) < 55 &&
          Math.abs(yy - (1 - bp.y) * host.clientHeight * 0.5) < 36
        )
          tag.hidden = true;
      }
      tag.style.left = xx + "px";
      tag.style.top = yy + "px";
    }
    if (lifting) {
      shaftCam.left = (-6 * host.clientWidth) / host.clientHeight;
      shaftCam.right = -shaftCam.left;
      shaftCam.top = 6;
      shaftCam.bottom = -6;
      shaftCam.updateProjectionMatrix();
    }
    renderer.render(scene, lifting ? shaftCam : camera);
  }
  return {
    render,
    point,
    auto: () => {
      if (full || manual !== -1) setMode("map");
    },
    select,
  };
}
