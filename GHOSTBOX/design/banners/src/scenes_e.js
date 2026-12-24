import { THREE, Set3, px } from './stage.js';
import { Ghost } from './ghost.js';
import * as P from './props.js';
const { TAU, cl, mix, E, kf, osc, hop, ring, blink, between, wrap, knock, gloss, INK, mesh, group, box, ball, cyl, caps, torus, lathe, extrude, rounded, roundRect, bubble, star, starShape, heart, bolt, gear, cable, put } = P;
const base = (accent, extra) => { const set = new Set3(accent), g = new Ghost(accent); set.add(g.root); return { set, g, ...(extra ? extra(set, g) : {}) }; };
const sum = (...f) => (cx) => f.reduce((a, q) => { const b = q(cx); return { y: a.y + b.y, r: a.r + b.r }; }, { y: 0, r: 0 });
const glint = (s) => { const g = extrude(rounded(Array.from({ length: 8 }, (_, i) => { const a = (i * Math.PI) / 4, q = i % 2 ? s * 0.26 : s; return [Math.cos(a) * q, Math.sin(a) * q]; }), s * 0.05), 0.03, 0.012, gloss('#ffffff', { glow: 0.6 }), 3); return g; };

export const F = {
  // photos, voice notes and messages hop into the box, the lid goes on
  archive: { dur: 4.6, build: () => base('#ffa41b', (set) => {
    const card = gloss('#f3a63a', { rough: 0.55, clear: 0.2 }), inner = gloss('#8a5410', { rough: 0.8, clear: 0 }), dark = gloss('#5e3a0c', { rough: 0.7, clear: 0 }), w = 2.0, h = 1.08, d = 1.3, k = 0.07, b = new THREE.Group();
    b.add(box(w, h, k, 0.03, card, 0, h / 2, d / 2), box(w, h, k, 0.03, inner, 0, h / 2, -d / 2), box(k, h, d, 0.03, card, -w / 2, h / 2, 0), box(k, h, d, 0.03, card, w / 2, h / 2, 0), box(w, k, d, 0.03, inner, 0, k / 2, 0));
    const lab = box(0.92, 0.5, 0.02, 0.01, gloss('#fffaf0', { rough: 0.5, clear: 0.3 }), 0, 0.46, d / 2 + 0.045); b.add(lab); for (const [y, q] of [[0.55, 0.62], [0.43, 0.44]]) { const c = caps(0.026, q, dark, (q - 0.62) / 2, y, d / 2 + 0.06); c.rotation.z = Math.PI / 2; b.add(c); } const slot = caps(0.055, 0.26, dark, 0, 0.87, d / 2 + 0.035); slot.rotation.z = Math.PI / 2; slot.scale.z = 0.2; b.add(slot);
    const lid = new THREE.Group(); lid.add(box(w + 0.16, 0.3, d + 0.18, 0.05, card, 0, 0, 0)); b.add(lid); set.add(b);
    const cv = document.createElement('canvas'); cv.width = 256; cv.height = 220; const c = cv.getContext('2d'); const gr = c.createLinearGradient(0, 0, 0, 220); gr.addColorStop(0, '#ff8f5c'); gr.addColorStop(1, '#ffd47a'); c.fillStyle = gr; c.fillRect(0, 0, 256, 220); c.fillStyle = '#fff3c9'; c.beginPath(); c.arc(182, 78, 27, 0, TAU); c.fill(); c.fillStyle = '#5a2f8f'; c.beginPath(); c.moveTo(0, 220); c.lineTo(78, 104); c.lineTo(150, 220); c.fill(); c.fillStyle = '#7d45c2'; c.beginPath(); c.moveTo(90, 220); c.lineTo(182, 130); c.lineTo(256, 210); c.lineTo(256, 220); c.fill();
    const tx = new THREE.CanvasTexture(cv); tx.colorSpace = THREE.SRGBColorSpace; const photo = group(box(0.86, 0.9, 0.07, 0.03, gloss('#ffffff', { rough: 0.5 }))); const im = mesh(new THREE.PlaneGeometry(0.7, 0.6), new THREE.MeshPhysicalMaterial({ map: tx, roughness: 0.3, clearcoat: 1 }), 0, 0.07, 0.038); photo.add(im);
    const voice = group(extrude(roundRect(1.25, 0.5, 0.25), 0.13, 0.05, gloss('#2aa8ff'))); const play = ball(0.15, gloss('#ffffff'), -0.38, 0, 0.09); play.scale.z = 0.35; voice.add(play); [0.1, 0.2, 0.13, 0.26, 0.16, 0.09].forEach((q, i) => voice.add(caps(0.025, q, gloss('#ffffff'), -0.12 + i * 0.115, 0, 0.12)));
    const items = [photo, bubble(1.15, 0.6, gloss('#ffffff'), { ink: '#ffa41b', tail: 1, lines: [0.85, 0.5] }), voice, bubble(1.05, 0.58, gloss('#7a4dff'), { tail: -1, lines: 'dots' })]; items.forEach((o) => set.add(o)); return { b, lid, items };
  }), update(s, t, p) {
    const X = px(1030), bx = px(625), h = 1.08, shut = 3.15, lift = kf(t, [[0, 1], [2.75, 1], [shut, 0, E.in], [3.85, 0], [4.25, 1, E.back], [4.6, 1]]), pat = t - 3.45;
    s.b.position.set(bx, 0, 0); s.b.rotation.set(0, 0.14, ring(t - shut, 3.6, 6) * 0.05); s.b.scale.y = 1 - 0.06 * Math.max(0, ring(t - shut, 2.4, 6)) - 0.05 * Math.max(0, ring(pat, 3, 8));
    s.lid.position.set(0.5 * lift, h + 0.04 + 0.72 * lift, 0); s.lid.rotation.z = -0.62 * lift;
    s.items.forEach((o, i) => { const t0 = -0.55 + i * 0.72, a = (t - t0) / 1.0, a2 = (t + 4.6 - t0) / 1.0, u = a >= 0 && a <= 1 ? a : a2 >= 0 && a2 <= 1 ? a2 : -1; if (u < 0) return put(o, 0, 0, 0, 0); const e = u; put(o, mix(-4.9, bx - 0.05, 1 - (1 - e) ** 1.25), mix(0.7, 0.55, e) + 1.75 * hop(Math.min(1, e * 0.93)) * 1.0, mix(0.55, 0.0, E.io(e)), 1 - 0.34 * cl((e - 0.72) / 0.28)); if (e > 0.965) o.visible = false; o.rotation.set(0, 0.15, mix(0.5, -0.75, e)); });
    const joy = t > shut && t < 4.2, hand = [bx + 0.5 * lift + mix(0.84, 1.02, 1 - lift), h + 0.04 + 0.72 * lift - 0.62 * lift, 0.7];
    s.g.pose({ x: X, y: 1.16 + 0.03 * osc(p, 2) + 0.08 * hop(pat / 0.3), scale: 1.0, turn: -0.4, tilt: 0.05 + 0.05 * (1 - lift), wave: p * TAU * 3, squash: 1 + 0.07 * ring(t - shut, 2.6, 6), grabL: hand, elbowL: [0, -0.18, 0.2], handR: joy ? [1.3, 0.7 + 0.1 * osc(t, 2.4), 0.4] : [1.26, -0.34, 0.3], elbowR: joy ? [0.3, -0.3, 0.1] : [0.02, -0.14, 0.15] },
      { eye: joy ? 'happy' : 'open', open: blink(t, 1.15), lookX: kf(wrap(t, 0.72), [[0, -1.1], [0.72, -0.7]]), lookY: 0.2, mouth: joy ? 'open' : 'smile', say: 0.9 });
    return { bump: sum(knock(t, shut, 640, 1.1), ...[0.45, 1.17, 1.89, 2.61].map((q) => knock(t, q, 640, 0.28, 220))) };
  } },

  // the stopwatch ticks, the ghost keeps time
  tasks: { dur: 4, build: () => base('#1fe0c0', (set) => {
    const mint = gloss('#1fe0c0', { rough: 0.25 }), white = gloss('#ffffff', { rough: 0.5, clear: 0.4, glow: 0.22 }), ink = gloss('#1b1830', { rough: 0.5 }), red = gloss('#ff3d57', { rough: 0.25 }), w = new THREE.Group(), R = 1.02;
    const rim = cyl(R, R, 0.42, mint); rim.rotation.x = Math.PI / 2; const tor = torus(R - 0.02, 0.1, mint, 0, 0, 0.21), dial = cyl(R - 0.1, R - 0.1, 0.04, white, 0, 0, 0.22); dial.rotation.x = Math.PI / 2; w.add(rim, tor, dial);
    for (let i = 0; i < 12; i++) { const a = (i / 12) * TAU, c = caps(i % 3 ? 0.02 : 0.034, i % 3 ? 0.07 : 0.13, ink, Math.sin(a) * 0.75, Math.cos(a) * 0.75, 0.25); c.rotation.z = -a; w.add(c); }
    const crown = new THREE.Group(); crown.add(cyl(0.1, 0.1, 0.22, mint, 0, R + 0.1, 0), cyl(0.21, 0.21, 0.2, red, 0, R + 0.28, 0)); w.add(crown); const side = new THREE.Group(); side.add(cyl(0.075, 0.075, 0.2, mint, 0, R + 0.08, 0), cyl(0.13, 0.13, 0.12, mint, 0, R + 0.2, 0)); side.rotation.z = -0.72; w.add(side);
    const hand = new THREE.Group(); hand.add(caps(0.042, 0.72, red, 0, 0.27, 0), ball(0.1, red)); hand.position.z = 0.3; w.add(hand); set.add(w); return { w, hand, crown };
  }), update(s, t, p) {
    const X = px(960), wx = px(560), tick = 0.5, n = Math.floor(t / tick + 1e-6), u = t - n * tick, step = 1 - Math.exp(-16 * u) * Math.cos(34 * u), beat = Math.exp(-12 * u), side = n % 2 ? 1 : -1, sway = mix(-side, side, E.back(cl(u / 0.26)));
    s.w.position.set(wx, 1.2 + 0.02 * osc(p, 2), 0); s.w.rotation.set(0, 0.22, 0.035 * ring(u, 5, 9) * side); s.w.scale.setScalar(1 + 0.02 * beat); s.hand.rotation.z = -((n - 1 + step) / 8) * TAU;
    s.g.pose({ x: X + 0.05 * sway, y: 1.16 + 0.05 * hop(u / 0.3), scale: 1.0, turn: -0.3, tilt: 0.1 * sway, wave: p * TAU * 4, squash: 1 + 0.035 * ring(u, 4, 8), handR: [1.28, -0.24 + 0.12 * sway, 0.3], grabL: [wx + 1.06, 1.12, 0.34], elbowL: [0, -0.25, 0.2], elbowR: [0.06, -0.16, 0.14] },
      { eye: n % 8 === 7 ? 'happy' : 'open', open: blink(t, 1.27, 2.77), lookX: -1, lookY: -0.1, mouth: n % 8 === 7 ? 'open' : n % 2 ? 'cat' : 'smile', say: 0.8 });
    // the word is a progress bar of ticks: one step to the right on every beat
    const at = 100 + (n % 8) * 155; return { bump: (cx) => { const w = Math.exp(-(((cx - at) / 120) ** 2)); return { y: -16 * w * hop(u / 0.36), r: 0 }; } };
  } },

  // the crown
  pro: { dur: 4, build: () => base('#ffc21a', (set, g) => {
    const gold = gloss('#ffc62b', { rough: 0.22, metal: 0.12, glow: 0.08 }), c = new THREE.Group(), n = 5, R = 0.64;
    c.add(lathe([[R + 0.0, -0.02], [R + 0.05, 0], [R + 0.05, 0.12], [R + 0.0, 0.14], [R - 0.05, 0.12], [R - 0.05, 0], [R, -0.02]], gold)); const g2 = new THREE.CylinderGeometry(R + 0.1, R, 0.62, 140, 14, true), pos = g2.attributes.position; for (let i = 0; i < pos.count; i++) { const x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i), a = Math.atan2(x, z), k = (y + 0.31) / 0.62, saw = Math.abs(((a / TAU) * n * 2 + 20) % 2 - 1); pos.setY(i, 0.08 + k * (0.18 + 0.5 * Math.pow(saw, 1.25))); } g2.computeVertexNormals();
    c.add(mesh(g2, gloss('#ffc62b', { rough: 0.22, metal: 0.12, glow: 0.08, side: THREE.DoubleSide }))); for (let i = 0; i < n; i++) { const a = ((i + 0.5) / n) * TAU + Math.PI / n; const q = R + 0.12; c.add(ball(0.1, gloss('#ffffff', { rough: 0.2 }), Math.sin(a) * q, 0.82, Math.cos(a) * q), ball(0.095, gloss(['#ff3d6e', '#2aa8ff', '#7a4dff', '#25d366', '#ff3d6e'][i]), Math.sin(a) * (R + 0.04), 0.26, Math.cos(a) * (R + 0.04))); }
    set.add(c); const gl = Array.from({ length: 5 }, () => { const o = glint(0.22); set.add(o); return o; }); return { c, gl };
  }), update(s, t, p) {
    const X = px(880), k = 1.04, up = 0.55, down = 1.5, a = cl((t - up) / (down - up)), fly = hop(a), y = 0.3 + 0.03 * osc(p, 2) + 0.12 * hop((t - up + 0.02) / 0.35), sq = 1 - 0.09 * kf(t, [[up - 0.32, 0], [up - 0.08, 1], [up + 0.06, -0.8], [up + 0.35, 0]]) - 0.13 * Math.max(0, ring(t - down, 2.4, 6)) + 0.05 * Math.min(0, ring(t - down, 2.4, 6)) * -1, tl = 0.05 * osc(p, 1), tr = -0.2 + 0.08 * osc(p, 1, 0.2), proud = between(t, 1.75, 3.6);
    const top = [X - Math.sin(tl) * 1.0 * k, y + (1.28 * sq - 0.27) * k * Math.cos(tl)];
    s.c.position.set(top[0], top[1] + 0.58 * fly, 0); s.c.scale.setScalar(k * 0.98); s.c.rotation.set(0.1 + 0.1 * fly, tr + a * TAU, tl + 0.05 * ring(t - down, 3, 6));
    s.g.pose({ x: X, y, scale: k, turn: tr, tilt: tl, wave: p * TAU * 3, squash: sq, handR: proud ? [0.98, -0.5, 0.62] : a > 0 && a < 1 ? [1.28, 0.8, 0.35] : [1.12, -0.36, 0.6], handL: proud ? [-0.98, -0.5, 0.62] : a > 0 && a < 1 ? [-1.28, 0.8, 0.35] : [-1.12, -0.36, 0.6], elbowL: [-0.46, 0.02, 0.05], elbowR: [0.46, 0.02, 0.05] },
      { eye: between(t, down, 1.95) ? 'happy' : 'open', lid: proud && t > 1.95 ? 0.36 : 0, lookY: a > 0 && a < 1 ? -1.4 : 0, lookX: -0.3, open: blink(t, 0.2, 3.7), mouth: a > 0 && a < 1 ? 'open' : between(t, down, 1.95) ? 'open' : 'smirk', say: 0.6, faceY: 0.03 });
    s.gl.forEach((o, i) => { const t0 = [1.62, 1.9, 2.25, 2.6, 2.95][i], q = (t - t0) / 0.6, at = [[-0.95, 0.72], [0.98, 0.5], [0.2, 0.98], [-0.6, 0.2], [0.75, 0.85]][i]; put(o, top[0] + at[0], top[1] + at[1] * 0.9, 1.0, hop(q)); o.rotation.z = q * 1.2; });
    return { bump: sum(knock(t, down, 420, 0.9, 600)) };
  } },

  // up the bars
  admin: { dur: 4, build: () => base('#b6f02c', (set) => {
    const H = [0.32, 0.58, 0.84, 1.1, 1.38], cols = ['#1fb8ff', '#1fe0c0', '#7be23c', '#b6f02c', '#ffd21f'], bars = H.map((h, i) => { const g = new THREE.Group(); const m = box(0.95, 1, 0.9, 0.1, gloss(cols[i], { rough: 0.28 }), 0, 0.5, 0); g.add(m); g.m = m; set.add(g); return g; }); return { bars, H };
  }), update(s, t, p) {
    const x = (i) => px(262 + i * 166), S = 0.52, jump = 0.44, land = [0, 1, 2, 3].map((i) => 1.72 + i * 0.44 + jump - 0.44), back = [0.75, 1.55], first = 1.68, hitB = Array(5).fill(-9);
    // 0..0.75 joy on top, a long jump back, then four hops up
    let i0 = 4, i1 = 4, u = 0, k = 0.62; if (t < back[0]) u = 0; else if (t < back[1]) { i0 = 4; i1 = 0; u = (t - back[0]) / (back[1] - back[0]); k = 0.5; } else if (t < first) { i0 = i1 = 0; u = 0; } else { const j = Math.min(3, Math.floor((t - first) / 0.5)), q = (t - first - j * 0.5) / 0.4; if (t >= first + 4 * 0.5 - 0.1) { i0 = i1 = 4; u = 0; } else { i0 = j; i1 = j + 1; u = cl(q); k = j === 3 ? 0.4 : 0.58; } }
    const hits = [[back[1], 0], [first + 0.4, 1], [first + 0.9, 2], [first + 1.4, 3], [first + 1.9, 4]], dip = (i) => hits.reduce((m, [a, b]) => m + (b === i ? ring(t - a, 2.6, 6) + ring(t + 4 - a, 2.6, 6) : 0), 0);
    s.bars.forEach((b, i) => { b.position.set(x(i), 0, -0.1); b.scale.y = s.H[i] * (1 - 0.17 * dip(i)); });
    const hy = (i) => s.H[i] * (1 - 0.17 * dip(i)), y = mix(hy(i0), hy(i1), u) + k * hop(u), X = mix(x(i0), x(i1), u), dir = i1 === i0 ? 0 : Math.sign(i1 - i0), grounded = dip(i1), joy = t < back[0] || t > first + 1.9;
    const jj = joy ? 0.09 * Math.abs(Math.sin((t > 2 ? t - 4 : t) * TAU * 1.35)) : 0;
    s.g.pose({ x: X, y: y + 1.12 * S + jj, z: 0.05, scale: S, turn: dir * 0.5 - 0.1, tilt: -dir * 0.14 * Math.sin(Math.PI * u), wave: p * TAU * 5, dragX: -dir * 0.3 * Math.sin(Math.PI * u), dragY: 0.1 * hop(u), squash: 1 + 0.12 * hop(u) - 0.24 * Math.max(0, grounded), handR: joy ? [1.3, 0.95, 0.3] : [1.35, 0.35, 0.3], handL: joy ? [-1.3, 0.95, 0.3] : [-1.35, 0.35, 0.3], elbowL: [-0.25, -0.2, 0.1], elbowR: [0.25, -0.2, 0.1] },
      { eye: joy ? 'happy' : 'open', lookX: dir, mouth: 'open', say: joy ? 1 : 0.6, brow: joy ? undefined : 0.24 });
    return { bump: sum(...hits.map(([a, i]) => knock(t, a, 262 + i * 166, i === 0 ? 0.9 : 0.5, 200))) };
  } },

  // a hug for the star
  donate: { dur: 4, build: () => base('#ff5c9a', (set) => {
    const st = star(0.7, gloss('#ffc41f', { rough: 0.2 }), 0.4), hs = Array.from({ length: 5 }, (_, i) => { const h = i % 2 ? star(0.22, gloss('#ffc41f', { rough: 0.2 }), 0.3) : heart(0.2, gloss('#ff3d7a')); set.add(h); return h; }); set.add(st); return { st, hs };
  }), update(s, t, p) {
    const X = px(895), sway = osc(p, 1), sqz = Math.max(0, osc(p, 2, -0.1)) ** 2, tl = 0.09 * sway;
    s.st.position.set(X - 0.02 + 0.05 * sway, 0.55 + 0.02 * osc(p, 2), 1.12); s.st.rotation.set(0.04, 0.08 * sway, tl * 1.4 + 0.02); s.st.scale.set(1 - 0.09 * sqz, 1 + 0.05 * sqz, 1);
    s.g.pose({ x: X, y: 1.22 + 0.02 * osc(p, 2), scale: 1.04, turn: 0.1 * sway, tilt: tl, nod: 0.06, wave: p * TAU * 2, squash: 1 + 0.02 * osc(p, 2), handL: [-0.5 + 0.08 * sqz, -0.72, 1.26], handR: [0.5 - 0.08 * sqz, -0.72, 1.26], elbowL: [-0.62, -0.1, 0.32], elbowR: [0.62, -0.1, 0.32] },
      { eye: between(t, 1.55, 2.6) ? 'happy' : 'heart', eyeSize: 1.05 + 0.1 * sqz, mouth: 'open', say: 0.55 + 0.35 * sqz, blush: 1.5, faceY: -0.18 });
    s.hs.forEach((h, i) => { const a = wrap(t - i * 0.8, 4) / 2.2; if (a >= 1) return put(h, 0, 0, 0, 0); const k = i % 2 ? 1 : -1; put(h, X + k * (1.05 + 0.75 * a + 0.12 * osc(a, 1.5)) , 1.0 + 1.75 * a, 0.7, E.back(cl(a * 5)) * (1 - E.in(cl((a - 0.72) / 0.28)))); h.rotation.set(0, 0.6 * osc(a, 1), -k * 0.25 + 0.2 * osc(a, 1.3)); });
    return {};
  } },

  // shouting through the megaphone
  subscribe: { dur: 3.6, build: () => base('#2aabee', (set) => {
    const w = gloss('#ffffff', { rough: 0.3 }), b = gloss('#2aabee', { rough: 0.25 }), d = gloss('#0b4f78', { rough: 0.6 }), m = new THREE.Group(); const horn = lathe([[0.17, 0], [0.2, 0.35], [0.33, 0.75], [0.62, 1.12], [0.7, 1.16], [0.7, 1.22], [0.6, 1.2], [0.3, 0.8], [0.12, 0.4], [0.001, 0.38]], gloss('#ffffff', { rough: 0.3, side: THREE.DoubleSide })); horn.rotation.z = Math.PI / 2; const rim = torus(0.67, 0.065, b, -1.19, 0, 0); rim.rotation.y = Math.PI / 2; const back = cyl(0.23, 0.2, 0.34, b, 0.12, 0, 0); back.rotation.z = Math.PI / 2; const grip = box(0.17, 0.52, 0.17, 0.07, b, -0.1, -0.36, 0); grip.rotation.z = 0.16; const deep = cyl(0.3, 0.12, 0.02, d, -0.75, 0, 0); deep.rotation.z = Math.PI / 2; m.add(horn, rim, back, grip, deep); set.add(m);
    const waves = Array.from({ length: 6 }, (_, i) => { const a = mesh(new THREE.TorusGeometry(1, 0.05, 14, 48, 1.25), i % 2 ? w : b); a.geometry.rotateZ(Math.PI - 0.625); set.add(a); return a; }); return { m, waves };
  }), update(s, t, p) {
    const X = px(985), T = 1.2, n = Math.floor(t / T + 1e-6), u = t - n * T, yell = kf(u, [[0, 0], [0.2, -0.25, E.soft], [0.32, 1, E.out], [0.78, 0.85], [0.98, 0, E.io], [T, 0]]), v = Math.max(0, yell), sh = v * osc(t, 16) * 0.02, tilt = 0.12, m = [X - 1.12 - 0.06 * v, 1.16 + sh, 0.95];
    s.m.position.set(...m); s.m.rotation.set(0, -0.28, -0.2 + 0.05 * v + sh); s.m.scale.setScalar(0.92 + 0.07 * v);
    s.waves.forEach((o, i) => { const t0 = Math.floor(i / 2) * T + 0.32 + (i % 2) * 0.2, a = wrap(t - t0, 3 * T) / 0.75; if (a >= 1) return put(o, 0, 0, 0, 0); const r = 0.35 + 1.75 * E.out(a); put(o, m[0] - 1.0, m[1] + 0.22, 0.75, r); o.rotation.set(0, 0.2, -0.2); const fat = (1 - a) ** 0.8; o.scale.set(r, r, Math.max(0.02, r * fat)); o.visible = a < 0.96; });
    s.g.pose({ x: X + 0.12 * v, y: 1.16 + 0.02 * osc(p, 3) + 0.06 * v, scale: 1.0, turn: -0.5, tilt: -0.05 - 0.09 * yell, wave: p * TAU * 3, squash: 1 + 0.07 * yell, dragX: 0.2 * v, sway: 1 + 2 * v, grabL: [m[0] - 0.02, m[1] - 0.5, 1.02], elbowL: [-0.05, -0.2, 0.2], handR: [1.28, 0.15 + 0.6 * v, 0.35], elbowR: [0.28, -0.3, 0.1] },
      { eye: v > 0.4 ? 'squint' : 'open', open: blink(u, 0.12), lookX: -1, brow: 0.2 + 0.15 * v, mouth: 'open', say: 0.2 + 0.8 * v });
    return { bump: (cx) => { const w = Math.exp(-(((cx - 420) / 460) ** 2)) * v; return { y: 4.6 * w * Math.sin(t * 88 + cx), r: 0.014 * w * Math.sin(t * 79 + cx * 0.7) }; } };
  } },
};
