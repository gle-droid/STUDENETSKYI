// A wave of the magic wand: one after another the letters jump up, turn upside down and take a colour. One more wave, and they are back.
import { THREE, Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, blink, between, cl, dent, hop, kf, letters, mix, osc, pulse, ramp } from '../motion.js';
import { ball, box, cyl, gloss, group, put, star } from '../props.js';
import TITLES from '../titles.json';

const X = px(985),
  WAVES = [1.35, 3.0],
  TURN = 0.62,
  SPEED = 1500; // px a second: how fast the spell runs along the title, from the ghost to the left
const COLORS = ['#ff4f8b', '#ffc41f', '#46d369', '#19c3ff', '#8f7bff', '#ff7a3d'];
const BLOCKS = [
  [TITLES.ai.en.glyphs[0], '#ff4f8b', 190],
  [TITLES.messages.ru.glyphs[3], '#ffc41f', 355],
  [TITLES.functions.ru.glyphs[0], '#19c3ff', 520],
];
const start = (n, x) => WAVES[n] + 0.12 + Math.max(0, 1010 - x) / SPEED;
// how far a letter at x has turned: 0, then half a turn, then a full one, which is the same as none
const turned = (t, x) => {
  const a = E.back(ramp(t, start(0, x), start(0, x) + TURN, E.lin)),
    b = E.back(ramp(t, start(1, x), start(1, x) + TURN, E.lin));
  return b >= 1 && t > start(1, x) + TURN ? 0 : a + b;
};
const up = (t, x) => WAVES.reduce((s, _, n) => s + hop((t - start(n, x)) / TURN), 0);
const landed = (t, x) => WAVES.reduce((s, _, n) => s + dent(t - start(n, x) - TURN, 2.6, 8), 0);
function face(glyph) {
  const cv = document.createElement('canvas');
  cv.width = cv.height = 256;
  const c = cv.getContext('2d'),
    k = Math.min(1, 175 / glyph.w); // a wide letter must not touch the edges
  c.translate(128 - (glyph.w * k) / 2, 128 + 75 * k);
  c.scale(TITLES.functions.ru.k * k, -TITLES.functions.ru.k * k);
  c.fillStyle = '#fff';
  c.fill(new Path2D(glyph.d));
  const map = new THREE.CanvasTexture(cv);
  map.colorSpace = THREE.SRGBColorSpace;
  map.anisotropy = 8;
  const m = new THREE.Mesh(new THREE.PlaneGeometry(0.86, 0.86), new THREE.MeshBasicMaterial({ map, transparent: true }));
  m.position.z = 0.436;
  return m;
}
export default {
  build() {
    const set = new Set3('#ff4f8b'),
      g = new Ghost('#ff4f8b'),
      blocks = BLOCKS.map(([glyph, color]) => group(box(0.86, 0.86, 0.86, 0.13, gloss(color, { rough: 0.22 })), face(glyph))),
      wand = group(
        cyl(0.05, 0.065, 1.0, gloss('#2b2440', { rough: 0.25 }), 0, 0.3),
        ball(0.075, gloss('#ffc41f', { rough: 0.2 }), 0, -0.2),
        star(0.27, gloss('#ffd94a', { rough: 0.2, glow: 0.35 })),
      ),
      sparks = Array.from({ length: 14 }, (_, i) => star(0.13, gloss(COLORS[i % COLORS.length], { rough: 0.25, glow: 0.3 })));
    wand.children[2].position.y = 0.95;
    set.add(g.root, wand, ...blocks, ...sparks);
    return { set, g, wand, blocks, sparks };
  },
  update(s, t) {
    // back over the shoulder, a quick stroke to the left, rest
    const stroke = (q) =>
      WAVES.reduce(
        (a, w) =>
          a +
          kf(q, [
            [w - 0.45, 0],
            [w - 0.12, -0.75, E.soft],
            [w + 0.1, 1, E.in],
            [w + 0.4, 0.85, E.out],
            [w + 0.85, 0, E.soft],
          ]),
        0,
      );
    const k = stroke(t),
      cast = cl(k);
    const hand = [X - 1.02 - 0.24 * k, 0.98 + 0.24 * Math.abs(k) + 0.03 * osc(t, 2), 0.95];
    s.wand.position.set(...hand);
    s.wand.rotation.set(0, 0, 0.35 + 0.85 * k + 0.03 * osc(t, 1));
    s.wand.children[2].rotation.z = 0.12 * osc(t, 2) + 1.2 * cast;
    s.wand.children[2].scale.setScalar(1 + 0.35 * cast);
    s.blocks.forEach((b, i) => {
      const at = BLOCKS[i][2],
        d = landed(t, at),
        half = 0.43;
      put(b, px(at), half - 0.02 - 0.06 * d + 1.05 * up(t, at), 0.1, 1);
      b.scale.set(1 + 0.08 * d, 1 - 0.14 * d, 1 + 0.08 * d);
      b.rotation.set(0.08, 0.2 - 0.12 * i, Math.PI * turned(t, at) + [0.05, -0.04, 0.05][i]);
    });
    // sparks run ahead of the spell
    s.sparks.forEach((q, i) => {
      const n = i % 2,
        a = (t - WAVES[n] - 0.06 - i * 0.022) / 0.85;
      if (a <= 0 || a >= 1) return put(q, 0, 0, 0, 0);
      put(q, X - 1.75 - 5.2 * a * (0.72 + 0.04 * i), 1.25 + 0.95 * Math.sin(a * 3 + i * 1.7) * a + 0.5 * hop(a), 1.0, (1 - E.in(a)) * (0.7 + 0.08 * (i % 5)));
      q.rotation.z = a * 5 + i;
    });
    act(
      s.g,
      t,
      (q, now) => {
        const v = stroke(q);
        return {
          x: X + 0.02 * osc(q, 1) - 0.1 * v,
          foot: -0.14,
          scale: 1.04,
          turn: -0.2 - 0.1 * v + 0.03 * osc(q, 1),
          tilt: 0.015 * osc(q, 1) + 0.11 * v,
          squash: 1 + 0.012 * osc(q, 2) + 0.05 * v,
          handR: mix([1.14, -0.4, 0.4], [1.28, 0.42, 0.3], cl(Math.abs(v))),
          elbowR: [0.25, -0.25, 0.1],
          ...(now ? { grabL: hand, elbowL: [-0.2, -0.3, 0.3] } : {}),
        };
      },
      {
        eye: between(t, WAVES[0] + 0.9, 2.5) || between(t, WAVES[1] + 0.9, 4.5) ? 'happy' : 'open',
        open: blink(t, 0.6),
        brow: k < -0.2 ? 0.35 : undefined,
        lookX: -0.9,
        lookY: 0.25,
        mouth: 'open',
        say: 0.45 + 0.5 * pulse(t, WAVES[0], WAVES[0] + 0.2, 2.2, 2.6) + 0.5 * pulse(t, WAVES[1], WAVES[1] + 0.2, 3.9, 4.3),
      },
    );
    return {
      cam: { s: 1 + 0.012 * cast },
      // a letter turns about its middle, 75 px above the line it stands on
      letters: letters((cx) => {
        const r = Math.PI * turned(t, cx),
          d = landed(t, cx);
        return { x: -75 * Math.sin(r), y: 75 * Math.cos(r) - 75 - 26 * up(t, cx), r, sx: 1 + 0.05 * d, sy: 1 - 0.1 * d };
      }),
      tint: (cx, i) => {
        const a = ramp(t, start(0, cx), start(0, cx) + TURN * 0.7) * (1 - ramp(t, start(1, cx), start(1, cx) + TURN * 0.7));
        return `#${new THREE.Color('#ffffff').lerp(new THREE.Color(COLORS[i % COLORS.length]), a).getHexString()}`;
      },
    };
  },
};
