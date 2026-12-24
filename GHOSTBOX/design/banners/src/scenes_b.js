import { THREE, Set3, px, RoundedBoxGeometry } from './stage.js';
import { Ghost, SheetGeometry } from './ghost.js';
import * as P from './props.js';
const { TAU, cl, mix, E, kf, osc, hop, ring, blink, between, wrap, knock, gloss, INK, mesh, group, box, ball, cyl, caps, torus, lathe, extrude, rounded, roundRect, bubble, star, starShape, heart, bolt, gear, cable, put } = P;
const base = (accent, extra) => { const set = new Set3(accent), g = new Ghost(accent); set.add(g.root); return { set, g, ...(extra ? extra(set, g) : {}) }; };

export const B = {
  // four characters: cap, pirate, granny, professor
  ai: { dur: 5.6, build: () => base('#ff4fc3', (set, g) => {
    const hats = [];
    { const m = gloss('#23232e', { rough: 0.62, clear: 0.15 }), h = new THREE.Group(); const top = ball(0.82, m, 0, 0.1, -0.05); top.scale.set(1.06, 0.42, 1.06); const v = ball(0.62, m, 0, -0.02, 0.62); v.scale.set(1.05, 0.13, 0.8); v.rotation.x = 0.2; h.add(top, v, ball(0.07, m, 0, 0.45, -0.05)); for (let i = 0; i < 3; i++) { const s = torus(0.815, 0.011, gloss('#ffffff', { rough: 0.5 }), 0, 0.1, -0.05); s.scale.set(1.055, 0.42, 1.055); s.rotation.y = [-0.55, 0, 0.55][i]; h.add(s); } h.position.y = 1.02; hats.push(h); }
    { const m = gloss('#17151f', { rough: 0.5, clear: 0.3 }), w = gloss('#ffc53d', { rough: 0.25, metal: 0.6 }), h = new THREE.Group(); const s = new THREE.Shape(); s.moveTo(-1.28, -0.1); s.quadraticCurveTo(-0.9, 0.16, -0.62, 0.6); s.quadraticCurveTo(0, 1.12, 0.62, 0.6); s.quadraticCurveTo(0.9, 0.16, 1.28, -0.1); s.quadraticCurveTo(0, 0.24, -1.28, -0.1); const f = extrude(s, 0.12, 0.05, m); f.position.set(0, -0.06, 0.52); f.rotation.x = -0.16; const b = f.clone(); b.position.z = -0.5; b.rotation.x = 0.2; const c = ball(0.74, m, 0, 0.16, 0); c.scale.set(1.04, 0.72, 0.9);
      const sk = group(ball(0.17, gloss('#ffffff'), 0, 0.03, 0), box(0.17, 0.1, 0.12, 0.03, gloss('#ffffff'), 0, -0.13, 0.03)); for (const k of [-1, 1]) sk.add(ball(0.045, m, k * 0.065, 0.03, 0.15)); const x1 = caps(0.032, 0.5, gloss('#ffffff'), 0, -0.05, -0.05); x1.rotation.z = 1.1; const x2 = x1.clone(); x2.rotation.z = -1.1; sk.add(x1, x2); sk.position.set(0, 0.45, 0.6); h.add(f, b, c, sk); h.position.y = 0.98; hats.push(h); }
    { const cv = document.createElement('canvas'); cv.width = cv.height = 512; const c = cv.getContext('2d'); c.fillStyle = '#e0123c'; c.fillRect(0, 0, 512, 512); for (let i = 0; i < 40; i++) { const x = (i % 8) * 64 + 32 + (Math.floor(i / 8) % 2) * 32, y = Math.floor(i / 8) * 102 + 40; c.fillStyle = i % 3 ? '#fff' : '#ffd23d'; for (let k = 0; k < 5; k++) { c.beginPath(); c.ellipse(x + Math.cos(k * TAU / 5) * 11, y + Math.sin(k * TAU / 5) * 18, 6, 9, 0, 0, TAU); c.fill(); } c.fillStyle = '#1f9a4c'; c.beginPath(); c.arc(x, y, 6, 0, TAU); c.fill(); }
      const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace; tex.wrapS = tex.wrapT = THREE.RepeatWrapping; tex.repeat.set(2, 1); const m = new THREE.MeshPhysicalMaterial({ map: tex, roughness: 0.6, side: THREE.DoubleSide });
      const geo = new SheetGeometry(96, 60, 0, TAU, 0.0, 0.69, 0.06, (v) => 0.95 * Math.pow(Math.max(0, Math.sin(Math.PI * cl((v - 0.27) / 0.42))), 0.5)), h = new THREE.Group(), s = mesh(geo, m); s.frustumCulled = false; h.add(s); h.sheet = geo;
      const red = gloss('#e0123c', { rough: 0.6, clear: 0.2 }), brow = torus(0.86, 0.05, red, 0, 0.42, 0.06); brow.visible = false; const k1 = ball(0.11, red, 0, -0.34, 1.02), l = ball(0.22, red, -0.2, -0.47, 0.98), r = ball(0.22, red, 0.2, -0.47, 0.98); l.scale.set(1, 0.55, 0.4); r.scale.set(1, 0.55, 0.4); l.rotation.z = 0.5; r.rotation.z = -0.5; h.add(k1, l, r); hats.push(h); }
    { const m = gloss('#2a2350', { rough: 0.45, clear: 0.4 }), h = new THREE.Group(), y = gloss('#ffc53d', { rough: 0.4 }); const c = cyl(0.66, 0.72, 0.36, m, 0, 0.02, 0), t = box(1.75, 0.09, 1.75, 0.035, m, 0, 0.24, 0); t.rotation.y = Math.PI / 4 + 0.12; const cord = caps(0.022, 0.6, y, 0.66, 0.02, 0.62), k = caps(0.055, 0.14, y, 0.66, -0.38, 0.62); h.add(c, t, ball(0.06, y, 0, 0.31, 0), cord, k); const cr = caps(0.02, 0.86, y, 0.33, 0.3, 0.31); cr.rotation.set(0, 0, 0); cr.rotation.z = Math.PI / 2; cr.rotation.y = -0.75; h.add(cr); h.position.y = 1.04; hats.push(h); }
    hats.forEach((h) => g.turn.add(h)); return { hats };
  }), update(s, t, p) {
    const n = 4, T = 1.4, i = Math.floor(t / T) % n, u = t - Math.floor(t / T) * T, X = px(812);
    // a quick turn on the spot: the next hat is on when the face is back
    const spin = kf(u, [[0, 0.5], [0.24, 1, E.out], [T - 0.2, 1], [T, 1.5, E.in]]), sw = Math.sin(Math.PI * cl((u - (T - 0.2)) / 0.2)) + Math.sin(Math.PI * cl(1 - u / 0.24));
    const pose = { x: X, y: 0.47 + 0.08 * hop(cl(u / 0.4)), scale: 1.13, turn: -0.26 + spin * TAU, wave: p * TAU * 4, squash: 1 + 0.14 * ring(u - 0.12, 2.4, 6) - 0.04 * cl((u - T + 0.25) * 6) };
    s.hats.forEach((h, k) => { h.visible = k === i; }); if (i === 2) s.hats[2].sheet.pose({ wave: pose.wave, squash: pose.squash, dragX: 0, dragY: 0, dragZ: 0, sway: 1 });
    if (i !== 2) s.hats[i].position.y = [1.0, 0.98, 0, 1.12][i] * pose.squash + 0.12 * hop(cl(u / 0.45));
    const b = 0.04 * osc(u, 1 / T);
    const act = [
      [{ handR: [1.0, -0.62, 0.72], handL: [-1.0, -0.62, 0.72], tilt: 0.1 + b }, { eye: 'open', lid: 0.42, mouth: 'smirk', brow: 0.2, lookX: -0.5 }],
      [{ handR: [1.35, 0.7, 0.3], elbowR: [0.3, -0.3, 0.1], handL: [-1.1, -0.5, 0.6], tilt: -0.08 + b }, { eye: 'open', mouth: 'open', say: 0.8, brow: 0.34, fang: 0, over: (c) => { c.fillStyle = '#14121f'; c.beginPath(); c.ellipse(0.33, 0.0, 0.2, 0.22, 0, 0, TAU); c.fill(); c.strokeStyle = '#14121f'; c.lineWidth = 0.045; c.beginPath(); c.moveTo(-1.1, -0.42); c.quadraticCurveTo(-0.1, -0.35, 0.33, -0.06); c.quadraticCurveTo(0.7, -0.3, 1.1, -0.36); c.stroke(); } }],
      [{ handR: [1.36, 0.52 + 0.1 * osc(u, 2.2), 0.4], elbowR: [0.3, -0.3, 0.1], handL: [-0.98, -0.5, 0.75], tilt: 0.02 + b }, { eye: 'open', eyeSize: 0.84, mouth: 'open', say: 0.35 + 0.3 * Math.abs(osc(u, 2.2)), brow: 0.42, under: (c) => { c.strokeStyle = 'rgba(20,18,31,.35)'; c.lineWidth = 0.022; for (const k of [-1, 1]) for (const d of [0, 1]) { c.beginPath(); c.moveTo(k * 0.52, 0.06 + d * 0.05); c.lineTo(k * 0.62, 0.03 + d * 0.075); c.stroke(); } } }],
      [{ handR: [1.2, 0.62, 0.5], elbowR: [0.3, -0.35, 0.1], handL: [-1.05, -0.45, 0.6], tilt: -0.03 + b }, { eye: 'open', eyeSize: 0.82, mouth: 'flat', browY: 0.03, brow: -0.12, lookX: -0.4, over: (c) => { c.strokeStyle = '#14121f'; c.lineWidth = 0.042; for (const k of [-1, 1]) { c.beginPath(); c.arc(k * 0.33, 0, 0.235, 0, TAU); c.stroke(); } c.beginPath(); c.moveTo(-0.1, -0.03); c.quadraticCurveTo(0, -0.08, 0.1, -0.03); c.moveTo(-0.565, -0.02); c.lineTo(-1.1, -0.12); c.moveTo(0.565, -0.02); c.lineTo(1.1, -0.12); c.stroke(); } }],
    ][i];
    s.g.pose({ ...pose, ...act[0], dragX: 0, sway: 1 + 2 * sw }, act[1]);
    const hits = [0, 1, 2, 3, 4].map((k) => knock(t, k * T + 0.05, 500, 0.5, 500));
    return { bump: (cx) => hits.reduce((a, f) => { const b2 = f(cx); return { y: a.y + b2.y, r: a.r + b2.r }; }, { y: 0, r: 0 }) };
  } },

  // glasses with a nose and a moustache; the ghost cannot keep a straight face
  humor: { dur: 4, build: () => base('#ffb31a', (set, g) => {
    const blk = gloss('#1a1722', { rough: 0.5, clear: 0.25 }), nose = gloss('#ff9d8a', { rough: 0.4, clear: 0.5 }), m = new THREE.Group(), brows = [];
    for (const k of [-1, 1]) { const r = torus(0.255, 0.05, blk, k * 0.35, 0, 0); m.add(r); const b = extrude(rounded([[-0.26, -0.07], [-0.2, 0.08], [0.2, 0.12], [0.27, -0.03]].map(([x, y]) => [x * k, y]), 0.06), 0.08, 0.03, blk); b.position.set(k * 0.36, 0.4, 0.02); m.add(b); brows.push(b); const leg = caps(0.035, 0.85, blk, k * 0.72, 0.03, -0.38); leg.rotation.set(Math.PI / 2, 0, k * 0.26); m.add(leg); }
    const br = torus(0.12, 0.04, blk, 0, 0.0, 0.0); br.scale.y = 0.6; const n = ball(0.2, nose, 0, -0.18, 0.14); n.scale.set(0.95, 1.12, 1.05); const n2 = ball(0.13, nose, -0.12, -0.27, 0.12), n3 = ball(0.13, nose, 0.12, -0.27, 0.12);
    const mo = new THREE.Group(); for (const k of [-1, 1]) { const a = ball(0.2, blk, k * 0.17, -0.42, 0.1); a.scale.set(1.25, 0.55, 0.55); a.rotation.z = -k * 0.32; const c = ball(0.13, blk, k * 0.38, -0.5, 0.06); c.scale.set(1.2, 0.5, 0.5); c.rotation.z = -k * 0.6; mo.add(a, c); }
    m.add(br, n, n2, n3, mo); g.turn.add(m); const tears = Array.from({ length: 6 }, () => { const o = lathe([[0, -0.13], [0.07, -0.112], [0.118, -0.06], [0.128, 0], [0.112, 0.06], [0.074, 0.13], [0.034, 0.2], [0, 0.26]], gloss('#7fd4ff', { rough: 0.08 })); set.add(o); return o; });
    return { m, brows, mo, tears };
  }), update(s, t, p) {
    const X = px(895), laugh = cl(kf(t, [[0, 0], [1.25, 0], [1.5, 1, E.out], [3.3, 1], [3.7, 0], [4, 0]])), ha = Math.abs(Math.sin(t * Math.PI * 4.2)) * laugh, hold = cl(kf(t, [[0, 0], [0.5, 0], [0.9, 1], [1.25, 1], [1.42, 0]]));
    const sq = 1 + 0.07 * ha - 0.05 * laugh - 0.05 * hold + 0.012 * hold * osc(t, 11), y = 1.13 + 0.13 * ha;
    s.m.position.set(0, 0.32 * sq + 0.02 * ha, 0.94 / Math.sqrt(sq)); s.m.rotation.set(-0.06, 0, 0.03 * osc(t, 4.2) * laugh);
    const wig = between(t, 0.12, 0.62) ? osc(t, 4) : 0; s.brows.forEach((b, i) => { b.position.y = 0.4 + 0.075 * cl(wig * (i ? 1 : -1), 0, 1) + 0.05 * ha + 0.05 * hold; });
    s.mo.position.y = 0.015 * osc(t, 8) * laugh; s.mo.scale.setScalar(1 + 0.05 * hold);
    s.g.pose({ x: X, y, scale: 1.0, turn: -0.24 + 0.1 * laugh * osc(t, 1.05), tilt: 0.05 * laugh * osc(t, 2.1) + 0.03 * osc(p, 1), nod: -0.2 * laugh, wave: p * TAU * 3, squash: sq,
      handR: mix([1.24, -0.36, 0.32], [0.62, -0.34 + 0.08 * ha, 1.0], laugh), handL: mix([-1.24, -0.36, 0.32], [-1.38, 0.3 + 0.35 * ha, 0.35], laugh), elbowL: mix([-0.02, -0.14, 0.15], [-0.2, -0.3, 0.1], laugh), elbowR: mix([0.02, -0.14, 0.15], [0.42, -0.28, 0.25], laugh) },
      { eye: laugh > 0.4 ? 'happy' : 'open', open: hold > 0.5 ? 1 : blink(t, 0.05), eyeSize: 0.86, lookX: hold > 0.3 ? 0.9 : -0.5, mouth: laugh > 0.35 ? 'open' : hold > 0.5 ? 'wavy' : 'smile', say: 0.55 + 0.45 * ha, mouthY: 0.17, mouthW: 0.2, faceY: 0, blush: 1 + hold });
    s.tears.forEach((o, i) => { const t0 = 1.65 + i * 0.27, a = (t - t0) / 0.62, k = i % 2 ? 1 : -1; if (a <= 0 || a >= 1) return put(o, 0, 0, 0, 0); const at = (a) => [X + k * (0.62 + 1.25 * a) - 0.1, 1.62 + 0.95 * hop(a * 0.72) - 1.1 * a * a], [x, yy] = at(a), [x2, y2] = at(a + 0.01); put(o, x, yy, 0.85, 1 - 0.4 * a); o.rotation.z = Math.atan2(y2 - yy, x2 - x) + Math.PI / 2; });
    const hits = [1.5, 1.74, 1.98, 2.22, 2.46, 2.7, 2.94, 3.18].map((a, i) => knock(t, a, 895, 0.42, 420));
    return { bump: (cx) => hits.reduce((a, f) => { const b = f(cx); return { y: a.y + b.y, r: a.r + b.r }; }, { y: 0, r: 0 }) };
  } },
};
