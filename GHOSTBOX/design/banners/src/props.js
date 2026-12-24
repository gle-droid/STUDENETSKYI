// Time helpers and the props of the scenes. No clocks, no Math.random: a frame depends on its time only.
import { THREE, RoundedBoxGeometry } from './stage.js';
export const TAU = Math.PI * 2;
export const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const mix = (a, b, k) => (Array.isArray(a) ? a.map((v, i) => v + (b[i] - v) * k) : a + (b - a) * k);
export const E = {
  lin: (x) => x, io: (x) => (x < 0.5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2), in: (x) => x * x * x, out: (x) => 1 - (1 - x) ** 3,
  back: (x) => 1 + 2.4 * (x - 1) ** 3 + 1.4 * (x - 1) ** 2, inBack: (x) => 2.6 * x ** 3 - 1.6 * x * x, soft: (x) => (1 - Math.cos(Math.PI * x)) / 2,
  spring: (x) => 1 - Math.exp(-6.2 * x) * Math.cos(11 * x),
};
// keyframes: [[time, value, ease into this key], ...]
export function kf(t, keys) {
  if (t <= keys[0][0]) return keys[0][1];
  for (let i = 1; i < keys.length; i++) if (t <= keys[i][0]) { const [a, va] = keys[i - 1], [b, vb, e = E.io] = keys[i]; return mix(va, vb, e((t - a) / (b - a || 1))); }
  return keys[keys.length - 1][1];
}
export const osc = (p, n = 1, ph = 0) => Math.sin(TAU * (p * n + ph));
export const hop = (x) => (x <= 0 || x >= 1 ? 0 : 4 * x * (1 - x));
export const ring = (dt, f = 3, d = 5) => (dt < 0 ? 0 : Math.exp(-d * dt) * Math.sin(TAU * f * dt));   // a knock that dies away
export const blink = (t, ...at) => at.reduce((m, a) => Math.min(m, cl(Math.abs(t - a) / 0.09)), 1);
export const between = (t, a, b) => t >= a && t < b;
export const wrap = (x, n) => ((x % n) + n) % n;
// letters near x jump when something lands at time t0 (px of the frame)
export const knock = (t, t0, x, k = 1, reach = 330) => (cx) => { const w = Math.exp(-(((cx - x) / reach) ** 2)), dt = t - t0 - Math.abs(cx - x) / 2600; return { y: 15 * k * w * ring(dt, 2.6, 6), r: 0.02 * k * w * ring(dt, 2.2, 6) * Math.sign(cx - x) }; };

