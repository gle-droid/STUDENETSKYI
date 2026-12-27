// The emoji of the bot: the classic things in the classic colours, in soft clay, moving in a loop of two seconds. 100 px, transparent.
// window.list() -> { name: emoji }; window.open_(name) frames a thing; window.frame(p) -> its picture at the moment p, 0…1.
import * as S from './stage.js';
import { clay, paint as g, puffyHeart, spot, spread, stroke } from './clay.js';
import { Ghost, SheetGeometry } from './ghost.js';
import { ball, bolt, box, bubble, caps, cyl, extrude, gear, group, lathe, mesh, rounded, roundRect, star, torus } from './props.js';

const { THREE } = S;
const TAU = Math.PI * 2;
const C = {
  red: '#ff3b3b',
  orange: '#ff9a1f',
  gold: '#ffcc1f',
  green: '#34c94f',
  sky: '#4fc0ff',
  blue: '#2f86ff',
  tile: '#3a8dff',
  white: '#ffffff',
  paper: '#f7f8fc',
  line: '#a9b8d0',
  steel: '#a8b4c8',
  dark: '#3b4358',
  ink: '#262b3a',
  wood: '#b9763c',
  skin: '#ffd21f',
  brow: '#5a3210',
};
const sin = (p, n = 1, ph = 0) => Math.sin(TAU * (p * n + ph));
const bump = (p, a, b) => (p <= a || p >= b ? 0 : Math.sin((Math.PI * (p - a)) / (b - a)) ** 2); // up and back between a and b
const ease = (k) => k * k * (3 - 2 * k);
const step = (p, a, b) => ease(Math.min(1, Math.max(0, (p - a) / (b - a)))); // from 0 to 1 between a and b
const swing = (p, a, b, n) => (p <= a || p >= b ? 0 : Math.sin((TAU * n * (p - a)) / (b - a)) * (1 - (p - a) / (b - a)) ** 1.5); // a push that dies away
const at = (o, x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0) => {
  o.position.set(x, y, z);
  o.rotation.set(rx, ry, rz);
  return o;
};
const poly = (pts, depth, color, r = 0.08, bevel = 0.07, puff = bevel) => extrude(rounded(pts, r), depth, bevel, g(color), 8, puff);
const flat = (r, h, color) => at(cyl(r, r, h, g(color)), 0, 0, 0, Math.PI / 2);
const tube = (pts, r, mat) => {
  const c = new THREE.CatmullRomCurve3(pts.map((q) => new THREE.Vector3(...q)));
  return group(mesh(new THREE.TubeGeometry(c, 80, r, 18), mat), ball(r, mat, ...pts[0]), ball(r, mat, ...pts.at(-1)));
};
const arc = (R, r, from, to, color) => {
  const m = mesh(new THREE.TorusGeometry(R, r, 20, 60, to - from), g(color));
  m.rotation.z = from;
  return group(m, ...[from, to].map((a) => ball(r, g(color), Math.cos(a) * R, Math.sin(a) * R)));
};
// what a thing does when it has nothing better to do
const sway =
  (root, k = 0.3) =>
  (p) => {
    root.rotation.y = k * sin(p);
    root.position.y = 0.04 * sin(p, 2);
  };
const still = (root, more) => ({ root, tick: more ?? sway(root) });
const letters = (text, font, color, w, h) => {
  const cv = document.createElement('canvas');
  cv.width = 512;
  cv.height = (512 * h) / w;
  const c = cv.getContext('2d');
  c.font = font;
  c.textAlign = 'center';
  c.fillStyle = color;
  const m = c.measureText(text);
  c.fillText(text, 256, (cv.height + m.actualBoundingBoxAscent - m.actualBoundingBoxDescent) / 2);
  const map = new THREE.CanvasTexture(cv);
  map.colorSpace = THREE.SRGBColorSpace;
  return new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map, transparent: true }));
};

// ------------------------------------------------------------------ parts that several emoji share
const tile = (...signs) => {
  const sign = group(...signs);
  sign.position.z = 0.27;
  return { root: group(box(2.3, 2.3, 0.44, 0.22, g(C.tile)), sign), sign };
};
const mark = (pts, r = 0.1) => poly(pts, 0.08, C.white, r, 0.05);
const button = (pts, dx) => {
  const { root, sign } = tile(mark(pts));
  return still(root, (p) => {
    sign.position.x = dx * (bump(p, 0.05, 0.35) + 0.6 * bump(p, 0.35, 0.6));
    root.rotation.y = 0.16 * Math.sign(dx) * bump(p, 0.05, 0.6);
  });
};
const slash = (z = 0) => group(at(torus(1.08, 0.18, g(C.red)), 0, 0, z), at(caps(0.17, 2.0, g(C.red)), 0, 0, z, 0, 0, Math.PI / 4));
const card = (w = 2.3, h = 2.1) => box(w, h, 0.2, 0.09, g(C.paper));
const bell = () => {
  const tongue = ball(0.25, g('#d98a12'), 0, -0.84),
    root = group(
      lathe(
        [
          [0.001, 0.95],
          [0.22, 0.93],
          [0.42, 0.82],
          [0.55, 0.6],
          [0.61, 0.25],
          [0.66, -0.08],
          [0.78, -0.34],
          [1.0, -0.52],
          [1.04, -0.62],
          [0.98, -0.72],
          [0.001, -0.74],
        ],
        g(C.gold),
      ),
      tongue,
      at(torus(0.17, 0.075, g(C.gold)), 0, 1.03),
    );
  return { root, tongue };
};
const speaker = () => {
  const cone = group(
      at(mesh(new THREE.CylinderGeometry(1.02, 0.34, 0.8, 60), g('#9fb0cd')), -0.1, 0, 0, 0, 0, -Math.PI / 2),
      at(cyl(0.9, 0.9, 0.05, g('#6c7b9a')), 0.3, 0, 0, 0, 0, Math.PI / 2),
      at(torus(0.95, 0.09, g('#c3cfe3')), 0.31, 0, 0, 0, Math.PI / 2),
      ball(0.3, g('#9fb0cd'), 0.3, 0, 0),
    ),
    root = group(box(0.62, 0.8, 0.8, 0.12, g('#7486a8'), -0.72, 0, 0), cone);
  return { root, cone };
};
// a yellow ball with a face: R is its radius
const R = 1.15;
const head = (color = C.skin, low = '#ffa61c') => mesh(new THREE.SphereGeometry(R, 72, 48), g(color, { low, rough: 0.45 }));
const yellow = { skin: g(C.skin, { low: '#ffb01f', rough: 0.45 }) };
const page = (n, w = 1.2, color = C.line) =>
  Array.from({ length: n }, (_, i) => {
    const long = i === n - 1 ? w * 0.6 : w;
    return box(long, 0.12, 0.04, 0.02, g(color), (long - w) / 2, -i * 0.32, 0.12);
  });

function ghost({ face = {}, pose = {}, tick } = {}) {
  const a = new Ghost('#8d6bff', { rim: 0.5 });
  a.dye.value = 0.6;
  for (const m of [a.skin, a.arms[0].material]) m.color.set('#f4f1ff');
  a.css = '#ff9ec7';
  a.bodyGeo = a.body.geometry = a.inner.geometry = new SheetGeometry(200, 90, 0, TAU, 0, 1);
  return {
    root: a.root,
    tick: (p) => {
      const more = tick?.(p) ?? {};
      a.pose(
        { wave: TAU * p, squash: 0.9 + 0.04 * sin(p, 2), tilt: 0.1 * sin(p), turn: 0.18 * sin(p, 1, 0.2), ...pose, ...more.pose },
        {
          eye: 'open',
          eyeSize: 1.7,
          gap: 0.36,
          faceY: 0.02,
          open: 1 - bump(p, 0.44, 0.56),
          mouth: 'open',
          mouthS: 1.7,
          mouthY: 0.09,
          blush: 0.9,
          ...face,
          ...more.face,
        },
      );
    },
  };
}
const magnifier = (inside, lens = '#cfe9ff') =>
  group(
    flat(0.84, 0.05, lens),
    ...inside,
    torus(0.88, 0.14, g(C.steel)),
    at(caps(0.16, 0.8, g(C.dark)), 0.98, -0.98, 0, 0, 0, Math.PI / 4),
  );
const chart = (pts, color) => {
  const line = pts.map(([x, y]) => new THREE.Vector3(x, y, 0.22)),
    root = group(card(2.4, 2.1)),
    parts = [];
  for (let i = 0; i < 3; i++)
    root.add(
      box(2.0, 0.035, 0.03, 0.01, g('#ccd6e6'), 0, -0.55 + i * 0.5, 0.1),
      box(0.035, 1.7, 0.03, 0.01, g('#ccd6e6'), -0.6 + i * 0.6, 0, 0.1),
    );
  line.slice(1).forEach((b, i) => {
    const a = line[i],
      m = caps(0.11, a.distanceTo(b), g(color));
    m.geometry.translate(0, a.distanceTo(b) / 2, 0);
    m.position.copy(a);
    m.rotation.z = Math.atan2(b.y - a.y, b.x - a.x) - Math.PI / 2;
    parts.push(m);
  });
  const end = line.at(-1),
    d = end.clone().sub(line.at(-2)),
    tip = poly(
      [
        [-0.34, -0.14],
        [0.34, -0.14],
        [0, 0.36],
      ],
      0.12,
      color,
      0.06,
      0.05,
    );
  tip.position.copy(end);
  tip.rotation.z = Math.atan2(d.y, d.x) - Math.PI / 2;
  root.add(...parts, tip);
  return still(root, (p) => {
    parts.forEach((m, i) =>
      m.scale.set(
        1,
        Math.max(0.001, 1 - bump(p, 0, 0.12) * 0 - (p < 0.12 ? step(p, 0, 0.1) : 1 - step(p, 0.12 + i * 0.12, 0.24 + i * 0.12))),
        1,
      ),
    );
    parts.forEach((m) => (m.visible = m.scale.y > 0.02));
    tip.scale.setScalar(Math.max(0.001, p < 0.12 ? 1 - step(p, 0, 0.1) : step(p, 0.5, 0.62) + 0.25 * bump(p, 0.58, 0.75)));
    root.rotation.set(0, 0.22 * sin(p), 0);
  });
};
const eyeball = (r, wide = 1) => {
  const iris = ball(r * 0.52, g(wide > 1 ? '#3c8bea' : C.ink), 0, 0, r * 0.62),
    dot = ball(r * 0.27, g(C.ink), 0, 0, r * 0.98),
    light = ball(r * 0.13, g(C.white, { glow: 0.6 }), 0, 0, r * 1.12),
    white = ball(r, g(C.white)),
    root = group(white, iris, dot, light);
  white.scale.set(0.82 * wide, 1.12 / wide ** 0.75, 0.78);
  iris.scale.z = dot.scale.z = 0.6;
  root.look = (x, y = 0) => {
    iris.position.set(x * 0.2 * r * wide, y * 0.2 * r, r * 0.55 - 0.08 * r * x * x);
    dot.position.set(x * 0.27 * r * wide, y * 0.27 * r, r * 0.86 - 0.12 * r * x * x);
    light.position.set(x * 0.3 * r * wide + 0.12 * r, y * 0.3 * r + 0.16 * r, r * 1.02 - 0.12 * r * x * x);
  };
  return root;
};
const glance = (p) => step(p, 0.05, 0.15) * -1 + step(p, 0.4, 0.52) * 2 - step(p, 0.85, 0.97);

