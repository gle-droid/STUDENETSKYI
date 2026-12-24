// Photos, voice notes and messages fly into the box. It is full; the lid needs some help.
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
import { ball, box, bubble, caps, extrude, gloss, group, mesh, put, roundRect } from '../props.js';

const X = px(1030),
  B = px(610),
  H = 1.08,
  FIRST = 1.28,
  EVERY = 0.24,
  FLY = 0.5,
  TRY = 2.62,
  JUMP = 2.98,
  SHUT = 3.36,
  OPEN = 4.12;
const lands = (i) => FIRST + i * EVERY + FLY,
  NEST = [
    [-0.55, 0.98, 0.32],
    [0.34, 1.02, -0.24],
    [-0.1, 1.2, 0.1],
    [0.62, 1.16, -0.4],
  ]; // where the things lie in the box: x, y, turn
export default {
  build() {
    const set = new Set3('#ffa41b'),
      g = new Ghost('#ffa41b');
    const card = gloss('#f3a63a', { rough: 0.55, clear: 0.2 }),
      inner = gloss('#8a5410', { rough: 0.8, clear: 0 }),
      dark = gloss('#5e3a0c', { rough: 0.7, clear: 0 }),
      w = 2.0,
      h = 1.08,
      d = 1.3,
      k = 0.07,
      b = new THREE.Group();
    b.add(
      box(w, h, k, 0.03, card, 0, h / 2, d / 2),
      box(w, h, k, 0.03, inner, 0, h / 2, -d / 2),
      box(k, h, d, 0.03, card, -w / 2, h / 2, 0),
      box(k, h, d, 0.03, card, w / 2, h / 2, 0),
      box(w, k, d, 0.03, inner, 0, k / 2, 0),
    );
    const lab = box(0.92, 0.5, 0.02, 0.01, gloss('#fffaf0', { rough: 0.5, clear: 0.3 }), 0, 0.46, d / 2 + 0.045);
    b.add(lab);
    for (const [y, q] of [
      [0.55, 0.62],
      [0.43, 0.44],
    ]) {
      const c = caps(0.026, q, dark, (q - 0.62) / 2, y, d / 2 + 0.06);
      c.rotation.z = Math.PI / 2;
      b.add(c);
    }
    const slot = caps(0.055, 0.26, dark, 0, 0.87, d / 2 + 0.035);
    slot.rotation.z = Math.PI / 2;
    slot.scale.z = 0.2;
    b.add(slot);
    const lid = new THREE.Group();
    lid.add(box(w + 0.16, 0.3, d + 0.18, 0.05, card, 0, 0, 0));
    b.add(lid);
    const cv = document.createElement('canvas');
    cv.width = 256;
    cv.height = 220;
    const c = cv.getContext('2d');
    const gr = c.createLinearGradient(0, 0, 0, 220);
    gr.addColorStop(0, '#ff8f5c');
    gr.addColorStop(1, '#ffd47a');
    c.fillStyle = gr;
    c.fillRect(0, 0, 256, 220);
    c.fillStyle = '#fff3c9';
    c.beginPath();
    c.arc(182, 78, 27, 0, TAU);
    c.fill();
    c.fillStyle = '#5a2f8f';
    c.beginPath();
    c.moveTo(0, 220);
    c.lineTo(78, 104);
    c.lineTo(150, 220);
    c.fill();
    c.fillStyle = '#7d45c2';
    c.beginPath();
    c.moveTo(90, 220);
    c.lineTo(182, 130);
    c.lineTo(256, 210);
    c.lineTo(256, 220);
    c.fill();
    const tx = new THREE.CanvasTexture(cv);
    tx.colorSpace = THREE.SRGBColorSpace;
    const photo = group(box(0.86, 0.9, 0.07, 0.03, gloss('#ffffff', { rough: 0.5 })));
    const im = mesh(
      new THREE.PlaneGeometry(0.7, 0.6),
      new THREE.MeshPhysicalMaterial({ map: tx, roughness: 0.3, clearcoat: 1 }),
      0,
      0.07,
      0.038,
    );
    photo.add(im);
    const voice = group(extrude(roundRect(1.25, 0.5, 0.25), 0.13, 0.05, gloss('#2aa8ff')));
    const play = ball(0.15, gloss('#ffffff'), -0.38, 0, 0.09);
    play.scale.z = 0.35;
    voice.add(play);
    [0.1, 0.2, 0.13, 0.26, 0.16, 0.09].forEach((q, i) => voice.add(caps(0.025, q, gloss('#ffffff'), -0.12 + i * 0.115, 0, 0.12)));
    const make = () => {
        return [
          photo.clone(),
          bubble(1.15, 0.6, gloss('#ffffff'), { ink: '#ffa41b', tail: 1, lines: [0.85, 0.5] }),
          voice.clone(),
          bubble(1.05, 0.58, gloss('#7a4dff'), { tail: -1, lines: 'dots' }),
        ];
      },
      old = make(),
      fresh = make();
    set.add(g.root, b, ...old, ...fresh);
    return { set, g, b, lid, old, fresh };
  },
  update(s, t) {
    const bump = NEST.reduce((m, _, i) => m + dent(t - lands(i), 3, 9), 0),
      slam = dent(t - SHUT, 2.6, 6.5),
      miss = dent(t - TRY, 3, 8),
      sq = 1 - 0.07 * bump - 0.24 * slam - 0.08 * miss + 0.05 * ring(t - OPEN, 2.6, 6);
    const lift =
      t < SHUT
        ? kf(t, [
            [1.9, 1],
            [2.36, 1.14, E.soft],
            [TRY, 0.34, E.in],
            [TRY + 0.16, 0.85, E.out],
            [TRY + 0.3, 0.5, E.soft],
            [JUMP + 0.1, 0.55],
            [SHUT, 0, E.in],
          ])
        : sp(t, [
            [0, 0],
            [OPEN, 1, 2.4, 0.45],
          ]);
    s.b.position.set(B, -SAG * (0.25 * bump + 1.1 * slam + 0.3 * miss), 0);
    s.b.rotation.set(0, 0.14, 0.05 * ring(t - SHUT, 3.4, 6) + 0.03 * ring(t - TRY, 3.4, 7));
    s.b.scale.set(1.06 / Math.sqrt(sq), 1.06 * sq, 1.06 / Math.sqrt(sq));
    s.lid.position.set(0.5 * lift, H + 0.04 + 0.72 * lift, 0);
    s.lid.rotation.z = -0.62 * lift;
    // the old things sink under the new ones; the new ones come to the same places
    const nest = (i, down) => {
        const [x, y, r] = NEST[i];
        return [B + x * 1.06 + 0.02 * ring(t - SHUT, 4, 6), (y - down) * 1.06 * sq, -0.12 + 0.12 * i, r];
      },
      squeeze = 0.55 * pulse(t, JUMP + 0.12, SHUT, OPEN + 0.02, OPEN + 0.16) + 0.24 * pulse(t, TRY - 0.1, TRY, TRY + 0.03, TRY + 0.16);
    s.old.forEach((o, i) => {
      const down = 0.7 * ramp(t, lands(i) - 0.04, lands(i) + 0.1),
        q = nest(i, down);
      put(o, q[0], q[1], q[2], t > lands(i) + 0.12 ? 0 : 0.74);
      o.rotation.set(0, 0.1, q[3]);
    });
    s.fresh.forEach((o, i) => {
      const a = (t - lands(i) + FLY) / FLY,
        q = nest(i, squeeze + 0.12 * dent(t - lands(i), 3, 9) - 0.3 * ring(t - OPEN - 0.02, 2, 5) * 0.4);
      if (a <= 0) return put(o, 0, 0, 0, 0);
      const k = cl(a),
        from = [-5.0, [1.0, 1.9, 0.6, 1.5][i], 0.8];
      put(
        o,
        mix(from[0], q[0], k),
        mix(from[1], q[1], k) + (1.15 + 0.12 * (i % 2)) * hop(k),
        mix(from[2], q[2], E.in(k)),
        mix(1.12, 0.74, E.in(k)),
      );
      o.rotation.set(0, mix(0.4, 0.1, k), a < 1 ? mix([1.6, -1.5, 1.9, -2.1][i], q[3], k) : q[3]);
    });
    const press = pulse(t, JUMP - 0.04, SHUT - 0.12, SHUT + 0.3, SHUT + 0.5),
      over = 0.5 * hop(press);
    const joy = between(t, SHUT, 4.6),
      push = between(t, JUMP - 0.1, SHUT + 0.05),
      onLid = (x) => {
        const r = s.lid.rotation.z,
          y = 0.3;
        return [
          s.b.position.x + (s.lid.position.x + x * Math.cos(r) - y * Math.sin(r)) * 1.06,
          (s.lid.position.y + x * Math.sin(r) + y * Math.cos(r)) * 1.06 * sq + s.b.position.y,
          0.5,
        ];
      },
      edge = [B + (0.5 * lift + mix(0.84, 1.02, 1 - lift)) * 1.06, (H + 0.04 + 0.72 * lift - 0.62 * lift) * 1.06 * sq, 0.7];
    act(
      s.g,
      t,
      (q, now) => {
        const j = leap(q, JUMP, SHUT, { h: 0.5, crouch: 0.2, deep: 0.17, air: 0.14, hard: 0.2 }),
          on = pulse(q, JUMP, SHUT, SHUT + 0.26, SHUT + 0.6),
          knock = NEST.reduce((m, _, i) => m + dent(q - lands(i), 3, 9), 0),
          pat = dent(q - 4.0, 3, 9);
        const r = {
          x: X - 0.62 * on,
          foot: -0.14 + j.up + 0.1 * hop((q - TRY) / 0.24),
          scale: 1,
          turn: -0.4 + 0.03 * osc(q, 1),
          tilt:
            0.04 +
            0.42 * on -
            0.09 * pulse(q, 2.2, 2.38, TRY - 0.1, TRY) +
            0.1 * pulse(q, TRY - 0.1, TRY, TRY + 0.05, TRY + 0.3) +
            0.012 * osc(q, 2),
          squash: j.squash + 0.012 * osc(q, 2) - 0.02 * knock - 0.03 * pat,
          handR: mix([1.24, -0.32, 0.36], [1.3, 0.8 + 0.12 * hz(q, 2.5), 0.4], pulse(q, SHUT + 0.5, SHUT + 0.7, 4.3, 4.6)),
          elbowR: [0.24, -0.24, 0.12],
        };
        return now
          ? {
              ...r,
              grabL: mix(edge, onLid(-0.3), press).map((v, i) => v + (i === 1 ? over : 0)),
              elbowL: mix([0, -0.18, 0.2], [-0.1, 0.22, 0.2], press),
              grabR: onLid(0.55).map((v, i) => v + (i === 1 ? over : 0)),
              holdR: press,
              handR: [r.handR[0], r.handR[1], r.handR[2] + 1.9 * hop(press)], // on the way to the lid it passes before the face
              elbowR: mix(r.elbowR, [0.2, 0.1, 0.2], press).map((v, i) => v + (i === 2 ? 0.45 * hop(press) : 0)),
            }
          : r;
      },
      {
        eye: push ? 'squint' : joy ? 'happy' : 'open',
        open: blink(t, 0.7, 4.72),
        eyeSize: between(t, TRY, JUMP - 0.1) ? 1.12 : 1,
        lookX: between(t, FIRST - 0.1, 2.5) ? mix(-1.2, -0.6, ((((t - FIRST) / EVERY) % 1) + 1) % 1) : -0.8,
        lookY: 0.2,
        brow: push ? 0.4 : between(t, TRY, JUMP - 0.1) ? -0.28 : undefined,
        mouth: joy ? 'open' : push ? 'wavy' : between(t, TRY, JUMP) ? 'o' : between(t, FIRST, 2.4) ? 'open' : 'smile',
        say: joy ? 0.95 : 0.5,
      },
    );
    const a = quake(t, SHUT, 1.2),
      b = quake(t, TRY, 0.4);
    return {
      cam: { x: a.x + b.x, y: a.y + b.y, r: a.r + b.r },
      letters: letters(...NEST.map((_, i) => thud(t, lands(i), 610, { k: 0.3 })), thud(t, SHUT, 610, { k: 1.1, toss: 52 })),
    };
  },
};
