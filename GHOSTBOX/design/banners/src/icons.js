// The emoji of the bot: things and ghosts that move in a loop of two seconds, 100 px, transparent.
// window.list() -> { name: emoji }; window.open(name) frames a thing; window.frame(p) -> its picture at the moment p, 0…1.
import * as S from './stage.js';
import { Ghost, SheetGeometry } from './ghost.js';
import {
  ball,
  bolt,
  box,
  bubble,
  caps,
  cyl,
  extrude,
  gear,
  gloss,
  group,
  heart,
  lathe,
  mesh,
  rounded,
  roundRect,
  star,
  torus,
} from './props.js';

const { THREE } = S;
const TAU = Math.PI * 2;
const C = {
  violet: '#7a45ff',
  deep: '#4a1fd6',
  lilac: '#a88bff',
  pink: '#ff4f9a',
  red: '#ff2f45',
  orange: '#ff8a1f',
  gold: '#ffc72b',
  green: '#22c55e',
  cyan: '#16b8ff',
  blue: '#2f7bff',
  white: '#ffffff',
  ink: '#1c1530',
  steel: '#a9b6cc',
};
const g = (color, o) => gloss(color, { rough: 0.25, glow: color === C.gold ? 0.2 : 0.05, ...o });
const sin = (p, n = 1, ph = 0) => Math.sin(TAU * (p * n + ph));
const bump = (p, a, b) => (p <= a || p >= b ? 0 : Math.sin((Math.PI * (p - a)) / (b - a)) ** 2); // up and back between a and b
const at = (o, x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0) => {
  o.position.set(x, y, z);
  o.rotation.set(rx, ry, rz);
  return o;
};
const poly = (pts, depth, color, r = 0.08, bevel = 0.07) => extrude(rounded(pts, r), depth, bevel, g(color), 8);
const flat = (r, h, color) => at(cyl(r, r, h, g(color)), 0, 0, 0, Math.PI / 2);
const tube = (pts, r, color, o) =>
  mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts.map((q) => new THREE.Vector3(...q))), 60, r, 18), g(color, o));
const arc = (R, r, from, to, color) => {
  const m = mesh(new THREE.TorusGeometry(R, r, 20, 60, to - from), g(color));
  m.rotation.z = from;
  const ends = [from, to].map((a) => ball(r, g(color), Math.cos(a) * R, Math.sin(a) * R));
  return group(m, ...ends);
};
// what a thing does when it has nothing better to do
const sway =
  (root, k = 0.32) =>
  (p) => {
    root.rotation.y = k * sin(p);
    root.position.y = 0.04 * sin(p, 2);
  };
const still = (root, more) => ({ root, tick: more ?? sway(root) });

// ------------------------------------------------------------------ ghosts
function ghost({ skin = C.lilac, accent = C.violet, face = {}, pose = {}, wear, tick } = {}) {
  const a = new Ghost(accent, { rim: 0.55 });
  a.dye.value = 0.75;
  for (const m of [a.skin, a.arms[0].material]) m.color.set(skin);
  a.css = '#ffffff';
  a.bodyGeo = a.body.geometry = a.inner.geometry = new SheetGeometry(200, 90, 0, TAU, 0, 1);
  if (wear) a.turn.add(wear);
  return {
    root: a.root,
    tick: (p) => {
      const more = tick?.(p, wear) ?? {};
      const blink = 1 - bump(p, 0.44, 0.56);
      a.pose(
        {
          hideL: true,
          hideR: true,
          wave: TAU * p,
          squash: 0.84 + 0.03 * sin(p, 2),
          tilt: 0.09 * sin(p),
          turn: 0.16 * sin(p, 1, 0.2),
          ...pose,
          ...more.pose,
        },
        {
          eye: 'open',
          eyeSize: 1.75,
          gap: 0.37,
          faceY: 0.03,
          open: blink,
          mouth: 'smile',
          mouthS: 1.8,
          mouthY: 0.09,
          blush: 0,
          ...face,
          ...more.face,
        },
      );
    },
  };
}
const horns = () => {
  const out = group();
  for (const k of [-1, 1]) {
    const path = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0, -0.1, 0),
      new THREE.Vector3(k * 0.2, 0.2, 0),
      new THREE.Vector3(k * 0.2, 0.5, 0.03),
      new THREE.Vector3(k * 0.02, 0.8, 0.08),
    ]);
    for (let i = 0; i <= 26; i++) {
      const q = path.getPoint(i / 26);
      out.add(ball(0.24 * (1 - i / 26) ** 0.8 + 0.02, g('#5a0a1c'), k * 0.55 + q.x, 0.86 + q.y, 0.1 + q.z));
    }
  }
  return out;
};
const glasses = () => {
  const blk = g(C.ink, { rough: 0.4 }),
    out = group();
  for (const k of [-1, 1]) {
    out.add(torus(0.34, 0.075, blk, k * 0.41, 0.34, 0.98));
    const brow = at(caps(0.075, 0.34, blk), k * 0.42, 0.86, 0.95, 0, 0, Math.PI / 2 - k * 0.2);
    const m = ball(0.27, blk, k * 0.22, -0.3, 1.02);
    m.scale.set(1.25, 0.6, 0.5);
    m.rotation.z = -k * 0.35;
    out.add(brow, m);
  }
  const nose = ball(0.2, g('#ff9d8a', { rough: 0.4 }), 0, 0.02, 1.16);
  nose.scale.set(0.95, 1.2, 1);
  out.add(nose);
  return out;
};
const topHat = () =>
  at(
    group(cyl(1.0, 1.0, 0.1, g(C.ink)), at(cyl(0.68, 0.6, 0.95, g(C.ink)), 0, 0.5), at(cyl(0.64, 0.62, 0.22, g(C.red)), 0, 0.18)),
    0.05,
    0.98,
    0,
    0.08,
    0,
    -0.12,
  );

// ------------------------------------------------------------------ things
const bubbleOf = (w, h, color, o) => bubble(w, h, g(color), { depth: 0.36, ...o });
const mic = (head, body, ring) =>
  group(
    ball(0.62, g(head, { rough: 0.45, metal: 0.3 }), 0, 0.72),
    cyl(0.5, 0.5, 0.16, g(ring), 0, 0.24),
    cyl(0.42, 0.24, 1.5, g(body), 0, -0.55),
  );
const loop = (color) => {
  const R = 0.78,
    out = group();
  for (const k of [0, Math.PI]) {
    const tip = extrude(
      rounded(
        [
          [-0.42, 0],
          [0.42, 0],
          [0, 0.62],
        ],
        0.06,
      ),
      0.2,
      0.07,
      g(color),
      6,
    );
    const a = 2.45;
    at(tip, Math.cos(a) * R, Math.sin(a) * R, 0, 0, 0, a);
    const half = group(arc(R, 0.17, 0.25, a, color), tip);
    half.rotation.z = k;
    out.add(half);
  }
  return out;
};
const slash = (R = 1.02, r = 0.17) => group(torus(R, r, g(C.red)), at(caps(r, R * 1.9, g(C.red)), 0, 0, 0, 0, 0, Math.PI / 4));
const bell = (color) => {
  const cup = lathe(
      [
        [0.001, 0.92],
        [0.3, 0.86],
        [0.52, 0.6],
        [0.6, 0.1],
        [0.72, -0.3],
        [0.98, -0.56],
        [0.98, -0.68],
        [0.001, -0.68],
      ],
      g(color),
    ),
    tongue = ball(0.24, g(color === C.gold ? C.orange : '#7d879c'), 0, -0.82);
  const root = group(cup, tongue, ball(0.17, g(color), 0, 1.0));
  return { root, tongue };
};

// columns with an arrow of the same colour over them
const chart = (heights, color) => {
  const bars = heights.map((h, i) => box(0.42, h, 0.4, 0.1, g(color), -0.84 + i * 0.56, h / 2 - 1.05)),
    root = group(box(2.5, 0.16, 0.6, 0.06, g(C.ink), 0, -1.12), ...bars);
  return still(root, (p) => {
    bars.forEach((b, i) => {
      const k = 1 - 0.45 * bump(p, 0.05 + i * 0.12, 0.45 + i * 0.12);
      b.scale.y = k;
      b.position.y = (heights[i] * k) / 2 - 1.05;
    });
    root.rotation.y = -0.3 + 0.1 * sin(p);
  });
};
const looking = (places, wide = 1) => {
  const eyes = places.map((x) => {
      const white = ball(0.62, g(C.white), x),
        iris = ball(0.3, g(C.violet), x, 0, 0.5),
        dot = ball(0.16, g(C.ink), x, 0, 0.74);
      white.scale.set(0.85 * wide, 1.15 / wide ** 0.6, 0.8);
      return { all: group(white, iris, dot), iris, dot, x };
    }),
    root = group(...eyes.map((e) => e.all));
  return still(root, (p) => {
    const look = Math.max(-1, Math.min(1, 1.8 * sin(p)));
    for (const e of eyes) {
      e.iris.position.x = e.x + 0.2 * wide * look;
      e.dot.position.x = e.x + 0.25 * wide * look;
      e.all.scale.y = 1 - 0.92 * bump(p, 0.44, 0.56);
    }
  });
};
const cube = (letter, color, [x, y]) => {
  const cv = document.createElement('canvas');
  cv.width = cv.height = 256;
  const c = cv.getContext('2d');
  c.font = '900 210px "Arial Black", "DejaVu Sans", sans-serif';
  c.textAlign = 'center';
  c.textBaseline = 'alphabetic';
  c.fillStyle = '#fff';
  c.fillText(letter, 128, 203);
  const map = new THREE.CanvasTexture(cv);
  map.colorSpace = THREE.SRGBColorSpace;
  const face = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map, transparent: true }));
  face.position.z = 0.56;
  const out = at(group(box(1.1, 1.1, 1.1, 0.18, g(color)), face), x, y);
  out.userData.y = y;
  return out;
};

