// The ghost in the funny glasses keeps a straight face for as long as it can.
import { THREE, Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, TAU, between, blink, cl, dent, hop, hz, kf, letters, mix, osc, pulse, quake, ramp, ring, thud, wrap } from '../motion.js';
import { ball, caps, extrude, gloss, lathe, put, rounded, torus } from '../props.js';

const X = px(895),
  BURST = 2.12,
  BACK = 3.72,
  HA = 0.21,
  SLAPS = [2.56, 2.98, 3.4]; // laughs from BURST until the glasses are BACK
// 0 = the hand is up, 1 = it is on the letters
const fist = (t) =>
  SLAPS.reduce(
    (m, a) =>
      Math.max(
        m,
        kf(t, [
          [a - 0.11, 0],
          [a, 1, E.in],
          [a + 0.07, 1],
          [a + 0.25, 0, E.soft],
        ]),
      ),
    0,
  );
const laughs = Array.from({ length: 7 }, (_, i) => BURST + 0.05 + i * HA);
export default {
  build() {
    const set = new Set3('#ffb31a'),
      g = new Ghost('#ffb31a');
    set.add(g.root);
    const blk = gloss('#1a1722', { rough: 0.5, clear: 0.25 }),
      nose = gloss('#ff9d8a', { rough: 0.4, clear: 0.5 }),
      m = new THREE.Group(),
      brows = [];
    for (const k of [-1, 1]) {
      const r = torus(0.255, 0.05, blk, k * 0.35, 0, 0);
      m.add(r);
      const b = extrude(
        rounded(
          [
            [-0.26, -0.07],
            [-0.2, 0.08],
            [0.2, 0.12],
            [0.27, -0.03],
          ].map(([x, y]) => [x * k, y]),
          0.06,
        ),
        0.08,
        0.03,
        blk,
      );
      b.position.set(k * 0.36, 0.4, 0.02);
      m.add(b);
      brows.push(b);
      const leg = caps(0.035, 0.85, blk, k * 0.72, 0.03, -0.38);
      leg.rotation.set(Math.PI / 2, 0, k * 0.26);
      m.add(leg);
    }
    const br = torus(0.12, 0.04, blk, 0, 0.0, 0.0);
    br.scale.y = 0.6;
    const n = ball(0.2, nose, 0, -0.18, 0.14);
    n.scale.set(0.95, 1.12, 1.05);
    const n2 = ball(0.13, nose, -0.12, -0.27, 0.12),
      n3 = ball(0.13, nose, 0.12, -0.27, 0.12);
    const mo = new THREE.Group();
    for (const k of [-1, 1]) {
      const a = ball(0.2, blk, k * 0.17, -0.42, 0.1);
      a.scale.set(1.25, 0.55, 0.55);
      a.rotation.z = -k * 0.32;
      const c = ball(0.13, blk, k * 0.38, -0.5, 0.06);
      c.scale.set(1.2, 0.5, 0.5);
      c.rotation.z = -k * 0.6;
      mo.add(a, c);
    }
    m.add(br, n, n2, n3, mo);
    g.turn.add(m);
    const tears = Array.from({ length: 8 }, () => {
      const o = lathe(
        [
          [0, -0.13],
          [0.07, -0.112],
          [0.118, -0.06],
          [0.128, 0],
          [0.112, 0.06],
          [0.074, 0.13],
          [0.034, 0.2],
          [0, 0.26],
        ],
        gloss('#7fd4ff', { rough: 0.08 }),
      );
      set.add(o);
      return o;
    });
    return { set, g, m, brows, mo, tears };
  },
  update(s, t) {
    const laugh = pulse(t, BURST, BURST + 0.08, BACK - 0.02, BACK + 0.02, E.lin),
      wig = between(t, 1.22, 1.62) ? hz(t - 1.22, 5) : 0;
    const path = (q) => {
      const hold = pulse(q, 1.55, 1.95, BURST - 0.05, BURST + 0.03),
        on = pulse(q, BURST, BURST + 0.08, BACK - 0.05, BACK + 0.05),
        ha = Math.abs(Math.sin((Math.PI * (q - BURST)) / HA)) * on,
        slap = SLAPS.reduce((m, a) => m + dent(q - a, 2.6, 9), 0);
      return {
        x: X - 0.05 * hold + 0.05 * on * hz(q, 1.2),
        foot: -0.17 + 0.15 * ha,
        scale: 1,
        turn: -0.2 + 0.03 * osc(q, 1) + 0.16 * on * hz(q - BURST, 1.2),
        tilt: 0.03 * osc(q, 1, 0.1) + 0.02 * hold * hz(q, 13) + 0.13 * on * hz(q - BURST, 1.2, 0.05) + 0.05 * dent(q - BACK, 2, 6),
        nod: -0.24 * on * (0.7 + 0.3 * hz(q, 2.4)) + 0.05 * hold,
        squash:
          1 +
          0.01 * osc(q, 2) -
          0.07 * hold +
          0.02 * hold * hz(q, 13) +
          0.2 * ring(q - BURST, 2.4, 5) +
          0.07 * ha -
          0.05 * slap -
          0.24 * dent(q - BACK, 2.5, 7),
        fat: 0.12 * hold,
        handR: mix(
          mix([1.24, -0.32, 0.36], [1.12, -0.5, 0.62], hold),
          [1.26 - 0.12 * fist(q), mix(0.72, -1.02, fist(q)), mix(0.5, 0.95, fist(q))],
          on,
        ),
        handL: mix(mix([-1.24, -0.32, 0.36], [-1.12, -0.5, 0.62], hold), [-0.62, -0.42 + 0.06 * ha, 1.02], on),
        elbowL: mix([-0.02, -0.14, 0.15], [-0.42, -0.25, 0.25], on),
        elbowR: mix([0.02, -0.14, 0.15], [0.3, -0.24, 0.12], on),
      };
    };
    const hold = pulse(t, 1.55, 1.95, BURST - 0.05, BURST + 0.03),
      fix = pulse(t, 4.02, 4.2, 4.36, 4.6, E.soft),
      ha = Math.abs(Math.sin((Math.PI * (t - BURST)) / HA)) * laugh,
      still = between(t, BACK, 4.6);
    const p = act(
      s.g,
      t,
      (q, now) => {
        const r = path(q);
        return now ? { ...r, handL: mix(r.handL, [-0.52, 0.1, 1.12], fix), elbowL: mix(r.elbowL, [-0.5, -0.3, 0.2], fix) } : r;
      },
      {
        eye: laugh ? (wrap(t - BURST, HA * 4) < HA * 2.6 ? 'happy' : 'squint') : 'open',
        open: still ? blink(t, 4.55) : blink(t, 0.72),
        eyeSize: mix(0.86, 1.02, hold),
        lookX: laugh ? 0 : between(t, 1.2, 1.62) ? 0.9 : hold > 0.3 ? 0.3 : between(t, BACK, 4.0) ? 0 : -0.5,
        mouth: laugh ? 'open' : hold > 0.25 ? 'wavy' : still && t < 4.4 ? 'flat' : 'smile',
        say: 0.6 + 0.4 * ha,
        mouthY: laugh ? 0.04 : 0.17,
        mouthW: 0.21,
        blush: 1 + 1.6 * hold + 1.2 * laugh,
      },
    );
    // the glasses: jump off with the first laugh, come back when nobody waits for them
    const off = cl((t - BURST) / (BACK - BURST)),
      away = t > BURST && t < BACK,
      sq = p.squash,
      jig = 0.32 * sq;
    s.m.visible = !away || off < 0.32 || off > 0.8;
    s.m.position.set(
      away ? 0.5 * Math.sin(Math.PI * off) : 0,
      jig + (away ? 7.2 * hop(off) : -0.07 * dent(t - BACK, 3, 7) - 0.06 * (1 - ramp(t, 4.1, 4.22)) * (t > BACK ? 1 : 0)),
      (0.94 / Math.sqrt(sq)) * (1 + 0.8 * p.fat) + (away ? 0.35 * Math.sin(Math.PI * off) : 0),
    );
    s.m.rotation.set(
      -0.06 - (away ? TAU * 2 * off : 0),
      away ? 0.8 * Math.sin(Math.PI * off) : 0,
      (away ? 1.2 * Math.sin(Math.PI * off) : 0) + (t > BACK ? 0.13 * (1 - ramp(t, 4.1, 4.24)) : 0) + 0.02 * hold * hz(t, 13, 0.3),
    );
    s.brows.forEach((b, i) => {
      b.position.y = 0.4 + 0.1 * cl(wig * (i ? 1 : -1), 0, 1) + 0.09 * hold + 0.12 * dent(t - BACK, 3, 7);
      b.rotation.z = (i ? -1 : 1) * 0.18 * hold;
    });
    s.mo.position.y = 0.012 * hz(t, 13) * hold;
    s.mo.scale.set(1 + 0.05 * hold, 1 + 0.12 * hold, 1);
    s.tears.forEach((o, i) => {
      const a = (t - BURST - 0.25 - i * 0.155) / 0.6,
        k = i % 2 ? 1 : -1;
      if (a <= 0 || a >= 1) return put(o, 0, 0, 0, 0);
      const at = (q) => [p.x + k * (0.62 + 1.7 * q), p.y + 0.52 + 1.0 * hop(q * 0.7) - 1.5 * q * q],
        [x, y] = at(a),
        [x2, y2] = at(a + 0.01);
      put(o, x, y, 0.85, 1.15 - 0.45 * a);
      o.rotation.z = Math.atan2(y2 - y, x2 - x) + Math.PI / 2;
    });
    const slap = SLAPS.map((a) => quake(t, a, 0.5)),
      end = quake(t, BACK, 0.7),
      all = [...slap, end];
    return {
      cam: { x: all.reduce((m, q) => m + q.x, 0), y: all.reduce((m, q) => m + q.y, 0), r: all.reduce((m, q) => m + q.r, 0) },
      letters: letters(
        ...laughs.map((a) => thud(t, a + HA * 0.9, 895, { k: 0.3, reach: 420 })),
        ...SLAPS.map((a) => thud(t, a, 1010, { k: 0.8, toss: 22 })),
        thud(t, BACK, 895, { k: 0.7 }),
      ),
    };
  },
};
