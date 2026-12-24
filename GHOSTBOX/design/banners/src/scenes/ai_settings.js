// Click by click up to the maximum and a bit further: the knob comes off. It has to be put back.
import { THREE, Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, TAU, between, blink, cl, dent, hz, kf, letters, mix, osc, pulse, quake, ramp, ring, sp, thud } from '../motion.js';
import { ball, box, caps, cyl, gloss } from '../props.js';

const X = px(985),
  B = px(466),
  REST = 0.42,
  CLICKS = [
    [1.24, 0.54],
    [1.48, 0.66],
    [1.68, 0.76],
    [1.85, 0.86],
    [2.0, 0.95],
    [2.14, 1.03],
  ],
  MAX = 2.16,
  OFF = 3.02,
  PUT = 3.84;
const level = (t) =>
  t < PUT
    ? sp(t, [[0, REST], ...CLICKS], 5, 0.5)
    : sp(
        t,
        [
          [0, 0],
          [PUT + 0.02, REST],
        ],
        3,
        0.55,
      );
const RAMP = ['#35e0c8', '#9be22e', '#ffc53d', '#ff7a1a', '#ff2f5e'].map((c) => new THREE.Color(c)),
  DARK = new THREE.Color('#3a3154');
export default {
  build() {
    const set = new Set3('#b14dff'),
      g = new Ghost('#b14dff'),
      v = gloss('#b14dff', { rough: 0.25 }),
      panel = new THREE.Group(),
      knob = new THREE.Group();
    panel.add(box(2.7, 2.15, 0.5, 0.16, gloss('#211b33', { rough: 0.32 }), 0, 1.1, 0));
    const pin = cyl(0.13, 0.13, 0.3, gloss('#d9dde8', { rough: 0.2, metal: 1 }), 0, 1.12, 0.3),
      well = cyl(0.6, 0.6, 0.02, gloss('#120e1f', { rough: 0.7 }), 0, 1.12, 0.255);
    pin.rotation.x = well.rotation.x = Math.PI / 2;
    panel.add(pin, well);
    const k = cyl(0.56, 0.62, 0.34, v, 0, 0, 0.17),
      top = cyl(0.46, 0.46, 0.06, gloss('#d79bff', { rough: 0.3 }), 0, 0, 0.36);
    k.rotation.x = top.rotation.x = Math.PI / 2;
    knob.add(k, top, caps(0.05, 0.24, gloss('#ffffff', { rough: 0.35 }), 0, 0.3, 0.39));
    for (let i = 0; i < 20; i++) {
      const a = (i / 20) * TAU,
        r = caps(0.035, 0.2, v, Math.cos(a) * 0.6, Math.sin(a) * 0.6, 0.17);
      r.rotation.x = Math.PI / 2;
      knob.add(r);
    }
    const leds = Array.from({ length: 13 }, (_, i) => {
      const a = (225 - (i / 12) * 270) * (Math.PI / 180),
        o = ball(
          0.072,
          new THREE.MeshPhysicalMaterial({ color: 0x3a3154, roughness: 0.3, clearcoat: 1 }),
          Math.cos(a) * 0.93,
          1.12 + Math.sin(a) * 0.93,
          0.28,
        );
      panel.add(o);
      return o;
    });
    set.add(g.root, panel, knob);
    return { set, g, panel, knob, leds };
  },
  update(s, t) {
    const k = level(t),
      mad = pulse(t, MAX, MAX + 0.12, OFF, OFF + 0.06),
      sh = mad * hz(t, 12),
      off = pulse(t, OFF, OFF + 0.12, PUT - 0.13, PUT, E.io),
      tick = CLICKS.reduce((m, [a]) => m + dent(t - a, 4, 14), 0),
      sq = 1 + 0.05 * mad * hz(t, 6) - 0.1 * dent(t - PUT, 2.8, 7) + 0.09 * ring(t - OFF, 2.6, 6);
    s.panel.position.set(B + 0.03 * sh, 0.09 * mad * Math.abs(hz(t, 6)) + 0.1 * Math.max(0, ring(t - OFF, 2.6, 6)), 0);
    s.panel.rotation.set(0, 0.2, 0.022 * sh + 0.03 * ring(t - PUT, 3, 6));
    s.panel.scale.set(1 / Math.sqrt(sq), sq, 1);
    // the knob sits on the panel or in the hand
    const seat = new THREE.Vector3(0, 1.12, 0.26).applyEuler(s.panel.rotation).multiply(s.panel.scale).add(s.panel.position),
      away = [B + 1.72 + 0.03 * osc(t, 3), 1.3 + 0.32 * pulse(t, OFF, OFF + 0.2, OFF + 0.25, OFF + 0.5, E.soft), 0.95],
      a = t < OFF ? k : mix(1.03, REST, ramp(t, PUT + 0.16, 4.55, E.soft)),
      spin = ((135 - 270 * (t < OFF ? k : mix(1.03, REST, ramp(t, OFF, PUT)))) * Math.PI) / 180;
    s.knob.position.set(...mix([seat.x, seat.y, seat.z], away, off));
    s.knob.rotation.set(0, 0.2 + 0.25 * off, spin + 0.5 * off * Math.sin(3 * (t - OFF)));
    s.knob.scale.setScalar(1 + 0.05 * tick);
    s.leds.forEach((o, i) => {
      const lit = (t < OFF + 0.02 || t > PUT) && i / 12 <= k + 0.012 && !(mad > 0.5 && hz(t, 6) < -0.55),
        c = RAMP[Math.min(4, Math.floor(i / 2.6))];
      o.material.color.copy(lit ? c : DARK);
      o.material.emissive.copy(c).multiplyScalar(lit ? 0.6 + 0.4 * mad : 0);
      o.scale.setScalar(lit ? 1 + 0.25 * mad : 1);
    });
    const kp = s.knob.position,
      ang = 0.95 - 1.7 * cl(a),
      hand = mix([kp.x + 0.56, kp.y + 0.5 * Math.sin(ang), kp.z + 0.36], [kp.x + 0.6, kp.y - 0.1, kp.z + 0.14], off),
      dazed = between(t, OFF, 3.6),
      sorry = between(t, 3.6, PUT + 0.02),
      phew = between(t, PUT, 4.55);
    act(
      s.g,
      t,
      (q, now) => {
        const m = pulse(q, MAX, MAX + 0.12, OFF, OFF + 0.06),
          w = m * hz(q, 12),
          lean = kf(q, [
            [1.2, 0],
            [MAX, -0.1],
            [MAX + 0.15, 0.04],
            [OFF, 0.02],
            [OFF + 0.12, -0.2, E.out],
            [3.45, -0.06],
            [PUT - 0.18, -0.08],
            [PUT, 0.1, E.in],
            [4.35, 0],
          ]);
        return {
          x: X + 0.04 * w + 0.16 * pulse(q, OFF, OFF + 0.1, 3.5, PUT),
          foot: -0.14 + 0.1 * m * Math.abs(hz(q, 6)) + 0.16 * Math.max(0, ring(q - OFF, 2, 6)),
          scale: 0.98,
          turn: -0.4 + 0.34 * pulse(q, 3.42, 3.52, 3.62, 3.74, E.soft) + 0.03 * osc(q, 1),
          tilt: 0.04 + lean + 0.03 * w,
          sway: 1 + 0.9 * m,
          squash:
            1 +
            0.012 * osc(q, 2) +
            0.09 * m +
            0.03 * w -
            0.035 * CLICKS.reduce((c, [z]) => c + dent(q - z, 4, 14), 0) -
            0.14 * dent(q - PUT, 2.6, 7) +
            0.12 * ring(q - OFF, 2.2, 6),
          handR: mix(
            mix([1.24, -0.32, 0.36], [1.32, 0.86 + 0.14 * w, 0.4], m),
            [1.1, 0.24, 0.86],
            pulse(q, OFF + 0.05, OFF + 0.2, PUT - 0.1, PUT + 0.1),
          ),
          elbowR: [0.26, -0.24, 0.1],
          ...(now ? { grabL: hand, elbowL: [0.08, -0.2, 0.22] } : {}),
        };
      },
      {
        eye: mad > 0.5 ? 'star' : phew ? 'happy' : 'open',
        eyeSize: mad > 0.5 ? 1.2 + 0.12 * sh : dazed ? 1.2 : 1 + 0.16 * cl((k - REST) / 0.6) * (t < OFF ? 1 : 0),
        open: dazed ? blink(t, 3.34) : blink(t, 0.7, 4.65),
        lookX: sorry ? 0 : dazed && t < 3.4 ? -0.6 : -1,
        lookY: dazed ? 0.3 : 0,
        mouth: mad > 0.3 ? 'open' : dazed ? 'o' : sorry ? 'wavy' : phew ? 'open' : k > 0.7 && t < OFF ? 'open' : 'cat',
        say: mad > 0.3 ? 0.95 + 0.1 * sh : dazed ? 0.3 : phew ? 0.6 : 0.4,
        brow: mad > 0.3 ? 0.36 : dazed || sorry ? -0.28 : between(t, 1.2, MAX) ? 0.2 : undefined,
        browY: dazed ? 0.05 : 0,
      },
    );
    const pop = quake(t, OFF, 1.1),
      back = quake(t, PUT, 0.5);
    return {
      cam: { x: pop.x + 2.5 * mad * hz(t, 9) + back.x, y: pop.y + back.y + 2 * mad * hz(t, 11, 0.3), r: pop.r },
      letters: letters(
        (cx) => {
          const w = Math.exp(-(((cx - 560) / 620) ** 2)) * mad;
          return { y: 5.5 * w * Math.sin(t * 74 + cx * 0.9) - 3 * w, r: 0.018 * w * Math.sin(t * 61 + cx) };
        },
        thud(t, OFF, 466, { k: 0.4, toss: 40 }),
        thud(t, PUT, 466, { k: 0.6 }),
      ),
    };
  },
};