export const ICONS = {
  // ---------------- the main menu and the sections
  ghost: [
    '👻',
    () =>
      ghost({
        tick: (p) => ({
          pose: { y: 0.1 * sin(p), handL: [-1.2, 0.42 + 0.16 * sin(p, 2), 0.35], handR: [1.2, 0.42 - 0.16 * sin(p, 2), 0.35] },
          face: { say: 0.7 + 0.3 * sin(p, 2) },
        }),
      }),
  ],
  humor: [
    '😈',
    () => {
      const dark = g('#2b0b5c'),
        horn = (k) =>
          clay(
            [
              { a: [k * 0.62, 0.72, 0], b: [k * 0.95, 1.05, 0], r: 0.27, r2: 0.2 },
              { a: [k * 0.95, 1.05, 0], b: [k * 0.98, 1.42, 0], r: 0.2, r2: 0.05 },
            ],
            g('#8a3cff', { low: '#5a1fd0' }),
            { size: [1.4, 1.7, 0.4] },
          ),
        eyes = [-1, 1].map((k) => spot(R, k * 0.4, 0.1, 0.14, 0.2, dark)),
        root = group(
          head('#a557ff', '#5a1fd0'),
          horn(-1),
          horn(1),
          ...eyes,
          ...[-1, 1].map((k) =>
            stroke(
              R,
              [
                [k * 0.72, 0.52],
                [k * 0.44, 0.4],
                [k * 0.2, 0.26],
              ],
              0.065,
              dark,
            ),
          ),
          stroke(
            R,
            [
              [-0.62, -0.28],
              [-0.36, -0.52],
              [0, -0.62],
              [0.36, -0.52],
              [0.62, -0.28],
            ],
            0.07,
            dark,
          ),
        );
      return still(root, (p) => {
        for (const e of eyes) e.scale.y = 0.2 * (1 - 0.9 * bump(p, 0.46, 0.56));
        root.rotation.set(0.1 * sin(p, 2), 0.32 * sin(p), 0.1 * sin(p, 1, 0.25));
      });
    },
  ],
  messages: [
    '🗂',
    () => {
      const folder = '#ffb629',
        paper = group(
          box(1.8, 1.3, 0.06, 0.03, g(C.white)),
          ...page(2, 1.2).map((m) => (m.position.set(m.position.x, m.position.y + 0.42, 0.05), m)),
        ),
        front = group(box(2.4, 1.45, 0.16, 0.07, g(C.gold), 0, 0.72, 0)),
        root = group(
          box(2.4, 1.75, 0.14, 0.06, g(folder), 0, -0.12, -0.3),
          box(1.0, 0.5, 0.14, 0.06, g(folder), -0.62, 0.75, -0.3),
          paper,
          at(front, 0, -1.0, 0.1),
        );
      return still(root, (p) => {
        const k = bump(p, 0.08, 0.92);
        paper.position.set(0, 0.12 + 0.42 * k, -0.12);
        front.rotation.x = 0.08 + 0.3 * k;
        root.rotation.y = 0.16 * sin(p);
      });
    },
  ],
  tools: [
    '🧰',
    () => {
      const red = g('#f2382f'),
        lid = group(
          box(2.4, 0.5, 1.2, 0.14, red, 0, 0.22, 0.6),
          tube(
            [
              [-0.5, 0.42, 0.6],
              [-0.46, 0.8, 0.6],
              [0.46, 0.8, 0.6],
              [0.5, 0.42, 0.6],
            ],
            0.1,
            g(C.dark),
          ),
        ),
        wrench = at(group(caps(0.13, 0.9, g(C.steel)), at(torus(0.24, 0.12, g(C.steel)), 0, 0.72)), 0.3, 0, 0, 0, 0, -0.25),
        root = group(
          box(2.4, 1.15, 1.2, 0.14, red, 0, -0.42, 0),
          at(lid, 0, 0.18, -0.6),
          wrench,
          ...[-0.62, 0.62].map((x) => box(0.34, 0.42, 0.12, 0.05, g(C.steel), x, 0.08, 0.62)),
        );
      return still(root, (p) => {
        const k = bump(p, 0.08, 0.75);
        lid.rotation.x = -1.0 * k;
        wrench.position.y = -0.55 + 1.0 * k;
        root.rotation.set(0.22, -0.3 + 0.1 * sin(p), 0);
      });
    },
  ],
  ai: [
    '🤖',
    () => {
      const eyes = [-1, 1].map((k) => ball(0.25, g('#38d5ff', { glow: 0.55 }), k * 0.44, 0.16, 0.66)),
        lamp = ball(0.21, g(C.red, { glow: 0.3 }), 0, 1.45, 0),
        teeth = [-1, 0, 1].map((k) => box(0.2, 0.2, 0.08, 0.03, g(C.white), k * 0.26, -0.46, 0.72)),
        root = group(
          box(2.1, 1.75, 1.3, 0.42, g('#b4c3da')),
          box(1.7, 0.72, 0.2, 0.3, g('#27324a'), 0, 0.16, 0.6),
          box(0.95, 0.34, 0.14, 0.1, g('#27324a'), 0, -0.46, 0.65),
          ...eyes,
          ...teeth,
          cyl(0.08, 0.08, 0.5, g(C.steel), 0, 1.1),
          lamp,
          ...[-1, 1].map((k) => at(cyl(0.36, 0.36, 0.26, g('#ff5a4d')), k * 1.12, 0, 0, 0, 0, Math.PI / 2)),
        );
      for (const e of eyes) e.scale.z = 0.4;
      return still(root, (p) => {
        for (const e of eyes) e.scale.y = 1 - 0.88 * bump(p, 0.42, 0.54);
        teeth.forEach((m, i) => (m.scale.y = 1 + 0.35 * sin(p, 3, i / 3)));
        root.rotation.set(0.05, 0.34 * sin(p), 0.07 * sin(p, 2));
        lamp.scale.setScalar(1 + 0.22 * sin(p, 2));
      });
    },
  ],
  pro: [
    '👑',
    () => {
      const n = 5,
        r = 0.9,
        gold = g(C.gold, { low: '#f59a0c', rough: 0.3, clear: 0.8 }),
        side = new THREE.CylinderGeometry(r + 0.2, r, 1, 200, 16, true),
        P = side.attributes.position,
        root = group(at(torus(r, 0.13, gold), 0, -0.6, 0, Math.PI / 2), at(torus(r + 0.03, 0.07, gold), 0, -0.18, 0, Math.PI / 2));
      for (let i = 0; i < P.count; i++) {
        const a = Math.atan2(P.getX(i), P.getZ(i)),
          k = P.getY(i) + 0.5;
        P.setY(i, -0.6 + k * (0.55 + 0.85 * Math.abs((((a / TAU) * n * 2 + 21) % 2) - 1) ** 1.35));
      }
      side.computeVertexNormals();
      root.add(mesh(side, g(C.gold, { low: '#f59a0c', rough: 0.3, clear: 0.8, side: THREE.DoubleSide })));
      root.add(at(cyl(r - 0.05, r - 0.05, 0.5, g('#c81f3d')), 0, -0.42));
      for (let i = 0; i < n; i++) {
        const a = (i / n) * TAU,
          b = a + TAU / n / 2,
          gem = ball(
            0.15,
            g(['#ff3355', '#2f9bff'][i % 2], { clear: 1, rough: 0.15 }),
            Math.sin(a) * (r + 0.05),
            -0.39,
            Math.cos(a) * (r + 0.05),
          );
        root.add(ball(0.17, gold, Math.sin(a) * (r + 0.2), 0.8, Math.cos(a) * (r + 0.2)), gem);
        root.add(ball(0.09, g(C.white), Math.sin(b) * (r + 0.05), -0.39, Math.cos(b) * (r + 0.05)));
      }
      return still(root, (p) => root.rotation.set(0.24, 0.45 * sin(p), 0.09 * sin(p, 2)));
    },
  ],
  profile: [
    '👤',
    () => {
      const mat = g('#5b8def', { low: '#2f5fc4' }),
        top = clay([{ e: [0, 0.52, 0], r: [0.56, 0.68, 0.55] }], mat),
        root = group(
          top,
          clay(
            [
              { e: [0, -1.12, 0], r: [1.2, 0.95, 0.55] },
              { a: [0, 0, 0], b: [0, -0.5, 0], r: 0.24, r2: 0.34, k: 0.2 },
              { e: [0, -2.1, 0], box: [4, 2, 3], round: 0.08, cut: true, k: 0.12 },
            ],
            mat,
          ),
        );
      return still(root, (p) => {
        root.rotation.y = 0.35 * sin(p);
        top.position.y = -0.07 * bump(p, 0.1, 0.4);
        top.rotation.z = 0.06 * sin(p, 2);
      });
    },
  ],
  settings: [
    '⚙️',
    () => {
      const big = group(
          gear(1.18, 8, g('#a3b1c8', { low: '#6f7f9c' }), 0.42, 0.46),
          torus(0.56, 0.1, g('#c6d1e2'), 0, 0, 0.2),
          torus(0.82, 0.05, g('#8595b1'), 0, 0, 0.25),
        ),
        root = group(big);
      return still(root, (p) => {
        big.rotation.z = (TAU / 8) * (step(p, 0, 0.42) + step(p, 0.5, 0.92));
        root.rotation.set(-0.12, 0.34, 0);
      });
    },
  ],
  invite: [
    '🤝',
    () => {
      const tone = g('#ffb838', { low: '#f28f1a', rough: 0.45 }),
        left = clay(
          [
            { a: [-0.8, -0.1, 0], b: [-0.25, 0.1, 0], r: 0.36, r2: 0.38 },
            { e: [0.1, 0.12, 0], r: [0.6, 0.42, 0.3] },
            { a: [0, 0.3, 0.1], b: [0.42, 0.56, 0.22], r: 0.17, r2: 0.15 },
          ],
          yellow.skin,
        ),
        right = clay(
          [
            { a: [0.95, -0.12, 0.05], b: [0.45, 0.05, 0.1], r: 0.36, r2: 0.37 },
            { e: [0.3, 0.02, 0.2], r: [0.5, 0.42, 0.28] },
            ...[0, 1, 2, 3].map((i) => ({
              a: [0.2 - i * 0.02, 0.2 - i * 0.24, 0.42],
              b: [-0.38 + i * 0.09, 0.12 - i * 0.25, 0.4],
              r: 0.135,
              r2: 0.12,
              k: 0.05,
            })),
          ],
          tone,
        ),
        root = group(
          group(left, at(cyl(0.46, 0.48, 0.34, g('#3f8bff')), -0.92, -0.14, 0, 0, 0, Math.PI / 2 + 0.3)),
          group(right, at(cyl(0.48, 0.46, 0.34, g(C.red)), 1.08, -0.16, 0.05, 0, 0, Math.PI / 2 - 0.3)),
        );
      return still(root, (p) => {
        const s = swing(p, 0.1, 0.85, 3);
        root.position.y = 0.16 * s;
        root.rotation.set(0, 0.15 * sin(p), 0.07 * s);
      });
    },
  ],
  donate: ['💛', () => beating(puffyHeart(g('#ffd91a', { low: '#ffb01a' })))],
  help: [
    '📖',
    () => {
      const root = group(),
        leaf = group(box(1.12, 1.5, 0.02, 0.01, g(C.white), 0.58, 0, 0)),
        cream = g('#fffaf0');
      for (const k of [-1, 1]) {
        const half = group(
          box(1.3, 1.72, 0.14, 0.05, g('#2f7df0'), k * 0.64, 0, -0.12),
          box(1.16, 1.54, 0.18, 0.05, cream, k * 0.6, 0, 0.03),
        );
        for (let i = 0; i < 4; i++)
          half.add(box(i === 3 ? 0.5 : 0.8, 0.1, 0.03, 0.01, g(C.line), k * 0.6 - (i === 3 ? 0.15 : 0), 0.45 - i * 0.29, 0.13));
        half.rotation.y = -k * 0.3;
        root.add(half);
      }
      leaf.position.z = 0.18;
      root.add(leaf);
      return still(root, (p) => {
        const k = step(p, 0.15, 0.7);
        leaf.rotation.y = -0.32 - (Math.PI - 0.64) * k;
        leaf.visible = k > 0.001 && k < 0.999;
        root.rotation.set(-0.35, 0.08 * sin(p), 0.04 * sin(p));
      });
    },
  ],
  connect: [
    '🔗',
    () => {
      const link = (color) => {
        const s = roundRect(1.55, 1.0, 0.49);
        s.holes.push(roundRect(0.88, 0.34, 0.165));
        return extrude(s, 0.12, 0.12, g(color, { metal: 0.15, rough: 0.3 }), 10);
      };
      const a = link('#8fa6c8'),
        b = link('#b9c8de'),
        root = group(a, b);
      return still(root, (p) => {
        const d = 0.58 - 0.16 * bump(p, 0.05, 0.35) + 0.05 * swing(p, 0.35, 0.9, 2);
        at(a, -d, 0, 0, 0.6, 0, 0);
        at(b, d, 0, 0, -0.75, 0, 0);
        root.rotation.set(0, 0.12 * sin(p), 0.72);
      });
    },
  ],
  admin: [
    '📊',
    () => {
      const bars = [C.green, C.red, C.blue].map((c, i) => box(0.46, 1, 0.26, 0.08, g(c), (i - 1) * 0.64, 0, 0.2)),
        root = group(card(2.4, 2.2), ...[0, 1, 2].map((i) => box(2.0, 0.04, 0.03, 0.01, g('#ccd6e6'), 0, -0.3 + i * 0.5, 0.1)), ...bars);
      return still(root, (p) => {
        bars.forEach((b, i) => {
          const h =
            [1.0, 1.65, 1.3][i] * (1 - 0.7 * bump(p, 0.02 + i * 0.08, 0.5 + i * 0.08)) + 0.12 * bump(p, 0.45 + i * 0.08, 0.65 + i * 0.08);
          b.scale.y = h;
          b.position.y = h / 2 - 0.88;
        });
        root.rotation.y = -0.18 + 0.14 * sin(p);
      });
    },
  ],
  // ---------------- the functions
  rhyme: [
    '🎤',
    () => {
      const grid = g('#8e9ab2', { rough: 0.35, metal: 0.2 }),
        top = group(ball(0.66, g('#c3cddd', { rough: 0.5, metal: 0.2 }))),
        m = group(
          top,
          cyl(0.6, 0.56, 0.2, g('#7a869e'), 0, -0.45),
          cyl(0.42, 0.25, 1.75, g('#474f66', { low: '#23283a' }), 0, -1.4),
          cyl(0.27, 0.27, 0.14, g('#7a869e'), 0, -2.3),
          box(0.16, 0.34, 0.1, 0.04, g(C.red), 0, -1.0, 0.38),
        ),
        root = group(at(m, 0, 0.9, 0));
      for (let i = 0; i < 6; i++) top.add(at(torus(0.655, 0.018, grid), 0, 0, 0, 0, (i * Math.PI) / 6, 0));
      for (const y of [-0.36, -0.12, 0.12, 0.36]) top.add(at(torus(Math.sqrt(0.66 ** 2 - y * y), 0.018, grid), 0, y, 0, Math.PI / 2));
      return still(root, (p) => {
        root.rotation.set(0, 0.2 * sin(p), -0.7 + 0.16 * sin(p, 2));
        root.position.y = 0.08 * Math.abs(sin(p, 2));
      });
    },
  ],
  role: [
    '🎭',
    () => {
      const mask = (color, low, k) => {
        const s = new THREE.Shape(),
          dark = g('#3a1a12');
        s.moveTo(-0.85, 0.75);
        s.quadraticCurveTo(0, 0.5, 0.85, 0.75);
        s.bezierCurveTo(1.0, -0.25, 0.6, -0.95, 0, -1.1);
        s.bezierCurveTo(-0.6, -0.95, -1.0, -0.25, -0.85, 0.75);
        const m = group(extrude(s, 0.12, 0.2, g(color, { low }), 12, 0.22)),
          z = 0.31,
          mouth = new THREE.Shape(),
          y = k > 0 ? -0.3 : -0.68;
        mouth.moveTo(-0.44, y);
        mouth.quadraticCurveTo(0, y - k * 0.16, 0.44, y);
        mouth.quadraticCurveTo(0, y - k * 0.78, -0.44, y);
        m.add(at(extrude(mouth, 0.02, 0.015, dark), 0, 0, z));
        for (const e of [-1, 1])
          m.add(
            tube(
              [
                [e * 0.4 - 0.2, 0.16, z],
                [e * 0.4, 0.16 + (k > 0 ? 0.14 : -0.1), z],
                [e * 0.4 + 0.2, 0.16 - (k > 0 ? 0 : e * -0.06), z],
              ],
              0.065,
              dark,
            ),
          );
        return m;
      };
      const sad = mask('#6db7ff', '#2c6fe0', -1),
        glad = mask('#ffd04a', '#ff9d1c', 1),
        root = group(at(sad, 0.55, -0.22, -0.35, 0, 0.1, -0.22), at(glad, -0.48, 0.22, 0.2, 0, -0.1, 0.18));
      return still(root, (p) => {
        glad.rotation.z = 0.18 + 0.1 * sin(p, 2);
        glad.position.y = 0.22 + 0.07 * Math.abs(sin(p, 2));
        sad.rotation.z = -0.22 - 0.07 * sin(p);
        root.rotation.y = 0.15 * sin(p);
      });
    },
  ],
  roast: [
    '🔥',
    () => {
      const flame = (color, low, glow) => {
        const s = new THREE.Shape();
        s.moveTo(0, -1);
        s.bezierCurveTo(0.95, -1, 1.12, -0.2, 0.72, 0.45);
        s.bezierCurveTo(0.62, 0.12, 0.45, 0.1, 0.4, 0.2);
        s.bezierCurveTo(0.46, 0.8, 0.12, 1.2, -0.18, 1.45);
        s.bezierCurveTo(-0.1, 0.9, -0.4, 0.62, -0.68, 0.25);
        s.bezierCurveTo(-1.12, -0.3, -0.88, -1, 0, -1);
        return extrude(s, 0.12, 0.2, g(color, { low, glow, rough: 0.5, clear: 0.2 }), 12, 0.24);
      };
      const a = flame('#ff3d1f', '#ff8a1f', 0.12),
        b = flame('#ff8a1f', '#ffb52e', 0.15),
        c = flame('#ffd84a', '#fff0a0', 0.25),
        root = group(a, at(b, 0.02, -0.32, 0.22), at(c, 0, -0.58, 0.4));
      return still(root, (p) => {
        a.scale.set(1 - 0.06 * sin(p, 2), 1 + 0.1 * sin(p, 2), 1);
        b.scale.set(0.64 + 0.05 * sin(p, 3), 0.64 + 0.09 * sin(p, 3, 0.3), 0.8);
        c.scale.set(0.36 + 0.03 * sin(p, 2), 0.38 + 0.08 * sin(p, 4, 0.6), 0.8);
        a.rotation.z = 0.05 * sin(p, 2, 0.2);
        b.rotation.z = 0.09 * sin(p, 2, 0.5);
        root.rotation.y = 0.16 * sin(p);
      });
    },
  ],
  sokrat: [
    '🏛',
    () => {
      const stone = g('#f3ead8', { low: '#cdbb9c', rough: 0.55, clear: 0.2 }),
        shade = g('#dccdb0', { low: '#b39f7d', rough: 0.55, clear: 0.2 }),
        root = group(
          box(2.6, 0.24, 1.0, 0.05, shade, 0, -1.06, 0),
          box(2.3, 0.22, 0.88, 0.05, stone, 0, -0.84, 0),
          box(2.3, 0.26, 0.88, 0.05, shade, 0, 0.42, 0),
          at(
            extrude(
              rounded(
                [
                  [-1.32, 0],
                  [1.32, 0],
                  [0, 0.78],
                ],
                0.06,
              ),
              0.6,
              0.07,
              stone,
              8,
            ),
            0,
            0.58,
          ),
          at(cyl(0.16, 0.16, 0.1, shade), 0, 0.84, 0.36, Math.PI / 2),
          box(1.9, 1.1, 0.3, 0.04, g('#8d7a5c'), 0, -0.2, -0.25),
          ...[-0.84, -0.28, 0.28, 0.84].flatMap((x) => [
            cyl(0.15, 0.18, 1.05, stone, x, -0.2, 0.22),
            box(0.42, 0.1, 0.42, 0.03, shade, x, 0.27, 0.22),
            box(0.42, 0.1, 0.42, 0.03, shade, x, -0.7, 0.22),
          ]),
        );
      return still(root, (p) => root.rotation.set(0.12, 0.42 * sin(p), 0));
    },
  ],
  say: [
    '🗣',
    () => {
      const s = new THREE.Shape(),
        P = [
          [-0.35, -1.15],
          [-0.5, -0.55],
          [-0.95, -0.2],
          [-1.05, 0.45],
          [-0.7, 1.0],
          [-0.05, 1.18],
          [0.5, 0.95],
          [0.68, 0.5],
          [0.66, 0.25],
          [0.92, -0.1],
          [0.72, -0.2],
          [0.76, -0.36],
          [0.4, -0.44],
          [0.74, -0.58],
          [0.62, -0.88],
          [0.3, -0.94],
          [0.25, -1.15],
        ];
      s.moveTo(...P[0]);
      s.splineThru(P.slice(1, 9).map((q) => new THREE.Vector2(...q)));
      for (const q of P.slice(9)) s.lineTo(...q);
      const m = extrude(s, 0.22, 0.1, g('#5b8def', { low: '#2f5fc4' }), 10, 0.16),
        rays = [
          [0.35, 0.3],
          [0, 0],
          [-0.35, -0.3],
        ].map(([a, y]) =>
          at(group(at(caps(0.075, 0.38, g('#2f86ff')), 0.32, 0, 0, 0, 0, Math.PI / 2)), 1.0, -0.42 + y * 0.45, 0.05, 0, 0, a),
        ),
        root = group(m, ...rays);
      return still(root, (p) => {
        const k = Math.abs(sin(p, 1.5));
        rays.forEach((r) => r.scale.setScalar(0.35 + 0.75 * k));
        m.rotation.z = 0.07 * k;
        root.rotation.y = 0.12 * sin(p);
      });
    },
  ],
  mic: [
    '🎙',
    () => {
      const dark = g('#4a5268'),
        m = group(
          caps(0.54, 0.85, g('#bcc7d9', { low: '#8a97b0', metal: 0.15 }), 0, 0.42),
          at(cyl(0.57, 0.57, 0.26, dark), 0, 0.3),
          box(0.2, 0.12, 0.08, 0.03, g(C.red, { glow: 0.3 }), 0, 0.3, 0.57),
        ),
        holder = arc(0.86, 0.09, Math.PI, TAU, '#6d7890'),
        root = group(m, at(holder, 0, 0.18), cyl(0.1, 0.1, 0.45, dark, 0, -0.88), at(cyl(0.6, 0.72, 0.2, dark), 0, -1.18));
      for (let i = 0; i < 5; i++)
        for (const y of [0.68, 0.86, 1.04]) m.add(ball(0.045, dark, Math.sin((i - 2) * 0.42) * 0.52, y, Math.cos((i - 2) * 0.42) * 0.52));
      return still(root, (p) => {
        m.position.x = 0.05 * swing(p, 0.1, 0.9, 6);
        m.scale.setScalar(1 + 0.05 * bump(p % 0.5, 0, 0.25));
        root.rotation.set(0.05, 0.36 * sin(p), 0);
      });
    },
  ],
  meme: [
    '🖼',
    () => {
      const sun = ball(0.24, g('#ffe14a', { glow: 0.3 }), 0.52, 0.32, 0.14),
        hill = (x, w, h, color, z) =>
          at(
            poly(
              [
                [-w, 0],
                [w, 0],
                [0, h],
              ],
              0.03,
              color,
              0.18,
              0.02,
            ),
            x,
            -0.74,
            z,
          ),
        gold = g('#f0ac2b', { low: '#c97a14' }),
        root = group(
          box(2.5, 2.0, 0.2, 0.1, gold),
          ...[-1, 1].flatMap((k) => [
            at(caps(0.13, 1.75, gold), k * 1.12, 0, 0.1),
            at(caps(0.13, 2.25, gold), 0, k * 0.87, 0.1, 0, 0, Math.PI / 2),
          ]),
          box(2.0, 1.52, 0.06, 0.03, g('#7fd3ff'), 0, 0, 0.1),
          hill(-0.35, 0.62, 1.0, '#3f9d55', 0.15),
          hill(0.4, 0.58, 0.7, '#62c45c', 0.19),
          sun,
        );
      sun.scale.z = 0.3;
      return still(root, (p) => {
        root.rotation.set(0, 0.2 * sin(p), 0.09 * swing(p, 0.1, 0.95, 3));
        sun.position.y = 0.3 + 0.1 * sin(p);
      });
    },
  ],
  sound: [
    '🔊',
    () => {
      const { root: s, cone } = speaker(),
        waves = [0.55, 0.92, 1.29].map((r) => arc(r, 0.1, -0.72, 0.72, C.blue)),
        root = group(at(s, -0.35, 0, 0, 0, -0.35, 0), ...waves);
      return still(root, (p) => {
        waves.forEach((w, i) => {
          w.position.set(0.02, 0, 0.2);
          w.scale.setScalar(0.92 + 0.14 * sin(p, 2, -i * 0.18));
        });
        cone.scale.setScalar(1 + 0.06 * sin(p, 2));
      });
    },
  ],
  art: [
    '🎨',
    () => {
      const s = new THREE.Shape();
      s.moveTo(0.1, -1.0);
      s.bezierCurveTo(-0.9, -1.1, -1.35, -0.4, -1.28, 0.1);
      s.bezierCurveTo(-1.2, 0.8, -0.5, 1.05, 0.15, 1.0);
      s.bezierCurveTo(0.95, 0.95, 1.4, 0.45, 1.25, -0.05);
      s.bezierCurveTo(1.1, -0.45, 0.62, -0.2, 0.42, -0.4);
      s.bezierCurveTo(0.25, -0.62, 0.6, -0.92, 0.1, -1.0);
      const h = new THREE.Path();
      h.absarc(-0.28, -0.52, 0.17, 0, TAU, true);
      s.holes.push(h);
      const drops = [
        [-0.82, -0.12, C.red],
        [-0.66, 0.42, C.orange],
        [-0.14, 0.62, '#ffe03a'],
        [0.42, 0.56, C.green],
        [0.86, 0.2, C.blue],
      ].map(([x, y, c]) => ball(0.21, g(c, { clear: 0.8, rough: 0.25 }), x, y, 0.2));
      const root = group(extrude(s, 0.12, 0.09, g('#d99a5b', { low: '#a9672f' }), 8), ...drops);
      return still(root, (p) => {
        drops.forEach((d, i) => {
          const k = 1 + 0.35 * bump((p + 1 - i * 0.12) % 1, 0, 0.3);
          d.scale.set(k, k, 0.6 * k);
        });
        root.rotation.set(-0.25, 0.22 * sin(p), 0.1 * sin(p, 1, 0.25));
      });
    },
  ],
  trash: [
    '🗑',
    () => {
      const steel = g('#a5b2c7', { low: '#75849f' }),
        lid = group(cyl(0.98, 1.02, 0.18, g('#bcc7d8')), at(torus(0.26, 0.075, g('#8795ae')), 0, 0.1)),
        ribs = Array.from({ length: 13 }, (_, i) => {
          const a = (i / 13) * TAU;
          return caps(0.05, 1.0, g('#7686a2'), Math.sin(a) * 0.77, -0.35, Math.cos(a) * 0.77);
        }),
        ballOf = clay(
          [
            { e: [0, 0, 0], r: 0.3 },
            { e: [0.16, 0.12, 0.1], r: 0.18 },
            { e: [-0.16, 0.1, 0.05], r: 0.19 },
            { e: [0, -0.15, 0.12], r: 0.2 },
          ],
          g(C.white),
          { k: 0.03, size: [0.5, 0.5, 0.5] },
        ),
        root = group(cyl(0.86, 0.68, 1.65, steel, 0, -0.35, 0), ...ribs, lid, ballOf);
      return still(root, (p) => {
        const k = step(p, 0.05, 0.25) - step(p, 0.6, 0.72);
        at(lid, -0.55 * k, 0.55 + 0.5 * k, -0.1 * k, 0, 0, 0.75 * k + 0.08 * swing(p, 0.72, 1, 2));
        const f = Math.min(1, Math.max(0, (p - 0.2) / 0.35));
        at(ballOf, 0.75 - 0.65 * f, 1.35 - 1.5 * f * f, 0, 0, 0, -3 * f);
        ballOf.visible = f > 0.02 && f < 0.98;
        root.rotation.set(0.2, 0.15, 0.03 * swing(p, 0.5, 1, 4));
      });
    },
  ],
  archive: [
    '📦',
    () => {
      const flaps = [-1, 1].map((k) => at(group(box(1.02, 0.08, 1.8, 0.03, g('#dfa765'), -k * 0.51, 0, 0)), k * 1.02, 0.66, 0)),
        root = group(
          box(2.04, 1.55, 1.8, 0.07, g('#cf9350', { low: '#a86c30' }), 0, -0.15, 0),
          ...flaps,
          box(0.42, 0.52, 0.04, 0.01, g('#f2dcb4'), 0, 0.36, 0.91),
          ...[0, 1].map((i) => box(0.5, 0.07, 0.03, 0.01, g('#8a5724'), 0.62, -0.55 - i * 0.15, 0.91)),
        );
      return still(root, (p) => {
        const k = step(p, 0.05, 0.3) - step(p, 0.6, 0.8);
        flaps.forEach((f, i) => (f.rotation.z = (i ? -1 : 1) * (2.0 * k + 0.08 * swing(p, 0.3, 0.6, 2))));
        root.rotation.set(0.36, -0.5 + 0.1 * sin(p), 0);
        root.scale.set(1 + 0.04 * swing(p, 0.75, 1, 1), 1 - 0.05 * swing(p, 0.75, 1, 1), 1);
      });
    },
  ],
  stalk: [
    '🕵️',
    () => {
      const felt = g('#7a5233', { low: '#54351e', rough: 0.6, clear: 0.15 }),
        hat = group(
          at(cyl(1.5, 1.5, 0.12, felt), 0, 0.42, 0.1, 0.12),
          clay(
            [
              { e: [0, 0.8, 0], r: [0.92, 0.62, 0.85] },
              { e: [0, 1.5, 0.05], r: [0.5, 0.28, 0.9], cut: true, k: 0.25 },
            ],
            felt,
          ),
          at(cyl(0.95, 0.97, 0.26, g('#2c2320')), 0, 0.58, 0.03, 0.05),
        ),
        eyes = [spot(R, -0.42, 0.02, 0.13, 0.19, g(C.brow)), spot(R, 0.42, 0.02, 0.13, 0.19, g(C.brow))],
        big = eyeball(0.44),
        glass = at(group(magnifier([big])), 0.45, -0.12, 1.5);
      const root = group(
        head(),
        ...eyes,
        hat,
        glass,
        stroke(
          R,
          [
            [-0.4, -0.5],
            [-0.12, -0.6],
            [0.16, -0.52],
          ],
          0.065,
          g(C.brow),
        ),
      );
      glass.scale.setScalar(0.66);
      return still(root, (p) => {
        const x = glance(p);
        big.look(x);
        glass.position.x = 0.42 + 0.08 * x;
        root.rotation.set(0.04, 0.12 * x, 0.05 * sin(p));
        hat.position.y = 0.05 * bump(p, 0.45, 0.7);
      });
    },
  ],
  mute: [
    '🔇',
    () => {
      const { root: s } = speaker(),
        bar = at(caps(0.16, 2.5, g(C.red)), 0, 0, 1.25, 0, 0, Math.PI / 4),
        root = group(at(s, 0, 0, 0, 0, -0.35, 0), bar);
      return still(root, (p) => {
        bar.scale.setScalar(1 + 0.08 * bump(p, 0.1, 0.35));
        root.rotation.z = 0.09 * swing(p, 0.1, 0.8, 3);
      });
    },
  ],
  antimat: [
    '🧼',
    () => {
      const F = [
          [-0.72, 0.6, 0.38],
          [-0.18, 0.88, 0.48],
          [0.46, 0.68, 0.4],
          [0.98, 0.46, 0.26],
          [1.0, 1.05, 0.15],
        ],
        foam = F.map(([x, y, r]) => ball(r, g('#d5f1ff', { clear: 1, rough: 0.12 }), x, y, 0.35)),
        root = group(
          clay([{ e: [0, -0.2, 0], box: [2.4, 1.15, 1.1], round: 0.45 }], g('#ff8dc0', { low: '#f0569a' }), { size: [1.4, 1, 0.8] }),
          at(extrude(roundRect(1.35, 0.46, 0.22), 0.02, 0.03, g('#ffb3d5')), 0, -0.25, 0.54),
          ...foam,
        );
      return still(root, (p) => {
        foam.forEach((f, i) => {
          f.position.y = F[i][1] + 0.12 * sin(p, 1, i * 0.27);
          f.scale.setScalar(1 + 0.12 * sin(p, 1, i * 0.4));
        });
        root.rotation.set(0.15, 0.2 * sin(p), 0.09 * sin(p, 1, 0.25));
      });
    },
  ],
  ban: [
    '🚫',
    () => {
      const s = slash(),
        root = group(s);
      s.rotation.z = Math.PI / 2;
      s.children[0].scale.setScalar(1.02);
      return still(root, (p) => {
        root.scale.setScalar(1 + 0.09 * bump(p, 0.05, 0.3) + 0.04 * swing(p, 0.3, 0.8, 2));
        root.rotation.y = 0.4 * sin(p);
      });
    },
  ],
  antigif: [
    '🚯',
    () => {
      const word = at(letters('GIF', '900 200px "DejaVu Sans", sans-serif', '#2f86ff', 1.9, 1.0), 0, 0, 0.1),
        s = slash(0.12),
        root = group(flat(1.05, 0.12, C.white), word, s);
      return still(root, (p) => {
        root.rotation.y = 0.35 * sin(p);
        word.position.x = 0.05 * swing(p, 0.1, 0.8, 5);
      });
    },
  ],
  stop: [
    '⛔',
    () => {
      const bar = box(1.45, 0.42, 0.16, 0.08, g(C.white), 0, 0, 0.26),
        root = group(clay([{ e: [0, 0, 0], r: [1.22, 1.22, 0.3] }], g(C.red), { size: [1.4, 1.4, 0.5] }), bar);
      return still(root, (p) => {
        root.rotation.y = 0.32 * sin(p);
        root.scale.setScalar(1 + 0.08 * bump(p, 0.05, 0.3));
        bar.scale.x = 1 + 0.12 * bump(p, 0.1, 0.4);
      });
    },
  ],
  spam: [
    '🔁',
    () => {
      const half = () => {
        const w = g(C.white);
        return group(
          tube(
            [
              [-0.74, -0.12, 0],
              [-0.74, 0.16, 0],
              [-0.6, 0.42, 0],
              [-0.3, 0.5, 0],
              [0.32, 0.5, 0],
            ],
            0.11,
            w,
          ),
          at(
            mark(
              [
                [0, 0.34],
                [0, -0.34],
                [0.46, 0],
              ],
              0.06,
            ),
            0.36,
            0.5,
            0,
          ),
        );
      };
      const b = half(),
        { root, sign } = tile(half(), b);
      b.rotation.z = Math.PI;
      return still(root, (p) => {
        sign.rotation.z = -Math.PI * (step(p, 0.05, 0.65) + 0.04 * swing(p, 0.65, 1, 1));
        root.rotation.y = 0.12 * sin(p);
      });
    },
  ],
  echo: [
    '📣',
    () => {
      const horn = lathe(
          [
            [0.3, -0.75],
            [0.34, -0.6],
            [0.5, 0.0],
            [0.72, 0.45],
            [1.05, 0.78],
          ],
          g('#ff4a3d', { side: THREE.DoubleSide }),
        ),
        body = group(
          horn,
          at(torus(1.05, 0.09, g(C.white)), 0, 0.78, 0, Math.PI / 2),
          cyl(0.7, 0.4, 0.5, g('#b5231c'), 0, 0.2),
          cyl(0.36, 0.36, 0.42, g('#e8edf6'), 0, -0.92, 0),
          at(
            tube(
              [
                [0, -0.5, -0.4],
                [0, -0.55, -0.85],
                [0, -0.05, -0.9],
                [0, 0.0, -0.55],
              ],
              0.09,
              g(C.dark),
            ),
            0,
            0,
            0,
          ),
        ),
        waves = [0.35, -0.05, -0.45].map((a) =>
          at(
            group(at(caps(0.07, 0.3, g(C.orange)), 0.28, 0, 0, 0, 0, Math.PI / 2)),
            1.05 + Math.abs(a + 0.05) * -0.15,
            0.4 + a * 1.4,
            0.6,
            0,
            0,
            a + 0.3,
          ),
        ),
        root = group(at(body, -0.1, 0, 0, 0.45, 0, -1.2), ...waves);
      return still(root, (p) => {
        const k = Math.abs(sin(p, 1.5));
        body.scale.setScalar(1 + 0.08 * k);
        waves.forEach((w) => w.scale.setScalar(0.3 + 0.85 * k));
        root.rotation.set(0, -0.2, 0.1 * k);
      });
    },
  ],
  print: [
    '⌨️',
    () => {
      const keys = [],
        root = group(box(2.8, 0.3, 1.6, 0.14, g('#7c8aa5', { low: '#5b6883' })));
      for (let r = 0; r < 3; r++)
        for (let k = 0; k < (r === 2 ? 3 : 6); k++)
          keys.push(
            box(
              r === 2 && k === 1 ? 1.5 : 0.34,
              0.26,
              0.36,
              0.08,
              g(C.white),
              r === 2 ? (k - 1) * 1.04 : (k - 2.5) * 0.42,
              0.24,
              (r - 1) * 0.46,
            ),
          );
      root.add(...keys);
      return still(root, (p) => {
        keys.forEach((k, i) => (k.position.y = 0.24 - 0.15 * bump((p * 2 + ((i * 7) % 15) / 15) % 1, 0, 0.3)));
        root.rotation.set(0.95, 0.12 + 0.06 * sin(p), 0);
      });
    },
  ],
  // ---------------- the other buttons
  back: [
    '⬅️',
    () =>
      button(
        [
          [-0.78, 0],
          [-0.02, 0.66],
          [-0.02, 0.25],
          [0.72, 0.25],
          [0.72, -0.25],
          [-0.02, -0.25],
          [-0.02, -0.66],
        ],
        -0.24,
      ),
  ],
  yes: [
    '✅',
    () => {
      const w = g(C.white),
        tick = group(at(caps(0.19, 0.5, w), -0.4, -0.2, 0, 0, 0, 0.78), at(caps(0.19, 1.15, w), 0.18, 0.04, 0, 0, 0, -0.68)),
        root = group(box(2.3, 2.3, 0.44, 0.22, g('#2fc24d')), at(tick, 0, 0, 0.3));
      return still(root, (p) => {
        tick.scale.setScalar(1 - 0.35 * bump(p, 0.02, 0.26) + 0.22 * bump(p, 0.2, 0.42));
        root.rotation.y = 0.22 * sin(p);
      });
    },
  ],
  no: [
    '❌',
    () => {
      const bars = [-1, 1].map((k) => at(caps(0.29, 2.0, g(C.red)), 0, 0, 0, 0, 0, (k * Math.PI) / 4)),
        root = group(...bars);
      return still(root, (p) => {
        bars.forEach((b, i) => (b.scale.y = 1 - 0.3 * bump(p, 0.03 + i * 0.1, 0.25 + i * 0.1)));
        root.rotation.set(0, 0.25 * sin(p), 0.12 * swing(p, 0.3, 0.9, 3));
      });
    },
  ],
  info: [
    'ℹ️',
    () => {
      const w = g(C.white),
        dot = ball(0.2, w, 0, 0.62, 0),
        { root } = tile(
          dot,
          tube(
            [
              [-0.24, 0.2, 0],
              [0, 0.2, 0],
              [0.02, 0.18, 0],
              [0.02, -0.6, 0],
            ],
            0.13,
            w,
          ),
          at(caps(0.13, 0.55, w), 0, -0.64, 0, 0, 0, Math.PI / 2),
        );
      dot.scale.z = 0.7;
      return still(root, (p) => {
        dot.position.y = 0.62 + 0.24 * bump(p, 0.08, 0.34) + 0.1 * bump(p, 0.34, 0.5);
        root.rotation.y = 0.25 * sin(p);
      });
    },
  ],
  list: [
    '📋',
    () => {
      const rows = page(4, 1.15),
        sheet = group(
          box(1.5, 1.9, 0.08, 0.03, g(C.white)),
          ...rows.map((m) => (m.position.set(m.position.x, m.position.y + 0.42, 0.06), m)),
        ),
        root = group(
          box(1.95, 2.4, 0.2, 0.09, g('#c58344', { low: '#9a5d28' })),
          at(sheet, 0, -0.12, 0.14),
          box(0.85, 0.3, 0.28, 0.1, g(C.steel), 0, 1.08, 0.16),
          at(torus(0.17, 0.08, g(C.steel)), 0, 1.3, 0.14),
        );
      return still(root, (p) => {
        rows.forEach((r, i) => {
          const k = p < 0.08 ? 1 - step(p, 0, 0.08) : step(p, 0.1 + i * 0.12, 0.24 + i * 0.12);
          r.scale.x = Math.max(0.001, k);
          r.position.x = -0.575 + (i === 3 ? 0.345 : 0.575) * k;
        });
        root.rotation.y = 0.24 * sin(p);
      });
    },
  ],
  on: [
    '🔔',
    () => {
      const { root: b, tongue } = bell(),
        root = group(at(group(b), 0, 1.0));
      b.position.y = -1.0;
      return still(root, (p) => {
        const k = swing(p, 0.04, 0.96, 4);
        root.children[0].rotation.z = 0.42 * k;
        tongue.position.x = -0.45 * swing(Math.max(0, p - 0.03), 0.04, 0.96, 4);
      });
    },
  ],
  off: [
    '🔕',
    () => {
      const { root: b } = bell(),
        bar = at(caps(0.15, 2.6, g(C.red)), 0, 0.05, 1.15, 0, 0, Math.PI / 4),
        root = group(b, bar);
      return still(root, (p) => {
        b.rotation.z = 0.09 * swing(p, 0.1, 0.8, 4);
        bar.scale.setScalar(1 + 0.07 * bump(p, 0.1, 0.35));
        root.rotation.y = 0.12 * sin(p);
      });
    },
  ],
  puzzle: [
    '🧩',
    () => {
      const s = new THREE.Shape(),
        a = 0.85,
        r = 0.32;
      s.moveTo(-a, -a);
      s.lineTo(-r * 0.7, -a);
      s.absarc(0, -a + 0.16, r, Math.PI + 0.7, -0.7, true);
      s.lineTo(a, -a);
      s.lineTo(a, -r * 0.7);
      s.absarc(a + 0.2, 0, r, -Math.PI + 0.75, Math.PI - 0.75, false);
      s.lineTo(a, a);
      s.lineTo(r * 0.7, a);
      s.absarc(0, a + 0.2, r, -0.85, Math.PI + 0.85, false);
      s.lineTo(-a, a);
      s.closePath();
      const m = extrude(s, 0.26, 0.1, g('#5ccf4f', { low: '#259a3c' }), 8),
        root = group(m);
      return still(root, (p) => {
        root.rotation.set(-0.15, 0.32 * sin(p), 0.25 + 0.16 * swing(p, 0.1, 0.9, 2));
        root.scale.setScalar(1 + 0.05 * bump(p, 0.05, 0.3));
      });
    },
  ],
  chats: [
    '💬',
    () => {
      const mat = g(C.white, { low: '#cfe0f7' }),
        body = clay(
          [
            { e: [0, 0.12, 0], box: [2.5, 1.75, 0.6], round: 0.3 },
            { a: [-0.62, -0.5, 0], b: [-1.0, -1.12, 0], r: 0.28, r2: 0.05, k: 0.18 },
          ],
          mat,
          { size: [1.4, 1.35, 0.5] },
        ),
        dots = [-1, 0, 1].map((i) => ball(0.2, g(C.blue), i * 0.58, 0.12, 0.3)),
        root = group(body, ...dots);
      for (const d of dots) d.scale.z = 0.5;
      return still(root, (p) => {
        dots.forEach((d, i) => (d.position.y = 0.12 + 0.26 * bump((p * 2 + 1 - i * 0.16) % 1, 0, 0.45)));
        root.rotation.y = 0.16 * sin(p);
      });
    },
  ],
  globe: [
    '🌐',
    () => {
      const w = g('#d8efff'),
        turn = group(...[0, 1, 2].map((i) => at(torus(1.13, 0.05, w), 0, 0, 0, 0, (i * Math.PI) / 3, 0))),
        root = group(
          ball(1.12, g('#3b9bff', { low: '#1c5fe0' })),
          turn,
          at(torus(1.13, 0.05, w), 0, 0, 0, Math.PI / 2),
          ...[-0.58, 0.58].map((y) => at(torus(0.97, 0.05, w), 0, y, 0, Math.PI / 2)),
        );
      return still(root, (p) => {
        turn.rotation.y = (Math.PI / 3) * p;
        root.rotation.set(0.22, 0, -0.2);
      });
    },
  ],
  params: [
    '🎛',
    () => {
      const spots = [
          [-0.6, 0.42],
          [0.6, 0.42],
          [0, -0.52],
        ],
        knobs = spots.map(([x, y]) =>
          at(
            group(at(cyl(0.38, 0.44, 0.34, g('#e4eaf4')), 0, 0, 0, Math.PI / 2), box(0.1, 0.34, 0.06, 0.03, g(C.red), 0, 0.17, 0.19)),
            x,
            y,
            0.32,
          ),
        ),
        root = group(
          box(2.4, 2.3, 0.34, 0.17, g('#5d6a87', { low: '#3c465e' })),
          ...spots.map(([x, y]) => at(torus(0.5, 0.05, g('#2f374b')), x, y, 0.18)),
          ...knobs,
        );
      return still(root, (p) => {
        knobs.forEach((k, i) => (k.rotation.z = [1.1, -1.1, 0.8][i] * sin(p, 1, i * 0.3)));
        root.rotation.set(-0.15, 0.2 * sin(p), 0);
      });
    },
  ],
  lock: [
    '🔒',
    () => {
      const steel = g(C.steel, { metal: 0.2, rough: 0.3 }),
        sh = group(
          tube(
            [
              [-0.55, -0.3, 0],
              [-0.55, 0.3, 0],
              [-0.4, 0.72, 0],
              [0, 0.9, 0],
              [0.4, 0.72, 0],
              [0.55, 0.3, 0],
              [0.55, -0.3, 0],
            ],
            0.15,
            steel,
          ),
        ),
        body = group(
          clay([{ e: [0, -0.55, 0], box: [2.0, 1.55, 0.85], round: 0.28 }], g(C.gold, { low: '#f0920e' }), { size: [1.2, 1.5, 0.6] }),
          at(flat(0.2, 0.06, '#6b3f08'), 0, -0.42, 0.42, Math.PI / 2),
          box(0.17, 0.5, 0.06, 0.03, g('#6b3f08'), 0, -0.66, 0.42),
        ),
        root = group(sh, body);
      return still(root, (p) => {
        const k = step(p, 0.05, 0.25) - step(p, 0.42, 0.52);
        sh.position.y = 0.2 + 0.32 * k;
        body.position.y = 0.05 * bump(p, 0.48, 0.64);
        root.rotation.set(0, 0.2 * sin(p), 0.07 * swing(p, 0.52, 1, 3));
      });
    },
  ],
  timer: [
    '⏱',
    () => {
      const hand = at(group(caps(0.065, 0.62, g(C.red), 0, 0.3, 0)), 0, 0, 0.3),
        knob = group(cyl(0.14, 0.14, 0.3, g(C.steel), 0, 1.3), box(0.52, 0.22, 0.34, 0.08, g(C.dark), 0, 1.48, 0)),
        root = group(
          flat(1.05, 0.46, C.white),
          torus(1.06, 0.17, g('#8f9db6')),
          knob,
          at(caps(0.1, 0.2, g(C.dark)), 0.86, 0.98, 0, 0, 0, -0.75),
          hand,
          ball(0.12, g(C.dark), 0, 0, 0.32),
        );
      for (let i = 0; i < 12; i++)
        root.add(
          at(
            box(0.055, i % 3 ? 0.1 : 0.2, 0.03, 0.01, g(C.dark)),
            Math.sin((i * TAU) / 12) * 0.76,
            Math.cos((i * TAU) / 12) * 0.76,
            0.24,
            0,
            0,
            (-i * TAU) / 12,
          ),
        );
      return still(root, (p) => {
        hand.rotation.z = -TAU * p;
        knob.position.y = -0.1 * bump(p, 0.02, 0.16);
        root.rotation.y = 0.2 * sin(p);
      });
    },
  ],
  clock: [
    '🕒',
    () => {
      const hand = (r, l, color) => at(group(caps(r, l, g(color), 0, l / 2, 0)), 0, 0, 0.3),
        hour = hand(0.08, 0.4, C.ink),
        min = hand(0.06, 0.66, C.ink),
        root = group(flat(1.1, 0.46, C.white), torus(1.1, 0.16, g('#5d6a87')), hour, min, ball(0.11, g(C.red), 0, 0, 0.32));
      for (let i = 0; i < 12; i++)
        root.add(
          at(
            box(0.055, i % 3 ? 0.09 : 0.2, 0.03, 0.01, g(C.dark)),
            Math.sin((i * TAU) / 12) * 0.8,
            Math.cos((i * TAU) / 12) * 0.8,
            0.24,
            0,
            0,
            (-i * TAU) / 12,
          ),
        );
      return still(root, (p) => {
        const k = step(p, 0.05, 0.8);
        min.rotation.z = -TAU * k;
        hour.rotation.z = -Math.PI / 2;
        root.rotation.y = 0.2 * sin(p);
      });
    },
  ],
  clean: [
    '🧹',
    () => {
      const straw = g('#f3bf45', { low: '#d18a1a', rough: 0.6 }),
        brush = extrude(
          rounded(
            [
              [-0.3, 0.35],
              [0.3, 0.35],
              [0.95, -1.0],
              [-0.95, -1.0],
            ],
            0.1,
          ),
          0.26,
          0.12,
          straw,
          8,
        ),
        broom = group(
          at(caps(0.11, 1.7, g(C.wood)), 0, 1.25),
          box(0.86, 0.24, 0.52, 0.1, g(C.red), 0, 0.32, 0),
          brush,
          ...[-0.5, -0.25, 0, 0.25, 0.5].map((x) => at(caps(0.022, 0.9, g('#b87414')), x * 0.95, -0.45, 0.26, 0, 0, x * 0.6)),
        ),
        root = group(broom);
      return still(root, (p) => {
        broom.rotation.set(0, 0.15, -0.5 + 0.3 * sin(p, 2));
        brush.scale.x = 1 + 0.08 * Math.cos(TAU * p * 2);
      });
    },
  ],
  key: [
    '🔑',
    () => {
      const gold = g(C.gold, { low: '#f0920e', clear: 0.8, rough: 0.3 }),
        s = new THREE.Shape(),
        h = new THREE.Path();
      s.absarc(0, 0, 0.72, 0, TAU);
      h.absarc(-0.22, 0, 0.24, 0, TAU, true);
      s.holes.push(h);
      const k = group(
          at(extrude(s, 0.12, 0.1, gold, 8), -0.85, 0, 0),
          at(caps(0.17, 1.5, gold), 0.45, 0, 0, 0, 0, Math.PI / 2),
          box(0.24, 0.6, 0.24, 0.07, gold, 0.75, -0.3, 0),
          box(0.24, 0.46, 0.24, 0.07, gold, 1.15, -0.26, 0),
        ),
        root = group(k);
      return still(root, (p) => {
        k.rotation.x = 1.1 * (step(p, 0.08, 0.3) - step(p, 0.45, 0.7)) + 0.1 * swing(p, 0.7, 1, 2);
        root.rotation.z = 0.75;
      });
    },
  ],
  ask: [
    '❓',
    () => {
      const red = g(C.red),
        q = tube(
          [
            [-0.6, 0.6, 0],
            [-0.44, 1.02, 0],
            [0.05, 1.2, 0],
            [0.54, 0.96, 0],
            [0.54, 0.44, 0],
            [0.12, 0.1, 0],
            [0, -0.32, 0],
          ],
          0.24,
          red,
        ),
        dot = ball(0.29, red, 0, -0.98, 0),
        root = group(q, dot);
      return still(root, (p) => {
        dot.position.y = -0.98 + 0.18 * bump(p, 0.1, 0.35);
        q.position.y = 0.12 * bump(p, 0.05, 0.4);
        q.rotation.z = 0.14 * swing(p, 0.1, 0.95, 2);
        root.rotation.y = 0.3 * sin(p);
      });
    },
  ],
  gift: [
    '🎁',
    () => {
      const red = g('#f5333f'),
        bow = group(ball(0.17, red, 0, 0.05, 0), ...[-1, 1].map((k) => at(torus(0.3, 0.1, red), k * 0.34, 0.2, 0, 0, 0.3 * k, k * 0.35))),
        lid = group(
          box(2.2, 0.5, 2.0, 0.09, g('#ffcf45')),
          box(0.4, 0.53, 2.05, 0.04, red),
          box(2.25, 0.53, 0.4, 0.04, red),
          at(bow, 0, 0.32, 0),
        ),
        root = group(
          box(1.95, 1.35, 1.8, 0.08, g(C.gold, { low: '#f59a1c' }), 0, -0.45, 0),
          box(0.4, 1.36, 1.85, 0.03, red, 0, -0.45, 0),
          box(2.0, 1.36, 0.4, 0.03, red, 0, -0.45, 0),
          lid,
        );
      for (const r of bow.children.slice(1)) r.scale.y = 0.72;
      return still(root, (p) => {
        const k = bump(p, 0.3, 0.7);
        at(lid, 0, 0.4 + 0.5 * k, 0, 0, 0, 0.14 * k);
        root.rotation.set(0.3, -0.5, 0.05 * swing(p, 0.02, 0.3, 3) + 0.03 * swing(p, 0.7, 1, 2));
        root.scale.y = 1 - 0.08 * bump(p, 0.18, 0.36);
      });
    },
  ],
  calendar: [
    '🗓',
    () => {
      const days = [];
      for (let i = 0; i < 12; i++)
        days.push(
          box(0.32, 0.27, 0.06, 0.03, g(i === 6 ? C.red : '#b9c6da'), -0.69 + (i % 4) * 0.46, 0.2 - Math.floor(i / 4) * 0.42, 0.13),
        );
      const root = group(
        box(2.2, 2.1, 0.2, 0.09, g(C.white), 0, -0.08, 0),
        box(2.2, 0.6, 0.24, 0.1, g(C.red), 0, 0.78, 0),
        ...days,
        ...[-0.75, -0.25, 0.25, 0.75].map((x) => at(torus(0.17, 0.055, g('#7c8aa5')), x, 1.06, 0, 0, Math.PI / 2)),
      );
      return still(root, (p) => {
        days.forEach((d, i) =>
          d.scale.setScalar(i === 6 ? 1 + 0.5 * bump(p, 0.35, 0.7) : 1 - 0.35 * bump(p, 0.03 + i * 0.03, 0.2 + i * 0.03)),
        );
        root.rotation.set(-0.05, 0.24 * sin(p), 0);
      });
    },
  ],
  write: [
    '✍️',
    () => {
      const pen = at(
          group(
            cyl(0.1, 0.1, 1.5, g('#2f6fe8'), 0, 0.75),
            cyl(0.1, 0.012, 0.28, g(C.ink), 0, -0.13),
            cyl(0.105, 0.105, 0.16, g(C.gold), 0, 0.12),
          ),
          -0.62,
          -0.62,
          0.42,
          0,
          0,
          -0.62,
        ),
        hand = group(
          clay(
            [
              { e: [0.62, -0.32, 0], r: [0.56, 0.46, 0.36] },
              { a: [0.85, -0.4, 0], b: [1.12, -0.52, 0], r: 0.36, r2: 0.34 },
              { a: [0.55, 0.0, 0.18], b: [0.12, 0.2, 0.3], r: 0.2, r2: 0.17 },
              { a: [0.12, 0.2, 0.3], b: [-0.32, -0.28, 0.42], r: 0.17, r2: 0.13, k: 0.06 },
              { a: [0.45, -0.38, 0.34], b: [-0.22, -0.42, 0.5], r: 0.17, r2: 0.14, k: 0.06 },
              { a: [0.45, -0.62, 0.1], b: [-0.12, -0.72, 0.22], r: 0.17, r2: 0.15, k: 0.05 },
              { a: [0.5, -0.8, 0.02], b: [0.08, -0.9, 0.1], r: 0.14, r2: 0.13, k: 0.05 },
            ],
            yellow.skin,
          ),
          pen,
        ),
        ink = tube(
          [
            [-1.3, -1.12, 0],
            [-1.05, -0.95, 0],
            [-0.85, -1.2, 0],
            [-0.6, -0.98, 0],
            [-0.4, -1.2, 0],
            [-0.1, -1.08, 0],
          ],
          0.05,
          g('#2f6fe8'),
        ),
        root = group(hand, ink);
      return still(root, (p) => {
        hand.position.set(
          -0.3 + 0.55 * step(p, 0.05, 0.75) - 0.55 * step(p, 0.82, 1),
          0.06 * sin(p, 5) * bump(p, 0.02, 0.8) + 0.2 * bump(p, 0.8, 1),
          0,
        );
        ink.scale.x = 1;
        hand.rotation.z = 0.05 * sin(p, 3);
      });
    },
  ],
  send: [
    '📨',
    () => {
      const edge = g('#9fb2d0'),
        letter = group(
          box(2.0, 1.5, 0.24, 0.09, g(C.white, { low: '#dbe6f6' })),
          tube(
            [
              [-0.88, 0.56, 0.13],
              [-0.45, 0.16, 0.15],
              [0, -0.12, 0.16],
              [0.45, 0.16, 0.15],
              [0.88, 0.56, 0.13],
            ],
            0.045,
            edge,
          ),
          ...[-1, 1].map((k) => at(caps(0.04, 0.75, edge), k * 0.62, -0.32, 0.12, 0, 0, k * 0.95)),
          ball(0.17, g(C.red), 0, -0.05, 0.14),
        ),
        lines = [0.36, 0, -0.36].map((y, i) => at(caps(0.075, [0.25, 0.4, 0.25][i], g(C.blue)), -1.0, y, 0, 0, 0, Math.PI / 2)),
        root = group(at(letter, 0.4, 0, 0), ...lines);
      return still(root, (p) => {
        const k = swing(p, 0.05, 0.9, 2);
        letter.position.x = 0.4 + 0.12 * k;
        letter.rotation.z = -0.08 * k;
        lines.forEach((l, i) => {
          l.scale.y = 0.55 + 0.6 * Math.abs(sin(p, 1, i * 0.15));
          l.position.x = -0.92 - 0.08 * sin(p, 2, i * 0.2);
        });
      });
    },
  ],
  prev: [
    '◀️',
    () =>
      button(
        [
          [-0.72, 0],
          [0.5, 0.74],
          [0.5, -0.74],
        ],
        -0.24,
      ),
  ],
  next: [
    '▶️',
    () =>
      button(
        [
          [0.72, 0],
          [-0.5, 0.74],
          [-0.5, -0.74],
        ],
        0.24,
      ),
  ],
  pause: [
    '⏸',
    () => {
      const bars = [-1, 1].map((k) => box(0.4, 1.25, 0.16, 0.07, g(C.white), k * 0.38, 0, 0)),
        { root } = tile(...bars);
      return still(root, (p) => {
        bars.forEach((b, i) => (b.scale.y = 1 - 0.4 * bump(p, 0.05 + i * 0.12, 0.35 + i * 0.12)));
        root.rotation.y = 0.18 * sin(p);
      });
    },
  ],
  test: [
    '🧪',
    () => {
      const tubeOf = lathe(
          [
            [0.001, -1.3],
            [0.24, -1.24],
            [0.4, -1.08],
            [0.45, -0.86],
            [0.45, 0.2],
            [0.001, 0.2],
          ],
          g('#41d267', { low: '#13a04a', clear: 1, rough: 0.2 }),
        ),
        drops = [0, 1, 2, 3].map((i) => ball(0.08 + (i % 2) * 0.04, g('#c9ffd6'), 0, 0, 0.42)),
        root = group(
          tubeOf,
          cyl(0.45, 0.45, 1.0, g('#d9ecfa', { clear: 1, rough: 0.15 }), 0, 0.68),
          at(torus(0.47, 0.1, g('#b7d2ea')), 0, 1.2, 0, Math.PI / 2),
          at(caps(0.045, 1.3, g(C.white, { glow: 0.3 })), -0.25, -0.1, 0.38),
          ...drops,
        );
      return still(root, (p) => {
        drops.forEach((d, i) => {
          const q = (p + i / 4) % 1;
          d.position.set([0.1, -0.06, 0.2, 0.02][i], -0.95 + 1.05 * q, 0.41);
          d.scale.setScalar(Math.max(0.001, Math.min(1, q * 5, (1 - q) * 5)));
        });
        root.rotation.z = -0.55 + 0.14 * sin(p, 2) * bump(p, 0, 1);
      });
    },
  ],
  star: [
    '⭐',
    () => {
      const root = group(star(1.25, g('#ffd034', { low: '#ffa41c' }), 0.4));
      return still(root, (p) => {
        root.rotation.set(0, TAU * step(p, 0.1, 0.62), 0.1 * swing(p, 0.62, 1, 2));
        root.scale.setScalar(1 + 0.1 * bump(p, 0.02, 0.6));
      });
    },
  ],
  bolt: [
    '⚡',
    () => {
      const root = group(bolt(1.2, g('#ffd034', { low: '#ff9d1c' })));
      root.children[0].scale.x = 1.12;
      return still(root, (p) => {
        root.scale.setScalar(1 + 0.16 * bump(p, 0.05, 0.2) + 0.12 * bump(p, 0.22, 0.4));
        root.rotation.set(0, 0.25 * sin(p), 0.12 * swing(p, 0.05, 0.6, 4));
      });
    },
  ],
  // ---------------- the texts of the bot and the newest functions
  warn: [
    '⚠️',
    () => {
      const bang = group(at(caps(0.13, 0.52, g(C.ink)), 0, 0.12), ball(0.16, g(C.ink), 0, -0.52, 0)),
        root = group(
          poly(
            [
              [0, 1.3],
              [1.4, -1.05],
              [-1.4, -1.05],
            ],
            0.2,
            C.gold,
            0.34,
            0.12,
            0.14,
          ),
          at(bang, 0, 0, 0.26),
        );
      return still(root, (p) => {
        root.rotation.set(0, 0.15 * sin(p), 0.13 * swing(p, 0.05, 0.75, 4));
        bang.scale.setScalar(1 + 0.18 * bump(p, 0.05, 0.4));
      });
    },
  ],
  wait: [
    '⏳',
    () => {
      const sand = g('#ffbe3a', { low: '#f09a1c', rough: 0.7, clear: 0 }),
        glass = new THREE.MeshPhysicalMaterial({
          color: '#d6eeff',
          emissive: '#3a5a70',
          transparent: true,
          opacity: 0.55,
          roughness: 0.08,
          clearcoat: 1,
          depthWrite: false,
        }),
        cone = () => cyl(0.62, 0.05, 0.72, sand),
        top = cone(),
        low = cyl(0.05, 0.64, 0.72, sand),
        jet = cyl(0.045, 0.045, 0.85, sand, 0, -0.42),
        cap = (y) => cyl(0.95, 0.95, 0.24, g('#e09a50', { low: '#c0752c' }), 0, y),
        root = group(
          top,
          low,
          jet,
          lathe(
            [
              [0.72, -0.98],
              [0.74, -0.7],
              [0.6, -0.38],
              [0.13, 0],
              [0.6, 0.38],
              [0.74, 0.7],
              [0.72, 0.98],
            ],
            glass,
          ),
          cap(1.06),
          cap(-1.06),
          ...[-1, 1].map((k) => cyl(0.075, 0.075, 2.0, g('#c0752c'), k * 0.82, 0, 0)),
        );
      return still(root, (p) => {
        const k = Math.min(1, p / 0.72);
        const a = Math.max(0.02, 1 - 0.9 * k),
          b = 0.12 + 0.88 * k;
        top.scale.setScalar(a);
        top.position.y = 0.04 + 0.36 * a;
        low.scale.setScalar(b);
        low.position.y = -0.94 + 0.36 * b;
        jet.visible = p < 0.7;
        root.rotation.z = Math.PI * step(p, 0.76, 1);
      });
    },
  ],
  signal: [
    '📡',
    () => {
      const dish = lathe(
          [
            [0.001, 0],
            [0.5, 0.08],
            [0.9, 0.32],
            [1.15, 0.66],
            [1.08, 0.72],
            [0.82, 0.42],
            [0.46, 0.2],
            [0.001, 0.12],
          ],
          g('#e6ecf5', { low: '#a9b8d0' }),
        ),
        top = group(
          dish,
          ...[0, 1, 2].map((i) =>
            at(
              caps(0.035, 0.9, g('#7c8aa5')),
              Math.sin((i * TAU) / 3) * 0.36,
              0.62,
              Math.cos((i * TAU) / 3) * 0.36,
              -Math.cos((i * TAU) / 3) * 0.55,
              0,
              Math.sin((i * TAU) / 3) * 0.55,
            ),
          ),
          ball(0.17, g(C.red, { glow: 0.3 }), 0, 1.02),
        ),
        waves = [0.4, 0.72].map((r) => arc(r, 0.08, 0.2, 1.35, C.blue)),
        root = group(
          at(top, -0.1, 0.05, 0, 0.55, 0, -0.75),
          poly(
            [
              [-0.62, -1.3],
              [0.42, -1.3],
              [0.05, -0.1],
              [-0.25, -0.1],
            ],
            0.4,
            '#7c8aa5',
            0.1,
          ),
          ...waves,
        );
      return still(root, (p) => {
        top.rotation.z = -0.75 + 0.12 * sin(p);
        waves.forEach((w, i) => {
          w.position.set(0.68, 0.85, 0.5);
          w.scale.setScalar(Math.max(0.001, 0.3 + 0.8 * bump((p * 2 + 1 - i * 0.16) % 1, 0, 0.9)));
        });
      });
    },
  ],
  plus: ['➕', () => spin(group(caps(0.3, 1.8, g(C.green)), at(caps(0.3, 1.8, g(C.green)), 0, 0, 0, 0, 0, Math.PI / 2)))],
  minus: [
    '➖',
    () => {
      const root = group(at(caps(0.36, 1.6, g(C.red)), 0, 0, 0, 0, 0, Math.PI / 2));
      return still(root, (p) => {
        root.scale.x = 1 - 0.3 * bump(p, 0.05, 0.3) + 0.06 * bump(p, 0.3, 0.5);
        root.rotation.y = 0.3 * sin(p);
      });
    },
  ],
  clip: [
    '📎',
    () => {
      const q = [
          [0.3, 0.62],
          [0.3, -0.55],
          [0.18, -0.9],
          [-0.1, -1.02],
          [-0.38, -0.9],
          [-0.5, -0.55],
          [-0.5, 0.72],
          [-0.34, 1.16],
          [0.1, 1.34],
          [0.54, 1.16],
          [0.7, 0.72],
          [0.7, -0.75],
        ],
        m = tube(
          q.map(([x, y], i) => [x - 0.1, y - 0.1, i * 0.022]),
          0.12,
          g('#8da2c4', { low: '#5f789f', metal: 0.2, rough: 0.28 }),
        ),
        root = group(m);
      return still(root, (p) => {
        root.rotation.set(0, 0.35 * sin(p), -0.6 + 0.16 * swing(p, 0.1, 0.9, 3));
      });
    },
  ],
  edit: [
    '✏️',
    () => {
      const pen = pencil(),
        root = group(pen);
      return still(root, (p) => {
        pen.rotation.z = -0.72 + 0.14 * sin(p, 2);
        pen.position.set(0.16 * sin(p, 2), 0.06 * sin(p, 4), 0);
      });
    },
  ],
  party: [
    '🎉',
    () => {
      const colors = [C.red, C.gold, C.blue, C.green, '#ff6fb5', '#9a5cff'],
        cone = group(
          cyl(0.86, 0.03, 1.9, g('#ffc62e', { low: '#ff9a1f' })),
          at(torus(0.84, 0.1, g('#ffdc6b')), 0, 0.94, 0, Math.PI / 2),
          at(cyl(0.78, 0.78, 0.04, g('#a85a10')), 0, 0.94, 0),
        ),
        bits = Array.from({ length: 14 }, (_, i) =>
          i % 3 ? ball(0.15, g(colors[i % 6])) : box(0.32, 0.22, 0.05, 0.02, g(colors[(i / 3) % 6])),
        ),
        streams = [0.35, 1.2].map((a, i) =>
          at(
            tube(
              [
                [0, 0, 0],
                [0.3, 0.14, 0],
                [0.55, -0.1, 0],
                [0.85, 0.12, 0],
                [1.1, -0.04, 0],
              ],
              0.055,
              g([C.blue, C.red][i]),
            ),
            0.15,
            0.12,
            0.1,
            0,
            0,
            a,
          ),
        ),
        root = group(at(cone, -0.5, -0.52, 0, 0.2, 0, -0.78), ...bits, ...streams);
      for (const [i, t] of [0.32, 0.56, 0.78].entries())
        cone.add(at(torus(0.86 * t + 0.02, 0.07, g(i % 2 ? C.blue : C.red)), 0, -0.95 + 1.9 * t, 0, Math.PI / 2, 0.18, 0));
      return still(root, (p) => {
        bits.forEach((b, i) => {
          const q = (p + 1 - (i % 2) * 0.12) % 1,
            f = 1 - (1 - Math.min(1, q / 0.75)) ** 2.4,
            a = -0.05 + (i / 13) * 1.7,
            d = (0.85 + ((i * 5) % 7) * 0.09) * f;
          b.position.set(0.1 + Math.cos(a) * d, 0.1 + Math.sin(a) * d - 0.35 * q * q, 0.3 - (i % 3) * 0.1);
          b.rotation.set(5 * q, 3 * q, i);
          b.scale.setScalar(Math.max(0.001, Math.min(1, q * 9) * Math.min(1, (1 - q) * 4)));
        });
        streams.forEach((s, i) =>
          s.scale.set(...Array(3).fill(Math.max(0.001, step(p, 0.02 + i * 0.05, 0.3) * (1 - step(p, 0.75, 0.95))))),
        );
        cone.position.set(-0.5 - 0.1 * swing(p, 0, 0.4, 1), -0.52 - 0.1 * swing(p, 0, 0.4, 1), 0);
      });
    },
  ],
  owl: [
    '🦉',
    () => {
      const cream = g('#f4dcb2', { low: '#dcb780', rough: 0.55, clear: 0.2 }),
        fur = g('#a06a3c', { low: '#74451f', rough: 0.55, clear: 0.2 }),
        dark = g('#7d4d28', { low: '#5a3416', rough: 0.55, clear: 0.2 }),
        top = group(
          clay(
            [
              { e: [0, 0.52, 0], r: [0.92, 0.72, 0.78] },
              { a: [-0.6, 0.95, 0.05], b: [-0.86, 1.42, 0], r: 0.24, r2: 0.05 },
              { a: [0.6, 0.95, 0.05], b: [0.86, 1.42, 0], r: 0.24, r2: 0.05 },
            ],
            fur,
          ),
          ...[-1, 1].map((k) => spot(0.86, k * 0.36, 0.0, 0.4, 0.42, cream, 0.1)),
          at(cyl(0.17, 0.01, 0.34, g(C.orange)), 0, 0.36, 0.86, 0.35),
        ),
        eyes = [-1, 1].map((k) =>
          at(
            group(ball(0.24, g('#ffb52e')), ball(0.16, g(C.ink), 0, 0, 0.13), ball(0.05, g(C.white, { glow: 0.5 }), 0.06, 0.08, 0.27)),
            k * 0.36,
            0.55,
            0.78,
          ),
        ),
        root = group(
          clay([{ e: [0, -0.5, 0], r: [0.88, 0.88, 0.72] }], fur),
          clay([{ e: [0, -0.55, 0.32], r: [0.6, 0.68, 0.48] }], cream),
          ...[-1, 1].map((k) => clay([{ e: [k * 0.84, -0.45, 0.05], r: [0.24, 0.66, 0.45], turn: [0, 0, k * 0.12] }], dark)),
          ...[-0.3, 0.3].map((x) => clay([{ e: [x, -1.34, 0.4], r: [0.24, 0.12, 0.26] }], g(C.orange))),
          top,
        );
      for (const s of top.children.slice(1, 3)) s.position.y += 0.55;
      top.add(...eyes);
      for (const e of eyes) e.children[0].scale.z = 0.5;
      return still(root, (p) => {
        top.rotation.z = 0.32 * (step(p, 0.08, 0.25) - 2 * step(p, 0.4, 0.58) + step(p, 0.8, 0.95));
        for (const e of eyes) e.scale.y = 1 - 0.92 * bump(p, 0.28, 0.38) - 0.92 * bump(p, 0.64, 0.74);
      });
    },
  ],
  bird: [
    '🐦',
    () => {
      const blue = g('#4db4f5', { low: '#2280d8', rough: 0.5 }),
        beak = [1, -1].map((k) =>
          at(group(at(cyl(0.01, 0.17, 0.42, g(C.orange)), 0.2, 0, 0, 0, 0, -Math.PI / 2)), 1.02, 0.47, 0.25, 0, 0, 0),
        ),
        wing = at(
          group(clay([{ e: [-0.3, -0.12, 0], r: [0.62, 0.34, 0.16], turn: [0, 0, 0.35] }], g('#2a86dc', { low: '#1b62b4' }))),
          0.1,
          0.02,
          0.66,
        ),
        root = group(
          clay(
            [
              { e: [0, -0.28, 0], r: [0.92, 0.78, 0.68] },
              { e: [0.55, 0.45, 0.05], r: 0.58, k: 0.35 },
              { a: [-0.65, -0.05, 0], b: [-1.4, 0.42, 0], r: 0.26, r2: 0.12, k: 0.3 },
            ],
            blue,
          ),
          clay([{ e: [0.42, -0.42, 0.24], r: [0.6, 0.56, 0.5] }], g('#ffffff', { low: '#d5e6f5' })),
          wing,
          ...beak,
          ball(0.13, g(C.ink), 0.74, 0.58, 0.56),
          ball(0.045, g(C.white, { glow: 0.5 }), 0.79, 0.63, 0.67),
          ...[-0.12, 0.26].map((x) => caps(0.05, 0.3, g(C.orange), x, -1.12, 0.1)),
        );
      return still(root, (p) => {
        const s = bump(p, 0.05, 0.25) + bump(p, 0.27, 0.47);
        beak[0].rotation.z = 0.3 * s;
        beak[1].rotation.z = -0.3 * s;
        wing.rotation.z = 0.55 * Math.abs(sin(p, 3)) * bump(p, 0.45, 1);
        root.position.y = 0.16 * bump(p, 0.5, 0.75) + 0.08 * bump(p, 0.75, 0.95);
        root.rotation.z = 0.08 * s;
      });
    },
  ],
  sun: [
    '☀️',
    () => {
      const rays = group(
          ...Array.from({ length: 10 }, (_, i) =>
            at(
              poly(
                [
                  [-0.19, 0],
                  [0.19, 0],
                  [0, 0.46],
                ],
                0.08,
                '#ffb02a',
                0.07,
                0.05,
              ),
              Math.sin((i / 10) * TAU) * 0.96,
              Math.cos((i / 10) * TAU) * 0.96,
              0,
              0,
              0,
              (-i / 10) * TAU,
            ),
          ),
        ),
        root = group(ball(0.8, g('#ffd83d', { low: '#ffae1f', glow: 0.12 })), rays);
      return still(root, (p) => {
        rays.rotation.z = (-TAU * p) / 10;
        rays.scale.setScalar(1 + 0.07 * sin(p, 2));
      });
    },
  ],
  down: [
    '📉',
    () =>
      chart(
        [
          [-0.88, 0.62],
          [-0.35, 0.12],
          [0.05, 0.36],
          [0.66, -0.42],
        ],
        C.blue,
      ),
  ],
  up: [
    '📈',
    () =>
      chart(
        [
          [-0.88, -0.62],
          [-0.35, -0.12],
          [0.05, -0.36],
          [0.66, 0.42],
        ],
        C.red,
      ),
  ],
  wave: [
    '👋',
    () => {
      const F = [
          [-0.42, 0.95, -0.2],
          [-0.13, 1.18, -0.06],
          [0.18, 1.14, 0.07],
          [0.48, 0.88, 0.22],
        ],
        hand = clay(
          [
            { e: [0, -0.42, 0], box: [1.24, 1.3, 0.56], round: 0.27 },
            ...F.map(([x, y, dx], i) => ({ a: [-0.45 + i * 0.3, 0.0, 0], b: [x + dx * 0.9, y, 0.03], r: 0.185, r2: 0.165, k: 0.05 })),
            { a: [0.35, -0.6, 0.08], b: [0.98, 0.02, 0.18], r: 0.24, r2: 0.18, k: 0.14 },
          ],
          yellow.skin,
          { size: [1.4, 1.5, 0.6] },
        ),
        turn = at(group(hand), 0, -1.0),
        root = group(turn);
      hand.position.y = 1.0;
      return still(root, (p) => {
        turn.rotation.z = 0.12 + 0.36 * sin(p, 2);
        root.rotation.y = 0.1;
      });
    },
  ],
  note: [
    '📝',
    () => {
      const pen = pencil(),
        rows = page(4, 1.25),
        root = group(box(1.95, 2.35, 0.14, 0.06, g(C.white)), ...rows, pen);
      rows.forEach((m) => m.position.set(m.position.x - 0.1, m.position.y + 0.65, 0.08));
      pen.scale.setScalar(0.62);
      return still(root, (p) => {
        const k = step(p, 0.08, 0.7) - step(p, 0.8, 1);
        pen.position.set(0.15 + 0.65 * k, 0.25 + 0.06 * sin(p, 6) * bump(p, 0.05, 0.75), 0.45);
        pen.rotation.z = -0.75;
        rows[3].scale.x = Math.max(0.001, k);
        rows[3].position.x = -0.725 + 0.375 * k;
        root.rotation.y = 0.12 * sin(p);
      });
    },
  ],
  love: ['❤️', () => beating(puffyHeart(g('#ff3a45', { low: '#e0142f' })))],
  brain: [
    '🧠',
    () => {
      const parts = [];
      for (const k of [-1, 1]) {
        parts.push({ e: [k * 0.52, 0.05, 0], r: [0.58, 0.78, 0.52], k: 0.02 });
        for (const [i, row] of [
          [0.18, 0.72, 0.62, 0.62],
          [0.2, 0.4, 0.95, 0.42],
          [0.2, 0.08, 1.06, 0.02],
          [0.2, -0.24, 0.98, -0.34],
          [0.22, -0.55, 0.7, -0.6],
        ].entries()) {
          const [x0, y0, x1, y1] = row;
          let last = null;
          for (let j = 0; j <= 5; j++) {
            const x = x0 + ((x1 - x0) * j) / 5,
              y = y0 + ((y1 - y0) * j) / 5 + 0.075 * Math.sin(j * 2.3 + i * 1.7 + k),
              q = [k * x, y, 0.62 * Math.sqrt(Math.max(0.02, 1 - ((x - 0.4) / 0.85) ** 2 - (y / 1.15) ** 2))];
            if (last) parts.push({ a: last, b: q, r: 0.165, k: 0.035 });
            last = q;
          }
        }
      }
      const root = group(
        clay(parts, g('#ff9db4', { low: '#ec6a8d', rough: 0.45 }), { size: [1.4, 1.1, 0.95] }),
        at(clay([{ a: [0, -0.6, -0.1], b: [0.05, -1.15, -0.1], r: 0.24, r2: 0.15 }], g('#f07f9d')), 0, 0, 0),
      );
      return still(root, (p) => {
        const k = sin(p, 2);
        root.scale.set(1 + 0.05 * k, 1 - 0.05 * k, 1);
        root.rotation.y = 0.28 * sin(p);
      });
    },
  ],
  eyes: [
    '👀',
    () => {
      const eyes = [-0.62, 0.62].map((x) => at(eyeball(0.98), x, 0, 0)),
        root = group(...eyes);
      for (const e of eyes) e.scale.set(0.72, 0.98, 0.7);
      return still(root, (p) => {
        for (const e of eyes) {
          e.look(glance(p), 0);
          e.scale.y = 0.98 * (1 - 0.92 * bump(p, 0.66, 0.78));
        }
      });
    },
  ],
  eye: [
    '👁',
    () => {
      const e = eyeball(0.85, 1.75),
        root = group(e);
      return still(root, (p) => {
        e.look(0.8 * glance(p), 0);
        e.scale.y = 1 - 0.92 * bump(p, 0.66, 0.78);
      });
    },
  ],
  card: [
    '🪪',
    () => {
      const root = group(
        box(2.6, 1.75, 0.16, 0.07, g(C.white, { low: '#dbe6f6' })),
        box(2.6, 0.42, 0.18, 0.08, g(C.tile), 0, 0.66),
        box(0.85, 0.98, 0.05, 0.02, g('#cfe3ff'), -0.72, -0.16, 0.09),
        at(ball(0.21, g('#5b8def')), -0.72, 0.05, 0.13),
        clay(
          [
            { e: [-0.72, -0.62, 0.08], r: [0.36, 0.34, 0.1] },
            { e: [-0.72, -1.05, 0], box: [2, 0.8, 1], round: 0.05, cut: true, k: 0.02 },
          ],
          g('#5b8def'),
        ),
        ...page(3, 1.0).map((m) => (m.position.set(m.position.x + 0.45, m.position.y + 0.16, 0.09), m)),
      );
      return still(root, (p) => root.rotation.set(0, 0.5 * sin(p), 0.05 * sin(p, 2)));
    },
  ],
  pin: [
    '📍',
    () => {
      const pin = group(
          ball(0.66, g('#ff3b3b', { low: '#d91a2c' }), 0, 0.72),
          cyl(0.075, 0.025, 1.55, g('#a8b4c8', { metal: 0.3, rough: 0.25 }), 0, -0.55),
          ball(0.14, g('#ffc4c4', { glow: 0.4 }), -0.22, 0.98, 0.5),
        ),
        rings = [0.32, 0.62].map((r) => at(torus(r, 0.05, g(C.red)), 0, -1.32, 0, Math.PI / 2 - 0.25)),
        root = group(pin, ...rings);
      return {
        root,
        tick: (p) => {
          const h = bump(p, 0.02, 0.5);
          pin.position.y = 0.55 * h;
          pin.rotation.z = -0.22 + 0.12 * swing(p, 0.48, 1, 3);
          rings.forEach((r, i) =>
            r.scale.setScalar(Math.max(0.001, step(p, 0.46 + i * 0.05, 0.62 + i * 0.05) * (1 - step(p, 0.86, 0.99)))),
          );
        },
      };
    },
  ],
  smile: [
    '🙂',
    () => {
      const f = smiling();
      return still(f.root, (p) => {
        f.blink(p);
        f.root.rotation.set(0.06 * sin(p, 2), 0.3 * sin(p), 0.1 * sin(p, 1, 0.25));
      });
    },
  ],
  idea: [
    '💡',
    () => {
      const mat = g('#ffd83d', { low: '#ffab1c', own: true }),
        bulb = clay(
          [
            { e: [0, 0.38, 0], r: 0.95 },
            { a: [0, -0.2, 0], b: [0, -0.62, 0], r: 0.52, r2: 0.44, k: 0.35 },
          ],
          mat,
        ),
        rays = group(
          ...[-1.1, -0.55, 0, 0.55, 1.1].map((a) =>
            at(caps(0.085, 0.22, g('#ffc62e')), Math.sin(a) * 1.32, 0.38 + Math.cos(a) * 1.32, 0, 0, 0, -a),
          ),
        ),
        root = group(
          bulb,
          rays,
          ...[-0.78, -0.97, -1.16].map((y, i) => at(torus(0.36 - i * 0.03, 0.1, g('#8f9db6')), 0, y, 0, Math.PI / 2)),
          cyl(0.38, 0.3, 0.5, g('#7c8aa5'), 0, -0.96),
          ball(0.18, g(C.dark), 0, -1.28),
          at(caps(0.06, 0.3, g(C.white, { glow: 0.4 })), -0.5, 0.72, 0.68, 0, 0, -0.6),
        );
      return still(root, (p) => {
        const k = bump(p, 0.12, 0.9);
        mat.emissive.set('#ffcf3a').multiplyScalar(0.45 * k);
        rays.children.forEach((r) => r.scale.setScalar(Math.max(0.001, step(p, 0.14, 0.3) * (1 - step(p, 0.72, 0.88)))));
        root.rotation.z = 0.07 * sin(p);
      });
    },
  ],
  letters: [
    '🔤',
    () => {
      const abc = ['a', 'b', 'c'].map((c, i) =>
          at(letters(c, '900 430px "DejaVu Sans", sans-serif', '#ffffff', 0.82, 1.1), (i - 1) * 0.66, 0, 0),
        ),
        { root } = tile(...abc);
      return still(root, (p) => {
        abc.forEach((c, i) => {
          c.position.y = 0.32 * bump(p, 0.05 + i * 0.13, 0.35 + i * 0.13);
          c.rotation.z = 0.14 * swing(p, 0.1 + i * 0.13, 0.7 + i * 0.1, 2);
        });
        root.rotation.y = 0.14 * sin(p);
      });
    },
  ],
  flip: [
    '🙃',
    () => {
      const f = smiling(),
        root = group(f.root);
      return still(root, (p) => {
        f.blink(p);
        f.root.rotation.set(0, 0.25 * sin(p), 0);
        root.rotation.z = Math.PI + 0.24 * sin(p);
      });
    },
  ],
  curse: [
    '💀',
    () => {
      const bone = g('#ffffff', { low: '#c9d3e6', rough: 0.5 }),
        dark = g('#2a2f42'),
        top = clay(
          [
            { e: [0, 0.32, 0], r: [1.08, 0.98, 0.95] },
            { e: [0, -0.42, 0.18], box: [1.3, 0.75, 1.1], round: 0.3, k: 0.3 },
            ...[-1, 1].map((k) => ({ e: [k * 0.44, 0.12, 0.95], r: [0.32, 0.36, 0.4], cut: true, k: 0.08 })),
            { a: [0, -0.22, 1.0], b: [0, -0.4, 1.0], r: 0.09, r2: 0.13, cut: true, k: 0.05 },
          ],
          bone,
        ),
        eyes = [-1, 1].map((k) => ball(0.33, dark, k * 0.43, 0.12, 0.66)),
        jaw = group(
          clay([{ e: [0, -0.98, 0.2], box: [1.0, 0.42, 0.95], round: 0.18 }], bone),
          ...[-0.24, 0, 0.24].map((x) => box(0.05, 0.26, 0.05, 0.02, dark, x, -0.93, 0.67)),
        ),
        root = group(
          top,
          ...eyes,
          ball(0.12, dark, 0, -0.32, 0.72),
          ...[-0.24, 0, 0.24].map((x) => box(0.05, 0.22, 0.05, 0.02, dark, x, -0.68, 0.72)),
          jaw,
        );
      return still(root, (p) => {
        jaw.position.y = -0.22 * Math.abs(sin(p, 2));
        root.rotation.set(-0.06 * Math.abs(sin(p, 2)), 0.26 * sin(p), 0.05 * sin(p, 2));
      });
    },
  ],
  morse: [
    '📟',
    () => {
      const W = [0.17, 0.52, 0.17, 0.17],
        signs = W.map((w) => box(w, 0.17, 0.05, 0.02, g('#0f4a24'), 0, 0.32, 0.36)),
        lamp = ball(0.13, g(C.red, { glow: 0.3 }), 0.92, -0.42, 0.3),
        root = group(
          clay([{ e: [0, 0, 0], box: [2.6, 1.8, 0.62], round: 0.28 }], g('#59657f', { low: '#363f55' }), { size: [1.5, 1.1, 0.5] }),
          box(2.0, 0.8, 0.08, 0.035, g('#a6f0b0', { glow: 0.12 }), 0, 0.32, 0.31),
          ...[-0.72, -0.26, 0.2].map((x) => box(0.34, 0.22, 0.14, 0.06, g('#c3cddd'), x, -0.45, 0.32)),
          lamp,
        );
      let x = -0.72;
      signs.forEach((s, i) => {
        s.position.x = x + W[i] / 2;
        x += W[i] + 0.17;
        root.add(s);
      });
      return still(root, (p) => {
        signs.forEach((s, i) => (s.visible = p < 0.05 || p > 0.08 + i * 0.16));
        lamp.scale.setScalar(1 + 0.6 * signs.reduce((a, _, i) => a + bump(p, 0.02 + i * 0.16, 0.14 + i * 0.16), 0));
        root.rotation.set(0, 0.14 * sin(p), 0.05 * swing(p, 0.05, 0.75, 8));
      });
    },
  ],
  sleep: [
    '💤',
    () => {
      // three letters Z that float up one after another, the bigger the higher
      const z = (k, x, y, color) => {
          const mat = g(color),
            bar = (h) => at(caps(0.18, 0.7, mat), 0, h, 0, 0, 0, Math.PI / 2),
            m = group(bar(0.46), bar(-0.46), at(caps(0.18, 1.16, mat), 0, 0, 0, 0, 0, -Math.atan2(0.72, 0.92)));
          m.scale.setScalar(k);
          return at(group(m), x, y);
        },
        all = [z(0.75, -1.3, -0.95, '#7cc4ff'), z(1, -0.3, -0.2, '#4aa3ff'), z(1.35, 1.05, 0.8, C.blue)],
        base = all.map((m) => m.position.clone()),
        root = group(...all);
      return still(root, (p) => {
        all.forEach((m, i) => {
          const ph = -i * 0.16;
          m.position.set(base[i].x + 0.07 * sin(p, 1, ph), base[i].y + 0.1 * sin(p, 1, ph + 0.2), 0);
          m.rotation.set(0, 0.25 * sin(p, 1, ph), -0.1 + 0.1 * sin(p, 1, ph));
          m.scale.setScalar(1 + 0.09 * sin(p, 1, ph));
        });
      });
    },
  ],
};
function beating(h) {
  const root = group(h);
  return still(root, (p) => {
    root.scale.setScalar(1 + 0.16 * bump(p, 0.03, 0.22) + 0.11 * bump(p, 0.24, 0.44));
    root.rotation.y = 0.22 * sin(p);
  });
}
function spin(root) {
  return still(root, (p) => {
    root.rotation.set(0, 0.2 * sin(p), (Math.PI / 2) * step(p, 0.08, 0.5) + 0.12 * swing(p, 0.5, 0.95, 2));
    root.scale.setScalar(1 + 0.08 * bump(p, 0.05, 0.5));
  });
}
function smiling() {
  const dark = g(C.brow),
    eyes = [-1, 1].map((k) => spot(R, k * 0.4, 0.26, 0.135, 0.21, dark)),
    root = group(
      head(),
      ...eyes,
      stroke(
        R,
        [
          [-0.58, -0.22],
          [-0.34, -0.46],
          [0, -0.55],
          [0.34, -0.46],
          [0.58, -0.22],
        ],
        0.07,
        dark,
      ),
    );
  return { root, blink: (p) => eyes.forEach((e) => (e.scale.y = 0.21 * (1 - 0.9 * bump(p, 0.46, 0.57)))) };
}
function pencil() {
  return group(
    cyl(0.32, 0.32, 1.45, g('#ffc62e', { low: '#ff9f1c' }), 0, 0.15),
    ...[-0.11, 0.11].map((x) => caps(0.02, 1.35, g('#e08a10'), x, 0.15, 0.3)),
    cyl(0.335, 0.335, 0.2, g('#b9c5d6'), 0, 0.95),
    cyl(0.32, 0.32, 0.3, g('#ff7f9d'), 0, 1.2),
    cyl(0.32, 0.1, 0.52, g('#ffe2bd'), 0, -0.83),
    cyl(0.1, 0.01, 0.2, g(C.ink), 0, -1.19),
  );
}

