// Everything the ghost has in its hands and on its head goes into the air; one thing takes its time to come back.
import { Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { TAU, between, blink, cl, dent, hop, letters, mix, osc, pulse, quake, ramp, ring, sp, thud } from '../motion.js';
import { bolt, bubble, gloss, heart, put } from '../props.js';

const X = px(860),
  BEAT = 0.3,
  GO = 1.44,
  HEAD = 4.04; // a throw on every beat; the last one lands on the head
const at = (n) => GO + n * BEAT;
// what each hand does: [time of a throw or of a catch]
const HAND = [
  { side: -1, throws: [at(1), at(3), at(5)], catches: [at(2), at(4), at(6)] },
  { side: 1, throws: [at(2), at(4), at(6)], catches: [at(3), at(5), at(7)] },
];
const keys = HAND.map(({ throws, catches }) => {
  const y = [[0, 0]],
    x = [[0, 0]];
  [...throws.map((t) => [t, 1]), ...catches.map((t) => [t, 0])]
    .sort((a, b) => a[0] - b[0])
    .forEach(([t, out]) => {
      if (out) {
        y.push([t - 0.2, -0.2], [t - 0.07, t === at(6) ? 0.5 : 0.26]);
        x.push([t - 0.16, -0.24]);
      } else {
        y.push([t - 0.12, 0.08], [t - 0.01, -0.24]);
        x.push([t - 0.2, 0.1]);
      }
    });
  y.push([at(7) + 0.3, 0]);
  x.push([at(7) + 0.1, 0]);
  return { x, y };
});
const hand = (i, t) => {
  const s = HAND[i].side;
  return [X + s * (1.26 + sp(t, keys[i].x, 3.2, 0.6)), 0.98 + sp(t, keys[i].y, 3.4, 0.55) + 0.015 * osc(t, 2, 0.1), 0.72];
};
const path = (t) => {
  const land = dent(t - HEAD, 2.2, 6),
    beats = [0, 1, 2, 3, 4, 5].reduce((s, n) => s + 0.045 * ring(t - at(n) + 0.1, 3.3, 7), 0),
    up = pulse(t, at(6), at(6) + 0.15, HEAD - 0.1, HEAD, (x) => x);
  return {
    x:
      X +
      sp(
        t,
        [
          [0, 0],
          [at(0.7), -0.06],
          [at(1.7), 0.06],
          [at(2.7), -0.06],
          [at(3.7), 0.06],
          [at(4.7), -0.06],
          [at(5.7), 0.05],
          [at(7), 0],
        ],
        2.4,
      ),
    foot: -0.12,
    scale: 0.8,
    turn: 0.04 * osc(t, 1),
    nod: -0.05 - 0.1 * pulse(t, GO, GO + 0.2, HEAD - 0.05, HEAD),
    tilt: 0.02 * osc(t, 1, 0.2) + 0.25 * ring(t - at(6), 1.4, 4) * 0.3,
    squash:
      1 +
      0.012 * osc(t, 2) -
      0.15 * pulse(t, GO - 0.26, GO - 0.08, GO - 0.03, GO + 0.04) +
      0.16 * ring(t - GO, 2.4, 6) +
      beats +
      0.05 * up -
      0.3 * land,
  };
};
export default {
  build() {
    const set = new Set3('#a6e22e'),
      g = new Ghost('#a6e22e'),
      items = [bolt(0.47, gloss('#ffc21a')), heart(0.39, gloss('#ff3d77')), bubble(0.98, 0.68, gloss('#2aa8ff'), { lines: [0.85, 0.5] })];
    set.add(g.root, ...items);
    return { set, g, items };
  },
  update(s, t) {
    const head = (q) => {
      const p = path(q),
        k = p.scale,
        h = (1.3 * p.squash + 1.28 * p.squash) * k;
      return [p.x - Math.sin(p.tilt) * h, p.foot + Math.cos(p.tilt) * h + 0.29, 0.1];
    };
    const held = (i, up) => (q) => {
      const h = hand(i, q);
      return [h[0], h[1] + up, h[2]];
    };
    // where each thing is: [from, thrown at, to, caught at, how high]; to the right they fly higher and nearer to us, so two things never meet
    const plan = [
      [
        [held(0, 0.42), at(1), held(1, 0.42), at(3), 1.42],
        [held(1, 0.42), at(4), held(0, 0.42), at(6), 1.0],
      ],
      [
        [held(1, 0.36), at(2), held(0, 0.36), at(4), 1.0],
        [held(0, 0.36), at(5), held(1, 0.36), at(7), 1.42],
      ],
      [
        [head, at(0), held(0, 0.36), at(2), 0.62],
        [held(0, 0.36), at(3), held(1, 0.36), at(5), 1.42],
        [held(1, 0.36), at(6), head, HEAD, 2.9],
      ],
    ].map((throws) => {
      let where = throws[0][0](t),
        u = 0,
        n = 0;
      for (const [from, a, to, b, h] of throws) {
        if (t >= b) {
          where = to(t);
          n += 1;
        } else if (t > a) {
          u = (t - a) / (b - a);
          const p = from(a),
            q = to(b);
          where = [
            mix(p[0], q[0], u),
            mix(p[1], q[1], u) + h * hop(u),
            mix(p[2], q[2], u) + (q[0] > p[0] ? 0.5 : -0.35) * Math.sin(Math.PI * u),
          ];
        }
      }
      return { where, u, n };
    });
    const bob = osc(t, 2, 0.15),
      [a, b, c] = plan,
      hit = ring(t - HEAD, 2.6, 4.5);
    put(s.items[0], ...a.where);
    s.items[0].rotation.set(0, 0.25 * osc(t, 1), 0.06 * bob - TAU * (a.u + a.n) * (a.n ? -1 : 1));
    put(s.items[1], ...b.where);
    s.items[1].rotation.set(0, 0.25 * osc(t, 1, 0.3) + TAU * b.u, -0.06 * bob + 0.4 * Math.sin(TAU * b.u));
    put(s.items[2], ...c.where);
    s.items[2].rotation.set(0, 0.12, (c.n === 2 ? TAU * c.u * -1 : 0.5 * Math.sin(TAU * c.u)) + 0.03 * osc(t, 1, 0.4) + 0.34 * hit);
    s.items[2].visible = c.where[1] < 3.6;
    const busy = t > GO && t < HEAD,
      high = plan.reduce((m, q) => (q.u > 0 && q.where[1] > m.where[1] ? q : m), { where: [X, 0] }),
      wait = between(t, at(7) + 0.12, HEAD - 0.12),
      look = busy ? cl((high.where[0] - X) / 0.8, -1.2, 1.2) : 0;
    act(
      s.g,
      t,
      (q, now) => ({
        ...path(q),
        ...(now ? { grabL: hand(0, t), grabR: hand(1, t), elbowL: [-0.3, -0.3, 0.15], elbowR: [0.3, -0.3, 0.15] } : {}),
      }),
      {
        eye: between(t, HEAD, HEAD + 0.2) ? 'squint' : between(t, HEAD + 0.2, HEAD + 0.62) ? 'happy' : 'open',
        open: blink(t, 0.7, wait ? 3.78 : 9),
        eyeSize: wait ? 1.1 : 1,
        lookX: look,
        lookY: busy ? -1.5 : -0.4,
        mouth: wait ? 'o' : between(t, HEAD, HEAD + 0.2) ? 'wavy' : 'open',
        say: wait ? 0.2 : t > HEAD + 0.2 ? 1 - 0.45 * ramp(t, 4.6, 5) : 0.55,
        brow: wait ? -0.25 : undefined,
        faceY: -0.02,
      },
    );
    return {
      cam: {
        ...quake(t, HEAD, 0.8),
        s: 1 - 0.14 * pulse(t, GO - 0.1, GO + 0.4, HEAD - 0.28, HEAD + 0.01) + 0.02 * dent(t - HEAD, 1.3, 5),
        at: [640, 594],
      },
      letters: letters(
        thud(t, HEAD, 860, { k: 0.8, toss: 30 }),
        ...[0, 1, 2, 3, 4, 5].map((n) => thud(t, at(n), n % 2 ? 700 : 1020, { k: 0.2 })),
      ),
    };
  },
};
