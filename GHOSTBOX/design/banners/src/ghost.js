// The GHOSTBOX ghost: a parametric sheet body with a wavy hem, two stub arms and a drawn face.
// Everything is a pure function of its arguments, so any frame can be rendered on its own.
import * as THREE from 'three';
import { mix } from './motion.js';

export const TAU = Math.PI * 2;
export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const lerp = (a, b, k) => a + (b - a) * k;
export const smooth = (a, b, x) => {
  const k = clamp((x - a) / (b - a));
  return k * k * (3 - 2 * k);
};

const R = 0.94,
  DOME = 0.98,
  SHOULDER = 0.3,
  SIDE = 1.42,
  SPLIT = 0.44,
  FLARE = 0.13,
  LOBES = 7;

// a point of the sheet: th 0 = straight at the camera, v 0 = crown, 1 = hem
function sheet(th, v, p, out) {
  let r,
    y,
    w = 0;
  if (v < SPLIT) {
    const a = ((v / SPLIT) * Math.PI) / 2;
    r = R * Math.pow(Math.sin(a), 0.94);
    y = SHOULDER + DOME * Math.cos(a);
  } else {
    const s = (v - SPLIT) / (1 - SPLIT);
    w = smooth(0.25, 1, s);
    r = R * (1 + 0.025 * Math.sin(Math.PI * s) + FLARE * s * s);
    y = SHOULDER - s * SIDE;
    const f = Math.sin((th * LOBES) / 2 + p.wave / 2);
    r += 0.075 * w * Math.cos(th * LOBES + p.wave + Math.PI);
    y -= 0.24 * w * w * Math.pow(Math.abs(f), 0.75) - 0.1 * w;
  }
  const sq = p.squash,
    xz = 1 / Math.sqrt(sq);
  r *= 1 + p.fat * Math.sin(Math.PI * Math.min(1, v * 1.25)) + p.flare * w;
  y *= sq;
  const d = (DOME + SHOULDER) * sq - y; // distance from the crown: lower parts trail behind
  const a = th + p.twist * d * d * 0.15;
  let x = Math.sin(a) * r * xz,
    z = Math.cos(a) * r * 0.94 * xz;
  x += p.dragX * d * d * 0.22 + p.sway * Math.sin(d * 1.5 - p.wave) * d * 0.05;
  y += p.dragY * d * d * 0.12;
  z += p.dragZ * d * d * 0.2;
  out.set(x, y, z);
  return out;
}

export class SheetGeometry extends THREE.BufferGeometry {
  constructor(nu, nv, th0, th1, v0, v1, lift = 0, open = null) {
    super();
    Object.assign(this, { nu, nv, th0, th1, v0, v1, lift, open }); // open(v): half the angle left free in front
    const n = (nu + 1) * (nv + 1);
    this.setAttribute('position', new THREE.BufferAttribute(new Float32Array(n * 3), 3).setUsage(THREE.DynamicDrawUsage));
    this.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(n * 3), 3).setUsage(THREE.DynamicDrawUsage));
    const uv = new Float32Array(n * 2),
      idx = [];
    // v of the texture follows the arc length, so the drawing is not stretched
    const len = [0],
      a = new THREE.Vector3(),
      b = new THREE.Vector3(),
      rest = restPose();
    for (let j = 1; j <= nv; j++) {
      sheet(0, lerp(v0, v1, (j - 1) / nv), rest, a);
      sheet(0, lerp(v0, v1, j / nv), rest, b);
      len.push(len[j - 1] + a.distanceTo(b));
    }
    this.arc = len[nv];
    this.span = (th1 - th0) * R;
    for (let j = 0; j <= nv; j++)
      for (let i = 0; i <= nu; i++) {
        const k = j * (nu + 1) + i;
        uv[k * 2] = i / nu;
        uv[k * 2 + 1] = 1 - len[j] / len[nv];
        if (i < nu && j < nv) {
          const q = k + nu + 1;
          idx.push(k, q, k + 1, q, q + 1, k + 1);
        }
      }
    this.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    this.setIndex(idx);
  }
  pose(p) {
    const P = this.attributes.position.array,
      N = this.attributes.normal.array;
    const a = new THREE.Vector3(),
      b = new THREE.Vector3(),
      c = new THREE.Vector3(),
      e = 0.004;
    const du = new THREE.Vector3(),
      dv = new THREE.Vector3();
    for (let j = 0; j <= this.nv; j++) {
      const v = lerp(this.v0, this.v1, j / this.nv),
        vv = Math.max(v, 0.006);
      const gap = this.open ? this.open(v) : 0;
      for (let i = 0; i <= this.nu; i++) {
        const th = lerp(this.th0 + gap, this.th1 - gap, i / this.nu),
          k = (j * (this.nu + 1) + i) * 3;
        sheet(th, v, p, a);
        sheet(th + e, vv, p, b);
        sheet(th - e, vv, p, c);
        du.subVectors(b, c);
        sheet(th, Math.min(1, vv + e), p, b);
        sheet(th, Math.max(0, vv - e), p, c);
        dv.subVectors(b, c);
        dv.cross(du).normalize();
        if (!isFinite(dv.x) || dv.lengthSq() < 0.5) dv.set(0, 1, 0);
        P[k] = a.x + dv.x * this.lift;
        P[k + 1] = a.y + dv.y * this.lift;
        P[k + 2] = a.z + dv.z * this.lift;
        N[k] = dv.x;
        N[k + 1] = dv.y;
        N[k + 2] = dv.z;
      }
    }
    this.attributes.position.needsUpdate = this.attributes.normal.needsUpdate = true;
  }
}

