import { THREE, Set3, px } from './stage.js';
import { Ghost } from './ghost.js';
import * as P from './props.js';
const { TAU, cl, mix, E, kf, osc, hop, ring, blink, between, wrap, knock, gloss, INK, mesh, group, box, ball, cyl, caps, torus, lathe, extrude, bubble, star, heart, bolt, put } = P;
const base = (accent, extra) => { const set = new Set3(accent), g = new Ghost(accent); set.add(g.root); return { set, g, ...(extra ? extra(set, g) : {}) }; };

// the ghost of the logo, printed on things
export function mark(h, x = 0, y = 0, z = 0, color = '#ffffff', ink = '#5a36d6') {
  const w = h * 0.78, s = new THREE.Shape(), b = -h / 2; s.moveTo(-w / 2, b); s.lineTo(-w / 2, h / 2 - w / 2); s.absarc(0, h / 2 - w / 2, w / 2, Math.PI, 0, true); s.lineTo(w / 2, b);
  for (let i = 0; i < 3; i++) { const a = w / 2 - (i * w) / 3; s.quadraticCurveTo(a - w / 6, b + h * 0.2, a - w / 3, b); }
  const m = extrude(s, 0.012, 0, gloss(color, { rough: 0.45, clear: 0.4 })), e = gloss(ink, { rough: 0.4 }), g = group(m);
  for (const k of [-1, 1]) { const o = ball(h * 0.075, e, k * w * 0.2, h * 0.13, 0.012); o.scale.set(0.8, 1.15, 0.12); g.add(o); }
  g.position.set(x, y, z); return g;
}

