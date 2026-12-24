// A king knows how to take off a crown: up in the air, a turn under it, and back on the head without hands.
import { THREE, Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act, crown } from '../actor.js';
import { E, SAG, TAU, between, blink, cl, dent, hop, leap, letters, mix, osc, pulse, quake, ramp, ring, sp, thud } from '../motion.js';
import { ball, extrude, gloss, lathe, mesh, put, rounded } from '../props.js';

const X = px(880),
  K = 1.04,
  UP = 1.52,
  CATCH = 2.62,
  TURN = [1.72, 2.36];
const glint = (s) =>
  extrude(
    rounded(
      Array.from({ length: 8 }, (_, i) => {
        const a = (i * Math.PI) / 4,
          q = i % 2 ? s * 0.24 : s;
        return [Math.cos(a) * q, Math.sin(a) * q];
      }),
      s * 0.05,
    ),
    0.03,
    0.012,
    gloss('#ffffff', { glow: 0.6 }),
    3,
  );
export default {
  build() {
    const set = new Set3('#ffc21a'),
      g = new Ghost('#ffc21a');
    const gold = gloss('#ffc62b', { rough: 0.22, metal: 0.12, glow: 0.08 }),
      c = new THREE.Group(),
      n = 5,
      R = 0.64;
    c.add(
      lathe(
        [
          [R + 0.0, -0.02],
          [R + 0.05, 0],
          [R + 0.05, 0.12],
          [R + 0.0, 0.14],
          [R - 0.05, 0.12],
          [R - 0.05, 0],
          [R, -0.02],
        ],
        gold,
      ),
    );
    const g2 = new THREE.CylinderGeometry(R + 0.1, R, 0.62, 140, 14, true),
      pos = g2.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i),
        y = pos.getY(i),
        z = pos.getZ(i),
        a = Math.atan2(x, z),
        k = (y + 0.31) / 0.62,
        saw = Math.abs((((a / TAU) * n * 2 + 20) % 2) - 1);
      pos.setY(i, 0.08 + k * (0.18 + 0.5 * Math.pow(saw, 1.25)));
    }
    g2.computeVertexNormals();
    c.add(mesh(g2, gloss('#ffc62b', { rough: 0.22, metal: 0.12, glow: 0.08, side: THREE.DoubleSide })));
    for (let i = 0; i < n; i++) {
      const a = ((i + 0.5) / n) * TAU + Math.PI / n;
      const q = R + 0.12;
      c.add(
        ball(0.1, gloss('#ffffff', { rough: 0.2 }), Math.sin(a) * q, 0.82, Math.cos(a) * q),
        ball(
          0.095,
          gloss(['#ff3d6e', '#2aa8ff', '#7a4dff', '#25d366', '#ff3d6e'][i]),
          Math.sin(a) * (R + 0.04),
          0.26,
          Math.cos(a) * (R + 0.04),
        ),
      );
    }
    const gl = Array.from({ length: 6 }, () => glint(0.27));
    set.add(g.root, c, ...gl);
    return { set, g, c, gl };
  },
  update(s, t) {
    const path = (q) => {
      const j = leap(q, UP - 0.03, UP + 0.4, { h: 0.2, crouch: 0.32, deep: 0.2, air: 0.13, hard: 0.13 }),
        hit = dent(q - CATCH, 2.2, 5.5),
        wait = pulse(q, 2.2, 2.4, CATCH - 0.08, CATCH);
      return {
        x: X,
        foot: -1.02 + j.up - SAG * 0.7 * hit,
        scale: K,
        turn: -0.18 + 0.03 * osc(q, 1) + TAU * E.soft(ramp(q, ...TURN, E.lin)),
        tilt: 0.012 * osc(q, 1, 0.2) + 0.05 * ring(q - CATCH, 1.5, 3.5),
        nod: -0.12 * wait,
        squash: j.squash + 0.012 * osc(q, 2) + 0.05 * wait - 0.32 * hit,
        ...(() => {
          const open = pulse(q, UP - 0.1, UP + 0.04, 2.95, 3.15),
            proud = [
              sp(
                q,
                [
                  [0, 0],
                  [3.0, 1],
                ],
                3,
                0.5,
              ),
              sp(
                q,
                [
                  [0, 0],
                  [3.16, 1],
                ],
                3,
                0.5,
              ),
            ],
            hip = (side, k) => [side * 0.98, -0.5 + 0.0 * k, 0.62];
          return {
            handL: mix(hip(-1, proud[0]), [-1.3, 0.72, 0.4], open),
            handR: mix(hip(1, proud[1]), [1.3, 0.72, 0.4], pulse(q, UP - 0.1, UP + 0.04, 3.1, 3.3)),
            elbowL: mix([-0.46, 0.02, 0.05], [-0.25, -0.25, 0.1], open),
            elbowR: mix([0.46, 0.02, 0.05], [0.25, -0.25, 0.1], open),
          };
        })(),
      };
    };
    const air = between(t, UP, CATCH),
      a = cl((t - UP) / (CATCH - UP)),
      happy = between(t, CATCH + 0.12, 3.25),
      proud = between(t, 3.25, 4.55);
    const p = act(s.g, t, path, {
      eye: between(t, CATCH, CATCH + 0.12) ? 'squint' : happy ? 'happy' : 'open',
      lid: air ? 0 : proud ? 0.36 : 0.36 * (1 - pulse(t, 4.55, 4.7, 9, 10)) * 0 + (t < UP - 0.3 || t > 4.55 ? 0.3 : 0),
      lookY: air ? -1.5 : between(t, UP - 0.32, UP) ? -1.2 : 0,
      lookX: air ? 0 : -0.3,
      open: blink(t, 0.7, 4.3),
      mouth: air || happy ? 'open' : between(t, CATCH, CATCH + 0.12) ? 'wavy' : 'smirk',
      say: happy ? 0.9 : 0.5,
      faceY: 0.03,
    });
    // the crown: rests on the head, flies, turns over, is late to calm down
    const seat = crown(p, -0.27),
      from = (() => {
        const f = { ...path(UP), tilt: path(UP).tilt },
          h = 1.3 * f.squash * K;
        return [
          f.x - Math.sin(f.tilt) * (h + (1.28 * f.squash - 0.27) * K),
          f.foot + Math.cos(f.tilt) * (h + (1.28 * f.squash - 0.27) * K),
        ];
      })(),
      to = (() => {
        const f = path(CATCH),
          h = 1.3 * f.squash * K;
        return [f.x, f.foot + h + (1.28 * f.squash - 0.27) * K];
      })(),
      jig = 0.07 * Math.max(0, ring(t - CATCH - 0.05, 3.2, 6));
    s.c.position.set(...(air ? [mix(from[0], to[0], a), mix(from[1], to[1], a) + 1.42 * hop(a)] : [seat[0], seat[1] + jig]), 0);
    const sq = 1 - 0.22 * dent(t - CATCH, 3, 9);
    s.c.scale.set((K * 1.02) / Math.sqrt(sq), K * 1.02 * sq, (K * 1.02) / Math.sqrt(sq));
    s.c.rotation.set(0.1 + (air ? TAU * E.soft(a) : 0), -0.2 + (air ? TAU * 1.0 * a : 0), p.tilt + 0.1 * ring(t - CATCH, 3, 6));
    s.gl.forEach((o, i) => {
      const q = (t - CATCH - 0.12 - i * 0.17) / 0.5,
        at = [
          [-0.95, 0.62],
          [0.95, 0.5],
          [0.3, 0.98],
          [-0.62, 0.1],
          [0.72, 0.9],
          [-0.35, 0.92],
        ][i];
      put(o, s.c.position.x + at[0], s.c.position.y + at[1] * 0.85, 1.0, hop(q));
      o.rotation.z = q * 1.4;
    });
    // gold runs through the letters
    const shine = (cx) => {
      const k = cl(1 - Math.abs((cx - (-160 + (t - CATCH - 0.1) * 1050)) / 190));
      return k > 0.01 && t > CATCH ? `rgb(255,${Math.round(255 - 56 * k)},${Math.round(255 - 212 * k)})` : undefined;
    };
    return {
      cam: {
        ...quake(t, CATCH, 1.1),
        s: 1 - 0.2 * pulse(t, UP - 0.12, UP + 0.32, CATCH - 0.3, CATCH + 0.01) + 0.03 * dent(t - CATCH, 1.3, 5),
        at: [640, 594],
      },
      tint: shine,
      letters: letters(
        thud(t, CATCH, 520, { k: 0.95, reach: 420, toss: 46, speed: 1700 }),
        thud(t, UP + 0.37, 520, { k: 0.25, reach: 500 }),
      ),
    };
  },
};
