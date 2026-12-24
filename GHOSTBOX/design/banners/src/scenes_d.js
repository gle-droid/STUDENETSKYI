import { THREE, Set3, px } from './stage.js';
import { Ghost } from './ghost.js';
import * as P from './props.js';
const { TAU, cl, mix, E, kf, osc, hop, ring, blink, between, wrap, knock, gloss, INK, mesh, group, box, ball, cyl, caps, torus, lathe, extrude, rounded, roundRect, bubble, star, starShape, heart, bolt, gear, cable, put } = P;
const base = (accent, extra) => { const set = new Set3(accent), g = new Ghost(accent); set.add(g.root); return { set, g, ...(extra ? extra(set, g) : {}) }; };
const sum = (...f) => (cx) => f.reduce((a, q) => { const b = q(cx); return { y: a.y + b.y, r: a.r + b.r }; }, { y: 0, r: 0 });

export const D = {
  // plug meets socket
  business: { dur: 4, build: () => base('#25d366', (set) => {
    const metal = gloss('#d9dde8', { rough: 0.18, metal: 1 }), white = gloss('#ffffff', { rough: 0.3 }), green = gloss('#25d366', { rough: 0.28 }), dark = gloss('#12151c', { rough: 0.5 });
    const lay = (m) => { m.rotation.z = Math.PI / 2; return m; };
    const plug = group(lay(cyl(0.27, 0.27, 0.44, white, 0.22, 0, 0)), lay(cyl(0.16, 0.25, 0.26, white, 0.55, 0, 0)), lay(torus(0.27, 0.035, green, 0.12, 0, 0))); plug.children[2].rotation.set(0, Math.PI / 2, 0); for (const k of [-1, 1]) plug.add(lay(cyl(0.042, 0.042, 0.34, metal, -0.15, k * 0.12, 0)));
    const sock = group(lay(cyl(0.33, 0.33, 0.5, green, -0.25, 0, 0)), lay(cyl(0.3, 0.17, 0.28, green, -0.62, 0, 0)), lay(cyl(0.27, 0.27, 0.03, dark, 0.005, 0, 0))); const lip = torus(0.31, 0.045, white, 0, 0, 0); lip.rotation.y = Math.PI / 2; sock.add(lip);
    const c1 = cable(green, 0.085, 90), c2 = cable(white, 0.085, 60), beads = Array.from({ length: 7 }, () => ball(0.125, gloss('#c9ffdd', { glow: 0.7 }))), rays = Array.from({ length: 9 }, () => caps(0.04, 0.22, gloss('#ffe24a', { glow: 0.7 })));
    set.add(plug, sock, c1, c2, ...beads, ...rays); return { plug, sock, c1, c2, beads, rays };
  }), update(s, t, p) {
    const X = px(815), join = 0.95, off = 3.35, gap = kf(t, [[0, 0.62], [0.35, 0.62], [0.72, 0.86, E.out], [join, 0, E.in], [off - 0.25, 0], [off, 0.06], [off + 0.12, 0.74, E.out], [4, 0.62]]), on = t > join && t < off, z = 1.16, y = 0.58 + 0.03 * osc(p, 2);
    const jolt = t > join && t < join + 0.5 ? osc(t, 14) * 0.03 * (1 - (t - join) / 0.5) : 0, L = [X - gap - 0.02, y + jolt, z], R = [X + gap + 0.02, y - jolt, z];
    s.sock.position.set(...L); s.sock.rotation.set(0, 0, 0.12 * gap); s.plug.position.set(...R); s.plug.rotation.set(0, 0, -0.1 * gap);
    s.c1.route([[L[0] - 0.7, L[1] - 0.03, z], [L[0] - 1.15, L[1] - 0.12, z - 0.05], [L[0] - 1.95, 0.27 + 0.03 * osc(p, 1), 0.7], [-3.1, 0.4, 0.4], [-3.9, 1.0, 0.2], [-5.2, 1.35, 0]]);
    s.c2.route([[R[0] + 0.62, R[1] - 0.02, z], [R[0] + 0.95, R[1] - 0.06, z - 0.05], [mix(R[0] + 0.95, 3.5, 0.5), 0.26 + 0.03 * osc(p, 1, 0.3), 0.75], [3.5, 0.55, 0.5], [4.1, 1.15, 0.25], [5.0, 1.6, 0]]);
    s.beads.forEach((b, i) => { const a = cl((t - join - 0.1) / 0.3) * cl((off - 0.1 - t) / 0.2); if (!on || a <= 0) return put(b, 0, 0, 0, 0); const k = wrap(t * 0.55 + i / 4, 1), c = i < 4 ? s.c1.curve : s.c2.curve, q = c.getPointAt(i < 4 ? 1 - k : wrap(t * 0.8 + i / 3, 1)); put(b, q.x, q.y, q.z, a * (i < 4 ? cl(k * 8) : 1)); });
    s.rays.forEach((r, i) => { const d = t - join, k = d / 0.42, a = (i / 9) * TAU + 0.35; if (d < 0 || k >= 1) return put(r, 0, 0, 0, 0); const q = 0.5 + 0.85 * E.out(k); put(r, X + Math.cos(a) * q, y + Math.sin(a) * q, 1.35, (1 - k * k) * 1.1); r.rotation.z = a - Math.PI / 2; });
    const joy = t > join + 0.08 && t < off - 0.35, strain = between(t, 0.3, join);
    s.g.pose({ x: X, y: 1.16 + 0.03 * osc(p, 2) + 0.16 * hop((t - join - 0.05) / 0.4), scale: 1.0, turn: 0.04 * osc(p, 1), tilt: 0.03 * osc(p, 2) + jolt, wave: p * TAU * 3, squash: 1 + 0.1 * ring(t - join, 2.6, 4.5) - 0.05 * (strain ? 1 : 0),
      grabL: [L[0] - 0.3, L[1] - 0.2, z + 0.1], grabR: [R[0] + 0.28, R[1] - 0.2, z + 0.1], elbowL: [-0.42, -0.12, 0.1], elbowR: [0.42, -0.12, 0.1] },
      { eye: joy ? 'star' : 'open', eyeSize: joy ? 1.1 + 0.1 * osc(t, 2) : 1, brow: strain ? 0.38 : undefined, lookY: 0.9, open: blink(t, 0.15, 3.7), mouth: joy ? 'open' : strain ? 'wavy' : 'smile', say: 0.9 });
    return { bump: sum(knock(t, join, 815, 1.2, 480), knock(t, off, 815, 0.4)) };
  } },

  // the dial goes up, the ghost goes mad
  ai_settings: { dur: 4.4, build: () => base('#b14dff', (set) => {
    const body = gloss('#211b33', { rough: 0.32 }), v = gloss('#b14dff', { rough: 0.25 }), w = gloss('#ffffff', { rough: 0.35 }), panel = new THREE.Group(); panel.add(box(2.7, 2.15, 0.5, 0.16, body, 0, 1.1, 0));
    const knob = new THREE.Group(); const k = cyl(0.56, 0.62, 0.34, v, 0, 0, 0.17); k.rotation.x = Math.PI / 2; const top = cyl(0.46, 0.46, 0.06, gloss('#d79bff', { rough: 0.3 }), 0, 0, 0.36); top.rotation.x = Math.PI / 2; knob.add(k, top, caps(0.05, 0.24, w, 0, 0.3, 0.39)); for (let i = 0; i < 20; i++) { const a = (i / 20) * TAU, r = caps(0.035, 0.2, v, Math.cos(a) * 0.6, Math.sin(a) * 0.6, 0.17); r.rotation.x = Math.PI / 2; knob.add(r); } knob.position.set(0, 1.12, 0.26); panel.add(knob);
    const leds = Array.from({ length: 13 }, (_, i) => { const a = (-225 + (i / 12) * 270) * -Math.PI / 180, m = new THREE.MeshPhysicalMaterial({ color: 0x3a3154, roughness: 0.3, clearcoat: 1 }); const o = ball(0.068, m, Math.cos(a) * 0.93, 1.12 + Math.sin(a) * 0.93, 0.28); panel.add(o); return o; }); set.add(panel); return { panel, knob, leds };
  }), update(s, t, p) {
    const X = px(985), bx = px(466), k = kf(t, [[0, 0.16], [0.5, 0.16], [0.95, 0.42], [1.2, 0.42], [1.7, 0.72], [1.9, 0.72], [2.35, 1, E.back], [3.3, 1], [3.75, 0.16, E.io], [4.4, 0.16]]), mad = cl((k - 0.75) / 0.25), sh = mad * osc(t, 12);
    s.panel.position.set(bx + 0.02 * sh, 0, 0); s.panel.rotation.set(0, 0.2, 0.012 * sh); s.knob.rotation.z = (135 - 270 * k) * Math.PI / 180;
    const ramp = ['#35e0c8', '#9be22e', '#ffc53d', '#ff7a1a', '#ff2f5e']; s.leds.forEach((o, i) => { const on = i / 12 <= k + 0.01, c = new THREE.Color(ramp[Math.min(4, Math.floor(i / 2.6))]); o.material.color.set(on ? c : new THREE.Color('#3a3154')); o.material.emissive.copy(c).multiplyScalar(on ? 0.6 + 0.35 * mad * Math.abs(osc(t, 6)) : 0); });
    const a = (140 - 60 * k) * Math.PI / 180, hand = [bx + 0.32 + 0.52 * Math.cos(-a * 0.5), 1.12 + 0.5 * Math.sin(0.9 - 1.6 * k), 0.72];
    s.g.pose({ x: X + 0.03 * sh, y: 1.15 + 0.03 * osc(p, 2) + 0.05 * mad * Math.abs(osc(t, 6)), scale: 0.98, turn: -0.4, tilt: 0.06 + 0.03 * sh, wave: p * TAU * 4, sway: 1 + 2 * mad, squash: 1 + 0.03 * sh, grabL: hand, elbowL: [0.1, -0.2, 0.25], handR: mix([1.26, -0.34, 0.3], [1.3, 0.75 + 0.12 * sh, 0.4], mad), elbowR: mix([0.02, -0.14, 0.15], [0.3, -0.3, 0.1], mad) },
      { eye: mad > 0.5 ? 'star' : 'open', eyeSize: mad > 0.5 ? 1.18 + 0.1 * sh : 1 + 0.12 * k, open: blink(t, 0.25, 4.0), lid: k < 0.3 ? 0.36 : 0, lookX: -1, mouth: mad > 0.3 ? 'open' : k > 0.35 ? 'cat' : 'flat', say: 0.9 + 0.1 * sh, brow: mad > 0.3 ? 0.35 : undefined });
    return { bump: (cx) => { const w = Math.exp(-(((cx - 560) / 560) ** 2)) * mad; return { y: 3.4 * w * Math.sin(t * 74 + cx * 0.9), r: 0.012 * w * Math.sin(t * 61 + cx) }; } };
  } },

  // afloat in a lifebuoy on the waves of the word
  help: { dur: 4, build: () => base('#ff3b4e', (set) => {
    const red = gloss('#ff3040', { rough: 0.3 }), w = gloss('#ffffff', { rough: 0.35 }), r = new THREE.Group(); const R = 1.24, q = 0.29;
    for (let i = 0; i < 8; i++) { const m = mesh(new THREE.TorusGeometry(R, q, 32, 26, TAU / 8 + 0.012), i % 2 ? w : red); m.rotation.set(Math.PI / 2, 0, (i * TAU) / 8 + 0.38); r.add(m); }
    set.add(r); return { r };
  }), update(s, t, p) {
    const X = px(895), b = osc(p, 2), tl = 0.07 * osc(p, 2, 0.22) + 0.03 * osc(p, 1);
    s.r.position.set(X, 0.42 + 0.09 * b, 0); s.r.rotation.set(0.2 + 0.05 * osc(p, 2, 0.1), 0.35 * osc(p, 1), tl * 1.3);
    const w = osc(t, 1.75);
    s.g.pose({ x: X, y: 1.12 + 0.09 * b, scale: 0.86, turn: -0.2 + 0.12 * osc(p, 1, 0.1), tilt: tl, wave: p * TAU * 2, squash: 1 - 0.02 * osc(p, 2, 0.3), handR: [1.42 + 0.16 * w, 0.86, 0.35], elbowR: [0.3, -0.3, 0.1], handL: [-1.22, -0.36, 0.72], elbowL: [-0.2, 0.05, 0.15] },
      { eye: 'open', eyeR: between(t, 2.3, 2.95) ? 'happy' : undefined, eyeL: between(t, 2.3, 2.95) ? 'happy' : undefined, open: blink(t, 0.8, 3.4), lookX: -0.5, mouth: 'open', say: 0.55 + 0.35 * Math.abs(osc(p, 3)) });
    return { bump: (cx) => ({ y: 7 * Math.sin(TAU * (p * 2) - cx * 0.0075) + 7, r: 0.016 * Math.cos(TAU * p * 2 - cx * 0.0075) }) };
  } },

  // three poses for the camera
  profile: { dur: 4.2, build: () => base('#ff7a59', (set) => {
    const sh = roundRect(2.72, 2.92, 0.1), hole = new THREE.Path(); const hw = 1.17, y0 = -0.98, y1 = 1.27; hole.moveTo(-hw, y0); hole.lineTo(-hw, y1); hole.lineTo(hw, y1); hole.lineTo(hw, y0); hole.closePath(); sh.holes.push(hole);
    const f = group(extrude(sh, 0.07, 0.025, gloss('#ffffff', { rough: 0.42, clear: 0.5 }))); set.add(f); return { f };
  }), update(s, t, p) {
    const X = px(885), T = 1.4, i = Math.floor(t / T) % 3, u = t - i * T, shot = T - 0.42, fl = u > shot ? Math.exp(-11 * (u - shot)) : 0, sp = 1 + 0.12 * ring(u, 2.2, 6);
    s.set.key.intensity = 2.5 + 7.5 * fl; s.set.scene.environmentIntensity = 0.66 + 0.9 * fl;
    const prev = (i + 2) % 3, k = E.back(cl(u / 0.3)), tl = mix([0.1, -0.12, 0.02][prev], [0.1, -0.12, 0.02][i], k), tr = mix([-0.3, 0.26, 0][prev], [-0.3, 0.26, 0][i], k), dx = mix([-0.05, 0.05, 0][prev], [-0.05, 0.05, 0][i], k);
    s.f.scale.setScalar(0.87); s.f.position.set(X + dx * 0.6, 1.24 + 0.02 * osc(p, 2), 0.95); s.f.rotation.set(-0.04, tr * 0.16, 0.05 * osc(p, 1) + tl * 0.5);
    const hold = (side) => [X + dx * 0.6 + side * 1.07, 0.5 + side * tl * 0.5, 1.08], face = [{ eye: 'open', mouth: 'open', say: 0.75, lookX: 0.2 }, { eyeL: 'closed', eye: 'open', mouth: 'smirk', fang: 1, brow: 0.12 }, { eye: 'star', mouth: 'o', say: 0.35, browY: 0.02 }][i];
    s.g.pose({ x: X + dx, y: 1.0 + 0.02 * osc(p, 3), scale: 0.86, turn: tr, tilt: tl, wave: p * TAU * 3, squash: sp, grabL: hold(-1), grabR: hold(1), elbowL: [-0.3, -0.2, 0.05], elbowR: [0.3, -0.2, 0.05] }, { ...face, open: face.eye === 'star' ? 1 : 1 });
    return { tint: () => (fl > 0.02 ? undefined : undefined) };
  } },

  // hands over the eyes, and one little peek
  privacy: { dur: 4.4, build: () => base('#5b6cff', (set) => {
    const gold = gloss('#ffc22e', { rough: 0.24 }), steel = gloss('#dfe3ee', { rough: 0.16, metal: 1 }), dark = gloss('#1a1626', { rough: 0.5 }), l = new THREE.Group(); l.add(box(1.32, 1.08, 0.52, 0.17, gold, 0, 0.54, 0), ball(0.13, dark, 0, 0.62, 0.26), box(0.1, 0.3, 0.06, 0.03, dark, 0, 0.44, 0.255)); l.children[1].scale.z = 0.25;
    const sh = new THREE.Group(); const arc = mesh(new THREE.TorusGeometry(0.4, 0.095, 20, 48, Math.PI), steel, 0, 0.36, 0); sh.add(arc, cyl(0.095, 0.095, 0.4, steel, 0.4, 0.17, 0), cyl(0.095, 0.095, 0.6, steel, -0.4, 0.07, 0)); sh.position.set(0, 1.04, 0); l.add(sh); set.add(l); return { l, sh };
  }), update(s, t, p) {
    const X = px(930), lx = px(545), snap = 2.5, peek = kf(t, [[0, 0], [0.75, 0], [1.1, 1, E.io], [snap + 0.02, 1], [snap + 0.16, 0, E.out], [4.4, 0]]), open = kf(t, [[0, 0], [0.3, 0], [0.6, 1, E.back], [snap - 0.12, 1], [snap, 0, E.in], [4.4, 0]]);
    s.l.position.set(lx, 0.12 * hop((t - snap) / 0.28), 0); s.l.rotation.set(0, 0.28, -0.04 + ring(t - snap, 3.4, 6) * 0.1); s.sh.position.y = 1.04 + 0.26 * open; s.sh.rotation.y = -0.5 * open;
    const gig = t > 2.9 ? 0.02 * osc(t, 6) * cl((4.2 - t) * 2) : 0, e = 0.33;
    s.g.pose({ x: X, y: 1.17 + 0.03 * osc(p, 2) + 0.12 * hop((t - snap) / 0.3) + gig, scale: 1.02, turn: -0.16 - 0.1 * peek, tilt: 0.05 * osc(p, 1) - 0.07 * peek, wave: p * TAU * 3, squash: 1 + 0.12 * ring(t - snap, 2.4, 5) + gig, handR0: 0.235, armR: 0.23,
      handL: [-e + 0.03, 0.46, 1.02], elbowL: [-0.68, -0.34, 0.42], handR: [e + 0.0 + 0.12 * peek, 0.46 - 0.56 * peek, 1.04], elbowR: [0.68, -0.34, 0.42] },
      { eye: 'open', open: blink(t, 1.75), lookX: kf(t, [[1.1, -1], [1.85, -1], [2.0, 0.9], [2.5, 0.9]]), mouth: between(t, 1.1, snap) ? 'cat' : t < snap ? 'smile' : 'wavy', blush: 1 + (t > snap ? 0.9 : 0) });
    return { bump: sum(knock(t, snap, 545, 1.1)) };
  } },
};
