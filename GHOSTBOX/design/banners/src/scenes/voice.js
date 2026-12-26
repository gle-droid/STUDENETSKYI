// The ghost takes a deep breath and screams into the microphone: the sound comes out as a jumping equalizer, the letters shake to the beat.
import { Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, between, blink, cl, dent, hz, letters, mix, osc, pulse, quake, sp, thud } from '../motion.js';
import { ball, cyl, gloss, group, put, torus } from '../props.js';

const X = px(985),
  BREATH = 1.02,
  BEATS = [1.5, 1.92, 2.34, 2.76, 3.18],
  LAST = 3.18,
  END = 3.75;
const COLORS = ['#ff4f8b', '#ff7a3d', '#ffc41f', '#46d369', '#19c3ff', '#6f7bff', '#b45cff'];
const REST = [0.24, 0.42, 0.3, 0.52, 0.34, 0.46, 0.26];
const loud = (t) => pulse(t, BEATS[0] - 0.05, BEATS[0] + 0.05, END - 0.1, END + 0.3, E.soft);
const beat = (t) => BEATS.reduce((s, b) => s + dent(t - b, 2.1, 6.5) * (b === LAST ? 1.35 : 1), 0);
export default {
  build() {
    const set = new Set3('#b45cff'),
      g = new Ghost('#b45cff'),
      mic = group(
        ball(0.27, gloss('#d9dce6', { rough: 0.35, metal: 0.55 }), 0, 0.34),
        torus(0.225, 0.05, gloss('#ffc41f', { rough: 0.2 }), 0, 0.17),
        cyl(0.18, 0.11, 0.78, gloss('#2b2440', { rough: 0.25 }), 0, -0.25),
        ball(0.11, gloss('#ffc41f', { rough: 0.2 }), 0, -0.65),
      ),
      bars = COLORS.map((c) => group(cyl(0.16, 0.16, 1, gloss(c, { rough: 0.22 })), ball(0.16, gloss(c, { rough: 0.22 })))),
      waves = Array.from({ length: BEATS.length }, () => torus(0.42, 0.055, gloss('#ffffff', { rough: 0.3, glow: 0.25 })));
    mic.children[1].rotation.x = Math.PI / 2;
    set.add(g.root, mic, ...bars, ...waves);
    return { set, g, mic, bars, waves };
  },
  update(s, t) {
    const l = loud(t),
      k = beat(t),
      breath = pulse(t, BREATH, BREATH + 0.36, BEATS[0] - 0.08, BEATS[0] + 0.03, E.soft),
      up = sp(
        t,
        [
          [0, 0],
          [BREATH - 0.05, 1],
          [END + 0.25, 0],
        ],
        2.4,
        0.62,
      );
    const shake = 0.02 * l * hz(t, 11);
    const at = mix([X - 1.02, 0.86, 1.25], [X - 1.12, 0.94, 1.3], up);
    s.mic.position.set(at[0] - 0.05 * k + shake, at[1] + 0.03 * osc(t, 2) + 0.03 * k, at[2]);
    s.mic.rotation.set(0.16, 0, mix(0.32, -0.5, up) + 0.07 * k);
    // the equalizer stands on the letters
    s.bars.forEach((b, i) => {
      const dance = 0.5 + 0.5 * hz(t, 2.38 + 0.31 * ((i * 3) % 4), i * 0.37),
        high = 0.55 + 1.15 * dance + 0.55 * Math.max(0, k) * (0.7 + 0.1 * ((i * 5) % 4)),
        h = Math.max(0.33, REST[i] + 0.1 * osc(t, 2, i * 0.19) + 0.05 + l * (high - REST[i]) - 0.12 * breath);
      put(b, px(150) + i * 0.52, -0.03, 0.35, 1);
      const [body, top] = b.children;
      body.scale.y = h - 0.16;
      body.position.y = (h - 0.16) / 2;
      top.position.y = h - 0.16;
    });
    s.waves.forEach((w, i) => {
      const a = (t - BEATS[i] - 0.02) / 0.62;
      if (a <= 0 || a >= 1) return put(w, 0, 0, 0, 0);
      put(w, X - 1.35 - 2.9 * E.out(a), 1.62 + 0.42 * E.out(a), 1.0, (0.35 + 1.5 * E.out(a)) * (1 - E.in(a)));
      w.rotation.set(0, 1.05, 0.12);
    });
    act(
      s.g,
      t,
      (q, now) => {
        const n = loud(q),
          b = beat(q),
          a = pulse(q, BREATH, BREATH + 0.36, BEATS[0] - 0.08, BEATS[0] + 0.03, E.soft);
        return {
          x: X + 0.02 * osc(q, 1) + 0.16 * a - 0.1 * n,
          foot: -0.14,
          scale: 1.04,
          turn: -0.12 * n - 0.16 + 0.04 * osc(q, 1),
          tilt: 0.02 * osc(q, 1) - 0.17 * a + 0.09 * n + 0.05 * b,
          nod: 0.03 - 0.12 * a,
          squash: 1 + 0.012 * osc(q, 2) + 0.12 * a - 0.09 * b,
          fat: 0.13 * a,
          handR: mix([1.12, -0.42, 0.45], [1.3, 0.62 + 0.18 * b, 0.35], cl(n)),
          elbowR: [0.3, -0.3, 0.1],
          ...(now ? { grabL: [s.mic.position.x + 0.05, s.mic.position.y - 0.22, s.mic.position.z - 0.1], elbowL: [-0.2, -0.4, 0.3] } : {}),
        };
      },
      {
        eye: l > 0.35 ? 'closed' : breath > 0.4 ? 'closed' : between(t, END + 0.1, 4.75) ? 'happy' : 'open',
        open: blink(t, 0.6),
        brow: 0.3 * l,
        browY: 0.05 * breath,
        lookX: -0.8,
        lookY: 0.1,
        mouth: breath > 0.3 ? 'o' : 'open',
        say: breath > 0.3 ? 0.3 : l > 0.1 ? 0.85 + 0.25 * cl(k) : 0.45,
        blush: 1 + 1.2 * l,
        faceX: -0.03,
      },
    );
    return {
      cam: { ...quake(t, LAST, 0.9), s: 1 + 0.018 * l * Math.max(0, k) },
      letters: letters(...BEATS.map((b) => thud(t, b, 380, { k: b === LAST ? 0.75 : 0.4, reach: 330, toss: b === LAST ? 26 : 12 }))),
    };
  },
};
