// The ghost puts all it has into one blow. Then it gives the button a little tap, to be sure.
import { THREE, Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, SAG, between, blink, dent, freeze, kf, leap, letters, mix, osc, pulse, quake, thud } from '../motion.js';
import { caps, cyl, gloss, lathe, torus } from '../props.js';

const X = px(925),
  B = px(500),
  STILL = 0.07, // the picture stands still for a moment on the blow
  JUMP = 1.56,
  HIT = 2.06,
  TAP = 3.32;
export default {
  build() {
    const set = new Set3('#ff7a1a'),
      g = new Ghost('#ff7a1a'),
      b = new THREE.Group(),
      h = new THREE.Group(),
      head = new THREE.Group();
    set.add(g.root, b, h);
    const cv = document.createElement('canvas');
    cv.width = 1024;
    cv.height = 128;
    const c = cv.getContext('2d');
    c.fillStyle = '#ffc61a';
    c.fillRect(0, 0, 1024, 128);
    c.fillStyle = '#17151f';
    for (let i = -2; i < 18; i++) {
      c.beginPath();
      c.moveTo(i * 64, 128);
      c.lineTo(i * 64 + 32, 128);
      c.lineTo(i * 64 + 96, 0);
      c.lineTo(i * 64 + 64, 0);
      c.fill();
    }
    const tx = new THREE.CanvasTexture(cv);
    tx.colorSpace = THREE.SRGBColorSpace;
    tx.wrapS = THREE.RepeatWrapping;
    tx.repeat.set(1.5, 1);
    tx.anisotropy = 8;
    const edge = torus(0.9, 0.06, gloss('#17151f'), 0, 0.35, 0);
    edge.rotation.x = Math.PI / 2;
    b.add(
      cyl(0.92, 0.98, 0.34, new THREE.MeshPhysicalMaterial({ map: tx, roughness: 0.35, clearcoat: 0.8 }), 0, 0.17, 0),
      edge,
      cyl(0.86, 0.9, 0.06, gloss('#17151f'), 0, 0.36, 0),
    );
    const cap = lathe(
      [
        [0.001, 0.34],
        [0.36, 0.31],
        [0.6, 0.22],
        [0.7, 0.08],
        [0.7, -0.3],
        [0.001, -0.3],
      ],
      gloss('#ff2b2b', { rough: 0.18 }),
    );
    b.add(cap);
    const y = gloss('#ffcf33'),
      o = gloss('#ff5a1f');
    h.add(caps(0.085, 1.45, y, 0, 0.75, 0));
    head.position.y = 1.55;
    const drum = cyl(0.3, 0.3, 0.62, o);
    drum.rotation.z = Math.PI / 2;
    head.add(drum);
    for (const k of [-1, 1]) {
      for (let i = 0; i < 3; i++) {
        const r = torus(0.3, 0.075, y, k * (0.36 + i * 0.105), 0, 0);
        r.rotation.y = Math.PI / 2;
        head.add(r);
      }
      const e = cyl(0.37, 0.37, 0.14, o, k * 0.72, 0, 0);
      e.rotation.z = Math.PI / 2;
      head.add(e);
    }
    h.add(head);
    return { set, g, b, cap, h, head };
  },
  update(s, clock) {
    const t = freeze(clock, HIT, STILL),
      press = dent(t - HIT, 2.2, 4.5),
      tap = pulse(t, TAP - 0.03, TAP, TAP + 0.12, TAP + 0.3, E.soft);
    // the hammer: on the shoulder, far back, over the head, down
    const swing = (q) =>
      kf(q, [
        [1.18, -0.12],
        [1.5, -0.75, E.soft],
        [JUMP + 0.2, -1.1],
        [HIT, 1.5, E.in],
        [HIT + 0.02, 1.5],
        [HIT + 0.26, 0.35, E.out],
        [2.75, 0.62, E.soft],
        [3.02, 0.9, E.soft],
        [TAP, 1.44, E.in],
        [TAP + 0.12, 1.44],
        [3.95, -0.2, E.io],
        [4.3, -0.12, E.soft],
      ]) +
      0.012 * osc(q, 2);
    const path = (q) => {
      const j = leap(q, JUMP, HIT, { h: 0.62, crouch: 0.32, deep: 0.2, air: 0.16, hard: 0.3 }),
        r = leap(q, HIT + 0.03, HIT + 0.42, { h: 0.34, crouch: 0.01, deep: 0, air: 0.08, hard: 0.17 }),
        lean = kf(q, [
          [1.18, 0],
          [1.5, -0.2, E.soft],
          [JUMP + 0.2, -0.24],
          [HIT, 0.24, E.in],
          [HIT + 0.3, -0.06, E.out],
          [2.8, 0],
          [TAP, 0.13],
          [3.7, 0.1],
          [4.1, 0],
        ]),
        near = kf(q, [
          [JUMP, 0],
          [HIT, 1, E.lin],
          [TAP + 0.2, 1],
          [4.05, 0],
        ]);
      return {
        x: X + 0.12 - 0.34 * near,
        foot: -0.14 + j.up + r.up * (q > HIT ? 1 : 0),
        scale: 0.92,
        turn: -0.34 - 0.08 * pulse(q, 1.2, 1.5, 3.6, 4) + 0.03 * osc(q, 1),
        tilt: lean + 0.015 * osc(q, 1, 0.2),
        squash: j.squash + (q > HIT ? r.squash - 1 : 0) + 0.012 * osc(q, 2),
        handR: mix([1.24, -0.2, 0.36], [1.34, 0.62, 0.3], pulse(q, 1.2, 1.5, 2.5, 2.9)),
        elbowR: [0.22, -0.2, 0.1],
      };
    };
    const a = swing(t),
      p = path(t),
      c = Math.cos(p.tilt),
      q = Math.sin(p.tilt),
      lift = kf(t, [
        [1.2, 0],
        [1.5, 0.35],
        [JUMP + 0.2, 1, E.soft],
        [HIT - 0.03, 0, E.in],
      ]),
      side = mix(-1.1, -0.62, lift),
      high = mix(1.0, 2.0, lift),
      grip = [p.x + side * c - q * high, p.foot + (high * c + side * q) * p.squash, mix(0.55, 0.2, lift)],
      mean = between(t, 1.22, HIT),
      wow = between(t, HIT, HIT + 0.44),
      glad = between(t, HIT + 0.5, 2.98),
      soft = between(t, 2.98, TAP + 0.1),
      done = between(t, TAP + 0.1, 4.25);
    // the head of the hammer rests on the cap while the cap goes down
    const top = 0.6 - 0.27 * Math.max(0, press) + 0.12 * Math.max(0, -press) - 0.07 * tap;
    s.b.position.set(B, -SAG * 1.2 * dent(t - HIT), 0);
    const k = 1 - 0.2 * press;
    s.b.scale.set(1 / Math.sqrt(k), k, 1 / Math.sqrt(k));
    s.cap.position.y = top;
    s.h.position.set(...grip);
    s.h.scale.setScalar(0.86);
    s.h.rotation.set(0, 0, a);
    s.head.scale.set(1 + 0.22 * Math.max(0, press), 1 - 0.2 * Math.max(0, press), 1);
    act(
      s.g,
      t,
      (z, now) => {
        const r = path(z);
        return now
          ? {
              ...r,
              grabL: [grip[0] - Math.sin(a) * 0.1, grip[1] + Math.cos(a) * 0.1, grip[2]],
              elbowL: mix([-0.1, -0.12, 0.2], [-0.5, 0.1, 0.1], lift),
            }
          : r;
      },
      {
        eye: wow ? 'squint' : glad || done ? 'happy' : 'open',
        brow: mean ? 0.42 : wow || glad || done ? undefined : 0.12,
        lookX: -1,
        lookY: soft ? 0.9 : 0.4,
        open: blink(t, 0.7, 4.6),
        mouth: mean || wow || glad ? 'open' : soft ? 'o' : 'smile',
        say: mean ? 0.3 : wow ? 1 : soft ? 0 : 0.8,
      },
    );
    const shock = quake(clock, HIT + 0.01, 2.6),
      zoom = 1 - 0.13 * pulse(t, 1.35, JUMP + 0.16, HIT - 0.1, HIT + 0.01) + 0.04 * dent(t - HIT, 1.2, 5);
    return {
      cam: { ...shock, s: zoom, at: [640, 594] },
      letters: letters(
        thud(t, HIT, 500, { k: 1.35, reach: 230, toss: 92, speed: 1900, far: 900 }),
        thud(t, TAP, 500, { k: 0.22 }),
        thud(t, HIT + 0.42, 900, { k: 0.4 }),
      ),
    };
  },
};