export const A = {
  // the ghost of the box: waves, dives, jumps out again
  main: { dur: 5, build: () => base('#7a4dff', (set, g) => {
    const side = gloss('#8a63ff', { rough: 0.34 }), dark = gloss('#4326b0', { rough: 0.7, clear: 0.1 }), w = 2.62, h = 1.16, d = 1.9, k = 0.07;
    const b = new THREE.Group(); set.add(b);
    b.add(box(w, h, k, 0.03, side, 0, h / 2, d / 2), box(w, h, k, 0.03, dark, 0, h / 2, -d / 2), box(k, h, d, 0.03, side, -w / 2, h / 2, 0), box(k, h, d, 0.03, side, w / 2, h / 2, 0), box(w, k, d, 0.03, dark, 0, k / 2, 0));
    b.add(mark(0.68, 0, h * 0.5, d / 2 + k / 2 + 0.012));
    g.materials.forEach((m) => { m.clippingPlanes = [new THREE.Plane(new THREE.Vector3(0, 1, 0), -0.08)]; });
    const flap = (len, wid, x, z, ry) => { const hinge = new THREE.Group(); hinge.position.set(x, h - 0.01, z); hinge.rotation.y = ry; const f = new THREE.Group(); f.add(box(len, wid, k * 0.8, 0.028, side, 0, wid / 2, 0)); hinge.add(f); b.add(hinge); return f; };
    const flaps = [flap(w - 0.02, 0.62, 0, d / 2, 0), flap(d - 0.04, 0.78, -w / 2, 0, -Math.PI / 2), flap(d - 0.04, 0.78, w / 2, 0, Math.PI / 2), flap(w - 0.02, 0.62, 0, -d / 2, Math.PI)];
    return { b, flaps };
  }), update(s, t, p) {
    const x = px(925), up = kf(t, [[0, 1], [2.3, 1], [2.52, 1.1, E.out], [2.78, -0.32, E.in], [3.38, -0.32], [3.62, 1.2, E.out], [3.95, 0.93, E.soft], [4.25, 1, E.soft], [5, 1]]);
    const hid = cl((0.55 - up) / 0.6), shake = between(t, 2.78, 3.4) ? osc(t, 7) * 0.035 * cl((3.42 - t) * 4) : 0, pop = t - 3.42;
    const rest = [1.95, 2.05, 2.05, 1.9], spr = ring(pop, 2.4, 4.2) * 0.75 + ring(t - 2.72, 3, 7) * -0.5;
    s.b.position.set(x, hop((t - 3.36) / 0.26) * 0.1, 0); s.b.rotation.set(0, -0.2 + shake, shake * 0.8);
    s.flaps.forEach((f, i) => { f.rotation.x = rest[i] * (1 - 0.5 * E.soft(hid)) + spr * (i % 2 ? 1 : 0.8) + 0.02 * osc(p, 2, i * 0.2); });
    const w = cl(t < 2.3 ? 1 : (t - 4.1) / 0.6), wv = osc(t, 1.7) * w, joy = between(t, 3.45, 4.3);
    s.g.pose({ x: x - 0.02, y: mix(0.12, 1.5, up) + 0.03 * osc(p, 2) , z: 0, scale: 0.84, turn: -0.24 + 0.14 * osc(p, 1, 0.1), tilt: 0.05 * osc(p, 2, 0.2) + 0.04 * wv, squash: 1 + 0.16 * ring(pop, 2.2, 5) + 0.08 * kf(t, [[2.3, 0], [2.5, 1], [2.75, 1], [2.9, 0]]), wave: p * TAU * 3,
      handR: joy ? [1.25, 0.95, 0.35] : mix([1.12, -0.25, 0.75], [1.38 + 0.16 * wv, 0.72 - Math.abs(wv) * 0.05, 0.45], w), elbowR: [0.28, -0.25, 0.1], handL: joy ? [-1.25, 0.95, 0.35] : [-1.02, -0.36, 0.86], elbowL: [-0.24, -0.1, 0.1] },
      { eye: 'open', eyeR: between(t, 1.25, 1.75) || joy ? 'happy' : undefined, eyeL: joy ? 'happy' : undefined, open: blink(t, 0.6, 2.15, 4.55), mouth: 'open', say: joy ? 1 : 0.42 + 0.12 * osc(p, 3), lookX: -0.35 });
    const hit = knock(t, 3.42, 925, 1.25), dive = knock(t, 2.76, 925, 0.7);
    return { bump: (cx) => { const a = hit(cx), b = dive(cx); return { y: a.y + b.y, r: a.r + b.r }; } };
  } },

  // three-object cascade
  functions: { dur: 3, build: () => base('#a6e22e', (set) => {
    const items = [bolt(0.4, gloss('#ffc21a')), heart(0.33, gloss('#ff3d77')), bubble(0.8, 0.58, gloss('#2aa8ff'), { lines: [0.85, 0.5] })]; items.forEach((o) => set.add(o)); return { items };
  }), update(s, t, p) {
    const T = 0.5, X = px(860), hand = (side, tt) => { const a = TAU * (tt / (2 * T) - (side > 0 ? 0 : 0.5)); return [X + side * (1.27 + 0.17 * Math.cos(a + 2.6)), 0.82 + 0.16 * Math.sin(a + 0.35), 0.7]; };
    const dwell = 1.25;                                    // beats a thing stays in the hand
    s.items.forEach((o, i) => {
      const k0 = Math.floor((t / T - i) / 3) * 3 + i, u = t / T - k0, from = (((k0 % 2) + 2) % 2) ? 1 : -1, fl = 3 - dwell;
      let q;
      if (u < fl) { const k = u / fl, a = hand(from, k0 * T), b = hand(-from, (k0 + fl) * T); q = [mix(a[0], b[0], k), mix(a[1], b[1], k) + 1.31 * hop(k) + 0.26, 0.7]; }
      else { q = hand(-from, t); q[1] += 0.26; }
      put(o, ...q); o.rotation.set(0.15 * osc(p, 2, i / 3), 0.35 * osc(p, 2, i / 3), i === 2 ? 0.25 * osc(p, 2, i / 3) : -(p * 2 + i / 3) * TAU * (i ? 0 : 1) + (i === 1 ? 0.35 * osc(p, 2, 0.2) : 0));
    });
    const L = hand(-1, t), R = hand(1, t), sway = osc(p, 3);
    s.g.pose({ x: X + 0.05 * sway, y: 0.92 + 0.04 * osc(p, 6, 0.2), scale: 0.8, turn: 0.08 * sway, tilt: 0.035 * sway, nod: -0.1, wave: p * TAU * 2, squash: 1 + 0.025 * osc(p, 6), grabL: L, grabR: R, elbowL: [-0.3, -0.3, 0.15], elbowR: [0.3, -0.3, 0.15] },
      { eye: 'open', lookX: -1.1 * sway, lookY: -1, open: blink(t, 1.4), mouth: 'open', say: 0.55, faceY: -0.04 });
    return {};
  } },

  // messages shoot out of the phone one after another
  automation: { dur: 3, build: () => base('#18bfff', (set) => {
    const N = 6, bs = Array.from({ length: N }, (_, i) => { const w = [1.3, 0.95, 1.5, 1.1, 1.4, 1.0][i], b = bubble(w, 0.62, gloss(i % 2 ? '#ffffff' : '#18bfff'), { tail: 1, lines: i % 3 === 1 ? 'dots' : [0.86, 0.5], ink: i % 2 ? '#18bfff' : '#ffffff' }); set.add(b); return b; });
    const ph = group(box(0.86, 1.56, 0.13, 0.06, gloss('#1b1a26', { rough: 0.2 })), box(0.76, 1.42, 0.02, 0.01, gloss('#18bfff', { glow: 0.55, rough: 0.2 }), 0, 0, 0.066)); set.add(ph); return { bs, ph };
  }), update(s, t, p) {
    const X = px(985), beat = 0.5, k = wrap(t, beat), kick = Math.exp(-9 * k) * cl(k * 40), at = [X - 1.42 + 0.09 * kick, 1.12 + 0.04 * osc(p, 1), 0.85];
    put(s.ph, ...at); s.ph.rotation.set(0.05, -0.5, 0.14 + 0.05 * kick);
    s.bs.forEach((b, i) => { const age = wrap(t - i * beat, 3), g = E.back(cl(age / 0.28)), fly = age * 2.35 + 0.35 * E.out(cl(age / 0.5)); put(b, at[0] - 0.35 - fly, at[1] + 0.32 + [0.62, -0.25, 0.95, 0.05, 0.42, -0.4][i] * E.out(cl(age / 0.9)) + 0.05 * osc(age, 0.6, i / 6), 0.6 - 0.1 * i % 0.4, age > 2.45 ? 0 : g); b.rotation.set(0, 0.16, 0.09 * Math.sin(i * 2.4) + 0.05 * osc(age, 0.5));
      if (b.dots) b.dots.forEach((d, j) => { d.position.y = 0.07 * Math.max(0, osc(t, 2, -j * 0.16)); }); });
    s.g.pose({ x: X + 0.05 * kick, y: 1.18 + 0.03 * osc(p, 2), scale: 1.02, turn: -0.42, tilt: 0.05 - 0.035 * kick, wave: p * TAU * 2, dragX: 0.16 * kick, squash: 1 - 0.03 * kick, grabL: [at[0] + 0.26, at[1] - 0.72, at[2] - 0.02], handR: [1.2, 0.18 + 0.3 * kick, 0.4], elbowL: [0, -0.3, 0.3], elbowR: [0.3, -0.42, 0.1] },
      { eye: 'open', brow: 0.28, browY: 0.02, lookX: -1, lookY: 0.3, open: blink(t, 0.95, 2.45), mouth: 'cat', mouthX: -0.03 });
    return {};
  } },
};