// fat: a full chest, flare: the hem spreads, twist: the hem is late in a turn
export const restPose = () => ({ wave: 0, squash: 1, dragX: 0, dragY: 0, dragZ: 0, sway: 1, fat: 0, flare: 0, twist: 0 });

// a stub arm: a soft tapered tube from the shoulder to the hand
class ArmGeometry extends THREE.BufferGeometry {
  constructor(rings = 22, sides = 20) {
    super();
    this.rings = rings;
    this.sides = sides;
    const n = (rings + 1) * (sides + 1),
      idx = [];
    this.setAttribute('position', new THREE.BufferAttribute(new Float32Array(n * 3), 3).setUsage(THREE.DynamicDrawUsage));
    for (let j = 0; j < rings; j++)
      for (let i = 0; i < sides; i++) {
        const k = j * (sides + 1) + i,
          q = k + sides + 1;
        idx.push(k, k + 1, q, q, k + 1, q + 1);
      }
    this.setIndex(idx);
  }
  pose(from, via, to, r0, r1) {
    const P = this.attributes.position.array,
      c = new THREE.QuadraticBezierCurve3(from, via, to);
    const len = c.getLength(),
      up = new THREE.Vector3(0, 0, 1),
      t = new THREE.Vector3(),
      n = new THREE.Vector3(),
      b = new THREE.Vector3(),
      o = new THREE.Vector3();
    const cap = clamp(r1 / Math.max(len, 0.01), 0.05, 0.6);
    for (let j = 0; j <= this.rings; j++) {
      // the last part of the rings closes the round end
      const k = j / this.rings,
        body = clamp(k / 0.62),
        end = clamp((k - 0.62) / 0.38);
      const s = body * (1 - cap * 0.35);
      c.getPoint(s, o);
      c.getTangent(Math.min(s, 0.999), t).normalize();
      if (!j) {
        if (Math.abs(t.dot(up)) > 0.9) up.set(0, 1, 0);
        n.crossVectors(t, up).normalize();
      } else n.addScaledVector(t, -n.dot(t)).normalize();
      b.crossVectors(t, n).normalize();
      const rr = lerp(r0, r1, body) * (end ? Math.cos((end * Math.PI) / 2) : 1);
      o.addScaledVector(t, Math.sin((end * Math.PI) / 2) * r1);
      for (let i = 0; i <= this.sides; i++) {
        const a = (i / this.sides) * TAU,
          q = (j * (this.sides + 1) + i) * 3;
        P[q] = o.x + (n.x * Math.cos(a) + b.x * Math.sin(a)) * rr;
        P[q + 1] = o.y + (n.y * Math.cos(a) + b.y * Math.sin(a)) * rr;
        P[q + 2] = o.z + (n.z * Math.cos(a) + b.z * Math.sin(a)) * rr;
      }
    }
    this.attributes.position.needsUpdate = true;
    this.computeVertexNormals();
    // weld the seam of the normals
    const N = this.attributes.normal.array;
    for (let j = 0; j <= this.rings; j++) {
      const a = j * (this.sides + 1) * 3,
        z = a + this.sides * 3;
      for (let q = 0; q < 3; q++) {
        const m = (N[a + q] + N[z + q]) / 2;
        N[a + q] = N[z + q] = m;
      }
    }
  }
}

