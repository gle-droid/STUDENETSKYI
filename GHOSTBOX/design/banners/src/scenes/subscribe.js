// A deep breath, and the whole word is blown to the left.
import { THREE, Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, TAU, between, blink, cl, hz, letters, mix, osc, pulse, ring, sp } from '../motion.js';
import { box, cyl, gloss, lathe, mesh, put, torus } from '../props.js';

const X = px(985),
  BREATH = 1.2,
  YELL = 1.86,
  END = 3.24,
  EVERY = 0.23,
  WAVES = 6;
const loud = (t) => pulse(t, YELL, YELL + 0.07, END - 0.16, END + 0.04, E.lin),
  beat = (t) => loud(t) * (0.8 + 0.2 * Math.cos((TAU * (t - YELL)) / EVERY));
export default {
  build() {
    const set = new Set3('#2aabee'),
      g = new Ghost('#2aabee');
    const w = gloss('#ffffff', { rough: 0.3 }),
      b = gloss('#2aabee', { rough: 0.25 }),
      d = gloss('#0b4f78', { rough: 0.6 }),
      m = new THREE.Group();
    const horn = lathe(
      [
        [0.17, 0],
        [0.2, 0.35],
        [0.33, 0.75],
        [0.62, 1.12],
        [0.7, 1.16],
        [0.7, 1.22],
        [0.6, 1.2],
        [0.3, 0.8],
        [0.12, 0.4],
        [0.001, 0.38],
      ],
      gloss('#ffffff', { rough: 0.3, side: THREE.DoubleSide }),
    );
    horn.rotation.z = Math.PI / 2;
    const rim = torus(0.67, 0.065, b, -1.19, 0, 0);
    rim.rotation.y = Math.PI / 2;
    const back = cyl(0.23, 0.2, 0.34, b, 0.12, 0, 0);
    back.rotation.z = Math.PI / 2;
    const grip = box(0.17, 0.52, 0.17, 0.07, b, -0.1, -0.36, 0);
    grip.rotation.z = 0.16;
    const deep = cyl(0.3, 0.12, 0.02, d, -0.75, 0, 0);
    deep.rotation.z = Math.PI / 2;
    m.add(horn, rim, back, grip, deep);
    const waves = Array.from({ length: WAVES }, (_, i) => {
      const a = mesh(new THREE.TorusGeometry(1, 0.05, 14, 56, 1.3), i % 2 ? w : b);
      a.geometry.rotateZ(Math.PI - 0.65);
      return a;
    });
    set.add(g.root, m, ...waves);
    return { set, g, m, waves };
  },
  update(s, t) {
    const v = beat(t),
      sh = loud(t) * hz(t, 15) * 0.022,
      inhale = pulse(t, BREATH, YELL - 0.12, YELL - 0.04, YELL + 0.04, E.soft),
      lift = sp(
        t,
        [
          [0, 0],
          [BREATH + 0.08, 0.35],
          [YELL - 0.03, 1, 3.4, 0.5],
          [END + 0.05, 0],
        ],
        2.6,
        0.55,
      ),
      m = [X - 1.1 - 0.12 * v + 0.2 * inhale, 1.02 + 0.16 * lift + sh + 0.012 * osc(t, 2), 0.95];
    s.m.position.set(...m);
    s.m.rotation.set(0, -0.28, mix(0.02, -0.2, lift) + 0.05 * v + sh);
    s.m.scale.setScalar(0.94 + 0.12 * v);
    s.waves.forEach((o, i) => {
      const a = (t - YELL - 0.03 - i * EVERY) / 0.62;
      if (a <= 0 || a >= 1) return put(o, 0, 0, 0, 0);
      const r = 0.35 + 3.4 * a ** 0.85,
        arc = mix(1.3, 0.85, a);
      o.geometry.dispose();
      o.geometry = new THREE.TorusGeometry(r, 0.14 * (1 - a) ** 0.75 * cl(a * 5) + 0.004, 14, 56, arc).rotateZ(Math.PI - arc / 2);
      put(o, m[0] - 0.95, m[1] + 0.2, 0.75);
      o.rotation.set(0, 0.2, -0.17);
    });
    act(
      s.g,
      t,
      (q, now) => {
        const b = beat(q),
          l = loud(q),
          i = pulse(q, BREATH, YELL - 0.12, YELL - 0.04, YELL + 0.04, E.soft),
          pant = pulse(q, END + 0.05, END + 0.2, 4.2, 4.7),
          tremor = l * hz(q, 15) * 0.012;
        const r = {
          x: X + 0.1 * i + 0.12 * b - 0.05 * ring(q - END, 1.8, 5),
          foot: -0.14,
          scale: 1,
          turn: -0.44 + 0.04 * osc(q, 1) - 0.06 * l + 0.22 * pulse(q, END + 0.3, END + 0.5, 4.2, 4.6),
          tilt: -0.02 - 0.16 * i + 0.13 * l + tremor + 0.1 * ring(q - END, 1.4, 4) * -1,
          nod: -0.06 * i,
          fat: 0.17 * i - 0.05 * l,
          squash: 1 + 0.012 * osc(q, 2) + 0.07 * i - 0.06 * b + 0.13 * ring(q - YELL, 2.4, 6) + 0.035 * pant * hz(q, 1.9),
          dragX: 0.16 * b,
          handR: mix(
            mix([1.24, -0.3, 0.36], [1.2, 0.12, 0.5], i),
            [1.32, 0.72, 0.35],
            Math.max(l, 0.9 * pulse(q, END + 0.45, END + 0.62, 4.2, 4.5)),
          ),
          elbowR: [0.26, -0.26, 0.1],
        };
        return now ? { ...r, grabL: [m[0] - 0.02, m[1] - 0.5, 1.02], elbowL: [-0.05, -0.2, 0.2] } : r;
      },
      {
        eye: loud(t) > 0.4 ? 'squint' : inhale > 0.35 ? 'closed' : between(t, END + 0.35, 4.55) ? 'happy' : 'open',
        open: blink(t, 0.7),
        lookX: -0.9,
        brow: inhale > 0.35 || loud(t) > 0.4 ? 0.36 : undefined,
        mouth: loud(t) > 0.4 ? 'open' : inhale > 0.35 ? 'o' : between(t, END, 4.6) ? 'open' : 'smile',
        say: loud(t) > 0.4 ? 0.9 + 0.1 * v : inhale > 0.35 ? 0.2 : 0.55,
        blush: 1 + loud(t) + 0.6 * pulse(t, END, END + 0.1, 4.2, 4.8),
      },
    );
    // the nearer to the horn, the harder a letter is hit; when the wind drops they swing back
    const wind =
        t < END
          ? sp(
              t,
              [
                [0, 0],
                [YELL + 0.03, 1],
              ],
              2.4,
              0.6,
            )
          : sp(
              t,
              [
                [0, 1],
                [END, 0],
              ],
              2.1,
              0.32,
            ),
      blow = (cx, i) => {
        const k = 0.35 + 0.65 * Math.exp(-(((cx - 520) / 480) ** 2)),
          shiver = loud(t) * k;
        return {
          x: -20 * wind * k,
          y: 5 * shiver * Math.sin(t * 88 + cx) - 6 * wind * k,
          r: -0.1 * wind * k + 0.025 * shiver * Math.sin(t * 79 + i * 2),
          sx: 1 - 0.03 * wind * k,
        };
      };
    return {
      cam: { x: -5 * loud(t) + 2.6 * loud(t) * hz(t, 9), y: 2.4 * loud(t) * hz(t, 12, 0.3), s: 1 + 0.02 * inhale, at: [700, 420] },
      letters: letters(blow),
    };
  },
};