// ------------------------------------------------------------------ the camera
const SS = 480;
let set, now, cam, view;
const pixels = document.createElement('canvas');
window.list = () => Object.fromEntries(Object.entries(ICONS).map(([k, [e]]) => [k, e]));
window.open_ = (name) => {
  if (!S.R) S.initGL(1);
  S.R.setSize(SS, SS, false);
  set = new S.Set3('#e6ecff');
  set.back.intensity = 1.2;
  set.scene.environmentIntensity = 0.8;
  set.key.intensity = 2.7;
  const front = new THREE.DirectionalLight('#ffffff', 1.6); // the face of a thing is what is seen at 20 px
  front.position.set(1, 2, 12);
  set.add(front);
  now = ICONS[name][1]();
  set.add(now.root);
  now.tick(0);
  spread(now.root);
  cam = new THREE.PerspectiveCamera(16, 1, 1, 60);
  cam.position.set(0, 0.25, 14);
  cam.lookAt(0, 0, 0);
  // the frame closes in on everything the thing touches in its loop
  const c = pixels.getContext('2d', { willReadFrequently: true }),
    n = 120;
  pixels.width = pixels.height = n;
  let [x0, y0, x1, y1] = [n, n, 0, 0];
  view = { x: 0, y: 0, k: 1 };
  for (let i = 0; i < 30; i++) {
    draw(i / 30);
    c.clearRect(0, 0, n, n);
    c.drawImage(S.R.domElement, 0, 0, n, n);
    const d = c.getImageData(0, 0, n, n).data;
    for (let j = 0; j < n * n; j++)
      if (d[j * 4 + 3] > 40) {
        x0 = Math.min(x0, j % n);
        x1 = Math.max(x1, (j % n) + 1);
        y0 = Math.min(y0, Math.floor(j / n));
        y1 = Math.max(y1, Math.floor(j / n) + 1);
      }
  }
  view = { x: (x0 + x1) / 2 / n, y: (y0 + y1) / 2 / n, k: (Math.max(x1 - x0, y1 - y0) / n) * 1.03 };
};
function draw(p) {
  now.tick(p);
  if (view.k !== 1) cam.setViewOffset(1000, 1000, (view.x - view.k / 2) * 1000, (view.y - view.k / 2) * 1000, view.k * 1000, view.k * 1000);
  S.R.setClearColor(0, 0);
  S.R.render(set.scene, cam);
}
window.frame = (p, size = 100) => {
  draw(p);
  const cv = document.createElement('canvas');
  let from = S.R.domElement;
  for (let s = SS / 2; s > size * 1.9; s /= 2) {
    const h = document.createElement('canvas');
    h.width = h.height = s;
    const x = h.getContext('2d');
    x.imageSmoothingQuality = 'high';
    x.drawImage(from, 0, 0, s, s);
    from = h;
  }
  cv.width = cv.height = size;
  const c = cv.getContext('2d');
  c.imageSmoothingQuality = 'high';
  c.drawImage(from, 0, 0, size, size);
  return cv.toDataURL('image/png').split(',')[1];
};
window.ready = true;
