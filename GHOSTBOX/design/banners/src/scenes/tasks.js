// The ghost presses the button, the hand runs round the dial, the letters count along. Time is up: done!
import { THREE, Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import {
  E,
  SAG,
  TAU,
  between,
  blink,
  cl,
  dent,
  hop,
  hz,
  kf,
  leap,
  letters,
  mix,
  osc,
  pulse,
  quake,
  ramp,
  ring,
  sp,
  thud,
} from '../motion.js';
import { ball, caps, cyl, extrude, gloss, put, rounded, torus } from '../props.js';

const X = px(970),
  W = px(560),
  PRESS = 1.62,
  DONE = 2.86,
  AWAY = 4.02;
const run = (t) => (t < PRESS ? 0 : t < DONE ? ramp(t, PRESS, DONE, (x) => (x < 0.5 ? 2 * x * x : 1 - 2 * (1 - x) * (1 - x))) : 1); // how much of the turn the hand has done
export default {
  build() {
    const set = new Set3('#1fe0c0'),
      g = new Ghost('#1fe0c0');
    const mint = gloss('#1fe0c0', { rough: 0.25 }),
      white = gloss('#ffffff', { rough: 0.5, clear: 0.4, glow: 0.22 }),
      ink = gloss('#1b1830', { rough: 0.5 }),
      red = gloss('#ff3d57', { rough: 0.25 }),
      w = new THREE.Group(),
      R = 1.02;
    const rim = cyl(R, R, 0.42, mint);
    rim.rotation.x = Math.PI / 2;
    const tor = torus(R - 0.02, 0.1, mint, 0, 0, 0.21),
      dial = cyl(R - 0.1, R - 0.1, 0.04, white, 0, 0, 0.22);
    dial.rotation.x = Math.PI / 2;
    w.add(rim, tor, dial);
    for (let i = 0; i < 12; i++) {
      const a = (i / 12) * TAU,
        c = caps(i % 3 ? 0.02 : 0.034, i % 3 ? 0.07 : 0.13, ink, Math.sin(a) * 0.75, Math.cos(a) * 0.75, 0.25);
      c.rotation.z = -a;
      w.add(c);
    }
    const crown = new THREE.Group();
    crown.add(cyl(0.1, 0.1, 0.22, mint, 0, R + 0.1, 0), cyl(0.21, 0.21, 0.2, red, 0, R + 0.28, 0));
    w.add(crown);
    const side = new THREE.Group();
    side.add(cyl(0.075, 0.075, 0.2, mint, 0, R + 0.08, 0), cyl(0.13, 0.13, 0.12, mint, 0, R + 0.2, 0));
    side.rotation.z = -0.72;
    w.add(side);
    const hand = new THREE.Group();
    hand.add(caps(0.042, 0.72, red, 0, 0.27, 0), ball(0.1, red));
    hand.position.z = 0.3;
    w.add(hand);
    const check = extrude(
      rounded(
        [
          [-0.62, 0.06],
          [-0.4, 0.28],
          [-0.14, 0.02],
          [0.44, 0.6],
          [0.66, 0.38],
          [-0.14, -0.42],
        ],
        0.07,
      ),
      0.2,
      0.05,
      gloss('#25d366', { rough: 0.22, glow: 0.05 }),
      8,
    );
    set.add(g.root, w, check);
    return { set, g, w, hand, crown, check };
  },
  update(s, t) {
    const push = pulse(t, PRESS - 0.03, PRESS, PRESS + 0.1, PRESS + 0.22),
      p = run(t),
      alarm = pulse(t, DONE, DONE + 0.04, DONE + 0.45, DONE + 0.62),
      sq = 1 - 0.13 * dent(t - PRESS, 2.8, 8) + 0.1 * ring(t - DONE, 3, 5) - 0.12 * dent(t - DONE - 0.62, 2.8, 8),
      up = 0.16 * alarm * Math.abs(hz(t - DONE, 3.2)),
      land = DONE + 0.62;
    s.w.position.set(W, 1.2 * sq + up + 0.012 * osc(t, 2) - SAG * (0.5 * dent(t - PRESS) + 0.6 * dent(t - land)), 0);
    s.w.rotation.set(0, 0.22, 0.11 * alarm * hz(t - DONE, 13));
    s.w.scale.set(1.04 / Math.sqrt(sq), 1.04 * sq, 1.04);
    s.crown.position.y = -0.14 * push;
    s.hand.rotation.z = -TAU * p + 0.14 * ring(t - DONE, 4, 7);
    // the tick jumps out of the dial
    const big =
      t < AWAY - 0.1
        ? sp(t, [
            [0, 0],
            [DONE + 0.03, 1.12, 2.3, 0.4],
          ])
        : kf(t, [
            [AWAY - 0.1, 1.12],
            [AWAY, 1.24, E.soft],
            [AWAY + 0.2, 0, E.in],
          ]);
    put(s.check, W - 0.02, 1.16 + up + 0.03 * hz(t, 0.8), 0.5 + 0.1 * cl(big), Math.max(0, big));
    s.check.rotation.set(0, 0.22 + 0.3 * ring(t - DONE, 1.6, 3), 0.25 * (1 - cl(big)) - 0.05 + 0.1 * ring(t - DONE, 2, 3));
    const tip = [-Math.sin(TAU * p) * -1, Math.cos(TAU * p)],
      glad = between(t, DONE, 4.4),
      count = between(t, PRESS + 0.1, DONE),
      rest = [W + 1.12, 1.02, 0.42],
      button = [W + 0.12, 2.66 - 0.12 * push, 0.3];
    act(
      s.g,
      t,
      (q, now) => {
        const j = leap(q, DONE + 0.05, DONE + 0.55, { h: 0.42, crouch: 0.16, deep: 0.12, air: 0.14, hard: 0.24 }),
          r2 = leap(q, 1.36, PRESS, { h: 0.2, crouch: 0.16, deep: 0.13, air: 0.08, hard: 0.13 }),
          up2 = pulse(q, 1.32, PRESS - 0.05, PRESS + 0.12, PRESS + 0.4),
          beat = cl((q - PRESS) / 0.3) * (q < DONE ? 1 : 0),
          joy = pulse(q, DONE + 0.03, DONE + 0.15, 3.85, 4.2);
        const r = {
          x: X - 0.26 * up2 + 0.03 * osc(q, 1),
          foot: -0.14 + j.up + r2.up,
          scale: 1,
          turn: -0.32 + 0.2 * joy + 0.03 * osc(q, 1),
          tilt: 0.02 + 0.16 * up2 + 0.03 * beat * Math.sin(TAU * run(q)) + 0.07 * joy * hz(q - DONE, 1.4),
          squash: j.squash + r2.squash - 1 + 0.012 * osc(q, 2),
          handR: mix([1.24, -0.3, 0.36], [1.24, 0.98 + 0.1 * hz(q, 2.8), 0.4], joy),
          elbowR: [0.24, -0.24, 0.12],
          handL: [-1.22, 0.98 + 0.1 * hz(q, 2.8, 0.4), 0.4],
          elbowL: [-0.24, -0.24, 0.12],
        };
        if (!now) return r;
        // the left hand is on the watch, then on the button, then in the air
        return { ...r, grabL: mix(rest, button, up2), holdL: 1 - joy, elbowL: mix([0, mix(-0.2, 0.15, up2), 0.2], r.elbowL, joy) };
      },
      {
        eye: glad ? 'happy' : 'open',
        open: blink(t, 0.7, 4.65),
        eyeSize: count ? 1.08 : 1,
        lookX: count ? -0.8 + 0.5 * tip[0] : -0.8,
        lookY: count ? -0.9 * tip[1] : between(t, 1.2, PRESS) ? -1.2 : -0.1,
        brow: count ? 0.2 : undefined,
        mouth: glad ? 'open' : count ? 'cat' : between(t, 1.25, PRESS) ? 'o' : 'smile',
        say: glad ? 1 : 0.3,
      },
    );
    // the word is a row of ticks: every letter jumps when the hand has done its share
    const tick = (cx) => {
        const a = (t - (PRESS + (DONE - PRESS) * (0.12 + 0.8 * Math.sqrt(cl((cx - 60) / 1160))))) / 0.26,
          k = hop(a);
        return { y: -30 * k, sy: 1 + 0.07 * k, sx: 1 - 0.03 * k };
      },
      ding = quake(t, DONE, 0.8);
    return {
      cam: ding,
      letters: letters(
        tick,
        thud(t, PRESS, 560, { k: 0.5 }),
        thud(t, DONE + 0.04, 560, { k: 0.3, toss: 44, speed: 2600 }),
        thud(t, DONE + 0.55, 970, { k: 0.5 }),
      ),
    };
  },
};
