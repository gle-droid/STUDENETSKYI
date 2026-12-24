// One ghost, four characters: a quick turn on the spot, and somebody else looks at you.
import { THREE, Set3, px } from '../stage.js';
import { Ghost, SheetGeometry } from '../ghost.js';
import { act } from '../actor.js';
import { E, TAU, blink, cl, hop, leaps, letters, osc, pulse, quake, ramp, ring, sp, thud } from '../motion.js';
import { ball, box, caps, cyl, extrude, gloss, group, mesh, torus } from '../props.js';

const X = px(812),
  TURNS = [1.4, 2.25, 3.1, 3.95],
  HALF = 0.19,
  CAST = [1, 2, 3, 0, 1]; // when the back is seen, and who comes out of the turn
const INK = '#14121f';
// what they do with their hands and how they stand
const POSE = [
  { handR: [1.02, -0.6, 0.72], elbowR: [0.42, -0.05, 0.05], handL: [-1.02, -0.6, 0.72], elbowL: [-0.42, -0.05, 0.05], tilt: 0.09 },
  { handR: [1.34, 0.66, 0.42], elbowR: [0.3, -0.3, 0.1], handL: [-1.12, -0.42, 0.55], elbowL: [-0.4, 0, 0.05], tilt: -0.06 },
  { handR: [1.32, 0.5, 0.5], elbowR: [0.3, -0.3, 0.1], handL: [-1.0, -0.46, 0.74], elbowL: [-0.42, 0.0, 0.05], tilt: 0.03 },
  { handR: [1.24, 0.5, 0.55], elbowR: [0.3, -0.35, 0.1], handL: [-1.05, -0.4, 0.66], elbowL: [-0.25, -0.1, 0.1], tilt: -0.04 },
];
export default {
  build() {
    const set = new Set3('#ff4fc3'),
      g = new Ghost('#ff4fc3');
    set.add(g.root);
    const hats = [];
    // the lad
    {
      const m = gloss('#23232e', { rough: 0.62, clear: 0.15 }),
        h = new THREE.Group();
      const top = ball(0.82, m, 0, 0.1, -0.05);
      top.scale.set(1.06, 0.42, 1.06);
      const v = ball(0.62, m, 0, -0.02, 0.62);
      v.scale.set(1.05, 0.13, 0.8);
      v.rotation.x = 0.2;
      h.add(top, v, ball(0.07, m, 0, 0.45, -0.05));
      for (let i = 0; i < 3; i++) {
        const s = torus(0.815, 0.011, gloss('#ffffff', { rough: 0.5 }), 0, 0.1, -0.05);
        s.scale.set(1.055, 0.42, 1.055);
        s.rotation.y = [-0.55, 0, 0.55][i];
        h.add(s);
      }
      h.position.y = 1.02;
      hats.push(h);
    }
    // the pirate
    {
      const m = gloss('#17151f', { rough: 0.5, clear: 0.3 }),
        h = new THREE.Group();
      const s = new THREE.Shape();
      s.moveTo(-1.28, -0.1);
      s.quadraticCurveTo(-0.9, 0.16, -0.62, 0.6);
      s.quadraticCurveTo(0, 1.12, 0.62, 0.6);
      s.quadraticCurveTo(0.9, 0.16, 1.28, -0.1);
      s.quadraticCurveTo(0, 0.24, -1.28, -0.1);
      const f = extrude(s, 0.12, 0.05, m);
      f.position.set(0, -0.06, 0.52);
      f.rotation.x = -0.16;
      const b = f.clone();
      b.position.z = -0.5;
      b.rotation.x = 0.2;
      const c = ball(0.74, m, 0, 0.16, 0);
      c.scale.set(1.04, 0.72, 0.9);
      const sk = group(ball(0.17, gloss('#ffffff'), 0, 0.03, 0), box(0.17, 0.1, 0.12, 0.03, gloss('#ffffff'), 0, -0.13, 0.03));
      for (const k of [-1, 1]) sk.add(ball(0.045, m, k * 0.065, 0.03, 0.15));
      const x1 = caps(0.032, 0.5, gloss('#ffffff'), 0, -0.05, -0.05);
      x1.rotation.z = 1.1;
      const x2 = x1.clone();
      x2.rotation.z = -1.1;
      sk.add(x1, x2);
      sk.position.set(0, 0.45, 0.6);
      h.add(f, b, c, sk);
      h.position.y = 0.98;
      hats.push(h);
    }
    // the granny
    {
      const cv = document.createElement('canvas');
      cv.width = cv.height = 512;
      const c = cv.getContext('2d');
      c.fillStyle = '#e0123c';
      c.fillRect(0, 0, 512, 512);
      for (let i = 0; i < 40; i++) {
        const x = (i % 8) * 64 + 32 + (Math.floor(i / 8) % 2) * 32,
          y = Math.floor(i / 8) * 102 + 40;
        c.fillStyle = i % 3 ? '#fff' : '#ffd23d';
        for (let k = 0; k < 5; k++) {
          c.beginPath();
          c.ellipse(x + Math.cos((k * TAU) / 5) * 11, y + Math.sin((k * TAU) / 5) * 18, 6, 9, 0, 0, TAU);
          c.fill();
        }
        c.fillStyle = '#1f9a4c';
        c.beginPath();
        c.arc(x, y, 6, 0, TAU);
        c.fill();
      }
      const tex = new THREE.CanvasTexture(cv);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
      tex.repeat.set(2, 1);
      const m = new THREE.MeshPhysicalMaterial({ map: tex, roughness: 0.6, side: THREE.DoubleSide });
      const geo = new SheetGeometry(
          96,
          60,
          0,
          TAU,
          0.0,
          0.69,
          0.06,
          (v) => 0.95 * Math.pow(Math.max(0, Math.sin(Math.PI * cl((v - 0.27) / 0.42))), 0.5),
        ),
        h = new THREE.Group(),
        s = mesh(geo, m);
      s.frustumCulled = false;
      h.add(s);
      h.sheet = geo;
      const red = gloss('#e0123c', { rough: 0.6, clear: 0.2 }),
        brow = torus(0.86, 0.05, red, 0, 0.42, 0.06);
      brow.visible = false;
      const k1 = ball(0.11, red, 0, -0.34, 1.02),
        l = ball(0.22, red, -0.2, -0.47, 0.98),
        r = ball(0.22, red, 0.2, -0.47, 0.98);
      l.scale.set(1, 0.55, 0.4);
      r.scale.set(1, 0.55, 0.4);
      l.rotation.z = 0.5;
      r.rotation.z = -0.5;
      h.add(k1, l, r);
      hats.push(h);
    }
    // the professor
    {
      const m = gloss('#2a2350', { rough: 0.45, clear: 0.4 }),
        h = new THREE.Group(),
        y = gloss('#ffc53d', { rough: 0.4 });
      const c = cyl(0.66, 0.72, 0.36, m, 0, 0.02, 0),
        t = box(1.75, 0.09, 1.75, 0.035, m, 0, 0.24, 0);
      t.rotation.y = Math.PI / 4 + 0.12;
      const cord = caps(0.022, 0.6, y, 0.66, 0.02, 0.62),
        k = caps(0.055, 0.14, y, 0.66, -0.38, 0.62);
      h.add(c, t, ball(0.06, y, 0, 0.31, 0), cord, k);
      const cr = caps(0.02, 0.86, y, 0.33, 0.3, 0.31);
      cr.rotation.set(0, 0, 0);
      cr.rotation.z = Math.PI / 2;
      cr.rotation.y = -0.75;
      h.add(cr);
      h.position.y = 1.04;
      hats.push(h);
    }
    // and what they hold
    const steel = gloss('#e8ecf5', { rough: 0.16, metal: 0.55 }),
      gold = gloss('#ffc53d', { rough: 0.25, metal: 0.3 }),
      wood = gloss('#d9924e', { rough: 0.5, clear: 0.4 }),
      dark = gloss('#3a2218', { rough: 0.5 });
    const curve = new THREE.Shape();
    curve.moveTo(-0.09, 0.14);
    curve.quadraticCurveTo(-0.02, 0.95, 0.42, 1.5);
    curve.quadraticCurveTo(0.24, 0.8, 0.12, 0.14);
    curve.closePath();
    const guard = torus(0.2, 0.04, gold, 0.1, -0.03, 0);
    guard.scale.set(0.8, 1, 1);
    const sabre = group(
      extrude(curve, 0.03, 0.018, steel),
      box(0.42, 0.08, 0.16, 0.035, gold, 0, 0.12, 0),
      caps(0.065, 0.26, dark, 0, -0.06, 0),
      guard,
      ball(0.085, gold, 0, -0.26, 0),
    );
    sabre.scale.setScalar(0.86);
    const pin = group(cyl(0.17, 0.17, 0.95, wood, 0, 0.62, 0), caps(0.06, 0.22, dark, 0, 0.0, 0), caps(0.06, 0.16, dark, 0, 1.24, 0)),
      stick = group(cyl(0.028, 0.045, 1.35, dark, 0, 0.55, 0), ball(0.06, gloss('#ffffff'), 0, 1.24, 0));
    const tools = [null, sabre, pin, stick];
    hats.forEach((h) => g.turn.add(h));
    tools.forEach((o) => o && g.turn.add(o));
    return { set, g, hats, tools };
  },
  update(s, t) {
    const n = TURNS.filter((a) => t >= a).length,
      who = CAST[n],
      land = n ? TURNS[n - 1] + HALF : -1,
      u = t - land;
    const path = (q) => {
      const j = leaps(q, ...TURNS.map((a) => [a - HALF, a + HALF, { h: 0.34, crouch: 0.2, deep: 0.13, air: 0.1, hard: 0.2 }])),
        m = TURNS.filter((a) => q >= a).length,
        spring = (f, h, z) => sp(q, [[0, f(CAST[0])], ...TURNS.map((a, i) => [a, f(CAST[i + 1])])], h, z);
      const turn = TURNS.reduce((r, a) => r + TAU * E.soft(ramp(q, a - HALF - 0.03, a + HALF + 0.05, E.lin)), 0);
      return {
        x: X,
        foot: -1.0 + j.up,
        scale: 1.13,
        turn: -0.26 + turn,
        tilt: spring((k) => POSE[k].tilt, 2.6, 0.5) + 0.02 * osc(q, 1, 0.1),
        squash: j.squash + 0.012 * osc(q, 2),
        handR: spring((k) => POSE[k].handR, 3, 0.55),
        elbowR: POSE[CAST[m]].elbowR,
        handL: spring((k) => POSE[k].handL, 3, 0.55),
        elbowL: POSE[CAST[m]].elbowL,
      };
    };
    // each one has a habit: the lad nods, the pirate shakes the sabre, the granny threatens, the professor points
    const on =
        pulse(t, land + 0.12, land + 0.22, (TURNS[n] ?? 9) - HALF - 0.2, (TURNS[n] ?? 9) - HALF - 0.1, E.soft) *
        (t > TURNS[3] ? 1 - ramp(t, 4.7, 4.95, E.soft) : 1) *
        (n ? 1 : 0.4),
      beat = Math.sin(TAU * [2.3, 2.6, 4.2, 2.2][who] * Math.max(0, (n ? u : t) - 0.12));
    const p = act(
      s.g,
      t,
      (q, now) => {
        const r = path(q);
        if (!now) return r;
        const d = [
          [0, 0],
          [0.1, 0.12],
          [0.12, 0.1],
          [0.02, 0.14],
        ][who];
        return {
          ...r,
          handR: [r.handR[0] + d[0] * beat * on, r.handR[1] + d[1] * beat * on, r.handR[2]],
          tilt: r.tilt + (who ? 0.02 : 0.055) * beat * on,
          nod: who ? 0 : 0.1 * beat * on,
        };
      },
      [
        { eye: 'open', lid: 0.42, mouth: 'smirk', brow: 0.2, lookX: -0.5 },
        {
          eye: 'open',
          mouth: 'open',
          say: 0.62 + 0.3 * beat * on,
          brow: 0.34,
          open: blink(t, 0.72, 4.75),
          over: (c) => {
            c.fillStyle = INK;
            c.beginPath();
            c.ellipse(0.33, 0.0, 0.2, 0.22, 0, 0, TAU);
            c.fill();
            c.strokeStyle = INK;
            c.lineWidth = 0.045;
            c.beginPath();
            c.moveTo(-1.1, -0.42);
            c.quadraticCurveTo(-0.1, -0.35, 0.33, -0.06);
            c.quadraticCurveTo(0.7, -0.3, 1.1, -0.36);
            c.stroke();
          },
        },
        {
          eye: 'open',
          eyeSize: 0.84,
          mouth: 'open',
          say: 0.4 + 0.4 * Math.abs(beat) * on,
          brow: 0.42,
          under: (c) => {
            c.strokeStyle = 'rgba(20,18,31,.35)';
            c.lineWidth = 0.022;
            for (const k of [-1, 1])
              for (const d of [0, 1]) {
                c.beginPath();
                c.moveTo(k * 0.52, 0.06 + d * 0.05);
                c.lineTo(k * 0.62, 0.03 + d * 0.075);
                c.stroke();
              }
          },
        },
        {
          eye: 'open',
          eyeSize: 0.82,
          mouth: beat * on > 0.3 ? 'o' : 'flat',
          say: 0.2,
          browY: 0.03 + 0.05 * Math.max(0, beat) * on,
          brow: -0.12,
          lookX: -0.4,
          over: (c) => {
            c.strokeStyle = INK;
            c.lineWidth = 0.042;
            for (const k of [-1, 1]) {
              c.beginPath();
              c.arc(k * 0.33, 0, 0.235, 0, TAU);
              c.stroke();
            }
            c.beginPath();
            c.moveTo(-0.1, -0.03);
            c.quadraticCurveTo(0, -0.08, 0.1, -0.03);
            c.moveTo(-0.565, -0.02);
            c.lineTo(-1.1, -0.12);
            c.moveTo(0.565, -0.02);
            c.lineTo(1.1, -0.12);
            c.stroke();
          },
        },
      ][who],
    );
    // the hats have a weight of their own
    s.hats.forEach((h, k) => {
      h.visible = k === who;
    });
    const loose = n ? 0.16 * hop(cl((u + 0.02) / 0.3)) + 0.05 * hop(cl((u - 0.28) / 0.18)) : 0;
    if (who === 2) s.hats[2].sheet.pose(s.g.sheet);
    else {
      s.hats[who].position.y = [1.0, 0.98, 0, 1.12][who] * p.squash + loose;
      s.hats[who].rotation.set(0, 0, 0.1 * ring(u, 3, 7));
    }
    s.tools.forEach((o, k) => {
      if (!o) return;
      o.visible = k === who;
      if (o.visible) {
        o.position.set(p.handR[0] + 0.02, p.handR[1] + 0.05, p.handR[2] + 0.12);
        o.rotation.set(0.1, 0, [0, -0.35, -0.3, -0.5][k] - 0.32 * beat * on + 0.6 * ring(u, 2.2, 6));
      }
    });
    return {
      cam: TURNS.reduce(
        (c, a) => {
          const q = quake(t, a + HALF, 0.45);
          return { x: c.x + q.x, y: c.y + q.y, r: c.r + q.r };
        },
        { x: 0, y: 0, r: 0 },
      ),
      letters: letters(...TURNS.map((a) => thud(t, a + HALF, 500, { k: 0.75, reach: 420, toss: 26 }))),
    };
  },
};
