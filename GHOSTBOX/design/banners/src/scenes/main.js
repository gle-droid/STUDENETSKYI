// The ghost waves out of its box, hides, the box shakes, leaps with a full turn and lets it out again.
import { THREE, Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import {
  E,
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
  SAG,
  thud,
} from '../motion.js';
import { ball, box, extrude, gloss, group } from '../props.js';

// the ghost of the logo, printed on the box
function mark(h, x, y, z, color = '#ffffff', ink = '#5a36d6') {
  const w = h * 0.78,
    s = new THREE.Shape(),
    b = -h / 2;
  s.moveTo(-w / 2, b);
  s.lineTo(-w / 2, h / 2 - w / 2);
  s.absarc(0, h / 2 - w / 2, w / 2, Math.PI, 0, true);
  s.lineTo(w / 2, b);
  for (let i = 0; i < 3; i++) {
    const a = w / 2 - (i * w) / 3;
    s.quadraticCurveTo(a - w / 6, b + h * 0.2, a - w / 3, b);
  }
  const m = extrude(s, 0.012, 0, gloss(color, { rough: 0.45, clear: 0.4 })),
    e = gloss(ink, { rough: 0.4 }),
    g = group(m);
  for (const k of [-1, 1]) {
    const o = ball(h * 0.075, e, k * w * 0.2, h * 0.13, 0.012);
    o.scale.set(0.8, 1.15, 0.12);
    g.add(o);
  }
  g.position.set(x, y, z);
  return g;
}
const W = 2.62,
  H = 1.16,
  D = 1.9,
  X = px(915),
  OPEN = [1.95, 2.05, 2.05, 1.9],
  SHUT = -1.56;
const DOWN = 1.62,
  UP = 2.5,
  LAND = 3.02,
  POP = 3.05; // the ghost is in, the box leaves, the box lands, the ghost is out

export default {
  build() {
    const set = new Set3('#7a4dff'),
      g = new Ghost('#7a4dff'),
      b = new THREE.Group(),
      k = 0.07;
    set.add(g.root, b);
    const side = gloss('#8a63ff', { rough: 0.34 }),
      dark = gloss('#4326b0', { rough: 0.7, clear: 0.1 });
    b.add(
      box(W, H, k, 0.03, side, 0, H / 2, D / 2),
      box(W, H, k, 0.03, dark, 0, H / 2, -D / 2),
      box(k, H, D, 0.03, side, -W / 2, H / 2, 0),
      box(k, H, D, 0.03, side, W / 2, H / 2, 0),
      box(W, k, D, 0.03, dark, 0, k / 2, 0),
      mark(0.68, 0, H / 2, D / 2 + k / 2 + 0.012),
    );
    const back = mark(0.68, 0, H / 2, -D / 2 - k / 2 - 0.012);
    back.rotation.y = Math.PI;
    b.add(back);
    g.materials.forEach((m) => {
      m.clippingPlanes = [new THREE.Plane(new THREE.Vector3(0, 1, 0), -0.08)];
    });
    const flap = (len, wid, x, z, ry) => {
      const hinge = new THREE.Group(),
        f = new THREE.Group();
      hinge.position.set(x, H - 0.01, z);
      hinge.rotation.y = ry;
      f.add(box(len, wid, k * 0.8, 0.028, side, 0, wid / 2, 0));
      hinge.add(f);
      b.add(hinge);
      return f;
    };
    return {
      set,
      g,
      b,
      flaps: [
        flap(W - 0.02, 0.62, 0, D / 2, 0),
        flap(D - 0.04, 0.78, -W / 2, 0, -Math.PI / 2),
        flap(D - 0.04, 0.78, W / 2, 0, Math.PI / 2),
        flap(W - 0.02, 0.62, 0, -D / 2, Math.PI),
      ],
    };
  },
  update(s, t) {
    // the box: something moves in it, it crouches, leaps with a turn, lands on the letters
    const j = leap(t, UP, LAND, { h: 0.98, crouch: 0.3, deep: 0.3, air: 0.16, hard: 0.36 }),
      thump = 0.3 * dent(t - DOWN - 0.06, 3, 9),
      sq = j.squash - thump + 0.1 * ring(t - POP, 3, 7) + 0.006 * osc(t, 2);
    const rock = (at, k) => {
        const u = (t - at) / 0.26;
        return u > 0 && u < 1 ? k * Math.sin(Math.PI * u) : 0;
      },
      lean = rock(1.86, 0.11) + rock(2.08, -0.12),
      foot = j.up - SAG * (0.55 * dent(t - DOWN - 0.06) + 1.15 * dent(t - LAND));
    s.b.position.set(X + (lean > 0 ? -1 : 1) * (1 - Math.cos(lean)) * W * 0.5, foot + Math.abs(Math.sin(lean)) * W * 0.5, 0);
    s.b.scale.set(1 / Math.sqrt(sq), sq, 1 / Math.sqrt(sq));
    s.b.rotation.set(0, -0.2 + TAU * E.soft(ramp(t, UP - 0.04, LAND, E.lin)), lean + 0.07 * hop(j.u) * (j.u < 1 ? 1 : 0));
    s.flaps.forEach((f, i) => {
      const late = 0.035 * [2, 0, 1, 3][i],
        shut = DOWN - 0.06 + late;
      f.rotation.x =
        t < LAND
          ? kf(t, [
              [1.3, OPEN[i]],
              [1.42, OPEN[i] + 0.16, E.soft],
              [shut, SHUT, E.in],
            ]) +
            0.35 * Math.abs(ring(t - shut, 4, 11)) * (t > shut ? 1 : 0)
          : sp(t, [
              [LAND, SHUT],
              [LAND + 0.01 + late * 0.4, OPEN[i], 2.9, 0.3],
            ]) +
            0.02 * osc(t, 1, i * 0.2) * ramp(t, 4, 4.8);
    });
    // the ghost: looks at us, ducks, is thrown out
    const joy = pulse(t, POP, POP + 0.12, 3.85, 4.2),
      hail = cl(1 - ramp(t, 1.15, 1.35)) + ramp(t, 3.85, 4.25),
      wv =
        Math.sin(TAU * 1.6 * (t < 2 ? t : t - 5)) *
        (t < 2 ? pulse(t, 0.15, 0.4, 0.95, 1.25, E.soft) : ramp(t, 4.1, 4.4, E.soft) * (1 - ramp(t, 4.6, 5, E.soft)));
    s.g.root.visible = t < DOWN + 0.02 || t > POP - 0.03;
    act(
      s.g,
      t,
      (q) => {
        const u =
          q < 2
            ? kf(q, [
                [1.2, 1],
                [1.42, 1.13, E.soft],
                [DOWN, -0.6, E.in],
              ])
            : sp(q, [
                [POP - 0.03, -0.55],
                [POP, 1.1, 2.3, 0.5],
                [3.75, 1, 1.7, 0.7],
              ]);
        return {
          x: X - 0.03,
          foot: mix(0.12, 1.5, u) - 1.09 + 0.02 * osc(q, 2),
          scale: 0.84,
          turn: -0.22 + 0.05 * osc(q, 1) + 0.24 * Math.sin(TAU * 1.25 * (q - POP)) * pulse(q, 3.2, 3.4, 3.8, 4.2),
          tilt: 0.1 * Math.sin(TAU * 1.25 * (q - POP)) * pulse(q, 3.2, 3.4, 3.8, 4.2),
          squash: 1 + 0.02 * osc(q, 2, 0.1) + 0.12 * pulse(q, 1.2, 1.42, 1.5, 1.6) + 0.2 * ring(q - POP, 2, 4.5),
          handR: mix(
            mix([1.1, -0.2, 0.8], [1.36 + 0.17 * wv, 0.7 - Math.abs(wv) * 0.05, 0.45], hail),
            [1.16 + 0.12 * hz(q, 2.5), 1.12, 0.35],
            joy,
          ),
          elbowR: [0.3, -0.25, 0.1],
          handL: mix([-1.02, -0.32, 0.88], [-1.2 + 0.12 * hz(q, 2.5), 1.1, 0.35], joy),
          elbowL: [-0.26, -0.1, 0.1],
        };
      },
      {
        eye: joy > 0.5 ? 'happy' : 'open',
        open: blink(t, 0.75, 4.42),
        eyeSize: between(t, 1.2, DOWN) ? 1.08 : 1,
        lookX: -0.35 - 0.7 * pulse(t, 1.15, 1.25, 1.5, 1.6),
        lookY: 0.9 * pulse(t, 1.15, 1.25, 1.5, 1.6),
        mouth: between(t, 1.22, DOWN) ? 'o' : 'open',
        say: between(t, 1.22, DOWN) ? 0.5 : mix(0.46, 1, joy),
      },
    );
    const hit = quake(t, LAND, 1.15),
      k = 1 + 0.035 * dent(t - LAND, 1.4, 5);
    return {
      cam: { ...hit, s: k, at: [915, 440] },
      letters: letters(thud(t, DOWN + 0.06, 915, { k: 0.55 }), thud(t, LAND, 915, { k: 1.15, toss: 52 })),
    };
  },
};
