// The star is tossed like a child, caught and hugged so hard that hearts pop out.
import { Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, TAU, between, blink, cl, dent, hop, hz, letters, mix, osc, pulse, quake, ring, thud } from '../motion.js';
import { gloss, heart, put, star } from '../props.js';

const X = px(895),
  TOSS = 1.5,
  CATCH = 2.42,
  HUG = 2.6;
const HEARTS = Array.from({ length: 10 }, (_, i) => {
  const a = -0.25 + (i / 9) * (Math.PI + 0.5);
  return {
    a,
    far: 1.5 + 0.35 * ((i * 7) % 3),
    late: 0.03 * ((i * 5) % 4),
    size: 0.8 + 0.22 * ((i * 3) % 4),
    up: 0.35 + 0.2 * ((i * 11) % 3),
  };
});
export default {
  build() {
    const set = new Set3('#ff5c9a'),
      g = new Ghost('#ff5c9a'),
      st = star(0.74, gloss('#ffc41f', { rough: 0.2 }), 0.4),
      hs = HEARTS.map((_, i) => (i % 4 === 3 ? star(0.24, gloss('#ffc41f', { rough: 0.2 }), 0.3) : heart(0.23, gloss('#ff3d7a'))));
    set.add(g.root, st, ...hs);
    return { set, g, st, hs };
  },
  update(s, t) {
    const cuddle = (q) => pulse(q, HUG + 0.15, HUG + 0.4, 4.1, 4.6),
      rock = (q) => hz(q - HUG - 0.15, 0.95) * cuddle(q),
      air = between(t, TOSS, CATCH),
      u = cl((t - TOSS) / (CATCH - TOSS)),
      squeeze =
        0.5 * pulse(t, HUG - 0.1, HUG, HUG + 0.12, HUG + 0.3) +
        0.3 * cuddle(t) * Math.max(0, hz(t - HUG, 1.9)) +
        0.6 * dent(t - CATCH, 2.6, 8);
    const path = (q) => {
      const low = pulse(q, TOSS - 0.3, TOSS - 0.09, TOSS - 0.05, TOSS + 0.03),
        hit = dent(q - CATCH, 2.2, 6),
        sway = rock(q),
        tip = pulse(q, TOSS + 0.1, TOSS + 0.25, CATCH - 0.12, CATCH);
      return {
        x: X + 0.1 * sway + 0.02 * osc(q, 1),
        foot: -0.14 + 0.16 * hop((q - TOSS + 0.02) / 0.3),
        scale: 1.04,
        turn: 0.03 * osc(q, 1) + 0.12 * sway,
        tilt: 0.02 * osc(q, 1) + 0.15 * sway,
        nod: 0.06 - 0.2 * tip - 0.06 * pulse(q, HUG, HUG + 0.2, 4.1, 4.5),
        squash: 1 + 0.012 * osc(q, 2) - 0.17 * low + 0.15 * ring(q - TOSS, 2.2, 5) + 0.04 * tip - 0.28 * hit,
      };
    };
    const p = path(t),
      c = Math.cos(p.tilt),
      q = Math.sin(p.tilt),
      arm = 0.71 * p.squash,
      base = [p.x - q * arm, p.foot + arm * c, 1.12],
      from = (() => {
        const f = path(TOSS);
        return [f.x, f.foot + 0.71 * f.squash + 0.12];
      })(),
      to = (() => {
        const f = path(CATCH);
        return [f.x, f.foot + 0.71 * f.squash];
      })();
    s.st.position.set(
      ...(air
        ? [mix(from[0], to[0], u), mix(from[1], to[1], u) + 2.4 * hop(u), 1.12]
        : [base[0], base[1] + 0.12 * pulse(t, TOSS - 0.1, TOSS, TOSS, TOSS + 0.01, E.in), base[2]]),
    );
    s.st.rotation.set(
      0.04,
      0.05 * osc(t, 1) + (air ? 0.5 * Math.sin(TAU * u) : 0),
      p.tilt * 1.2 + 0.02 - (air ? TAU * 1.2 * E.soft(u) : 0),
    );
    s.st.scale.set(1 - 0.16 * squeeze, 1 + 0.08 * squeeze, 1 + 0.05 * squeeze);
    const open = pulse(t, TOSS - 0.02, TOSS + 0.12, CATCH - 0.06, CATCH + 0.05),
      glad = between(t, CATCH + 0.02, 4.3),
      hug = [
        [-0.5 + 0.1 * squeeze, -0.58, 1.28],
        [0.5 - 0.1 * squeeze, -0.58, 1.28],
      ],
      out = [
        [-1.12, 0.72, 0.75],
        [1.12, 0.72, 0.75],
      ];
    act(
      s.g,
      t,
      (z, now) => {
        const r = path(z);
        return now
          ? {
              ...r,
              handL: mix(hug[0], out[0], open),
              handR: mix(hug[1], out[1], open),
              elbowL: mix([-0.62, -0.1, 0.32], [-0.3, -0.35, 0.25], open),
              elbowR: mix([0.62, -0.1, 0.32], [0.3, -0.35, 0.25], open),
            }
          : r;
      },
      {
        eye: air ? 'open' : glad ? 'happy' : 'heart',
        eyeSize: air ? 1.12 : 1.06 + 0.1 * squeeze,
        open: air ? 1 : blink(t, 0.72),
        lookY: -1.6,
        mouth: 'open',
        say: air ? 0.45 : glad ? 0.6 + 0.4 * squeeze : 0.55,
        blush: 1.5 + (glad ? 0.8 : 0),
        faceY: -0.16,
      },
    );
    s.hs.forEach((h, i) => {
      const k = HEARTS[i],
        a = (t - HUG - k.late) / 1.35;
      if (a <= 0 || a >= 1) return put(h, 0, 0, 0, 0);
      const r = 0.55 + k.far * E.out(cl(a * 1.6));
      put(
        h,
        X + Math.cos(k.a) * r + 0.1 * hz(a, 1.4, i * 0.3),
        1.15 + Math.sin(k.a) * r * 0.86 + k.up * a,
        i % 2 ? 0.9 : -0.7,
        k.size * E.back(cl(a * 5)) * (1 - E.in(cl((a - 0.62) / 0.38))),
      );
      h.rotation.set(0, 0.7 * hz(a, 1.1, i * 0.2), -Math.cos(k.a) * 0.45 + 0.2 * hz(a, 1.3, i * 0.4));
    });
    const sway = rock(t);
    return {
      cam: {
        ...quake(t, CATCH, 0.9),
        s: 1 - 0.21 * pulse(t, TOSS - 0.12, TOSS + 0.3, CATCH - 0.28, CATCH + 0.01) + 0.03 * dent(t - CATCH, 1.3, 5),
        at: [640, 594],
      },
      letters: letters(thud(t, CATCH, 895, { k: 0.95, toss: 30 }), thud(t, HUG, 895, { k: 0.2, toss: 16 }), (cx) => ({
        r: 0.035 * sway,
        y: -5 * Math.abs(sway) * Math.exp(-(((cx - 895) / 600) ** 2)),
      })),
    };
  },
};
