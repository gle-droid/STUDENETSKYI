import { THREE, Set3, px } from './stage.js';
import { Ghost } from './ghost.js';
import * as P from './props.js';
const { TAU, cl, mix, E, kf, osc, hop, ring, blink, between, wrap, knock, gloss, INK, mesh, group, box, ball, cyl, caps, torus, lathe, extrude, rounded, roundRect, bubble, star, starShape, heart, bolt, gear, cable, put } = P;
const base = (accent, extra) => { const set = new Set3(accent), g = new Ghost(accent); set.add(g.root); return { set, g, ...(extra ? extra(set, g) : {}) }; };
const sum = (...f) => (cx) => f.reduce((a, q) => { const b = q(cx); return { y: a.y + b.y, r: a.r + b.r }; }, { y: 0, r: 0 });

export const C = {
  // a message is thrown away, the ghost pulls it back out
  messages: { dur: 4.6, build: () => base('#2f7bff', (set) => {
    const steel = gloss('#39405c', { rough: 0.35 }), dark = gloss('#141726', { rough: 0.8, clear: 0 }), bin = new THREE.Group();
    bin.add(lathe([[0.001, 0], [0.5, 0], [0.54, 0.05], [0.66, 1.02], [0.7, 1.05], [0.7, 1.11], [0.62, 1.11], [0.5, 0.1], [0.001, 0.08]], steel)); for (let i = 0; i < 14; i++) { const a = (i / 14) * TAU, c = caps(0.03, 0.66, steel, Math.sin(a) * 0.61, 0.52, Math.cos(a) * 0.61); c.rotation.set(0.115 * Math.cos(a), 0, -0.115 * Math.sin(a)); bin.add(c); }
    bin.add(cyl(0.56, 0.52, 0.02, dark, 0, 0.6, 0));
    const hinge = new THREE.Group(); hinge.position.set(-0.7, 1.13, 0); const lid = group(lathe([[0.001, 0.12], [0.3, 0.11], [0.68, 0.05], [0.74, 0.0], [0.72, -0.03], [0.001, -0.02]], steel), torus(0.11, 0.035, steel, 0, 0.17, 0)); lid.position.x = 0.7; hinge.add(lid); bin.add(hinge); set.add(bin);
    const b = bubble(1.75, 0.94, gloss('#2f7bff'), { lines: [0.92, 0.7, 0.45], tail: 1 }); set.add(b); return { bin, hinge, b };
  }), update(s, t, p) {
    const X = px(985), bx = px(600), home = [bx + 0.05, 2.02, 0.25], inn = [bx, 0.75, 0], fall = 1.15, shut = 1.52, grab = 2.3, out = 2.5;
    const lift = kf(t, [[0, 0], [fall, 0], [fall + 0.3, 1, E.in], [out, 1], [out + 0.3, 0, E.back], [4.6, 0]]), inside = t > fall + 0.26 && t < out;
    const shiver = between(t, 0.75, fall) ? osc(t, 13) * 0.05 : 0, float = 0.05 * osc(p, 2) * (1 - lift);
    put(s.b, mix(home[0], inn[0], lift) + shiver, mix(home[1], inn[1], lift) + float, mix(home[2], inn[2], lift), inside ? 0 : mix(1, 0.52, lift)); s.b.rotation.set(0, 0.12 - 0.1 * lift, 0.04 * osc(p, 1) + lift * -0.9 + ring(t - out - 0.2, 2, 5) * 0.3);
    s.bin.position.set(bx, 0, 0); s.bin.rotation.z = ring(t - shut, 4, 7) * 0.09 + (between(t, grab - 0.15, out) ? osc(t, 8) * 0.03 : 0); s.bin.scale.y = 1 + ring(t - shut, 3, 7) * -0.1;
    s.hinge.rotation.z = kf(t, [[0, 2.0], [fall + 0.28, 2.0], [shut, 0, E.in], [grab - 0.3, 0], [grab, 2.15, E.back], [4.6, 2.0]]);
    const reach = kf(t, [[0, 0], [grab - 0.35, 0], [grab, 1, E.io], [out, 1], [3.5, 1], [3.95, 0]]), lean = kf(t, [[0, 0], [1.6, 0], [2.2, 1], [out, 1], [out + 0.35, -0.35, E.out], [3.2, 0]]), scared = between(t, fall + 0.05, 1.95), joy = t > out + 0.05 && t < 4.1;
    const target = t < out ? [bx + 0.3, 1.12, 0.3] : [s.b.position.x + 0.72, s.b.position.y - 0.36, 0.3], rest = [X - 1.12, 0.72, 0.7];
    s.g.pose({ x: X - 0.36 * lean, y: 1.16 + 0.03 * osc(p, 2) + 0.12 * hop((t - fall - 0.1) / 0.3) + 0.14 * hop((t - out - 0.1) / 0.35), scale: 1.0, turn: -0.34, tilt: 0.16 * lean, wave: p * TAU * 3, squash: 1 + 0.1 * ring(t - fall - 0.1, 2.4, 6) + 0.1 * ring(t - out - 0.15, 2.2, 5),
      grabL: mix(rest, target, reach), elbowL: [0, -0.12, 0.15], handR: scared ? [1.0, 0.36, 0.85] : joy ? [1.3, 0.75 + 0.1 * osc(t, 2.5), 0.4] : [1.26, -0.34, 0.3], elbowR: scared || joy ? [0.3, -0.3, 0.1] : [0.02, -0.14, 0.15] },
      { eye: joy ? 'happy' : 'open', eyeSize: scared ? 1.12 : 1, open: scared ? 1 : blink(t, 0.45), lookX: -1, lookY: t > fall && t < out ? 0.8 : -0.2, mouth: scared ? 'o' : joy ? 'open' : t > 1.9 && t < out ? 'wavy' : 'smile', say: scared ? 1 : 0.9, brow: t > 1.9 && t < out ? 0.36 : scared ? -0.3 : undefined, browY: scared ? 0.05 : 0 });
    return { bump: sum(knock(t, shut, 600, 0.9), knock(t, out + 0.02, 600, 0.6)) };
  } },

  // a toy hammer against the red button
  tools: { dur: 3.2, build: () => base('#ff7a1a', (set) => {
    const cv = document.createElement('canvas'); cv.width = 1024; cv.height = 128; const c = cv.getContext('2d'); c.fillStyle = '#ffc61a'; c.fillRect(0, 0, 1024, 128); c.fillStyle = '#17151f'; for (let i = -2; i < 18; i++) { c.beginPath(); c.moveTo(i * 64, 128); c.lineTo(i * 64 + 32, 128); c.lineTo(i * 64 + 96, 0); c.lineTo(i * 64 + 64, 0); c.fill(); }
    const tx = new THREE.CanvasTexture(cv); tx.colorSpace = THREE.SRGBColorSpace; tx.wrapS = THREE.RepeatWrapping; tx.repeat.set(1.5, 1); tx.anisotropy = 8;
    const b = new THREE.Group(), hz = new THREE.MeshPhysicalMaterial({ map: tx, roughness: 0.35, clearcoat: 0.8 }); b.add(cyl(0.92, 0.98, 0.34, hz, 0, 0.17, 0), torus(0.9, 0.06, gloss('#17151f'), 0, 0.35, 0)); b.children[1].rotation.x = Math.PI / 2; b.add(cyl(0.86, 0.9, 0.06, gloss('#17151f'), 0, 0.36, 0));
    const red = gloss('#ff2b2b', { rough: 0.18 }), cap = lathe([[0.001, 0.34], [0.36, 0.31], [0.6, 0.22], [0.7, 0.08], [0.7, -0.3], [0.001, -0.3]], red); b.add(cap); set.add(b);
    const h = new THREE.Group(), y = gloss('#ffcf33'), o = gloss('#ff5a1f'); h.add(caps(0.085, 1.45, y, 0, 0.75, 0)); const head = new THREE.Group(); head.position.y = 1.55; const drum = cyl(0.3, 0.3, 0.62, o); drum.rotation.z = Math.PI / 2; head.add(drum);
    for (const k of [-1, 1]) { for (let i = 0; i < 3; i++) { const r = torus(0.3, 0.075, y, k * (0.36 + i * 0.105), 0, 0); r.rotation.y = Math.PI / 2; head.add(r); } const e = cyl(0.37, 0.37, 0.14, o, k * 0.72, 0, 0); e.rotation.z = Math.PI / 2; head.add(e); } h.add(head); set.add(h); return { b, cap, h, head };
  }), update(s, t, p) {
    const X = px(925), bx = px(520), hit = [0.62, 1.42], a = kf(t, [[0, -0.26], [0.36, -0.42], [0.62, 1.44, E.in], [0.74, 1.3, E.out], [0.86, 1.42, E.in], [1.02, 1.4], [1.24, 0.25, E.out], [1.42, 1.44, E.in], [1.54, 1.28, E.out], [1.68, 1.42, E.in], [2.1, 1.42], [2.75, -0.26, E.io], [3.2, -0.26]]);
    const press = Math.max(...hit.map((q) => (t < q ? 0 : Math.exp(-5 * (t - q))))), swing = cl((a + 0.5) / 1.9), gx = X - 1.02 - 0.12 * swing, gy = mix(1.08, 0.86, swing);
    s.b.position.set(bx, 0, 0); s.b.scale.y = 1 - 0.1 * press; s.cap.position.y = 0.6 - 0.22 * press;
    s.h.position.set(gx, gy, 0.42); s.h.scale.setScalar(0.84); s.h.rotation.set(0, 0, a); s.head.scale.set(1 + 0.16 * press, 1 - 0.12 * press, 1);
    const at = (d) => [gx - Math.sin(a) * d, gy + Math.cos(a) * d, 0.42], happy = between(t, 1.75, 2.75);
    s.g.pose({ x: X + 0.1 * (1 - swing), y: 1.04 + 0.1 * press + 0.02 * osc(p, 2), scale: 0.92, turn: -0.36 - 0.1 * swing, tilt: mix(-0.08, 0.15, swing), wave: p * TAU * 2, squash: 1 + 0.06 * (1 - swing) - 0.06 * press, dragX: 0.14 * press, grabL: at(0.1), handR: [1.3, 0.1 + 0.35 * swing, 0.3], elbowL: [-0.1, -0.1, 0.2], elbowR: [0.25, -0.2, 0.1] },
      { eye: happy ? 'happy' : press > 0.45 ? 'squint' : 'open', brow: happy ? undefined : 0.4, lookX: -1, lookY: 0.4, mouth: happy ? 'open' : 'open', say: happy ? 0.8 : 0.35 + 0.5 * press, open: 1 });
    return { bump: sum(knock(t, hit[0], 520, 1.5, 420), knock(t, hit[1], 520, 1.7, 420)) };
  } },

  // running on top of the big gear
  settings: { dur: 4, build: () => base('#14d8b4', (set) => {
    const a = gear(1.2, 12, gloss('#14d8b4', { rough: 0.3 }), 0.42, 0.34), b = gear(0.86, 8, gloss('#ffc53d', { rough: 0.3 }), 0.4, 0.32), c = gear(0.62, 6, gloss('#ff5d6c', { rough: 0.3 }), 0.4, 0.32); set.add(a, b, c); set.behind = [a, b, c]; return { a, b, c };
  }), update(s, t, p) {
    const X = px(860), turn = (p * TAU * 4) / 12, cy = 0.02, step = p * 8;
    put(s.a, X, cy, -0.5); s.a.rotation.set(0, 0, turn); put(s.b, X - 1.92, 0.42, -0.5); s.b.rotation.z = -turn * (12 / 8) + 0.2; put(s.c, X + 1.6, 0.86, -0.5); s.c.rotation.z = -turn * (12 / 6) + 0.12;
    const run = osc(p, 8), off = 0.09 * osc(p, 1), tip = between(t, 2.35, 3.25) ? hop((t - 2.35) / 0.9) : 0;
    s.g.pose({ x: X + off + 0.1 * tip, y: cy + 1.2 + 0.68 + 0.06 * Math.abs(run) + 0.05 * tip, z: -0.3, scale: 0.64, turn: 0.34, tilt: -0.05 + 0.06 * osc(p, 2) + 0.2 * tip * osc(t, 1.6), wave: p * TAU * 8, dragX: -0.22 - 0.1 * tip, squash: 1 + 0.03 * run,
      handR: [1.42, 0.3 + 0.24 * osc(p, 4) + 0.25 * tip, 0.35], handL: [-1.42, 0.3 - 0.24 * osc(p, 4) + 0.25 * tip, 0.35], elbowL: [-0.15, 0.1, 0], elbowR: [0.15, 0.1, 0] },
      { eye: 'open', eyeSize: tip > 0.2 ? 1.12 : 1, lookX: 0.6, lookY: 0.7, open: blink(t, 1.1), mouth: tip > 0.2 ? 'wavy' : 'open', say: 0.45, brow: tip > 0.2 ? -0.32 : 0.16 });
    return { shadow: 0.5 };
  } },
};