// ---------------------------------------------------------------- face, drawn in body units
const INK = '#12101c';
function star(c, r, inner = 0.5, n = 5) {
  c.beginPath();
  for (let i = 0; i < n * 2; i++) {
    const a = -Math.PI / 2 + (i * Math.PI) / n,
      q = i % 2 ? r * inner : r;
    c.lineTo(Math.cos(a) * q, Math.sin(a) * q);
  }
  c.closePath();
}
function heart(c, r) {
  c.beginPath();
  c.moveTo(0, r * 0.95);
  c.bezierCurveTo(-r * 1.5, -r * 0.1, -r * 0.8, -r * 1.15, 0, -r * 0.4);
  c.bezierCurveTo(r * 0.8, -r * 1.15, r * 1.5, -r * 0.1, 0, r * 0.95);
  c.closePath();
}

function eye(c, f, side, accent) {
  const kind = (side < 0 ? f.eyeL : f.eyeR) ?? f.eye ?? 'open';
  const open = clamp(f.open ?? 1),
    w = 0.142 * (f.eyeSize ?? 1),
    h = 0.212 * (f.eyeSize ?? 1);
  c.save();
  c.translate(side * (f.gap ?? 0.33), 0);
  c.lineCap = c.lineJoin = 'round';
  c.strokeStyle = c.fillStyle = INK;
  const arc = (dir) => {
    c.lineWidth = 0.058;
    c.beginPath();
    c.moveTo(-0.125, 0.045 * dir);
    c.quadraticCurveTo(0, -0.125 * dir, 0.125, 0.045 * dir);
    c.stroke();
  };
  if (kind === 'happy') arc(1);
  else if (kind === 'closed') arc(-1);
  else if (kind === 'squint') {
    c.lineWidth = 0.056;
    c.beginPath();
    c.moveTo(-0.1 * -side, -0.09);
    c.lineTo(0.09 * -side, 0);
    c.lineTo(-0.1 * -side, 0.09);
    c.stroke();
  } else if (kind === 'flat') {
    c.lineWidth = 0.058;
    c.beginPath();
    c.moveTo(-0.11, 0);
    c.lineTo(0.11, 0);
    c.stroke();
  } else if (open < 0.14) {
    c.lineWidth = 0.055;
    c.beginPath();
    c.moveTo(-0.115, 0.02);
    c.quadraticCurveTo(0, 0.055, 0.115, 0.02);
    c.stroke();
  } else if (kind === 'star' || kind === 'heart') {
    c.scale(1, open);
    c.fillStyle = kind === 'heart' ? '#ff2f5e' : accent;
    c.strokeStyle = INK;
    c.lineWidth = 0.03;
    if (kind === 'star') star(c, 0.185, 0.48);
    else heart(c, 0.155);
    c.fill();
    if (kind === 'star') c.stroke();
    c.fillStyle = 'rgba(255,255,255,.95)';
    c.beginPath();
    c.ellipse(-0.045, -0.05, 0.026, 0.034, 0.4, 0, TAU);
    c.fill();
  } else {
    const lid = f.lid ?? 0; // 0 = open wide, 0.5 = smug half-closed
    c.scale(1, open);
    c.save();
    if (lid > 0) {
      c.beginPath();
      c.rect(-0.3, -h + 2 * h * lid, 0.6, 1);
      c.clip();
    }
    c.beginPath();
    c.ellipse(0, 0, w, h, 0, 0, TAU);
    c.fill();
    c.clip();
    // the colour of the section glows at the bottom of the pupil
    c.fillStyle = accent;
    c.globalAlpha = 0.9;
    c.beginPath();
    c.ellipse((f.lookX ?? 0) * 0.02, h * 0.98, w * 0.86, h * 0.52, 0, 0, TAU);
    c.fill();
    c.globalAlpha = 1;
    c.fillStyle = INK;
    c.beginPath();
    c.ellipse((f.lookX ?? 0) * 0.03, h * 0.2 + (f.lookY ?? 0) * 0.02, w * 0.6, h * 0.62, 0, 0, TAU);
    c.fill();
    c.fillStyle = '#fff';
    const gx = -0.03 + (f.lookX ?? 0) * 0.03,
      gy = -h * 0.42 + (f.lookY ?? 0) * 0.03;
    c.beginPath();
    c.ellipse(gx, gy, 0.056, 0.072, 0.3, 0, TAU);
    c.fill();
    c.beginPath();
    c.ellipse(gx + 0.09, gy + 0.165, 0.026, 0.034, 0.3, 0, TAU);
    c.fill();
    c.restore();
    if (lid > 0) {
      c.lineWidth = 0.05;
      c.beginPath();
      c.moveTo(-w * 1.18, -h + 2 * h * lid);
      c.lineTo(w * 1.18, -h + 2 * h * lid);
      c.stroke();
    }
  }
  c.restore();
  if (f.brow !== undefined) {
    // brow: angle (>0 = angry), browY: how high
    c.save();
    c.translate(side * (f.gap ?? 0.33), -0.34 - (f.browY ?? 0));
    c.rotate(-side * f.brow);
    c.strokeStyle = INK;
    c.lineCap = 'round';
    c.lineWidth = 0.05;
    c.beginPath();
    c.moveTo(-0.085, 0);
    c.lineTo(0.085, 0);
    c.stroke();
    c.restore();
  }
}

