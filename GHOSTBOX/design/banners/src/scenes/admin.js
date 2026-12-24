// From the top of the chart back to its beginning, and every column throws the ghost up to the next one.
import { THREE, Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, TAU, between, blink, cl, dent, hop, hz, letters, mix, osc, pulse, quake, ring, sp, thud } from '../motion.js';
import { box, gloss } from '../props.js';

const HIGH = [0.34, 0.6, 0.86, 1.12, 1.4],
  COLORS = ['#1fb8ff', '#1fe0c0', '#7be23c', '#b6f02c', '#ffd21f'],
  LOW = 0.17,
  S = 0.54,
  at = (i) => px(254 + i * 170),
  BACK = [1.46, 2.12];
// the way up: lands on a column, it goes down under the weight, shoots up and throws
const LAND = [BACK[1], 2.52, 2.9, 3.28, 3.72],
  THROW = LAND.map((t) => t + 0.12);
const tall = (i, t) => {
  const drop = 1.5 + (4 - i) * 0.09;
  return sp(t, [
    [0, HIGH[i]],
    [drop, LOW, 3.4, 0.6],
    [LAND[i], LOW * 0.6, 6, 0.7],
    [THROW[i] - 0.05, HIGH[i], i === 4 ? 2.1 : 2.8, 0.4],
  ]);
};
export default {
  build() {
    const set = new Set3('#b6f02c'),
      g = new Ghost('#b6f02c'),
      bars = COLORS.map((c) => {
        const b = new THREE.Group();
        b.add(box(0.98, 1, 0.92, 0.1, gloss(c, { rough: 0.28 }), 0, 0.5, 0));
        return b;
      });
    set.add(g.root, ...bars);
    return { set, g, bars };
  },
  update(s, t) {
    s.bars.forEach((b, i) => {
      const h = Math.max(0.06, tall(i, t)),
        w = 1 + 0.1 * dent(t - LAND[i], 3, 9);
      b.position.set(at(i), 0, -0.1);
      b.scale.set(w, h, w);
    });
    const path = (q) => {
      let x = at(4),
        foot = tall(4, q),
        sq = 1,
        dir = 0,
        u = 0,
        fly = 0,
        flip = 0;
      const hop1 = (a, b, i, j, h) => {
        u = cl((q - a) / (b - a));
        fly = E.soft(cl(Math.min(q - a, b - q) / 0.08));
        dir = Math.sign(j - i);
        x = mix(at(i), at(j), u);
        foot = mix(tall(i, a), tall(j, b), u) + h * hop(u);
      };
      if (q >= BACK[0] && q < BACK[1]) {
        hop1(...BACK, 4, 0, 0.42);
        flip = TAU * E.soft(u);
      } else if (q >= BACK[1])
        for (let i = 0; i < 5; i++) {
          if (q >= LAND[i] && (i === 4 || q < THROW[i])) {
            x = at(i);
            foot = tall(i, q);
          } else if (i < 4 && q >= THROW[i] && q < LAND[i + 1]) hop1(THROW[i], LAND[i + 1], i, i + 1, [0.5, 0.48, 0.44, 0.46][i]);
        }
      const crouch = 0.18 * pulse(q, BACK[0] - 0.26, BACK[0] - 0.06, BACK[0] - 0.02, BACK[0] + 0.05),
        give = LAND.reduce((m, a) => m + dent(q - a, 2.6, 8), 0),
        joy = pulse(q, LAND[4] + 0.1, LAND[4] + 0.25, 4.45, 4.75);
      sq = 1 + 0.012 * osc(q, 2) - crouch - 0.26 * give + 0.13 * fly * Math.cos(Math.PI * u) ** 2 + 0.1 * ring(q - THROW[4], 2, 5);
      return {
        x,
        foot: foot - 0.06,
        z: 0.05,
        scale: S,
        flip,
        squash: sq,
        turn: dir * 0.5 * fly - 0.08 + 0.05 * osc(q, 1),
        tilt: fly ? -dir * 0.12 * Math.sin(Math.PI * u) * (flip ? 0 : 1) : 0.08 * joy * hz(q, 2.2),
        handR: mix([1.22, -0.2, 0.4], [1.28, 0.95, 0.3], Math.max(joy, fly * 0.85)),
        handL: mix([-1.22, -0.2, 0.4], [-1.28, 0.95, 0.3], Math.max(joy, fly * 0.85)),
        elbowL: [-0.24, -0.16, 0.1],
        elbowR: [0.24, -0.16, 0.1],
      };
    };
    const joy = between(t, LAND[4], 4.62),
      down = between(t, 1.18, BACK[0]);
    act(s.g, t, path, {
      eye: joy ? 'happy' : 'open',
      open: blink(t, 0.7, 4.75),
      eyeSize: 1.06,
      lookX: t > BACK[1] && t < LAND[4] ? 1 : down || (t < BACK[1] && t > BACK[0]) ? -1 : 0,
      lookY: down ? 0.8 : 0,
      mouth: down ? 'o' : 'open',
      say: joy ? 1 : down ? 0.3 : 0.6,
      brow: t > BACK[1] && t < LAND[4] ? 0.26 : undefined,
    });
    return {
      cam: quake(t, LAND[4], 0.7),
      letters: letters(...LAND.map((a, i) => thud(t, a, 254 + i * 170, { k: i ? 0.5 : 0.75, reach: 170, toss: i === 4 ? 44 : 0 }))),
    };
  },
};
