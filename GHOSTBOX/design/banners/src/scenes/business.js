// The plug falls out, the ghost pulls the two ends together, and the current runs along the cable and through the word.
import { Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, TAU, between, blink, cl, dent, hop, hz, kf, leap, letters, mix, osc, pulse, quake, ring, thud } from '../motion.js';
import { ball, cable, caps, cyl, gloss, group, put, torus } from '../props.js';

const X = px(815),
  PULL = 1.44,
  SLIP = 2.12,
  JOIN = 2.56;
const gap = (t) =>
  t < PULL
    ? kf(t, [
        [1.2, 0],
        [PULL, 0.05, E.in],
      ])
    : t < JOIN
      ? kf(t, [
          [PULL, 0.05],
          [PULL + 0.12, 1.02, E.out],
          [1.68, 0.9, E.soft],
          [2.02, 0.3],
          [SLIP, 0.34],
          [SLIP + 0.1, 0.72, E.out],
          [JOIN - 0.14, 0.94, E.soft],
          [JOIN, 0, E.in],
        ])
      : 0;
export default {
  build() {
    const set = new Set3('#25d366'),
      g = new Ghost('#25d366'),
      metal = gloss('#d9dde8', { rough: 0.18, metal: 1 }),
      white = gloss('#ffffff', { rough: 0.3 }),
      green = gloss('#25d366', { rough: 0.28 }),
      dark = gloss('#12151c', { rough: 0.5 }),
      lay = (m) => {
        m.rotation.z = Math.PI / 2;
        return m;
      };
    const band = torus(0.27, 0.035, green, 0.12, 0, 0);
    band.rotation.y = Math.PI / 2;
    const plug = group(lay(cyl(0.27, 0.27, 0.44, white, 0.22, 0, 0)), lay(cyl(0.16, 0.25, 0.26, white, 0.55, 0, 0)), band);
    for (const k of [-1, 1]) plug.add(lay(cyl(0.042, 0.042, 0.34, metal, -0.15, k * 0.12, 0)));
    const lip = torus(0.31, 0.045, white, 0, 0, 0);
    lip.rotation.y = Math.PI / 2;
    const sock = group(
      lay(cyl(0.33, 0.33, 0.5, green, -0.25, 0, 0)),
      lay(cyl(0.3, 0.17, 0.28, green, -0.62, 0, 0)),
      lay(cyl(0.27, 0.27, 0.03, dark, 0.005, 0, 0)),
      lip,
    );
    const c1 = cable(green, 0.085, 90),
      c2 = cable(white, 0.085, 60),
      beads = Array.from({ length: 10 }, () => ball(0.14, gloss('#c9ffdd', { glow: 0.7 }))),
      rays = Array.from({ length: 11 }, () => caps(0.045, 0.26, gloss('#ffe24a', { glow: 0.7 })));
    set.add(g.root, plug, sock, c1, c2, ...beads, ...rays);
    return { set, g, plug, sock, c1, c2, beads, rays };
  },
  update(s, t) {
    const d = gap(t),
      z = 1.16,
      strain = pulse(t, 1.62, 1.78, JOIN - 0.02, JOIN),
      shake = strain * hz(t, 15) * 0.022,
      jolt = t > JOIN ? hz(t - JOIN, 14) * 0.035 * Math.exp(-5 * (t - JOIN)) : 0,
      y = 0.58 + 0.02 * osc(t, 2) + 0.05 * pulse(t, PULL, PULL + 0.1, 1.7, 1.9);
    const L = [X - d - 0.02, y + jolt + shake, z],
      R = [X + d + 0.02, y - jolt - shake, z];
    s.sock.position.set(...L);
    s.sock.rotation.set(0, 0, 0.12 * d);
    s.plug.position.set(...R);
    s.plug.rotation.set(0, 0, -0.1 * d);
    // the cables: loose at rest, tight when somebody pulls
    const tug = pulse(t, 1.2, PULL, PULL + 0.03, PULL + 0.2),
      whip = 0.32 * ring(t - PULL - 0.02, 2.2, 3.4),
      low = mix(0.26, 0.5, tug);
    s.c1.route([
      [L[0] - 0.7, L[1] - 0.03, z],
      [L[0] - 1.15, L[1] - 0.12, z - 0.05],
      [L[0] - 1.95, low + 0.03 * osc(t, 1) + whip * 0.7, 0.7],
      [-3.1, 0.4 + 0.12 * tug - whip * 0.5, 0.4],
      [-3.9, 1.0, 0.2],
      [-5.2, 1.35, 0],
    ]);
    s.c2.route([
      [R[0] + 0.62, R[1] - 0.02, z],
      [R[0] + 0.95, R[1] - 0.06, z - 0.05],
      [mix(R[0] + 0.95, 3.5, 0.5), low + 0.03 * osc(t, 1, 0.3) - whip * 0.5, 0.75],
      [3.5, 0.55 + 0.14 * tug + whip * 0.3, 0.5],
      [4.1, 1.15, 0.25],
      [5.0, 1.6, 0],
    ]);
    s.beads.forEach((b, i) => {
      const a = (t - JOIN - 0.04 - (i % 5) * 0.2) / 0.62;
      if (a <= 0 || a >= 1) return put(b, 0, 0, 0, 0);
      const q = (i < 5 ? s.c1 : s.c2).curve.getPointAt(E.lin(a));
      put(b, q.x, q.y, q.z, cl(a * 9) * cl((1 - a) * 9));
    });
    s.rays.forEach((r, i) => {
      const k = (t - JOIN) / 0.4,
        a = (i / 11) * TAU + 0.35;
      if (k < 0 || k >= 1) return put(r, 0, 0, 0, 0);
      const q = 0.5 + (i % 2 ? 1.15 : 0.85) * E.out(k);
      put(r, X + Math.cos(a) * q, y + Math.sin(a) * q, 1.35, (1 - k * k) * 1.15);
      r.rotation.z = a - Math.PI / 2;
    });
    const oops = between(t, PULL, 1.66),
      slip = between(t, SLIP, SLIP + 0.2),
      joy = between(t, JOIN, 4.3);
    act(
      s.g,
      t,
      (q, now) => {
        const j = leap(q, JOIN + 0.03, JOIN + 0.42, { h: 0.36, crouch: 0.01, deep: 0, air: 0.14, hard: 0.2 }),
          st = pulse(q, 1.62, 1.78, JOIN - 0.02, JOIN),
          dance = pulse(q, JOIN + 0.42, JOIN + 0.6, 4.05, 4.4);
        return {
          x: X + 0.05 * dance * hz(q - JOIN, 1.25),
          foot: -0.14 + j.up + 0.14 * hop((q - PULL) / 0.26),
          scale: 1,
          turn: 0.05 * osc(q, 1) + 0.12 * dance * hz(q - JOIN, 1.25),
          tilt: 0.015 * osc(q, 2) + 0.02 * st * hz(q, 7.5) + 0.07 * dance * hz(q - JOIN, 1.25),
          squash:
            j.squash +
            0.012 * osc(q, 2) -
            0.1 * st +
            0.12 * ring(q - PULL, 2.4, 6) -
            0.05 * pulse(q, SLIP + 0.1, JOIN - 0.1, JOIN - 0.04, JOIN) +
            0.03 * dance * hz(q - JOIN, 2.5),
          sway: 1 + 1.4 * pulse(q, JOIN, JOIN + 0.03, JOIN + 0.3, JOIN + 0.6),
          ...(now
            ? {
                grabL: [L[0] - 0.3, L[1] - 0.2, z + 0.1],
                grabR: [R[0] + 0.28, R[1] - 0.2, z + 0.1],
                elbowL: [-0.42, -0.12, 0.1],
                elbowR: [0.42, -0.12, 0.1],
              }
            : {}),
        };
      },
      {
        eye: joy ? (t < 3.9 ? 'star' : 'happy') : slip ? 'squint' : 'open',
        eyeSize: joy && t < 3.9 ? 1.12 + 0.1 * hz(t, 2.5) : oops ? 1.16 : 1,
        brow: strain > 0.4 ? 0.4 : oops ? -0.3 : undefined,
        lookX: oops ? 0.5 : 0,
        lookY: t < PULL - 0.2 || joy ? 0.1 : 0.9,
        open: blink(t, 0.7, 4.65),
        mouth: joy ? 'open' : oops ? 'o' : strain > 0.4 ? 'wavy' : 'smile',
        say: 0.95,
      },
    );
    // the letters light up as the current passes
    const lit = (cx) => {
        const a = (t - JOIN - 0.06 - Math.abs(cx - 815) / 1500) / 0.7;
        return a > 0 && a < 1 ? cl(a * 8) * (1 - E.in(a)) : 0;
      },
      shock = quake(t, JOIN, 1.3);
    return {
      cam: { ...shock, s: 1 + 0.03 * strain - 0.015 * dent(t - JOIN, 1.4, 5), at: [815, 400] },
      tint: (cx) => {
        const k = lit(cx);
        return k > 0.01 ? `rgb(${Math.round(255 - 218 * k)},${Math.round(255 - 44 * k)},${Math.round(255 - 153 * k)})` : undefined;
      },
      letters: letters(thud(t, PULL + 0.02, 815, { k: 0.25 }), thud(t, JOIN, 815, { k: 0.8, toss: 58, speed: 1500, far: 1100 })),
    };
  },
};