function mouth(c, f) {
  const k = f.mouth ?? 'smile',
    o = clamp(f.say ?? 1);
  c.save();
  c.translate(f.mouthX ?? 0, 0.3 + (f.mouthY ?? 0));
  c.scale(f.mouthS ?? 1, f.mouthS ?? 1);
  c.strokeStyle = c.fillStyle = INK;
  c.lineCap = c.lineJoin = 'round';
  c.lineWidth = 0.044;
  if (k === 'smile') {
    c.beginPath();
    c.moveTo(-0.085, -0.012);
    c.quadraticCurveTo(0, 0.075, 0.085, -0.012);
    c.stroke();
  } else if (k === 'cat') {
    c.beginPath();
    c.moveTo(-0.11, -0.02);
    c.quadraticCurveTo(-0.055, 0.06, 0, -0.012);
    c.quadraticCurveTo(0.055, 0.06, 0.11, -0.02);
    c.stroke();
  } else if (k === 'smirk') {
    c.beginPath();
    c.moveTo(-0.08, 0.02);
    c.quadraticCurveTo(0.03, 0.055, 0.12, -0.045);
    c.stroke();
  } else if (k === 'sad') {
    c.beginPath();
    c.moveTo(-0.08, 0.04);
    c.quadraticCurveTo(0, -0.045, 0.08, 0.04);
    c.stroke();
  } else if (k === 'flat') {
    c.beginPath();
    c.moveTo(-0.075, 0.01);
    c.lineTo(0.075, 0.01);
    c.stroke();
  } else if (k === 'wavy') {
    c.beginPath();
    for (let i = 0; i <= 24; i++) c.lineTo(-0.13 + (i * 0.26) / 24, 0.01 + Math.sin((i / 24) * TAU * 1.5) * 0.024);
    c.stroke();
  } else if (k === 'o') {
    c.beginPath();
    c.ellipse(0, 0.03, 0.04 + 0.03 * o, 0.04 + 0.055 * o, 0, 0, TAU);
    c.fill();
  } else if (k === 'zip') {
    const z = clamp(f.say ?? 1);
    c.lineWidth = 0.03;
    c.beginPath();
    c.moveTo(-0.24, 0.02);
    c.lineTo(0.24, 0.02);
    c.stroke();
    c.lineWidth = 0.022;
    for (let i = 0; i <= 10; i++) {
      const x = -0.23 + i * 0.046;
      if ((x + 0.23) / 0.46 <= z) {
        c.beginPath();
        c.moveTo(x, -0.018);
        c.lineTo(x, 0.058);
        c.stroke();
      }
    }
    c.save();
    c.translate(-0.24 + 0.48 * z, 0.02);
    c.fillStyle = f.zip ?? '#b9bdd0';
    c.beginPath();
    c.roundRect(-0.028, -0.035, 0.056, 0.07, 0.015);
    c.fill();
    c.beginPath();
    c.roundRect(-0.017, 0.03, 0.034, 0.1, 0.017);
    c.fill();
    c.restore();
  } else if (k === 'open') {
    // a wide laughing mouth with a tongue
    const w = f.mouthW ?? 0.155,
      h = 0.045 + 0.2 * o;
    c.beginPath();
    c.moveTo(-w, -0.035);
    c.quadraticCurveTo(0, 0.0, w, -0.035);
    c.bezierCurveTo(w * 1.02, h * 0.75, w * 0.5, h, 0, h);
    c.bezierCurveTo(-w * 0.5, h, -w * 1.02, h * 0.75, -w, -0.035);
    c.closePath();
    c.fill();
    c.save();
    c.clip();
    c.fillStyle = '#ff5a76';
    c.beginPath();
    c.ellipse(0, h * 1.02, w * 0.68, h * 0.42, 0, 0, TAU);
    c.fill();
    c.restore();
  }
  if (f.fang) {
    c.fillStyle = '#fff';
    c.strokeStyle = INK;
    c.lineWidth = 0.02;
    c.beginPath();
    c.moveTo(0.028, 0.03);
    c.lineTo(0.05, 0.085);
    c.lineTo(0.075, 0.018);
    c.closePath();
    c.fill();
    c.stroke();
  }
  c.restore();
}

