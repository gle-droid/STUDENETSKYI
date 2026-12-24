// The word turns into a wave and throws the ghost in its lifebuoy up into the air.
import { THREE, Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, TAU, between, blink, dent, hop, hz, letters, mix, osc, pulse, quake, ramp, ring, thud } from '../motion.js';
import { gloss, lathe, mesh, put } from '../props.js';

const C = 895,
  X = px(C),
  FROM = 1.3,
  SPEED = 980,
  WIDE = 185,
  CREST = 62,
  UP = FROM + (C + 330) / SPEED - 0.06,
  DOWN = UP + 0.78;
// the wave: its crest is at this px at the time t; how high the word is lifted at the place x
const crest = (t) => -330 + (t - FROM) * SPEED;
const swell = (t, x) =>
  t < FROM - 0.2 ? 0 : CREST * Math.exp(-(((x - crest(t)) / WIDE) ** 2)) - 0.3 * CREST * Math.exp(-(((x - crest(t) + 260) / 150) ** 2));
// the wave tips the lifebuoy; in the air it comes level again
const slope = (t) => (-0.32 * (swell(t, C - 60) - swell(t, C + 60))) / 40,
  lean = (t) => (t < UP ? slope(t) : slope(UP) * (1 - ramp(t, UP, UP + 0.3)));
const float = (t) => 0.05 * osc(t, 2),
  path = (t) =>
    t < UP
      ? swell(t, C) / 150
      : between(t, UP, DOWN)
        ? mix(swell(UP, C) / 150, 0, ramp(t, UP, DOWN, E.lin)) + 0.5 * hop((t - UP) / (DOWN - UP))
        : -0.3 * dent(t - DOWN, 1.7, 3.6) * (1 - ramp(t, 4.4, 4.9));
export default {
  build() {
    const set = new Set3('#ff3b4e'),
      g = new Ghost('#ff3b4e'),
      red = gloss('#ff3040', { rough: 0.3 }),
      white = gloss('#ffffff', { rough: 0.35 }),
      r = new THREE.Group();
    for (let i = 0; i < 8; i++) {
      const m = mesh(new THREE.TorusGeometry(1.24, 0.29, 32, 26, TAU / 8 + 0.012), i % 2 ? white : red);
      m.rotation.set(Math.PI / 2, 0, (i * TAU) / 8 + 0.38);
      r.add(m);
    }
    const drops = Array.from({ length: 12 }, () =>
      lathe(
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
        gloss('#8fdcff', { rough: 0.06 }),
      ),
    );
    set.add(g.root, r, ...drops);
    return { set, g, r, drops };
  },
  update(s, t) {
    const tip = (q) =>
        0.05 * osc(q, 2, 0.22) +
        lean(q) +
        0.3 * Math.sin(TAU * ramp(q, UP, DOWN, E.lin)) * between(q, UP, DOWN) +
        0.13 * ring(q - DOWN, 1.3, 2.6) * (1 - ramp(q, 4.4, 4.9)),
      y = path(t),
      tilt = tip(t),
      turn = TAU * E.soft(ramp(t, UP - 0.05, DOWN, E.lin)),
      hit = dent(t - DOWN, 2.6, 6),
      sq = 1 - 0.2 * hit;
    s.r.position.set(X, 0.42 + float(t) + y, 0);
    s.r.rotation.set(0.2 + 0.03 * osc(t, 2, 0.1) + 0.25 * hop((t - UP) / (DOWN - UP)), 0.1 * osc(t, 1) + turn, tilt * 1.15);
    s.r.scale.set(1 + 0.08 * hit, sq, 1 + 0.08 * hit);
    const fly = pulse(t, UP - 0.12, UP + 0.05, DOWN + 0.35, DOWN + 0.7),
      see = pulse(t, 1.16, 1.3, UP - 0.12, UP),
      wave = (q) =>
        hz(q < 2.5 ? q : q - 5, 1.6) *
        (q < 2.5 ? pulse(q, 0.1, 0.4, 0.95, 1.2, E.soft) : ramp(q, 3.7, 4.0, E.soft) * (1 - ramp(q, 4.7, 5, E.soft)));
    act(
      s.g,
      t,
      (q) => {
        const f = pulse(q, UP - 0.12, UP + 0.05, DOWN + 0.35, DOWN + 0.7),
          e = pulse(q, 1.16, 1.3, UP - 0.12, UP),
          w = wave(q);
        return {
          x: X,
          foot: 0.0 + float(q) * 1.1 + path(q),
          scale: 0.86,
          turn: -0.2 + 0.05 * osc(q, 1, 0.1) - 0.35 * e + TAU * E.soft(ramp(q, UP - 0.05, DOWN, E.lin)),
          tilt: tip(q),
          squash:
            1 -
            0.012 * osc(q, 2, 0.3) +
            0.12 * pulse(q, UP - 0.05, UP + 0.05, UP + 0.15, UP + 0.3) -
            0.06 * e -
            0.26 * dent(q - DOWN - 0.02, 2.4, 6),
          handR: mix(mix([1.4 + 0.16 * w, 0.84, 0.35], [1.24, 0.2, 0.7], e), [1.2, 1.08, 0.3], f),
          elbowR: [0.3, -0.3, 0.1],
          handL: mix([-1.22, -0.34, 0.72], [-1.2, 1.08, 0.3], f),
          elbowL: [-0.24, -0.1 * f + 0.05, 0.12],
        };
      },
      {
        eye: between(t, UP + 0.1, 3.75) ? 'happy' : 'open',
        eyeSize: 1 + 0.14 * see,
        open: blink(t, 0.72, 4.6),
        lookX: -0.5 - 0.7 * see,
        lookY: 0.4 * see,
        brow: see > 0.4 ? -0.3 : undefined,
        mouth: see > 0.4 ? 'o' : 'open',
        say: see > 0.4 ? 0.8 : mix(0.6, 1, fly),
      },
      { weight: 0.8 },
    );
    // the splash
    s.drops.forEach((o, i) => {
      const k = i - 5.5,
        a = (t - DOWN - 0.01 * (i % 3)) / (0.55 + 0.05 * (i % 4));
      if (a <= 0 || a >= 1) return put(o, 0, 0, 0, 0);
      const at = (q) => [
          X + Math.sign(k) * (1.1 + Math.abs(k) * 0.1) + k * 0.36 * q,
          0.15 + (0.75 + 0.35 * ((i * 7) % 4)) * 2.4 * q - 3.4 * q * q,
        ],
        [x, yy] = at(a),
        [x2, y2] = at(a + 0.01);
      put(o, x, yy, 0.7 + 0.1 * (i % 4), (0.75 + 0.18 * ((i * 5) % 4)) * (1 - 0.5 * a));
      o.rotation.z = Math.atan2(y2 - yy, x2 - x) + Math.PI / 2;
    });
    const calm = ramp(t, 0, 0.5) * (1 - ramp(t, 1.2, 1.5)); // at both ends of the film the letters are still
    return {
      cam: quake(t, DOWN, 0.8),
      letters: letters(
        (cx) => ({ y: -swell(t, cx) + 2.5 * calm * osc(t, 2, -cx / 1100), r: (0.0042 * (swell(t, cx - 30) - swell(t, cx + 30))) / 1.6 }),
        thud(t, DOWN, C, { k: 0.95, toss: 34, speed: 1500 }),
      ),
    };
  },
};