export const ICONS = {
  // ---------------- the main menu and the sections
  ghost: ['👻', () => ghost({ face: { mouth: 'open', say: 0.7, mouthS: 1.5 } })],
  humor: [
    '😈',
    () =>
      ghost({
        skin: '#ff4d6a',
        accent: '#b3123a',
        wear: horns(),
        face: { mouth: 'open', say: 0.7, mouthS: 1.5, brow: 0.42, browY: -0.05, lid: 0.12 },
        tick: (p) => ({ face: { say: 0.45 + 0.4 * Math.abs(sin(p, 2)) } }),
      }),
  ],
  messages: [
    '🗂',
    () => {
      const paper = box(1.7, 1.3, 0.06, 0.05, g(C.white), 0, 0.3, 0);
      paper.add(box(1.1, 0.1, 0.03, 0.01, g(C.lilac), -0.15, 0.42, 0.04), box(0.8, 0.1, 0.03, 0.01, g(C.lilac), -0.3, 0.22, 0.04));
      const front = at(extrude(roundRect(2.2, 1.35, 0.16), 0.12, 0.06, g(C.gold)), 0, -0.25, 0.22);
      const root = group(
        at(extrude(roundRect(2.2, 1.6, 0.16), 0.1, 0.05, g(C.orange)), 0, -0.1, -0.18),
        at(extrude(roundRect(0.95, 0.5, 0.14), 0.1, 0.05, g(C.orange)), -0.6, 0.72, -0.18),
        paper,
        front,
      );
      return still(root, (p) => {
        paper.position.y = 0.28 + 0.3 * bump(p, 0.1, 0.9);
        front.rotation.x = 0.16 + 0.14 * bump(p, 0.1, 0.9);
        root.rotation.y = 0.18 * sin(p);
      });
    },
  ],
  tools: [
    '🧰',
    () => {
      const lid = group(box(2.3, 0.5, 1.2, 0.12, g(C.red), 0, 0.2, 0.6)),
        handle = tube(
          [
            [-0.45, 0.4, 0.6],
            [-0.45, 0.8, 0.6],
            [0.45, 0.8, 0.6],
            [0.45, 0.4, 0.6],
          ],
          0.1,
          C.ink,
        );
      lid.add(handle);
      lid.position.set(0, 0.2, -0.6);
      const root = group(
        box(2.3, 1.1, 1.2, 0.12, g('#d6162f'), 0, -0.4, 0),
        lid,
        box(0.42, 0.4, 0.1, 0.06, g(C.gold), 0, 0.02, 0.63),
        box(1.9, 0.14, 0.06, 0.03, g(C.ink), 0, -0.55, 0.6),
      );
      return still(root, (p) => {
        lid.rotation.x = -0.35 * bump(p, 0.15, 0.6);
        root.rotation.set(0.24, -0.35 + 0.12 * sin(p), 0);
      });
    },
  ],
  ai: [
    '🤖',
    () => {
      const eyes = [-1, 1].map((k) => ball(0.23, g(C.cyan, { glow: 0.7 }), k * 0.42, 0.06, 0.72)),
        lamp = ball(0.2, g(C.pink, { glow: 0.5 }), 0, 1.42, 0);
      for (const e of eyes) e.scale.z = 0.4;
      const root = group(
        box(2.0, 1.6, 1.3, 0.34, g(C.lilac, { metal: 0.15 }), 0, 0, 0),
        box(1.6, 1.08, 0.2, 0.26, g(C.ink), 0, 0, 0.6),
        ...eyes,
        cyl(0.07, 0.07, 0.6, g(C.steel), 0, 1.0),
        lamp,
        box(0.6, 0.1, 0.05, 0.04, g(C.cyan, { glow: 0.7 }), 0, -0.32, 0.72),
        ...[-1, 1].map((k) => at(cyl(0.34, 0.34, 0.24, g(C.violet)), k * 1.08, 0, 0, 0, 0, Math.PI / 2)),
      );
      return still(root, (p) => {
        const b = 1 - bump(p, 0.42, 0.54);
        for (const e of eyes) e.scale.y = 0.12 + 0.88 * b;
        root.rotation.set(0.05, 0.38 * sin(p), 0.06 * sin(p, 2));
        lamp.scale.setScalar(1 + 0.2 * sin(p, 2));
      });
    },
  ],
  pro: [
    '👑',
    () => {
      const n = 5,
        R = 0.86,
        gold = g(C.gold),
        side = new THREE.CylinderGeometry(R + 0.16, R, 0.9, 160, 14, true),
        P = side.attributes.position,
        root = group(torus(R, 0.13, gold, 0, -0.48, 0));
      root.children[0].rotation.x = Math.PI / 2;
      for (let i = 0; i < P.count; i++) {
        const a = Math.atan2(P.getX(i), P.getZ(i)),
          k = (P.getY(i) + 0.45) / 0.9;
        P.setY(i, -0.48 + k * (0.35 + 0.95 * Math.abs((((a / TAU) * n * 2 + 21) % 2) - 1) ** 1.2));
      }
      side.computeVertexNormals();
      root.add(mesh(side, gloss(C.gold, { rough: 0.25, glow: 0.2, side: THREE.DoubleSide })));
      for (let i = 0; i < n; i++) {
        const a = (i / n) * TAU;
        root.add(ball(0.17, g(C.white), Math.sin(a) * (R + 0.17), 0.88, Math.cos(a) * (R + 0.17)));
        root.add(ball(0.17, g([C.pink, C.cyan, C.violet, C.green, C.red][i]), Math.sin(a) * (R + 0.02), -0.12, Math.cos(a) * (R + 0.02)));
      }
      return still(root, (p) => root.rotation.set(0.24, (TAU * p) / n, 0.07 * sin(p)));
    },
  ],
  profile: ['👤', () => ghost({ wear: glasses(), face: { mouth: 'none', eyeSize: 1.35, faceY: 0.05, gap: 0.41 } })],
  settings: [
    '⚙️',
    () => {
      const big = gear(1.12, 9, g(C.steel, { metal: 0.35 }), 0.42, 0.3),
        root = group(big, torus(0.42, 0.1, g(C.violet), 0, 0, 0.24));
      return still(root, (p) => {
        big.rotation.z = (TAU * p) / 9;
        root.rotation.set(-0.15, 0.4, 0);
      });
    },
  ],
  invite: [
    '🤝',
    () => {
      const a = ghost({ face: { mouth: 'open', say: 0.6, mouthS: 1.4, lookX: 0.8 } }),
        b = ghost({ skin: '#ff8fc0', accent: C.pink, face: { mouth: 'open', say: 0.6, mouthS: 1.4, lookX: -0.8 } }),
        root = group(group(a.root), group(b.root));
      root.children[0].position.set(-0.82, 0, 0);
      root.children[1].position.set(0.82, -0.05, 0.5);
      return still(root, (p) => {
        a.tick(p);
        b.tick((p + 0.5) % 1);
        root.children[0].position.y = 0.16 * Math.abs(sin(p));
        root.children[1].position.y = -0.05 + 0.16 * Math.abs(sin(p, 1, 0.25));
      });
    },
  ],
  donate: [
    '💛',
    () => {
      const h = heart(1.05, g(C.pink)),
        root = group(h);
      return still(root, (p) => {
        h.scale.setScalar(1 + 0.12 * bump(p % 0.5, 0.05, 0.25) + 0.08 * bump(p % 0.5, 0.22, 0.4));
        root.rotation.y = 0.35 * sin(p);
      });
    },
  ],
  help: [
    '📖',
    () => {
      const root = group(),
        leaf = group();
      for (const k of [-1, 1]) {
        const half = group(
          box(1.25, 1.6, 0.14, 0.05, g(C.violet), k * 0.62, 0, -0.1),
          box(1.12, 1.44, 0.16, 0.04, g(C.white, { rough: 0.6 }), k * 0.58, 0, 0.04),
        );
        for (let i = 0; i < 3; i++)
          half.add(box(i === 2 ? 0.5 : 0.78, 0.12, 0.03, 0.01, g(C.lilac), k * 0.6 - (i === 2 ? 0.14 : 0), 0.36 - i * 0.32, 0.13));
        half.rotation.y = -k * 0.32;
        root.add(half);
      }
      leaf.add(box(1.1, 1.42, 0.02, 0.01, g(C.white, { rough: 0.6 }), 0.56, 0, 0));
      leaf.position.z = 0.16;
      root.add(leaf);
      return still(root, (p) => {
        const k = Math.min(1, Math.max(0, (p - 0.2) / 0.5));
        leaf.rotation.y = -0.34 - (Math.PI - 0.68) * (1 - Math.cos(Math.PI * k)) * 0.5;
        leaf.visible = k > 0 && k < 1;
        root.rotation.set(-0.35, 0.1 * sin(p), 0.04 * sin(p));
      });
    },
  ],
  connect: [
    '🔗',
    () => {
      const link = (color) => {
        const s = roundRect(1.5, 0.95, 0.47),
          h = roundRect(0.86, 0.32, 0.158);
        s.holes.push(h);
        return extrude(s, 0.18, 0.09, g(color), 8);
      };
      const a = link(C.violet),
        b = link(C.cyan),
        root = group(a, b);
      return still(root, (p) => {
        const d = 0.55 - 0.07 * bump(p, 0.1, 0.5);
        at(a, -d, 0, 0, 0.55, 0, 0);
        at(b, d, 0, 0, -0.75, 0, 0);
        root.rotation.set(0, 0.15 * sin(p), 0.6);
      });
    },
  ],
  admin: [
    '📊',
    () => {
      const bars = [C.cyan, C.violet, C.pink].map((c, i) => box(0.58, 1, 0.58, 0.12, g(c), (i - 1) * 0.74, 0, 0)),
        root = group(...bars);
      return still(root, (p) => {
        bars.forEach((b, i) => {
          const h = [0.9, 1.4, 2.0][i] * (1 + 0.16 * sin(p, 1, -i * 0.15));
          b.scale.y = h;
          b.position.y = h / 2 - 1;
        });
        root.rotation.set(0.2, -0.4 + 0.1 * sin(p), 0);
      });
    },
  ],
  // ---------------- the functions
  rhyme: [
    '🎤',
    () => {
      const m = mic(C.steel, C.violet, C.gold),
        root = group(m);
      return still(root, (p) => {
        m.rotation.set(0.1, 0.4, -0.6 + 0.14 * sin(p, 2));
        m.position.y = 0.06 * Math.abs(sin(p, 2));
      });
    },
  ],
  role: ['🎭', () => ghost({ wear: topHat(), face: { mouth: 'smirk' }, pose: { squash: 0.78 } })],
  roast: [
    '🔥',
    () => {
      const flame = (R, color, glow) => {
        const s = new THREE.Shape();
        s.moveTo(0, -1);
        s.bezierCurveTo(0.95, -1, 1.05, -0.15, 0.62, 0.42);
        s.bezierCurveTo(0.55, 0.15, 0.4, 0.12, 0.34, 0.2);
        s.bezierCurveTo(0.42, 0.75, 0.1, 1.1, -0.12, 1.3);
        s.bezierCurveTo(-0.08, 0.8, -0.35, 0.65, -0.62, 0.28);
        s.bezierCurveTo(-1.05, -0.3, -0.85, -1, 0, -1);
        const m = extrude(s, 0.3, 0.14, g(color, { glow }), 8);
        m.scale.setScalar(R);
        return m;
      };
      const a = flame(1, '#ff3b1f', 0.12),
        b = flame(0.66, C.orange, 0.2),
        c = flame(0.36, '#ffe03a', 0.35),
        root = group(a, at(b, 0, -0.3, 0.2), at(c, 0, -0.56, 0.36));
      return still(root, (p) => {
        a.scale.set(1 - 0.05 * sin(p, 2), 1 + 0.09 * sin(p, 2), 1);
        b.scale.set(0.66 + 0.05 * sin(p, 3), 0.66 + 0.08 * sin(p, 3, 0.3), 0.8);
        c.scale.set(0.36, 0.36 + 0.08 * sin(p, 2, 0.6), 0.8);
        root.rotation.set(0, 0.2 * sin(p), 0.05 * sin(p, 2, 0.25));
      });
    },
  ],
  sokrat: [
    '🏛',
    () => {
      const stone = g('#d9ccff', { rough: 0.4 }),
        root = group(
          box(2.4, 0.26, 0.9, 0.06, g(C.violet), 0, -0.98, 0),
          box(2.1, 0.2, 0.8, 0.05, stone, 0, -0.76, 0),
          box(2.2, 0.24, 0.85, 0.05, stone, 0, 0.44, 0),
          at(
            poly(
              [
                [-1.25, 0],
                [1.25, 0],
                [0, 0.72],
              ],
              0.6,
              C.violet,
              0.06,
            ),
            0,
            0.62,
          ),
          ...[-0.78, 0, 0.78].map((x) => cyl(0.2, 0.22, 1.05, stone, x, -0.16, 0)),
        );
      return still(root, (p) => root.rotation.set(0.12, 0.45 * sin(p), 0));
    },
  ],
  say: [
    '🗣',
    () => {
      const waves = [0.32, 0.62].map((R) => arc(R, 0.1, -0.75, 0.75, C.pink)),
        a = ghost({
          tick: (p) => ({
            pose: { turn: 0.45, x: -0.4, tilt: 0.05 * sin(p, 2) },
            face: { mouth: 'open', mouthS: 1.8, say: 0.15 + 0.85 * Math.abs(sin(p, 2)) },
          }),
        }),
        root = group(a.root, ...waves);
      return still(root, (p) => {
        a.tick(p);
        waves.forEach((w, i) => {
          w.position.set(0.72, -0.05, 0.7);
          w.scale.setScalar(0.75 + 0.35 * Math.abs(sin(p, 2, -0.08 * i)));
        });
      });
    },
  ],
  mic: [
    '🎙',
    () => {
      const m = group(
          caps(0.52, 0.75, g(C.red), 0, 0.4),
          ...[0.2, 0.45, 0.7].map((y) => at(torus(0.53, 0.05, g(C.ink)), 0, y, 0, Math.PI / 2)),
        ),
        root = group(
          m,
          arc(0.86, 0.1, Math.PI, TAU, C.steel),
          cyl(0.1, 0.1, 0.5, g(C.steel), 0, -0.95),
          box(1.1, 0.18, 0.6, 0.08, g(C.steel), 0, -1.25, 0),
        );
      root.children[1].position.y = 0.15;
      return still(root, (p) => {
        m.position.set(0.05 * sin(p, 6), 0.03 * sin(p, 5), 0); // it cannot stand still from the noise
        root.rotation.set(0, 0.3 * sin(p), 0.05 * sin(p, 2));
      });
    },
  ],
  meme: [
    '🖼',
    () => {
      const sun = ball(0.22, g('#ffe03a', { glow: 0.3 }), 0.5, 0.35, 0.12),
        root = group(
          box(2.4, 1.9, 0.26, 0.12, g(C.gold), 0, 0, 0),
          box(1.96, 1.46, 0.06, 0.04, g(C.cyan), 0, 0, 0.13),
          at(
            poly(
              [
                [-0.95, 0],
                [0.35, 0],
                [-0.3, 0.85],
              ],
              0.04,
              C.violet,
              0.06,
              0.02,
            ),
            0,
            -0.68,
            0.18,
          ),
          at(
            poly(
              [
                [-0.35, 0],
                [0.92, 0],
                [0.32, 0.6],
              ],
              0.04,
              C.green,
              0.06,
              0.02,
            ),
            0,
            -0.68,
            0.24,
          ),
          sun,
        );
      return still(root, (p) => {
        root.rotation.set(0, 0.3 * sin(p), 0.07 * sin(p, 2));
        sun.position.y = 0.35 + 0.08 * sin(p, 2);
      });
    },
  ],
  sound: [
    '🔊',
    () => {
      const horn = mesh(new THREE.CylinderGeometry(1.0, 0.36, 0.75, 60), g(C.violet)),
        waves = [0.5, 0.88].map((R) => arc(R, 0.11, -0.8, 0.8, C.cyan)),
        root = group(at(horn, -0.2, 0, 0, 0, 0, -Math.PI / 2), box(0.6, 0.76, 0.76, 0.12, g(C.deep), -0.78, 0, 0), ...waves);
      return still(root, (p) => {
        waves.forEach((w, i) => {
          w.position.set(0.3, 0, 0);
          w.scale.setScalar(1 + 0.14 * sin(p, 2, -i * 0.15));
        });
        horn.scale.setScalar(1 + 0.05 * sin(p, 2));
        root.rotation.y = -0.35 + 0.08 * sin(p);
      });
    },
  ],
  art: [
    '🎨',
    () => {
      const s = new THREE.Shape();
      s.absellipse(0, 0, 1.2, 0.98, 0, TAU);
      const h = new THREE.Path();
      h.absarc(0.5, -0.42, 0.2, 0, TAU, true);
      s.holes.push(h);
      const drops = [
        [-0.72, -0.05, C.red],
        [-0.42, 0.48, C.gold],
        [0.16, 0.58, C.green],
        [0.7, 0.26, C.cyan],
        [-0.3, -0.5, C.violet],
      ].map(([x, y, c]) => {
        const d = ball(0.24, g(c), x, y, 0.2);
        d.scale.z = 0.6;
        return d;
      });
      const root = group(extrude(s, 0.14, 0.09, g('#f2b880'), 6), ...drops);
      return still(root, (p) => {
        drops.forEach((d, i) => d.scale.setScalar(1 + 0.22 * bump((p + i * 0.2) % 1, 0, 0.4)));
        root.rotation.set(-0.3, 0.25 * sin(p), 0.1 * sin(p));
      });
    },
  ],
  trash: [
    '🗑',
    () => {
      const lid = group(cyl(0.95, 0.95, 0.18, g(C.lilac)), at(torus(0.26, 0.08, g(C.lilac)), 0, 0.1)),
        ribs = Array.from({ length: 11 }, (_, i) => {
          const a = (i / 11) * TAU;
          return at(caps(0.06, 0.95, g(C.deep)), Math.sin(a) * 0.76, -0.35, Math.cos(a) * 0.76, 0, 0, 0);
        }),
        root = group(cyl(0.84, 0.66, 1.6, g(C.violet), 0, -0.35, 0), ...ribs, lid);
      return still(root, (p) => {
        const k = bump(p, 0.1, 0.6);
        at(lid, -0.25 * k, 0.55 + 0.35 * k, 0, 0, 0, 0.4 * k);
        root.rotation.set(0.22, 0.2, 0.03 * sin(p, 4) * k);
      });
    },
  ],
  archive: [
    '📦',
    () => {
      const flaps = [-1, 1].map((k) => {
          const f = group(box(0.98, 0.08, 1.7, 0.03, g('#e2a765', { rough: 0.55 }), -k * 0.49, 0, 0));
          f.position.set(k * 0.98, 0.62, 0);
          return f;
        }),
        root = group(
          box(1.96, 1.5, 1.7, 0.08, g('#c98a48', { rough: 0.55 }), 0, -0.15, 0),
          ...flaps,
          box(0.4, 0.5, 0.04, 0.01, g(C.violet), 0, 0.33, 0.86),
        );
      return still(root, (p) => {
        flaps.forEach((f, i) => (f.rotation.z = (i ? -1 : 1) * 1.5 * bump(p, 0.15, 0.75)));
        root.rotation.set(0.35, -0.55 + 0.1 * sin(p), 0);
        root.position.y = 0.05 * sin(p, 2);
      });
    },
  ],
  stalk: [
    '🕵️',
    () => {
      const pupil = ball(0.3, g(C.ink), 0, 0, 0.12),
        eye = ball(0.62, g(C.white), 0, 0, -0.1);
      eye.scale.set(1.15, 0.85, 0.4);
      pupil.scale.z = 0.5;
      const lens = group(flat(0.86, 0.06, '#c9b8ff'), eye, pupil, ball(0.09, g(C.white), 0.12, 0.13, 0.28), torus(0.92, 0.15, g(C.violet))),
        root = group(lens, at(caps(0.17, 0.8, g(C.gold)), 1.05, -1.05, 0, 0, 0, Math.PI / 4));
      return still(root, (p) => {
        pupil.position.x = 0.26 * sin(p);
        root.children[0].children[3].position.x = 0.12 + 0.26 * sin(p);
        root.rotation.set(0, 0.2 * sin(p), 0.08 * sin(p, 1, 0.25));
      });
    },
  ],
  mute: [
    '🔇',
    () =>
      ghost({
        face: { mouth: 'zip', say: 1, mouthS: 1.7, mouthY: 0.1, lid: 0.2, zip: '#ffffff' },
        tick: (p) => ({ face: { say: 1 - 0.8 * bump(p, 0.1, 0.6) } }),
      }),
  ],
  antimat: [
    '🧼',
    () => {
      const foam = [
          [-0.75, 0.62, 0.36],
          [-0.2, 0.86, 0.46],
          [0.45, 0.68, 0.38],
          [0.95, 0.5, 0.24],
        ].map(([x, y, r]) => ball(r, g('#d8f4ff', { rough: 0.12 }), x, y, 0.35)),
        root = group(
          box(2.3, 1.1, 1.1, 0.4, g('#ff7fb6'), 0, -0.15, 0),
          at(extrude(roundRect(1.3, 0.42, 0.2), 0.03, 0.03, g('#ff5a9e')), 0, -0.25, 0.55),
          ...foam,
        );
      return still(root, (p) => {
        foam.forEach((f, i) => {
          f.position.y = [0.62, 0.86, 0.68, 0.5][i] + 0.12 * sin(p, 1, i * 0.27);
          f.scale.setScalar(1 + 0.12 * sin(p, 1, i * 0.4));
        });
        root.rotation.set(0.15, 0.2 * sin(p), 0.1 * sin(p, 1, 0.25));
      });
    },
  ],
  ban: [
    '🚫',
    () => {
      const b = bubbleOf(1.75, 1.2, C.violet, { lines: 'dots' }),
        root = group(at(b, 0, 0.02, -0.2), slash(1.12, 0.16));
      return still(root, (p) => {
        root.rotation.y = 0.32 * sin(p);
        root.children[1].scale.setScalar(1 + 0.06 * bump(p % 0.5, 0, 0.25));
      });
    },
  ],
  antigif: [
    '🚯',
    () => {
      const cv = document.createElement('canvas');
      cv.width = 512;
      cv.height = 352;
      const c = cv.getContext('2d');
      c.fillStyle = C.cyan;
      c.fillRect(0, 0, 512, 352);
      c.fillStyle = '#fff';
      c.font = '900 210px Arial, sans-serif';
      c.textAlign = 'center';
      c.textBaseline = 'middle';
      c.fillText('GIF', 256, 188);
      const map = new THREE.CanvasTexture(cv);
      map.colorSpace = THREE.SRGBColorSpace;
      const face = mesh(new THREE.PlaneGeometry(1.86, 1.28), new THREE.MeshPhysicalMaterial({ map, roughness: 0.4 }), 0, 0, 0.17),
        root = group(box(2.2, 1.6, 0.3, 0.2, g(C.cyan)), face, at(caps(0.15, 2.3, g(C.red)), 0, 0, 0.36, 0, 0, -0.95));
      return still(root, (p) => root.rotation.set(0, 0.32 * sin(p), 0.06 * sin(p, 2)));
    },
  ],
  stop: [
    '⛔',
    () => {
      const oct = rounded(
          Array.from({ length: 8 }, (_, i) => [1.15 * Math.cos((i + 0.5) * (Math.PI / 4)), 1.15 * Math.sin((i + 0.5) * (Math.PI / 4))]),
          0.1,
        ),
        root = group(extrude(oct, 0.26, 0.1, g(C.red), 6), box(1.4, 0.4, 0.14, 0.08, g(C.white), 0, 0, 0.24));
      return still(root, (p) => {
        root.rotation.y = 0.35 * sin(p);
        root.scale.setScalar(1 + 0.05 * bump(p % 0.5, 0, 0.25));
      });
    },
  ],
  spam: [
    '🔁',
    () => {
      const l = loop(C.green),
        root = group(l);
      return still(root, (p) => {
        l.rotation.z = -Math.PI * (p < 0.5 ? 4 * p ** 3 : 1 - (2 - 2 * p) ** 3 / 2);
        root.rotation.set(-0.15, 0.3, 0);
      });
    },
  ],
  echo: [
    '📣',
    () => {
      const horn = mesh(new THREE.CylinderGeometry(0.95, 0.3, 1.5, 60), g(C.pink)),
        mouth = cyl(0.8, 0.8, 0.05, g(C.white), 0, 0.75, 0),
        body = group(
          horn,
          mouth,
          at(torus(0.93, 0.1, g(C.white)), 0, 0.72, 0, Math.PI / 2),
          cyl(0.32, 0.32, 0.4, g(C.violet), 0, -0.9, 0),
          at(caps(0.13, 0.5, g(C.violet)), 0, -0.55, -0.55, 0.5),
        ),
        root = group(at(body, 0, 0, 0, 0.35, 0, -1.1));
      return still(root, (p) => {
        body.scale.setScalar(1 + 0.06 * sin(p, 3));
        root.rotation.set(0, -0.35, 0.13 * sin(p, 2));
      });
    },
  ],
  print: [
    '⌨️',
    () => {
      const keys = [],
        colors = [C.white, C.lilac, C.pink],
        root = group(box(2.7, 0.3, 1.5, 0.14, g(C.deep)));
      for (let r = 0; r < 3; r++)
        for (let k = 0; k < (r === 2 ? 3 : 5); k++)
          keys.push(
            box(
              r === 2 && k === 1 ? 1.35 : 0.38,
              0.26,
              0.34,
              0.08,
              g(colors[(k * 7 + r * 3) % 5 === 2 ? 2 : (k + r) % 2]),
              r === 2 ? (k - 1) * 1.0 : (k - 2) * 0.48,
              0.24,
              (r - 1) * 0.44,
            ),
          );
      root.add(...keys);
      return still(root, (p) => {
        keys.forEach((k, i) => (k.position.y = 0.24 - 0.13 * bump((p * 2 + ((i * 5) % 13) / 13) % 1, 0, 0.3)));
        root.rotation.set(0.95, 0.25 + 0.06 * sin(p), 0);
      });
    },
  ],
  // ---------------- the other buttons
  back: [
    '⬅️',
    () => {
      // white, because its button is red
      const a = poly(
          [
            [-1.15, 0],
            [-0.1, 0.95],
            [-0.1, 0.4],
            [1.1, 0.4],
            [1.1, -0.4],
            [-0.1, -0.4],
            [-0.1, -0.95],
          ],
          0.3,
          C.white,
          0.1,
          0.09,
        ),
        root = group(a);
      return still(root, (p) => {
        a.position.x = -0.14 * bump(p % 0.5, 0, 0.35);
        root.rotation.y = 0.28;
      });
    },
  ],
  yes: [
    '✅',
    () => {
      // white around, because it stands on green buttons
      const tick = group(
          at(caps(0.17, 0.5, g(C.green)), -0.38, -0.16, 0.32, 0, 0, 0.78),
          at(caps(0.17, 1.1, g(C.green)), 0.2, 0.06, 0.32, 0, 0, -0.72),
        ),
        root = group(box(2, 2, 0.5, 0.42, g(C.white)), tick);
      return still(root, (p) => {
        root.rotation.y = 0.3 * sin(p);
        root.children[1].scale.setScalar(1 + 0.12 * bump(p, 0.1, 0.4));
      });
    },
  ],
  no: [
    '❌',
    () => {
      const root = group(...[-1, 1].map((k) => at(box(2.6, 0.62, 0.5, 0.2, g(C.red)), 0, 0, 0, 0, 0, (k * Math.PI) / 4)));
      return still(root);
    },
  ],
  info: [
    'ℹ️',
    () => {
      const i = group(ball(0.19, g(C.white), 0, 0.5, 0.3), caps(0.16, 0.52, g(C.white), 0, -0.22, 0.3)),
        root = group(flat(1.12, 0.45, C.blue), torus(1.02, 0.14, g(C.blue)), i);
      return still(root, (p) => {
        i.children[0].position.y = 0.5 + 0.16 * bump(p, 0.1, 0.5);
        root.rotation.y = 0.35 * sin(p);
      });
    },
  ],
  list: [
    '📋',
    () => {
      const rows = [0.35, -0.1, -0.55].map((y, i) =>
          group(ball(0.1, g([C.green, C.cyan, C.pink][i]), -0.52, y, 0.2), box(0.8, 0.13, 0.05, 0.02, g(C.lilac), 0.12, y, 0.19)),
        ),
        root = group(
          box(1.75, 2.2, 0.2, 0.16, g(C.violet)),
          box(1.45, 1.8, 0.1, 0.05, g(C.white), 0, -0.1, 0.1),
          box(0.8, 0.36, 0.3, 0.1, g(C.gold), 0, 1.0, 0.12),
          ...rows,
        );
      return still(root, (p) => {
        rows.forEach((r, i) => (r.position.x = 0.1 * bump((p + 1 - i * 0.12) % 1, 0, 0.35)));
        root.rotation.y = 0.32 * sin(p);
      });
    },
  ],
  on: [
    '🔔',
    () => {
      const { root: b, tongue } = bell(C.gold),
        root = group(b);
      return still(root, (p) => {
        const k = sin(p, 3) * Math.cos(Math.PI * p) ** 2;
        b.rotation.z = 0.36 * k;
        tongue.position.x = -0.32 * k;
      });
    },
  ],
  off: [
    '🔕',
    () => {
      const { root: b } = bell(C.steel),
        root = group(b, at(caps(0.15, 2.5, g(C.red)), 0, 0.05, 1.05, 0, 0, 0.8));
      return still(root, sway(root, 0.2));
    },
  ],
  puzzle: [
    '🧩',
    () => {
      const s = new THREE.Shape(),
        a = 0.85,
        r = 0.3;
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
      const m = extrude(s, 0.32, 0.07, g(C.green), 6),
        root = group(m);
      return still(root, (p) => root.rotation.set(-0.15, 0.4 * sin(p), 0.25 + 0.1 * sin(p, 1, 0.25)));
    },
  ],
  chats: [
    '💬',
    () => {
      const b = bubbleOf(2.3, 1.6, C.cyan, { lines: 'dots', tail: -1 }),
        root = group(b);
      b.dots.forEach((d, i) => {
        d.position.x = (i - 1) * 0.52;
        d.scale.set(1.8, 1.8, 0.9);
      });
      return still(root, (p) => {
        b.dots.forEach((d, i) => (d.position.y = 0.22 * bump((p * 1 + 1 - i * 0.13) % 1, 0, 0.4)));
        root.rotation.y = 0.2 * sin(p);
      });
    },
  ],
  globe: [
    '🌐',
    () => {
      const w = g(C.white),
        turn = group(...[0, 1, 2].map((i) => at(torus(1.01, 0.045, w), 0, 0, 0, 0, (i * Math.PI) / 3, 0))),
        root = group(
          ball(1, g(C.blue)),
          turn,
          at(torus(1.01, 0.045, w), 0, 0, 0, Math.PI / 2),
          ...[-0.5, 0.5].map((y) => at(torus(0.875, 0.045, w), 0, y, 0, Math.PI / 2)),
        );
      return still(root, (p) => {
        turn.rotation.y = (Math.PI / 3) * p;
        root.rotation.set(0.25, 0, -0.2);
      });
    },
  ],
  params: [
    '🎛',
    () => {
      const knobs = [C.pink, C.gold, C.cyan].map((c, i) => box(0.46, 0.34, 0.3, 0.12, g(c), (i - 1) * 0.64, 0, 0.26)),
        root = group(
          box(2.3, 2.1, 0.3, 0.26, g(C.deep)),
          ...[-1, 0, 1].map((i) => caps(0.06, 1.3, g(C.lilac), i * 0.64, 0, 0.17)),
          ...knobs,
        );
      return still(root, (p) => {
        knobs.forEach((k, i) => (k.position.y = 0.5 * sin(p, 1, i * 0.3)));
        root.rotation.set(-0.12, 0.28 * sin(p), 0);
      });
    },
  ],
  lock: [
    '🔒',
    () => {
      const sh = group(
          at(arc(0.52, 0.15, 0, Math.PI, C.steel), 0, 0.34),
          cyl(0.15, 0.15, 0.6, g(C.steel), 0.52, 0.06),
          cyl(0.15, 0.15, 0.6, g(C.steel), -0.52, 0.06),
        ),
        root = group(
          sh,
          box(1.9, 1.5, 0.8, 0.26, g(C.gold), 0, -0.55, 0),
          at(flat(0.2, 0.08, C.ink), 0, -0.42, 0.4, Math.PI / 2),
          box(0.17, 0.5, 0.08, 0.04, g(C.ink), 0, -0.68, 0.4),
        );
      return still(root, (p) => {
        sh.position.y = 0.2 + 0.2 * bump(p, 0.1, 0.45);
        root.rotation.y = 0.32 * sin(p);
      });
    },
  ],
  timer: [
    '⏱',
    () => {
      const hand = at(group(caps(0.08, 0.55, g(C.red), 0, 0.3, 0)), 0, 0, 0.32),
        root = group(
          flat(1.05, 0.5, C.white),
          torus(1.05, 0.17, g(C.violet)),
          cyl(0.15, 0.15, 0.3, g(C.violet), 0, 1.28),
          box(0.55, 0.2, 0.3, 0.08, g(C.violet), 0, 1.45, 0),
          hand,
          ball(0.13, g(C.red), 0, 0, 0.32),
        );
      for (let i = 0; i < 4; i++) root.add(ball(0.08, g(C.ink), Math.sin((i * TAU) / 4) * 0.74, Math.cos((i * TAU) / 4) * 0.74, 0.26));
      return still(root, (p) => {
        hand.rotation.z = -TAU * p;
        root.rotation.y = 0.22 * sin(p);
      });
    },
  ],
  clock: [
    '🕒',
    () => {
      const hour = at(group(caps(0.1, 0.36, g(C.ink), 0, 0.22, 0)), 0, 0, 0.34),
        min = at(group(caps(0.08, 0.6, g(C.violet), 0, 0.34, 0)), 0, 0, 0.36),
        root = group(flat(1.1, 0.5, C.white), torus(1.08, 0.19, g(C.cyan)), hour, min, ball(0.13, g(C.ink), 0, 0, 0.36));
      return still(root, (p) => {
        min.rotation.z = -TAU * p;
        hour.rotation.z = -Math.PI / 2;
        root.rotation.y = 0.25 * sin(p);
      });
    },
  ],
  clean: [
    '🧹',
    () => {
      const brush = extrude(
          rounded(
            [
              [-0.34, 0.3],
              [0.34, 0.3],
              [0.86, -0.95],
              [-0.86, -0.95],
            ],
            0.1,
          ),
          0.3,
          0.1,
          g(C.gold),
          6,
        ),
        root = group(
          group(
            at(caps(0.12, 1.5, g(C.violet)), 0, 1.15),
            box(0.95, 0.26, 0.56, 0.1, g(C.red), 0, 0.3, 0),
            brush,
            ...[-0.36, 0, 0.36].map((x) => at(caps(0.035, 0.65, g(C.orange)), x * 1.2, -0.45, 0.27, 0, 0, x * 0.75)),
          ),
        );
      return still(root, (p) => root.children[0].rotation.set(0, 0.2, -0.5 + 0.26 * sin(p, 2)));
    },
  ],
  key: [
    '🔑',
    () => {
      const root = group(
        at(torus(0.52, 0.2, g(C.gold)), -0.75, 0, 0),
        at(caps(0.16, 1.5, g(C.gold)), 0.55, 0, 0, 0, 0, Math.PI / 2),
        box(0.24, 0.55, 0.24, 0.07, g(C.gold), 0.85, -0.3, 0),
        box(0.24, 0.45, 0.24, 0.07, g(C.gold), 1.25, -0.26, 0),
      );
      const outer = group(root);
      return still(outer, (p) => {
        root.rotation.set(0.6 * sin(p), 0, 0);
        outer.rotation.z = 0.7;
      });
    },
  ],
  ask: [
    '❓',
    () => {
      const q = tube(
          [
            [-0.56, 0.62, 0],
            [-0.4, 1.02, 0],
            [0.05, 1.18, 0],
            [0.52, 0.92, 0],
            [0.5, 0.42, 0],
            [0.1, 0.12, 0],
            [0, -0.3, 0],
          ],
          0.23,
          C.pink,
        ),
        dot = ball(0.27, g(C.pink), 0, -0.92, 0),
        root = group(q, dot, ball(0.23, g(C.pink), -0.56, 0.62, 0), ball(0.23, g(C.pink), 0, -0.3, 0));
      return still(root, (p) => {
        dot.position.y = -0.92 + 0.14 * bump(p % 0.5, 0, 0.3);
        root.rotation.set(0, 0.4 * sin(p), 0.08 * sin(p, 1, 0.25));
      });
    },
  ],
  gift: [
    '🎁',
    () => {
      const bow = [-1, 1].map((k) => at(torus(0.3, 0.12, g(C.gold)), k * 0.32, 0.36, 0, 0, 0.3 * k, 0)),
        lid = group(box(2.05, 0.42, 1.6, 0.1, g(C.pink)), box(0.42, 0.46, 1.64, 0.05, g(C.gold)), ...bow),
        root = group(box(1.8, 1.25, 1.4, 0.1, g(C.violet), 0, -0.5, 0), box(0.42, 1.28, 1.44, 0.04, g(C.gold), 0, -0.5, 0), lid);
      for (const b of bow) b.scale.y = 0.8;
      return still(root, (p) => {
        const k = bump(p, 0.1, 0.5);
        at(lid, 0, 0.3 + 0.28 * k, 0, 0, 0, 0.14 * sin(p, 4) * k);
        root.rotation.set(0.25, -0.4 + 0.08 * sin(p), 0);
      });
    },
  ],
  calendar: [
    '🗓',
    () => {
      const days = [];
      for (let y = 0; y < 3; y++)
        for (let x = 0; x < 4; x++)
          days.push(box(0.3, 0.26, 0.06, 0.04, g(y === 1 && x === 2 ? C.pink : C.lilac), (x - 1.5) * 0.44, 0.12 - y * 0.4, 0.2));
      const root = group(
        box(2.2, 2.1, 0.32, 0.2, g(C.white)),
        box(2.2, 0.62, 0.36, 0.18, g(C.red), 0, 0.78, 0),
        ...[-0.55, 0.55].map((x) => caps(0.1, 0.3, g(C.ink), x, 1.08, 0.08)),
        ...days,
      );
      return still(root, (p) => {
        days[6].scale.setScalar(1 + 0.4 * bump(p % 0.5, 0, 0.3));
        root.rotation.y = 0.3 * sin(p);
      });
    },
  ],
  write: [
    '✍️',
    () => {
      const pen = group(
          cyl(0.26, 0.26, 1.5, g(C.violet), 0, 0.25),
          cyl(0.27, 0.27, 0.2, g(C.steel), 0, 1.05),
          cyl(0.27, 0.27, 0.3, g(C.pink), 0, 1.28),
          cyl(0.26, 0.09, 0.42, g('#ffd9a8'), 0, -0.7),
          cyl(0.09, 0.01, 0.16, g(C.ink), 0, -0.98),
        ),
        root = group(
          pen,
          tube(
            [
              [-0.95, -1.15, 0],
              [-0.55, -1.0, 0],
              [-0.2, -1.2, 0],
              [0.2, -1.05, 0],
              [0.7, -1.15, 0],
            ],
            0.075,
            C.cyan,
          ),
        );
      return still(root, (p) => at(pen, 0.1 + 0.3 * sin(p), 0.06 * sin(p, 3), 0, 0, 0, -0.6 + 0.08 * sin(p, 3)));
    },
  ],
  send: [
    '📨',
    () => {
      const plane = new THREE.BufferGeometry(),
        n = [1.25, 0, 0],
        l = [-1.1, 0.12, 0.95],
        r = [-1.1, 0.12, -0.95],
        m = [-0.75, -0.02, 0],
        k = [-0.8, -0.5, 0];
      const tri = (...a) => a.flat();
      plane.setAttribute('position', new THREE.Float32BufferAttribute([tri(n, l, m), tri(n, m, r), tri(n, m, k)].flat(), 3));
      plane.computeVertexNormals();
      const skin = gloss(C.cyan, { rough: 0.35, side: THREE.DoubleSide }),
        body = mesh(plane, skin),
        root = group(body);
      return still(root, (p) => {
        root.rotation.set(1.0 + 0.12 * sin(p), 0, 0.55 + 0.08 * sin(p, 1, 0.2));
        body.position.x = 0.12 * sin(p);
      });
    },
  ],
  prev: [
    '◀️',
    () =>
      still(
        poly(
          [
            [-1, 0],
            [0.7, 1.05],
            [0.7, -1.05],
          ],
          0.3,
          C.violet,
          0.22,
          0.1,
        ),
      ),
  ],
  next: [
    '▶️',
    () =>
      still(
        poly(
          [
            [1, 0],
            [-0.7, 1.05],
            [-0.7, -1.05],
          ],
          0.3,
          C.violet,
          0.22,
          0.1,
        ),
      ),
  ],
  test: [
    '🧪',
    () => {
      const glass = [
          [0.001, -1.0],
          [0.85, -0.98],
          [0.98, -0.8],
          [0.9, -0.6],
          [0.36, 0.3],
          [0.32, 0.9],
          [0.42, 1.0],
          [0.001, 1.0],
        ],
        drops = [C.pink, C.gold, C.cyan].map((c, i) => ball(0.13, g(c), (i - 1) * 0.3, 0, 0.62)),
        root = group(
          lathe(glass, g(C.green)),
          cyl(0.36, 0.34, 0.75, g('#e6f6ff'), 0, 0.66),
          at(torus(0.38, 0.09, g(C.white)), 0, 1.02, 0, Math.PI / 2),
          ...drops,
        );
      return still(root, (p) => {
        drops.forEach((d, i) => d.position.set((i - 1) * 0.34, -0.55 + 0.3 * sin(p, 1, i / 3), 0.98 - 0.13 * (1 + sin(p, 1, i / 3))));
        root.rotation.set(0.1, 0, 0.18 * sin(p, 2));
      });
    },
  ],
  star: ['⭐', () => still(star(1.15, g(C.gold), 0.4))],
  bolt: ['⚡', () => still(bolt(1.15, g(C.gold)))],
  // ---------------- the texts of the bot and the newest functions
  warn: [
    '⚠️',
    () => {
      const mark = group(box(0.26, 0.72, 0.2, 0.1, g(C.ink), 0, 0.12, 0.3), ball(0.17, g(C.ink), 0, -0.52, 0.3)),
        root = group(
          poly(
            [
              [0, 1.2],
              [1.3, -1.0],
              [-1.3, -1.0],
            ],
            0.3,
            C.gold,
            0.3,
            0.1,
          ),
          mark,
        );
      return still(root, (p) => {
        root.rotation.set(0, 0.25 * sin(p), 0.09 * sin(p, 4) * bump(p, 0.1, 0.6));
        mark.scale.setScalar(1 + 0.12 * bump(p, 0.1, 0.6));
      });
    },
  ],
  wait: [
    '⏳',
    () => {
      const glass = lathe(
          [
            [0.001, -0.85],
            [0.62, -0.85],
            [0.62, -0.5],
            [0.12, 0],
            [0.62, 0.5],
            [0.62, 0.85],
            [0.001, 0.85],
          ],
          g('#d9f1ff'),
        ),
        top = ball(0.34, g(C.gold), 0, 0.48, 0.36),
        low = ball(0.34, g(C.gold), 0, -0.52, 0.36),
        cap = (y) => cyl(0.86, 0.86, 0.22, g(C.violet), 0, y),
        root = group(glass, top, low, cap(1.0), cap(-1.0));
      return still(root, (p) => {
        const k = Math.min(1, p / 0.75);
        top.scale.setScalar(1.05 - 0.75 * k);
        low.scale.setScalar(0.3 + 0.75 * k);
        const turn = Math.max(0, (p - 0.75) / 0.25);
        root.rotation.z = Math.PI * turn * turn * (3 - 2 * turn);
      });
    },
  ],
  signal: [
    '📡',
    () => {
      const dish = lathe(
          [
            [0.001, 0],
            [0.6, 0.12],
            [1.0, 0.45],
            [0.92, 0.5],
            [0.55, 0.22],
            [0.001, 0.12],
          ],
          g(C.steel),
        ),
        head = group(dish, cyl(0.05, 0.05, 0.7, g(C.ink), 0, 0.45), ball(0.16, g(C.red, { glow: 0.5 }), 0, 0.85)),
        waves = [0.45, 0.75].map((r) => arc(r, 0.08, 0.35, 1.2, C.cyan)),
        root = group(at(head, 0, 0.1, 0, 0.35, 0, -0.75), poly([[-0.7, -1.1], [0.7, -1.1], [0.12, 0.1], [-0.12, 0.1]], 0.3, C.violet, 0.1), ...waves);
      for (const w of waves) w.position.set(0.55, 0.62, 0.3);
      return still(root, (p) => {
        root.rotation.y = 0.2 * sin(p);
        waves.forEach((w, i) => w.scale.setScalar(0.75 + 0.35 * bump((p * 2 + 1 - i * 0.2) % 1, 0, 0.8)));
      });
    },
  ],
  pause: ['⏸', () => still(group(box(0.62, 1.9, 0.5, 0.2, g(C.violet), -0.55), box(0.62, 1.9, 0.5, 0.2, g(C.violet), 0.55)))],
  plus: ['➕', () => still(group(box(2.1, 0.62, 0.5, 0.2, g(C.green)), box(0.62, 2.1, 0.5, 0.2, g(C.green))))],
  minus: ['➖', () => still(box(2.1, 0.66, 0.5, 0.2, g(C.red)))],
  clip: [
    '📎',
    () => {
      const q = [
          [0.42, 0.75],
          [0.42, -0.7],
          [0.05, -1.1],
          [-0.42, -0.7],
          [-0.42, 0.7],
          [-0.08, 1.1],
          [0.75, 1.1],
          [0.85, 0.6],
          [0.85, -0.8],
        ],
        root = group(at(tube(q.map(([x, y], i) => [x - 0.2, y, i * 0.04]), 0.14, C.blue), 0, 0, 0, 0, 0, -0.5));
      return still(root, sway(root, 0.5));
    },
  ],
  edit: [
    '✏️',
    () => {
      const pen = group(
          cyl(0.32, 0.32, 1.3, g(C.gold), 0, 0.15),
          cyl(0.33, 0.33, 0.18, g(C.steel), 0, 0.88),
          cyl(0.32, 0.32, 0.32, g(C.pink), 0, 1.12),
          cyl(0.32, 0.1, 0.5, g('#ffe0b8'), 0, -0.75),
          cyl(0.1, 0.01, 0.2, g(C.ink), 0, -1.1),
        ),
        root = group(pen);
      return still(root, (p) => {
        pen.rotation.z = -0.7 + 0.12 * sin(p, 2);
        pen.position.x = 0.14 * sin(p, 2);
      });
    },
  ],
  party: [
    '🎉',
    () => {
      const rim = at(torus(0.72, 0.1, g(C.gold)), 0, 0.85, 0, Math.PI / 2),
        cone = at(group(cyl(0.72, 0.03, 1.7, g(C.violet)), rim), -0.45, -0.5, 0, 0.25, 0, -0.75),
        bits = Array.from({ length: 11 }, (_, i) => ball(0.14, g([C.pink, C.gold, C.cyan, C.green, C.orange][i % 5]))),
        root = group(cone, ...bits);
      return still(root, (p) => {
        bits.forEach((b, i) => {
          const q = (p + (i * 7) / 11) % 1,
            a = 0.1 + (i / 10) * 1.4;
          b.position.set(0.2 + Math.cos(a) * 1.35 * q, 0.2 + Math.sin(a) * 1.35 * q, 0.3);
          b.scale.setScalar(Math.min(1, q * 6) * Math.min(1, (1 - q) * 3) + 0.001);
        });
        cone.rotation.z = -0.75 + 0.05 * sin(p, 2);
      });
    },
  ],
  owl: [
    '🦉',
    () => {
      const body = ball(1.05, g('#9a6238', { rough: 0.5 })),
        belly = ball(0.75, g('#f0d2a4', { rough: 0.5 }), 0, -0.42, 0.52),
        eyes = [-1, 1].map((k) => group(at(cyl(0.44, 0.44, 0.16, g(C.white)), k * 0.42, 0.35, 0.92, Math.PI / 2), ball(0.22, g(C.ink), k * 0.38, 0.35, 1.04))),
        ears = [-1, 1].map((k) => at(cyl(0.01, 0.3, 0.6, g('#7a4a26')), k * 0.62, 1.0, 0.1, 0, 0, -k * 0.45)),
        beak = at(cyl(0.18, 0.01, 0.36, g(C.orange)), 0, 0.02, 1.08, 0.3),
        root = group(body, belly, ...eyes, ...ears, beak);
      belly.scale.y = 0.85;
      return still(root, (p) => {
        root.rotation.z = 0.28 * sin(p);
        for (const e of eyes) e.scale.y = 1 - 0.9 * bump(p, 0.44, 0.56);
      });
    },
  ],
  bird: [
    '🐦',
    () => {
      const wing = ball(0.55, g(C.blue), -0.15, -0.1, 0.72),
        beak = at(cyl(0.01, 0.2, 0.5, g(C.orange)), 1.15, 0.42, 0.2, 0, 0, -Math.PI / 2),
        tail = at(box(0.8, 0.34, 0.24, 0.1, g(C.blue)), -1.05, 0.1, 0, 0, 0, -0.5),
        root = group(ball(0.9, g(C.cyan), 0, -0.2), ball(0.62, g(C.cyan), 0.5, 0.45), ball(0.55, g(C.white), 0.3, -0.45, 0.45), wing, beak, tail, ball(0.13, g(C.ink), 0.68, 0.58, 0.57));
      wing.scale.set(1.1, 0.7, 0.4);
      return still(root, (p) => {
        wing.rotation.z = 0.5 * sin(p, 4) * bump(p, 0, 0.7);
        beak.scale.x = 1 + 0.5 * Math.abs(sin(p, 2)) * bump(p, 0.3, 1);
        root.position.y = 0.12 * Math.abs(sin(p, 2));
      });
    },
  ],
  sun: [
    '☀️',
    () => {
      const rays = group(...Array.from({ length: 8 }, (_, i) => at(caps(0.14, 0.32, g(C.orange)), Math.sin((i / 8) * TAU) * 1.15, Math.cos((i / 8) * TAU) * 1.15, 0, 0, 0, (-i / 8) * TAU))),
        core = ball(0.74, g(C.gold, { glow: 0.35 })),
        root = group(core, rays);
      return still(root, (p) => {
        rays.rotation.z = (-TAU * p) / 8;
        rays.scale.setScalar(1 + 0.06 * sin(p, 2));
      });
    },
  ],
  down: ['📉', () => chart([1.7, 1.2, 0.75, 0.35], C.red)],
  up: ['📈', () => chart([0.35, 0.75, 1.2, 1.7], C.green)],
  wave: [
    '👋',
    () => ghost({ pose: { hideR: false }, face: { mouth: 'open', say: 0.6, eye: 'happy', mouthS: 1.5 }, tick: (p) => ({ pose: { handR: [1.25 + 0.22 * sin(p, 4), 0.75, 0.35], elbowR: [0.3, -0.2, 0.1] } }) }),
  ],
  note: [
    '📝',
    () => {
      const pen = group(cyl(0.13, 0.13, 0.9, g(C.pink), 0, 0.5), cyl(0.13, 0.01, 0.25, g(C.ink), 0, -0.05)),
        lines = [0.55, 0.15, -0.25].map((y) => box(1.1, 0.12, 0.05, 0.02, g(C.lilac), -0.1, y, 0.12)),
        root = group(box(1.75, 2.1, 0.16, 0.08, g(C.white)), box(1.75, 0.34, 0.22, 0.08, g(C.violet), 0, 0.95), ...lines, pen);
      return still(root, (p) => {
        pen.position.set(-0.45 + 0.9 * (0.5 - 0.5 * Math.cos(TAU * p)), -0.35 + 0.07 * sin(p, 5), 0.35);
        pen.rotation.z = -0.6;
        root.rotation.y = 0.15 * sin(p);
      });
    },
  ],
  love: [
    '❤️',
    () => {
      const root = group(heart(1.15, g(C.red)));
      return still(root, (p) => {
        root.scale.setScalar(1 + 0.13 * bump(p, 0.05, 0.25) + 0.09 * bump(p, 0.27, 0.45));
        root.rotation.y = 0.2 * sin(p);
      });
    },
  ],
  brain: [
    '🧠',
    () => {
      const pink = g('#ff8fb0', { rough: 0.4 }),
        root = group();
      for (const k of [-1, 1])
        for (const [x, y, r] of [
          [0.42, 0.55, 0.46],
          [0.85, 0.2, 0.42],
          [0.4, 0.05, 0.48],
          [0.82, -0.32, 0.38],
          [0.36, -0.48, 0.42],
        ])
          root.add(ball(r, pink, k * x, y, 0.1 * (1 - x)));
      root.add(cyl(0.2, 0.14, 0.5, g('#e8708f'), 0, -0.95));
      return still(root, (p) => {
        root.scale.set(1 + 0.05 * sin(p, 2), 1 - 0.04 * sin(p, 2), 1);
        root.rotation.y = 0.35 * sin(p);
      });
    },
  ],
  eyes: ['👀', () => looking([-0.62, 0.62])],
  eye: ['👁', () => looking([0], 1.4)],
  card: [
    '🪪',
    () => {
      const root = group(
        box(2.4, 1.6, 0.16, 0.14, g(C.white)),
        box(2.4, 0.36, 0.2, 0.1, g(C.blue), 0, 0.62),
        ball(0.24, g(C.violet), -0.65, 0.08, 0.12),
        at(ball(0.38, g(C.violet)), -0.65, -0.45, 0.02),
        box(0.95, 0.14, 0.06, 0.03, g(C.steel), 0.5, 0.08, 0.1),
        box(0.7, 0.14, 0.06, 0.03, g(C.steel), 0.38, -0.28, 0.1),
      );
      root.children[3].scale.set(1, 0.65, 0.5);
      return still(root, (p) => root.rotation.set(0, 0.45 * sin(p), 0.06 * sin(p, 2)));
    },
  ],
  pin: [
    '📍',
    () => {
      const root = group(
          lathe(
            [
              [0.001, -1.3],
              [0.12, -1.1],
              [0.42, -0.45],
              [0.74, 0.1],
              [0.82, 0.5],
              [0.66, 0.95],
              [0.34, 1.2],
              [0.001, 1.28],
            ],
            g(C.red),
          ),
          ball(0.36, g(C.white), 0, 0.5, 0.62),
        ),
        shadow = cyl(0.55, 0.55, 0.06, g(C.violet), 0, -1.32);
      return {
        root: group(root, shadow),
        tick: (p) => {
          const h = Math.abs(sin(p, 1));
          root.position.y = 0.45 * h;
          root.scale.y = 0.92 + 0.08 * Math.min(1, h * 4);
          shadow.scale.set(1 - 0.45 * h, 1, 1 - 0.45 * h);
        },
      };
    },
  ],
  smile: ['🙂', () => ghost({ face: { eye: 'happy', mouth: 'smile' } })],
  idea: [
    '💡',
    () => {
      const bulb = ball(0.82, g(C.gold, { glow: 0.45 }), 0, 0.35),
        root = group(bulb, cyl(0.5, 0.38, 0.4, g(C.gold, { glow: 0.45 }), 0, -0.45), ...[-0.7, -0.88, -1.06].map((y) => cyl(0.36, 0.36, 0.13, g(C.steel), 0, y)), ball(0.2, g(C.ink), 0, -1.16));
      return still(root, (p) => {
        bulb.material.emissiveIntensity = 0.25 + 0.75 * bump(p, 0.1, 0.8);
        bulb.scale.setScalar(1 + 0.07 * bump(p, 0.1, 0.8));
        root.rotation.z = 0.12 * sin(p);
      });
    },
  ],
  letters: [
    '🔤',
    () => {
      const cubes = ['А', 'Б', 'Я'].map((c, i) => cube(c, [C.pink, C.gold, C.cyan][i], [[-0.62, -0.55], [0.62, -0.55], [0, 0.6]][i])),
        root = group(...cubes);
      return still(root, (p) => {
        cubes.forEach((c, i) => {
          c.position.y = c.userData.y + 0.22 * bump(p, 0.1 + i * 0.2, 0.4 + i * 0.2);
          c.rotation.y = 0.25 * sin(p, 1, i / 3);
        });
      });
    },
  ],
  flip: [
    '🙃',
    () => {
      const a = ghost({ skin: '#8fe3ff', accent: '#168fd6', face: { eye: 'happy', mouth: 'open', say: 0.6, mouthS: 1.5 } }),
        root = group(a.root);
      return {
        root,
        tick: (p) => {
          a.tick(p);
          root.rotation.z = Math.PI + 0.22 * sin(p);
        },
      };
    },
  ],
  curse: [
    '💀',
    () => {
      const bone = g('#f4efff', { rough: 0.4 }),
        jaw = group(box(0.95, 0.42, 0.7, 0.14, bone, 0, -0.95, 0.25), ...[-0.24, 0, 0.24].map((x) => box(0.05, 0.34, 0.05, 0.02, g(C.ink), x, -0.92, 0.61))),
        eyes = [-1, 1].map((k) => ball(0.3, g(C.ink), k * 0.4, 0.05, 0.82)),
        fires = [-1, 1].map((k) => ball(0.12, g(C.green, { glow: 0.9 }), k * 0.4, 0.05, 1.08)),
        nose = at(cyl(0.01, 0.13, 0.22, g(C.ink)), 0, -0.32, 0.95),
        root = group(ball(1.02, bone, 0, 0.25), box(1.15, 0.5, 0.8, 0.18, bone, 0, -0.55, 0.3), jaw, ...eyes, ...fires, nose);
      return still(root, (p) => {
        jaw.position.y = -0.16 * Math.abs(sin(p, 2));
        for (const f of fires) f.scale.setScalar(1 + 0.35 * sin(p, 3));
        root.rotation.set(0, 0.28 * sin(p), 0.05 * sin(p, 4));
      });
    },
  ],
  morse: [
    '📟',
    () => {
      const signs = [0.16, 0.5, 0.16, 0.16].map((w) => box(w, 0.16, 0.06, 0.03, g('#0d3b1e'), 0, 0.35, 0.36)),
        key = cyl(0.3, 0.3, 0.22, g(C.red), 0.6, -0.55, 0.3),
        root = group(box(2.4, 1.8, 0.6, 0.24, g(C.violet)), box(1.9, 0.75, 0.1, 0.08, g('#9dffb0', { glow: 0.3 }), 0, 0.35, 0.29), key, ...[-0.65, -0.1].map((x) => box(0.4, 0.2, 0.16, 0.08, g(C.lilac), x, -0.55, 0.32)));
      key.rotation.x = Math.PI / 2;
      let x = -0.7;
      signs.forEach((s, i) => {
        const w = [0.16, 0.5, 0.16, 0.16][i];
        s.position.x = x + w / 2;
        x += w + 0.16;
        root.add(s);
      });
      return still(root, (p) => {
        signs.forEach((s, i) => s.scale.setScalar(p > 0.08 + i * 0.18 && p < 0.92 ? 1 : 0.001));
        key.position.z = 0.36 - 0.12 * signs.reduce((a, _, i) => a + bump(p, 0.02 + i * 0.18, 0.14 + i * 0.18), 0);
        root.rotation.set(0, 0.2 * sin(p), 0);
      });
    },
  ],
};