export class Ghost {
  constructor(accent, { rim = 1 } = {}) {
    this.accent = new THREE.Color(accent);
    this.css = accent;
    this.root = new THREE.Group();
    this.turn = new THREE.Group();
    this.root.add(this.turn);
    const rimColor = { value: this.accent.clone() },
      rimK = { value: rim };
    this.rim = rimK;
    this.dye = { value: 0.92 };
    this.skin = new THREE.MeshPhysicalMaterial({
      color: 0xfbfaff,
      roughness: 0.42,
      clearcoat: 0.4,
      clearcoatRoughness: 0.3,
      envMapIntensity: 0.9,
    });
    this.skin.onBeforeCompile = (s) => {
      s.uniforms.rimColor = rimColor;
      s.uniforms.rimK = rimK;
      s.uniforms.dye = this.dye;
      s.vertexShader =
        'varying float vLocalY;\n' + s.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n vLocalY = position.y;\n');
      s.fragmentShader =
        'uniform vec3 rimColor; uniform float rimK; uniform float dye; varying float vLocalY;\n' +
        s.fragmentShader
          .replace(
            '#include <color_fragment>',
            `#include <color_fragment>
         diffuseColor.rgb = mix(diffuseColor.rgb, rimColor, smoothstep(-0.3, -1.42, vLocalY) * dye);\n`,
          )
          .replace(
            '#include <opaque_fragment>',
            `float fr = pow(1.0 - clamp(dot(normalize(normal), normalize(vViewPosition)), 0.0, 1.0), 2.4);
         float low = smoothstep(0.2, -0.9, normal.y);
         outgoingLight = mix(outgoingLight, rimColor * 0.95, clamp((fr * 0.5 + low * 0.1) * rimK, 0.0, 0.85));
         #include <opaque_fragment>\n`,
          );
    };
    const inside = new THREE.MeshStandardMaterial({
      color: this.accent.clone().multiplyScalar(0.28),
      roughness: 0.9,
      side: THREE.BackSide,
    });
    this.bodyGeo = new SheetGeometry(126, 72, 0, TAU, 0, 1);
    this.body = new THREE.Mesh(this.bodyGeo, this.skin);
    this.body.castShadow = this.body.receiveShadow = true;
    this.inner = new THREE.Mesh(this.bodyGeo, inside);
    this.faceGeo = new SheetGeometry(56, 44, -1.18, 1.18, 0.2, 0.86, 0.006);
    this.cv = document.createElement('canvas');
    this.cv.width = 1400;
    this.cv.height = Math.round((1400 * this.faceGeo.arc) / this.faceGeo.span);
    this.tex = new THREE.CanvasTexture(this.cv);
    this.tex.colorSpace = THREE.SRGBColorSpace;
    this.tex.anisotropy = 16;
    this.face = new THREE.Mesh(
      this.faceGeo,
      new THREE.MeshPhysicalMaterial({
        map: this.tex,
        transparent: true,
        roughness: 0.4,
        clearcoat: 0.25,
        clearcoatRoughness: 0.25,
        envMapIntensity: 0.4,
      }),
    );
    this.face.renderOrder = 2;
    const armSkin = this.skin.clone();
    armSkin.onBeforeCompile = (s) => {
      const keep = this.dye;
      this.dye = { value: 0 };
      this.skin.onBeforeCompile(s);
      this.dye = keep;
    };
    armSkin.customProgramCacheKey = () => 'arm';
    this.arms = [-1, 1].map(() => {
      const m = new THREE.Mesh(new ArmGeometry(), armSkin);
      m.castShadow = m.receiveShadow = true;
      m.frustumCulled = false;
      return m;
    });
    for (const m of [this.body, this.inner, this.face]) m.frustumCulled = false;
    this.turn.add(this.body, this.inner, this.face, ...this.arms);
    this.materials = [this.skin, armSkin, inside, this.face.material];
  }
  drawFace(f) {
    const c = this.cv.getContext('2d'),
      k = this.cv.width / this.faceGeo.span;
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, this.cv.width, this.cv.height);
    c.setTransform(k, 0, 0, k, this.cv.width / 2 + (f.faceX ?? 0) * k, this.cv.height * 0.43 + (f.faceY ?? 0) * k);
    if (f.blush !== 0) {
      c.fillStyle = f.blushColor ?? this.css;
      c.globalAlpha = 0.34 * (f.blush ?? 1);
      for (const s of [-1, 1]) {
        c.beginPath();
        c.ellipse(s * ((f.gap ?? 0.33) + 0.2), 0.19, 0.1, 0.058, 0, 0, TAU);
        c.fill();
      }
      c.globalAlpha = 1;
    }
    if (f.under) f.under(c);
    eye(c, f, -1, this.css);
    eye(c, f, 1, this.css);
    mouth(c, f);
    if (f.over) f.over(c);
    this.tex.needsUpdate = true;
  }
  // pose: x y z, turn (yaw), tilt (roll), nod (pitch), scale, plus the sheet parameters. A hand is given in body units (handL)
  // or in the world, where a thing is (grabL); holdL from 1 to 0 lets the thing go
  pose(p, f = {}) {
    const q = (this.sheet = { ...restPose(), ...p });
    this.root.position.set(p.x ?? 0, p.y ?? 0, p.z ?? 0);
    this.root.scale.setScalar(p.scale ?? 1);
    this.turn.rotation.set(p.nod ?? 0, p.turn ?? 0, p.tilt ?? 0, 'ZYX');
    this.bodyGeo.pose(q);
    this.faceGeo.pose(q);
    this.root.updateMatrixWorld(true);
    const local = (w) => {
      const v = this.turn.worldToLocal(new THREE.Vector3(...w));
      return [v.x, v.y, v.z];
    };
    const place = (thing, hand, hold = 1) => (thing && hold ? mix(hand, local(thing), hold) : hand);
    const hands = [place(p.grabL, p.handL ?? [-1.2, -0.42, 0.28], p.holdL), place(p.grabR, p.handR ?? [1.2, -0.42, 0.28], p.holdR)];
    const sq = q.squash,
      xz = 1 / Math.sqrt(sq);
    hands.forEach((h, i) => {
      const s = i ? 1 : -1,
        from = new THREE.Vector3(s * 0.66 * xz, -0.04 * sq, 0.22),
        to = new THREE.Vector3(h[0], h[1], h[2] ?? 0.3);
      const e = (i ? p.elbowR : p.elbowL) ?? [s * 0.12, -0.12, 0.05];
      const via = from
        .clone()
        .lerp(to, 0.5)
        .add(new THREE.Vector3(e[0], e[1], e[2] ?? 0));
      this.arms[i].geometry.pose(from, via, to, p.armR ?? 0.23, p.handR0 ?? 0.175);
      this.arms[i].visible = !(i ? p.hideR : p.hideL);
    });
    this.drawFace(f);
  }
  // where the crown is, for hats: position in body units
  crown(p) {
    const o = new THREE.Vector3();
    sheet(0, 0, { ...restPose(), ...p }, o);
    return o;
  }
}
