// The ghost balances on a gear. The gears start, it runs, they stop dead, it flies on.
import { Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, TAU, between, blink, cl, dent, hz, leap, letters, mix, osc, pulse, quake, ramp, ring, sp, thud } from '../motion.js';
import { gear, gloss, put } from '../props.js';

const X = px(800),
  Y = -0.2,
  START = 1.42,
  STOP = 2.9,
  FLY = [2.9, 3.34],
  BACK = [3.82, 4.28],
  TEETH = 17;
// the wheels: [x, y, radius, teeth, colour]; the first one drives the others
const WHEELS = [
  [X, Y, 1.2, 12, '#14d8b4'],
  [X - 1.93, Y + 0.42, 0.86, 8, '#ffc53d'],
  [X + 1.71, Y + 0.5, 0.62, 6, '#ff5d6c'],
];
const TOP = Y + 1.2,
  SIDE = [WHEELS[2][0], WHEELS[2][1] + 0.62];
// the first wheel in teeth: a little back, faster and faster, dead stop
const wheel = (t) =>
  sp(
    t,
    [
      [0, 0],
      [1.2, -0.35],
      [START, 0],
    ],
    3,
    0.8,
  ) +
  TEETH * ramp(t, START, STOP, (x) => x ** 2.1) +
  (t > STOP ? 0.42 * ring(t - STOP, 5, 9) : 0);
const speed = (t) => (wheel(t + 0.01) - wheel(t - 0.01)) / 0.02;
export default {
  build() {
    const set = new Set3('#14d8b4'),
      g = new Ghost('#14d8b4'),
      wheels = WHEELS.map(([, , r, n, color], i) => gear(r, n, gloss(color, { rough: 0.3 }), i ? 0.4 : 0.42, i ? 0.32 : 0.34));
    set.add(g.root, ...wheels);
    set.behind = wheels;
    return { set, g, wheels };
  },
  update(s, t) {
    const turn = (wheel(t) * TAU) / 12,
      jerk = quake(t, STOP, 1),
      step = 0.05 * dent(t - FLY[1], 2.4, 6);
    WHEELS.forEach(([x, y, , n], i) => {
      let a = turn;
      if (i) {
        const at = Math.atan2(y - Y, x - X),
          tooth = ((at - turn) * 12) / TAU;
        a = at + Math.PI - ((0.5 - tooth) * TAU) / n;
      } // a tooth of one falls between two of the other
      put(s.wheels[i], x, y - (i === 2 ? step : 0) - 0.04 * dent(t - BACK[1], 2.4, 6) * (i ? 0 : 1), -0.5);
      s.wheels[i].rotation.set(0, 0, a);
    });
    const path = (q) => {
      const v = q < STOP ? ramp(q, START, STOP, (x) => x ** 1.1) : 1 - ramp(q, STOP, STOP + 0.07), // how fast the wheel under the feet goes
        run = pulse(q, START, START + 0.2, STOP, STOP + 0.07),
        wide = pulse(q, STOP, STOP + 0.12, BACK[0] - 0.2, BACK[0] - 0.02), // the arms go out for the balance
        out = cl((q - FLY[0]) / (FLY[1] - FLY[0])),
        home = cl((q - BACK[0]) / (BACK[1] - BACK[0])),
        one = leap(q, ...FLY, { h: 0.44, crouch: 0.01, deep: 0, air: 0.12, hard: 0.3 }),
        two = leap(q, ...BACK, { h: 0.4, crouch: 0.2, deep: 0.14, air: 0.12, hard: 0.24 });
      const teeter = Math.exp(-3.2 * Math.max(0, q - FLY[1])) * (q > FLY[1] ? 1 : 0) * hz(q - FLY[1], 2.6),
        slip = -0.42 * v * run,
        arm = (k) =>
          mix(
            mix([k * 1.32, 0.12 + k * 0.12 * osc(q, 2, 0.2), 0.35], [k * 1.28, 0.3 + k * 0.5 * hz(q, 2.75), 0.55], run * cl(v * 3)),
            [k * 1.35, 0.55 + k * 0.45 * teeter, 0.35],
            wide,
          ),
        at = q < STOP ? X + slip : q < BACK[0] ? mix(X - 0.42, SIDE[0], out) : mix(SIDE[0], X, home),
        foot = q < STOP ? TOP - 0.1 * v * run : q < BACK[0] ? mix(TOP - 0.1, SIDE[1], out) : mix(SIDE[1], TOP, home);
      return {
        x: at,
        z: -0.3,
        foot: foot - 0.08 + one.up + two.up + 0.1 * run * v * Math.abs(hz(q, 5.5)),
        scale: 0.66,
        turn:
          mix(-0.1, 0.62, cl(pulse(q, 1.2, 1.4, STOP + 0.2, FLY[1] + 0.1))) -
          0.75 * pulse(q, BACK[0] - 0.2, BACK[0], BACK[1] - 0.1, BACK[1] + 0.15) +
          0.04 * osc(q, 1),
        tilt: 0.05 * osc(q, 2) * (1 - run) - 0.34 * v * run + 0.3 * teeter + 0.08 * ring(q - BACK[1], 1.6, 4),
        flip: q > FLY[0] && q < FLY[1] ? -TAU * E.soft(out) : 0,
        squash:
          one.squash + two.squash - 1 + 0.012 * osc(q, 2) + 0.05 * run * v * hz(q, 11) - 0.05 * pulse(q, 1.2, 1.35, START, START + 0.1),
        handR: arm(1),
        handL: arm(-1),
        elbowL: [-0.15, 0.08, 0],
        elbowR: [0.15, 0.08, 0],
      };
    };
    const fast = cl(speed(t) / 24),
      fear = between(t, STOP - 0.4, FLY[1] + 0.36),
      glad = t > BACK[1] - 0.05 && t < 4.72;
    act(
      s.g,
      t,
      path,
      {
        eye: glad ? 'happy' : 'open',
        eyeSize: fear ? 1.16 : 1,
        lookX: fast > 0.02 ? 0.7 : -0.2,
        lookY: between(t, 1.15, STOP) ? 0.8 : 0.2,
        open: blink(t, 0.7),
        mouth: fear ? (t > STOP ? 'o' : 'wavy') : 'open',
        say: glad ? 0.9 : fear ? 0.9 : 0.45,
        brow: fear ? -0.32 : between(t, START, STOP) ? 0.26 : undefined,
        browY: fear ? 0.04 : 0,
      },
      { waves: 3 },
    );
    const hum = 2.2 * fast * between(t, START, STOP);
    return {
      shadow: 0.5,
      cam: { ...jerk, y: jerk.y + 0.5 * hum * hz(t, 13) },
      letters: letters(thud(t, STOP, 640, { k: 0.35, reach: 700, toss: 26 }), thud(t, BACK[1], 800, { k: 0.5 }), (cx) => ({
        y: hum * hz(t, 11, cx / 300),
      })),
    };
  },
};