// ------------------------------------------------------------------ the camera
const SS = 480;
let set, now, cam, view;
const pixels = document.createElement('canvas');
window.list = () => Object.fromEntries(Object.entries(ICONS).map(([k, [e]]) => [k, e]));
window.open_ = (name) => {
  if (!S.R) S.initGL(1);
  S.R.setSize(SS, SS, false);
  set = new S.Set3('#b9a4ff');
  set.back.intensity = 2;
  set.scene.environmentIntensity = 0.8;
  set.key.intensity = 2.7;
  const front = new THREE.DirectionalLight('#ffffff', 1.15); // the face of a thing is what is seen at 20 px
  front.position.set(1, 2, 12);
  set.add(front);
  now = ICONS[name][1]();
  set.add(now.root);
  cam = new THREE.PerspectiveCamera(16, 1, 1, 60);
  cam.position.set(0, 0.25, 14);
  cam.lookAt(0, 0, 0);
  // the frame closes in on everything the thing touches in its loop
  const c = pixels.getContext('2d', { willReadFrequently: true }),
    n = 120;
  pixels.width = pixels.height = n;
  let [x0, y0, x1, y1] = [n, n, 0, 0];
  view = { x: 0, y: 0, k: 1 };
  for (let i = 0; i < 12; i++) {
    draw(i / 12);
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