const mats = new Map();
export function gloss(color, { rough = 0.28, metal = 0, clear = 1, glow = 0, side = THREE.FrontSide } = {}) {
  const key = [color, rough, metal, clear, glow, side].join(); if (mats.has(key)) return mats.get(key);
  const c = new THREE.Color(color);
  const m = new THREE.MeshPhysicalMaterial({ color: c, roughness: rough, metalness: metal, clearcoat: clear, clearcoatRoughness: 0.12, side, emissive: c.clone().multiplyScalar(glow), envMapIntensity: 1.25 });
  mats.set(key, m); return m;
}
export const INK = '#14121f';
export function mesh(geo, mat, x = 0, y = 0, z = 0) { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.castShadow = m.receiveShadow = true; return m; }
export const group = (...o) => { const g = new THREE.Group(); g.add(...o); return g; };
export const box = (w, h, d, r, mat, ...p) => mesh(new RoundedBoxGeometry(w, h, d, 5, r), mat, ...p);
export const ball = (r, mat, ...p) => mesh(new THREE.SphereGeometry(r, 40, 28), mat, ...p);
export const cyl = (r0, r1, h, mat, ...p) => mesh(new THREE.CylinderGeometry(r0, r1, h, 56), mat, ...p);
export const caps = (r, l, mat, ...p) => mesh(new THREE.CapsuleGeometry(r, l, 10, 24), mat, ...p);
export const torus = (R, r, mat, ...p) => mesh(new THREE.TorusGeometry(R, r, 24, 80), mat, ...p);
export const lathe = (pts, mat, ...p) => mesh(new THREE.LatheGeometry(pts.map(([x, y]) => new THREE.Vector2(x, y)), 64), mat, ...p);
export function extrude(shape, depth, bevel, mat, seg = 6, puff = bevel) {
  const g = new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: bevel > 0, bevelThickness: puff, bevelSize: bevel, bevelOffset: -bevel, bevelSegments: seg, curveSegments: 24 });
  g.translate(0, 0, -depth / 2); return mesh(g, mat);
}
export function roundRect(w, h, r) { const s = new THREE.Shape(), x = -w / 2, y = -h / 2; s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.quadraticCurveTo(x + w, y, x + w, y + r); s.lineTo(x + w, y + h - r); s.quadraticCurveTo(x + w, y + h, x + w - r, y + h); s.lineTo(x + r, y + h); s.quadraticCurveTo(x, y + h, x, y + h - r); s.lineTo(x, y + r); s.quadraticCurveTo(x, y, x + r, y); return s; }
// a polygon with rounded corners
export function rounded(pts, r) {
  const s = new THREE.Shape(), n = pts.length, v = (i) => new THREE.Vector2(...pts[(i + n) % n]);
  for (let i = 0; i < n; i++) { const p = v(i), a = v(i - 1).sub(p), b = v(i + 1).sub(p); const ra = Math.min(r, a.length() / 2), rb = Math.min(r, b.length() / 2); a.normalize().multiplyScalar(ra).add(p); b.normalize().multiplyScalar(rb).add(p); i ? s.lineTo(a.x, a.y) : s.moveTo(a.x, a.y); s.quadraticCurveTo(p.x, p.y, b.x, b.y); }
  s.closePath(); return s;
}
export const starShape = (R, inner = 0.54, r = 0.24, n = 5) => rounded(Array.from({ length: n * 2 }, (_, i) => { const a = Math.PI / 2 + (i * Math.PI) / n, q = i % 2 ? R * inner : R; return [Math.cos(a) * q, Math.sin(a) * q]; }), r * R);
export const star = (R, mat, depth = 0.24) => extrude(starShape(R), R * depth * 0.6, R * 0.085, mat, 10, R * 0.15);
export function heart(R, mat) { const s = new THREE.Shape(); s.moveTo(0, -R); s.bezierCurveTo(-R * 1.55, R * 0.05, -R * 0.85, R * 1.2, 0, R * 0.45); s.bezierCurveTo(R * 0.85, R * 1.2, R * 1.55, R * 0.05, 0, -R); return extrude(s, R * 0.28, R * 0.18, mat, 8); }
export const bolt = (R, mat) => extrude(rounded([[0.36, 1.05], [-0.66, -0.2], [-0.08, -0.2], [-0.36, -1.05], [0.66, 0.2], [0.08, 0.2]].map(([x, y]) => [x * R, y * R]), R * 0.07), R * 0.34, R * 0.06, mat, 8);
// a chat bubble; lines: relative widths of the grey "text" lines on it, or 'dots'
export function bubble(w, h, mat, { tail = 1, lines = [0.8, 0.5], ink = '#ffffff', depth = 0.16 } = {}) {
  const r = Math.min(h * 0.46, 0.3), x = -w / 2, y = -h / 2, s = new THREE.Shape();
  s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.quadraticCurveTo(x + w, y, x + w, y + r); s.lineTo(x + w, y + h - r); s.quadraticCurveTo(x + w, y + h, x + w - r, y + h); s.lineTo(x + r, y + h); s.quadraticCurveTo(x, y + h, x, y + h - r); s.lineTo(x, y + r); s.quadraticCurveTo(x, y, x + r, y);
  const g = group(extrude(s, depth, 0.06, mat));
  if (tail) { const t = extrude(rounded([[-0.02, 0.24], [0.3, 0.1], [0.26, -0.18], [-0.2, -0.22]].map(([a, b]) => [a, b]), 0.05), depth * 0.9, 0.05, mat); t.position.set(tail > 0 ? w / 2 - 0.24 : -w / 2 + 0.24, -h / 2 + 0.06, 0); t.scale.x = tail > 0 ? 1 : -1; g.add(t); }
  const m = gloss(ink, { rough: 0.4, clear: 0.3 }), z = depth / 2 + 0.065;
  if (lines === 'dots') g.dots = [-1, 0, 1].map((i) => { const d = ball(Math.min(0.1, h * 0.12), m, i * 0.29, 0, z); d.scale.z = 0.5; g.add(d); return d; });
  else lines.forEach((k, i) => { const len = (w - 0.4) * k, c = caps(0.045, len - 0.09, m, -(w - 0.4) / 2 + len / 2, (lines.length - 1) * 0.105 - i * 0.21, z); c.rotation.z = Math.PI / 2; c.castShadow = false; g.add(c); });
  return g;
}
export function gear(R, teeth, mat, depth = 0.34, hole = 0.36) {
  const s = new THREE.Shape(), pts = [], r = R * 0.8;
  for (let i = 0; i < teeth; i++) { const a = (i / teeth) * TAU, w = TAU / teeth; for (const [k, q] of [[-0.31, r], [-0.19, R], [0.19, R], [0.31, r]]) pts.push([Math.cos(a + k * w) * q, Math.sin(a + k * w) * q]); }
  const sh = rounded(pts, R * 0.05); const h = new THREE.Path(); h.absarc(0, 0, R * hole, 0, TAU, true); sh.holes.push(h);
  return extrude(sh, depth, 0.05, mat, 5);
}
// a cable along points; rebuilt when it moves
export function cable(mat, r = 0.07, seg = 60) {
  const m = mesh(new THREE.BufferGeometry(), mat); m.frustumCulled = false;
  m.route = (pts) => { m.geometry.dispose(); m.geometry = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts.map((p) => new THREE.Vector3(...p)), false, 'centripetal'), seg, r, 14); m.curve = m.geometry.parameters.path; };
  return m;
}
export const put = (o, x, y, z = 0, s = 1) => { o.position.set(x, y, z); o.scale.setScalar(s); o.visible = s > 0.004; return o; };
