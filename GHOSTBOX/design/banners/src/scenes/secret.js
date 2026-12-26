// The ghost in a hat and dark glasses vanishes: only the hat and the glasses go for a walk over the letters.
import { THREE, Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, TAU, between, blink, cl, dent, kf, letters, mix, osc, pulse, quake, ring, thud } from '../motion.js';
import { ball, box, caps, cyl, gloss, lathe, put, torus } from '../props.js';

const X = px(940),
  FAR = px(330),
  GONE = 1.42,
  BACK = 3.72;
const STEPS = [1.86, 2.1, 2.34, 3.06, 3.3, 3.54];
const walk = (t) =>
  kf(t, [
    [GONE + 0.2, X],
    [2.44, FAR, E.soft],
    [2.94, FAR],
    [BACK - 0.06, X, E.soft],
  ]);
const puff = (n, at, seed) =>
  Array.from({ length: n }, (_, i) => ({
    a: (i / n) * TAU + seed,
    at,
    far: i % 3 === 2 ? 0.35 : 0.85 + 0.16 * ((i * 5) % 4),
    size: 0.8 + 0.14 * ((i * 3) % 4),
  }));
const PUFFS = [...puff(18, GONE, 0.2), ...puff(18, BACK, 0.5)];
export default {
  build() {
    const set = new Set3('#7a5cff'),
      g = new Ghost('#7a5cff'),
      body = [...g.turn.children].filter((o) => o.visible);
    set.add(g.root);
    const felt = gloss('#463a78', { rough: 0.6, clear: 0.2 }),
      band = gloss('#8f6bff', { rough: 0.35 }),
      dark = gloss('#0d0b14', { rough: 0.08 }),
      hat = new THREE.Group(),
      shades = new THREE.Group();
    const crown = lathe(
      [
        [0.66, 0],
        [0.65, 0.2],
        [0.6, 0.48],
        [0.53, 0.62],
        [0.4, 0.66],
        [0.2, 0.6],
        [0, 0.56],
      ],
      felt,
    );
    const brim = lathe(
      [
        [0, 0],
        [0.7, -0.01],
        [0.95, -0.03],
        [1.1, 0.05],
        [1.13, 0.09],
        [1.1, 0.11],
        [0.94, 0.05],
        [0.7, 0.05],
        [0, 0.06],
      ],
      felt,
    );
    hat.add(brim, crown, cyl(0.672, 0.68, 0.15, band, 0, 0.11));
    for (const k of [-1, 1]) {
      const l = ball(0.27, dark, k * 0.32, 0, 0);
      l.scale.set(1.08, 0.86, 0.32);
      const leg = caps(0.035, 0.7, dark, k * 0.68, 0.06, -0.36);
      leg.rotation.set(Math.PI / 2, 0, k * 0.24);
      const shine = box(0.05, 0.2, 0.02, 0.01, gloss('#ffffff', { rough: 0.3, glow: 0.5 }), k * 0.32 - 0.09, 0.05, 0.088);
      shine.rotation.z = -0.5;
      shades.add(l, leg, shine);
    }
    shades.add(box(0.2, 0.06, 0.07, 0.03, dark, 0, 0.09, 0.02));
    g.turn.add(hat, shades);
    const smoke = PUFFS.map(() => ball(0.27, gloss('#ffffff', { rough: 0.85, clear: 0 })));
    set.add(...smoke);
    return { set, g, body, hat, shades, smoke };
  },
  update(s, t) {
    const gone = between(t, GONE, BACK);
    s.body.forEach((o) => {
      o.visible = true;
    });
    const path = (q) => {
      const duck = pulse(q, GONE - 0.32, GONE - 0.06, GONE, GONE + 0.12, E.soft),
        going = pulse(q, GONE + 0.2, GONE + 0.45, 2.3, 2.46, E.soft) - pulse(q, 2.92, 3.1, 3.5, BACK, E.soft),
        air = pulse(q, GONE, GONE + 0.2, BACK - 0.1, BACK, E.soft),
        look = pulse(q, 2.46, 2.54, 2.86, 2.94, E.soft) * Math.sin(TAU * cl((q - 2.46) / 0.46));
      return {
        x: walk(q),
        foot: -0.15 + air * (0.05 + 0.07 * Math.abs(Math.sin((Math.PI * (q - 1.86)) / 0.24))),
        scale: 1,
        turn: -0.12 + 0.05 * osc(q, 1) - 0.42 * going + 0.5 * look,
        tilt: 0.02 * osc(q, 1) + 0.1 * going,
        squash: 1 + 0.012 * osc(q, 2) - 0.16 * duck + 0.2 * ring(q - BACK, 2.3, 5) * (q > BACK ? 1 : 0),
        handR: mix([1.18, -0.4, 0.4], [0.62, 0.98, 0.72], pulse(q, 0.95, 1.2, GONE - 0.02, GONE + 0.1) + pulse(q, 4.02, 4.2, 4.42, 4.65)),
        handL: [-1.18, -0.4, 0.4],
        elbowR: [0.4, -0.2, 0.15],
      };
    };
    const p = act(s.g, t, (q) => path(q), {
      eye: 'open',
      open: blink(t, 0.6),
      mouth: between(t, BACK, 4.7) ? 'smirk' : 'smile',
      say: 0.6,
      blush: 1 + 0.8 * between(t, BACK, 4.6),
      brow: 0,
    });
    if (gone)
      s.body.forEach((o) => {
        o.visible = false;
      });
    const nudge = pulse(t, 1.12, 1.26, GONE, GONE + 0.1) + pulse(t, 4.14, 4.26, 4.42, 4.6),
      drop = 0.1 * dent(t - GONE, 2, 5) - 0.12 * ring(t - BACK, 2.4, 6);
    s.hat.position.set(0, 0.86 * p.squash - 0.05 * nudge - drop, 0.02);
    s.hat.rotation.set(0.1 + 0.1 * nudge, 0, -0.1 - 0.09 * nudge + 0.12 * ring(t - GONE, 2.2, 4) + 0.05 * osc(t, 2) * (gone ? 1 : 0));
    s.shades.position.set(0, 0.4 * p.squash - 1.5 * drop, 0.92 / Math.sqrt(p.squash));
    s.shades.rotation.set(-0.06, 0, 0.1 * ring(t - GONE, 2.6, 4));
    s.smoke.forEach((o, i) => {
      const k = PUFFS[i],
        a = (t - k.at + 0.05) / 0.72;
      if (a <= 0 || a >= 1) return put(o, 0, 0, 0, 0);
      const r = k.far * E.out(a);
      put(
        o,
        X + Math.cos(k.a) * r,
        1.12 + Math.sin(k.a) * r * 1.05 + 0.25 * a,
        0.75 + 0.3 * Math.sin(k.a * 3),
        k.size * (0.7 + 1.1 * E.out(a)) * (1 - E.in(a)) * cl(a * 9),
      );
    });
    return {
      cam: quake(t, BACK, 0.7),
      letters: letters(
        thud(t, BACK, 940, { k: 0.85, toss: 24 }),
        ...STEPS.map((a) => thud(t, a, 640 + walk(a) * 150, { k: 0.4, reach: 130 })),
      ),
    };
  },
};
