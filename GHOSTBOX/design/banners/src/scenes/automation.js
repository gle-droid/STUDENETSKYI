// The phone answers by itself: a volley of messages, each one knocks the old one out. Then the ghost blows on the hot barrel.
import { Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, TAU, between, blink, cl, dent, letters, mix, osc, pulse, quake, ramp, sp, thud } from '../motion.js';
import { ball, box, bubble, gloss, group, put } from '../props.js';

const X = px(985),
  FROM = 1.52,
  EVERY = 0.2;
// where the messages hang: [x, y, z, width, text, blue]
const SLOTS = [
  [-3.42, 2.28, 0.1, 1.15, 'dots', 1],
  [-2.95, 0.98, 0.5, 1.5, [0.86, 0.5], 0],
  [-1.62, 1.95, 0.35, 1.45, [0.8, 0.55], 0],
  [-1.05, 0.72, 0.6, 1.0, 'dots', 1],
  [-0.12, 2.36, 0.2, 1.4, [0.86, 0.5], 1],
];
const shot = (i) => FROM + i * EVERY,
  HIT = 0.17,
  BLOW = 3.02,
  FLIP = 3.62;
const kick = (t) => SLOTS.reduce((s, _, i) => s + dent(t - shot(i), 3.4, 11), 0);
const phone = (t) => {
  const k = kick(t),
    aim = sp(
      t,
      [
        [0, 0],
        [1.22, 1],
        [FROM - 0.05, 0],
      ],
      3,
      0.6,
    ),
    puff = sp(
      t,
      [
        [0, 0],
        [2.68, 1],
        [FLIP, 0],
      ],
      2.4,
      0.62,
    ),
    pos = mix([X - 1.42, 1.12, 0.85], [X - 1.2, 0.4, 1.12], puff);
  return {
    at: [
      pos[0] + 0.16 * aim + 0.17 * k,
      pos[1] + 0.05 * aim + 0.02 * osc(t, 2) + 0.5 * pulse(t, FLIP, FLIP + 0.18, FLIP + 0.25, FLIP + 0.5, E.soft),
      pos[2],
    ],
    rot: [0.05, mix(-0.5, -0.32, puff), mix(0.14, -0.02, puff) + 0.1 * k - 0.1 * aim - TAU * ramp(t, FLIP, FLIP + 0.46, E.soft)],
    puff,
  };
};
export default {
  build() {
    const set = new Set3('#18bfff'),
      g = new Ghost('#18bfff'),
      make = ([, , , w, lines, blue]) =>
        bubble(w, 0.66, gloss(blue ? '#18bfff' : '#ffffff'), { tail: 1, lines, ink: blue ? '#ffffff' : '#18bfff' });
    const old = SLOTS.map(make),
      fresh = SLOTS.map(make),
      ph = group(
        box(0.86, 1.56, 0.13, 0.06, gloss('#1b1a26', { rough: 0.2 })),
        box(0.76, 1.42, 0.02, 0.01, gloss('#18bfff', { glow: 0.55, rough: 0.2 }), 0, 0, 0.066),
        ...[
          [-0.1, 0.42, 0.42],
          [0.08, 0.14, 0.46],
          [-0.14, -0.14, 0.34],
          [0.1, -0.42, 0.42],
        ].map(([x, y, w], i) => box(w, 0.18, 0.02, 0.009, gloss(i % 2 ? '#dff5ff' : '#ffffff', { rough: 0.4, glow: 0.35 }), x, y, 0.08)),
      ),
      smoke = Array.from({ length: 7 }, () => ball(0.15, gloss('#ffffff', { rough: 0.8, clear: 0 })));
    set.add(g.root, ph, ...old, ...fresh, ...smoke);
    return { set, g, old, fresh, ph, smoke };
  },
  update(s, t) {
    const ph = phone(t),
      k = kick(t);
    s.ph.position.set(...ph.at);
    s.ph.rotation.set(...ph.rot);
    SLOTS.forEach(([x, y, z], i) => {
      const a = t - shot(i),
        h = a - HIT,
        home = [x + 0.03 * osc(t, 1, i * 0.23), y + 0.05 * osc(t, 1, i * 0.31), z],
        turn = [0, 0.14, 0.05 * Math.sin(i * 2.4 + 1) + 0.02 * osc(t, 1, i * 0.17)];
      const o = s.old[i],
        q = Math.max(0, h);
      put(o, home[0] - 5.6 * q - 1.5 * q * q, home[1] + (i % 2 ? -0.6 : 1.5) * q - 3 * q * q, z + 0.3 * q, h < 1 ? 1 : 0);
      o.rotation.set(turn[0], turn[1] + 1.2 * q, turn[2] + (i % 2 ? 3.4 : -3.8) * q);
      const n = s.fresh[i],
        from = [phone(shot(i)).at[0] - 0.4, phone(shot(i)).at[1] + 0.25, 0.95];
      if (a <= 0) put(n, 0, 0, 0, 0);
      else {
        put(
          n,
          ...sp(t, [
            [0, from],
            [shot(i), home, 2.5, 0.58],
          ]),
          mix(0.35, 1, E.back(cl(a / 0.2))),
        );
        n.rotation.set(turn[0], turn[1], turn[2] + 0.9 * Math.exp(-6 * a) * Math.cos(TAU * 1.7 * a) * (i % 2 ? -1 : 1) * cl(a * 9));
      }
      for (const b of [o, n])
        b.dots?.forEach((d, j) => {
          d.position.y = 0.07 * Math.max(0, osc(t, 6, -j * 0.16));
        });
    });
    s.smoke.forEach((o, i) => {
      const a = (t - BLOW - 0.04 - i * 0.055) / 0.7;
      if (a <= 0 || a >= 1) return put(o, 0, 0, 0, 0);
      put(
        o,
        X - 1.1 - (1.0 + 0.13 * ((i * 3) % 4)) * E.out(a),
        1.2 + 0.5 * a + 0.16 * Math.sin(i * 2.3) * E.out(a),
        1.2 + 0.1 * (i % 3),
        (0.4 + 1.25 * E.out(a)) * (1 - E.in(a)) * (0.75 + 0.2 * (i % 3)),
      );
    });
    const blow = pulse(t, BLOW - 0.02, BLOW + 0.06, BLOW + 0.42, BLOW + 0.52, E.soft),
      breath = pulse(t, BLOW - 0.3, BLOW - 0.06, BLOW, BLOW + 0.2, E.soft),
      war = pulse(t, 1.22, 1.3, 2.62, 2.75);
    act(
      s.g,
      t,
      (q, now) => {
        const w = kick(q),
          a = sp(
            q,
            [
              [0, 0],
              [1.22, 1],
              [FROM - 0.05, 0],
            ],
            3,
            0.6,
          ),
          b = pulse(q, BLOW - 0.3, BLOW - 0.06, BLOW, BLOW + 0.2, E.soft),
          c = pulse(q, BLOW - 0.02, BLOW + 0.06, BLOW + 0.42, BLOW + 0.52, E.soft);
        return {
          x: X + 0.02 + 0.09 * w,
          foot: -0.14 + 0.24 * pulse(q, BLOW - 0.34, BLOW - 0.08, BLOW + 0.44, FLIP + 0.1, E.soft),
          scale: 1.02,
          turn: -0.42 + 0.05 * osc(q, 1),
          tilt: 0.03 - 0.1 * a - 0.05 * w - 0.06 * b + 0.12 * c,
          squash: 1 + 0.012 * osc(q, 2) - 0.03 * a - 0.045 * w + 0.05 * b - 0.03 * c,
          fat: 0.09 * b,
          handR: mix([1.2, -0.2, 0.42], [1.32, 0.42, 0.35], cl(pulse(q, 1.25, 1.5, 2.6, 2.9) * (0.75 + 0.3 * w))),
          elbowR: [0.3, -0.36, 0.1],
          ...(now ? { grabL: [ph.at[0] + 0.3, ph.at[1] - 0.6, ph.at[2] - 0.2], elbowL: [0, -0.3, 0.3] } : {}),
        };
      },
      {
        eye: breath > 0.4 || blow > 0.2 ? 'closed' : between(t, BLOW + 0.5, FLIP + 0.45) ? 'open' : 'open',
        eyeR: between(t, FLIP + 0.12, FLIP + 0.55) ? 'happy' : undefined,
        lid: between(t, BLOW + 0.48, 4.3) ? 0.34 : 0,
        brow: 0.14 + 0.24 * war,
        browY: 0.02,
        lookX: -1,
        lookY: 0.2,
        open: blink(t, 0.65, 4.5),
        mouth: blow > 0.1 ? 'o' : war > 0.5 ? 'open' : between(t, BLOW + 0.5, 4.3) ? 'smirk' : 'cat',
        say: blow > 0.1 ? 0.15 : 0.35 + 0.5 * cl(k),
        mouthX: -0.03,
      },
    );
    const cam = quake(t, shot(4) + 0.02, 0.35);
    return {
      cam: { ...cam, x: (cam.x ?? 0) + 5 * k },
      letters: letters(...SLOTS.map(([x], i) => thud(t, shot(i) + HIT, 640 + x * 150, { k: 0.45, reach: 170 }))),
    };
  },
};
