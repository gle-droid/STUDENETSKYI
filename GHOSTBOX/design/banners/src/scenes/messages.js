// A message slips into the bin and the lid falls. The ghost dives after it and brings it back.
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
import { bubble, caps, cyl, gloss, group, lathe, mesh, put, torus } from '../props.js';

const X = px(985),
  B = px(585),
  SLIP = 1.3,
  SHUT = 1.74,
  JUMP = 2.12,
  IN = 2.5,
  OUT = 3.06,
  HOME = [3.74, 4.2],
  HELD = [B + 0.12, 2.02, 0.35];
export default {
  build() {
    const set = new Set3('#2f7bff'),
      g = new Ghost('#2f7bff'),
      bin = new THREE.Group(),
      steel = gloss('#39405c', { rough: 0.35 }),
      dark = gloss('#141726', { rough: 0.8, clear: 0 });
    bin.add(
      lathe(
        [
          [0.001, 0],
          [0.56, 0],
          [0.6, 0.05],
          [0.74, 1.02],
          [0.78, 1.05],
          [0.78, 1.11],
          [0.7, 1.11],
          [0.56, 0.1],
          [0.001, 0.08],
        ],
        steel,
      ),
    );
    for (let i = 0; i < 16; i++) {
      const a = (i / 16) * TAU,
        c = caps(0.03, 0.66, steel, Math.sin(a) * 0.68, 0.52, Math.cos(a) * 0.68);
      c.rotation.set(0.14 * Math.cos(a), 0, -0.14 * Math.sin(a));
      bin.add(c);
    }
    bin.add(cyl(0.58, 0.54, 0.02, dark, 0, 0.3, 0));
    const hinge = new THREE.Group(),
      lid = group(
        lathe(
          [
            [0.001, 0.12],
            [0.34, 0.11],
            [0.76, 0.05],
            [0.82, 0.0],
            [0.8, -0.03],
            [0.001, -0.02],
          ],
          steel,
        ),
        torus(0.12, 0.038, steel, 0, 0.17, 0),
      );
    hinge.position.set(-0.78, 1.13, 0);
    lid.position.x = 0.78;
    hinge.add(lid);
    bin.add(hinge);
    const b = bubble(1.75, 0.94, gloss('#2f7bff'), { lines: [0.92, 0.7, 0.45], tail: 1 }),
      junk = [0, 1, 2].map((i) => {
        const geo = new THREE.IcosahedronGeometry(0.17, 1),
          at = geo.attributes.position;
        for (let n = 0; n < at.count; n++) {
          const k = 1 + 0.2 * Math.sin(n * 12.9 + i * 4) * Math.sin(Math.round(at.getX(n) * 90) + Math.round(at.getY(n) * 70));
          at.setXYZ(n, at.getX(n) * k, at.getY(n) * k, at.getZ(n) * k);
        }
        geo.computeVertexNormals();
        return mesh(geo, gloss('#eef1fb', { rough: 0.75, clear: 0 }));
      });
    const floor = new THREE.Plane(new THREE.Vector3(0, 1, 0), 9);
    g.materials.forEach((m) => {
      m.clippingPlanes = [floor];
    });
    set.add(g.root, bin, b, ...junk);
    return { set, g, bin, hinge, b, junk, floor };
  },
  update(s, t) {
    const inside = between(t, SHUT - 0.02, OUT - 0.02),
      rummage = pulse(t, IN + 0.05, IN + 0.12, OUT - 0.14, OUT - 0.08, E.lin);
    // the bin
    const jolt = dent(t - SHUT, 3, 8) + 0.8 * dent(t - IN, 3, 8) - 0.9 * ring(t - OUT + 0.02, 2.6, 6),
      hops = 0.1 * rummage * Math.abs(hz(t, 5.5)),
      sag = SAG * (0.7 * dent(t - SHUT) + 0.6 * dent(t - IN) + 0.5 * dent(t - OUT, 2.6, 8));
    const sq = 1 - 0.13 * jolt - 0.1 * pulse(t, OUT - 0.14, OUT - 0.05, OUT - 0.03, OUT + 0.03) + 0.04 * rummage * hz(t, 11);
    s.bin.position.set(B, hops - sag, 0);
    s.bin.scale.set(1 / Math.sqrt(sq), sq, 1 / Math.sqrt(sq));
    s.bin.rotation.z = 0.09 * rummage * hz(t, 5.5, 0.25) + 0.05 * ring(t - SHUT, 3.5, 6);
    s.hinge.rotation.z =
      t < JUMP
        ? kf(t, [
            [SLIP + 0.24, 2.0],
            [SHUT, 0, E.in],
          ]) +
          0.3 * Math.abs(ring(t - SHUT, 4.5, 10)) * (t > SHUT ? 1 : 0)
        : kf(t, [
            [JUMP + 0.12, 0],
            [IN - 0.1, 2.15, E.back],
            [IN + 0.04, 1.9],
            [IN + 0.14, 0.5, E.in],
          ]) *
            (t < OUT - 0.1 ? 1 : 0) +
          rummage * 0.16 * hz(t, 11) +
          (t < OUT - 0.1
            ? 0
            : sp(
                t,
                [
                  [0, 0.5],
                  [OUT - 0.07, 2.0],
                ],
                2.8,
                0.42,
              )) +
          0.012 * osc(t, 2);
    // the message: slips out of the hand, comes back over the head
    const rise = E.out(cl((t - OUT) / 0.2)),
      carry = [B, mix(0.8, 2.22, rise) + 0.12 * ring(t - OUT - 0.18, 2, 5), 0.55],
      back = ramp(t, HOME[0] - 0.02, HOME[1] - 0.05),
      where =
        t < SLIP
          ? HELD
          : t < SHUT
            ? [
                mix(HELD[0], B - 0.02, ramp(t, SLIP, SLIP + 0.3)),
                HELD[1] - 0.05 * ramp(t, SLIP, SLIP + 0.08) - 9.5 * Math.max(0, t - SLIP - 0.08) ** 2,
                mix(HELD[2], 0, ramp(t, SLIP, SLIP + 0.28)),
              ]
            : mix(carry, HELD, back),
      fall = cl((t - SLIP) / 0.36);
    put(
      s.b,
      where[0],
      where[1] + 0.03 * osc(t, 2) * (t < SLIP || t > HOME[1] ? 1 : 0),
      where[2],
      inside ? 0 : t < SHUT ? 1 - 0.3 * E.in(fall) : mix(0.6, 1, rise),
    );
    s.b.rotation.set(
      0,
      0.1,
      t < SHUT
        ? -1.15 * E.fall(fall) + 0.02 * osc(t, 1)
        : 0.02 * osc(t, 1) * back + 0.12 * hz(t - OUT, 1.6) * pulse(t, OUT, OUT + 0.2, HOME[0], HOME[1]),
    );
    s.junk.forEach((o, i) => {
      const a = (t - IN - 0.12 - i * 0.11) / 0.85,
        k = [1, -1, 0.45][i];
      if (a <= 0 || a >= 1) return put(o, 0, 0, 0, 0);
      put(o, B + k * 2.3 * a, 1.0 + [1.55, 1.3, 1.75][i] * hop(a * 0.62) - 1.6 * a * a, 0.2 + 0.4 * a, 0.9);
      o.rotation.set(5 * a, 3 * a, -6 * a * k);
    });
    // the ghost
    const path = (q) => {
      const u = cl((q - JUMP) / (IN - JUMP)),
        h = cl((q - HOME[0]) / (HOME[1] - HOME[0])),
        one = leap(q, JUMP, IN, { h: 0.86, crouch: 0.22, deep: 0.17, hard: 0 }),
        two = leap(q, ...HOME, { h: 0.52, crouch: 0.2, deep: 0.1, hard: 0.2 }),
        gasp = pulse(q, SLIP + 0.1, SLIP + 0.18, 1.98, 2.08),
        idle = { foot: -0.14, scale: 1, x: X };
      if (q < IN)
        return {
          x: mix(X, B, u),
          foot: mix(-0.14, 0.62, u) + one.up + 0.13 * hop((q - SHUT) / 0.24),
          scale: mix(1, 0.56, E.in(u)),
          flip: 2.75 * E.soft(u),
          turn: -0.34 * (1 - u),
          tilt:
            0.02 * osc(q, 1) +
            0.14 * pulse(q, SLIP + 0.04, SLIP + 0.25, SHUT - 0.02, SHUT + 0.06) -
            0.1 * pulse(q, SHUT, SHUT + 0.08, 1.96, JUMP),
          squash: one.squash + 0.012 * osc(q, 2) + 0.13 * ring(q - SHUT, 2.4, 6),
          handR: mix([1.22, -0.32, 0.36], [1.04, 0.32, 0.88], gasp),
          elbowR: [0.24 * gasp + 0.02, -0.18, 0.12],
        };
      if (q < OUT - 0.02) return { x: B, foot: 0.12, scale: 0.5 };
      if (q < HOME[0]) {
        const v = E.out(cl((q - OUT) / 0.2));
        return {
          x: B,
          foot: mix(-0.55, 0.5, v) + 0.1 * ring(q - OUT - 0.15, 2, 5),
          scale: mix(0.54, 0.66, v),
          turn: 0.1 * hz(q - OUT, 1.6),
          tilt: 0.06 * hz(q - OUT, 1.6) * pulse(q, OUT + 0.1, OUT + 0.3, HOME[0] - 0.2, HOME[0]),
          squash: 1 + 0.18 * ring(q - OUT, 2.2, 5) - 0.12 * pulse(q, HOME[0] - 0.2, HOME[0] - 0.05, HOME[0] - 0.02, HOME[0] + 0.02),
        };
      }
      return {
        ...idle,
        x: mix(B, X, h),
        foot: mix(0.5, -0.14, h) + two.up,
        scale: mix(0.66, 1, E.soft(h)),
        turn: -0.34 * E.soft(h),
        tilt: -0.2 * Math.sin(Math.PI * h) + 0.02 * osc(q, 1),
        squash: two.squash + 0.012 * osc(q, 2),
        handR: mix([1.3, 0.75, 0.4], [1.22, -0.32, 0.36], ramp(q, HOME[1], HOME[1] + 0.3)),
        elbowR: [0.26 - 0.24 * ramp(q, HOME[1], HOME[1] + 0.3), -0.24, 0.12],
      };
    };
    s.floor.constant = between(t, OUT - 0.02, HOME[0] + 0.05) ? -0.95 : 9; // what is in the bin does not show through its wall
    s.g.root.visible = t < IN || t > OUT - 0.02;
    const joy = t > OUT && t < HOME[1] + 0.25,
      gasp = between(t, SLIP + 0.1, JUMP - 0.12),
      brave = between(t, JUMP - 0.12, IN),
      dive = ramp(t, JUMP - 0.16, JUMP),
      away = ramp(t, HOME[0], HOME[0] + 0.15);
    const grip = [s.b.position.x + 0.72, s.b.position.y - 0.3, s.b.position.z],
      reach = mix(grip, [B + 0.75, 1.55, 0.5], ramp(t, SLIP, SLIP + 0.2, E.out)),
      rest = [X - 1.14, 0.78, 0.7],
      up = [s.b.position.x, s.b.position.y - 0.24, s.b.position.z];
    act(
      s.g,
      t,
      (q, now) => {
        const r = path(q);
        if (!now || !s.g.root.visible) return r;
        // over the head with the message; then the left hand goes round it, and the right one lets it go
        if (t > OUT - 0.02) {
          const round = mix([up[0] - 0.62, up[1], up[2]], grip, away);
          return {
            ...r,
            grabL: [round[0], round[1], round[2] + 0.5 * Math.sin(Math.PI * away)],
            grabR: [up[0] + 0.62, up[1], up[2]],
            holdR: 1 - away,
            elbowL: mix([-0.3, -0.1, 0.1], [0, -0.14, 0.15], away),
            elbowR: mix([0.3, -0.1, 0.1], r.elbowR ?? [0.3, -0.1, 0.1], away),
          };
        }
        return {
          ...r,
          grabL: t < SLIP ? grip : t < SHUT ? reach : mix(reach, rest, ramp(t, SHUT, SHUT + 0.16)),
          holdL: 1 - dive,
          handL: [-0.75, 1.35, 0.5],
          handR: mix(r.handR, [0.75, 1.35, 0.5], dive),
          elbowL: mix([0, -0.14, 0.15], [-0.4, 0, 0.2], dive),
          elbowR: mix(r.elbowR, [0.4, 0, 0.2], dive),
        };
      },
      {
        eye: joy ? 'happy' : brave ? 'squint' : 'open',
        eyeSize: gasp ? 1.14 : 1,
        open: gasp ? 1 : blink(t, 0.7, 4.62),
        lookX: -0.9,
        lookY: gasp ? 0.9 : -0.2,
        mouth: gasp ? 'o' : joy ? 'open' : brave ? 'wavy' : 'smile',
        say: gasp ? (t > SHUT ? 1 : 0.4) : 0.95,
        brow: gasp ? -0.3 : undefined,
        browY: gasp ? 0.05 : 0,
      },
      { weight: t < IN || t > HOME[0] ? 1 : 0.5 },
    );
    const a = quake(t, SHUT, 0.8),
      b = quake(t, IN, 0.7),
      c = quake(t, HOME[1], 0.6);
    return {
      cam: { x: a.x + b.x + c.x, y: a.y + b.y + c.y, r: a.r + b.r + c.r },
      letters: letters(
        thud(t, SHUT, 585, { k: 0.8, toss: 34 }),
        thud(t, IN, 585, { k: 0.7 }),
        thud(t, OUT, 585, { k: 0.6, toss: 24 }),
        thud(t, HOME[1], 985, { k: 0.8 }),
      ),
    };
  },
};
