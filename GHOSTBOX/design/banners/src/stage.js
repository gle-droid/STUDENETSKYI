// Renderer, studio light, camera and the two finished frames (ru, en) of one moment.
import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import TITLES from './titles.json';

export { THREE, RoundedBoxGeometry };
export const W = 1280,
  H = 640,
  FLOOR = 640 - 46 - 150; // FLOOR: the top edge of the title, in px
export let R = null;
let cam = null,
  lens = null,
  SS = 1;

// world units: 1 = 150 px at z = 0; the origin lies on the top edge of the title, in the middle of the frame
export const UNIT = 150;
export const px = (x) => (x - W / 2) / UNIT;

export function initGL(ss = 1) {
  SS = ss;
  const cv = document.createElement('canvas');
  cv.width = W * SS;
  cv.height = H * SS;
  R = new THREE.WebGLRenderer({ canvas: cv, antialias: true, alpha: true, preserveDrawingBuffer: true });
  R.setPixelRatio(1);
  R.setSize(W * SS, H * SS, false);
  R.outputColorSpace = THREE.SRGBColorSpace;
  R.toneMapping = THREE.NeutralToneMapping;
  R.toneMappingExposure = 1.0;
  R.localClippingEnabled = true;
  R.shadowMap.enabled = true;
  R.shadowMap.type = THREE.PCFShadowMap;
  const fov = 22,
    d = H / UNIT / 2 / Math.tan((fov * Math.PI) / 360);
  cam = new THREE.PerspectiveCamera(fov, W / H, 1, 60);
  // the picture plane z = 0 keeps the px scale; the view centre is the middle of the frame
  const cy = (FLOOR - H / 2) / UNIT;
  cam.position.set(0, cy, d);
  cam.lookAt(0, cy, 0);
  cam.updateProjectionMatrix();
  lens = cam.projectionMatrix.clone();
  return R.getContext().getParameter(R.getContext().VERSION);
}

// soft boxes of a photo studio: reflections on glossy things come from here
function studioEnv(accent) {
  const s = new THREE.Scene(),
    c = new THREE.Color(accent);
  const wall = new THREE.Mesh(new THREE.SphereGeometry(20, 32, 16), new THREE.MeshBasicMaterial({ color: 0x0b0b10, side: THREE.BackSide }));
  s.add(wall);
  const panel = (w, h, pos, color, k) => {
    const m = new THREE.Mesh(
      new THREE.PlaneGeometry(w, h),
      new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(k), side: THREE.DoubleSide }),
    );
    m.position.set(...pos);
    m.lookAt(0, 0, 0);
    s.add(m);
  };
  panel(9, 5, [-7, 9, 6], 0xffffff, 7.5);
  panel(3.2, 12, [-13, 1, 1], 0xf2f4ff, 5);
  panel(3, 12, [12, 2, 3], c.clone().lerp(new THREE.Color(0xffffff), 0.35), 4.2);
  panel(14, 2.4, [0, -9, 5], c, 1.4);
  panel(12, 3, [0, 10, -8], 0xffffff, 3.2);
  const g = new THREE.PMREMGenerator(R),
    t = g.fromScene(s, 0.02).texture;
  g.dispose();
  return t;
}

export class Set3 {
  constructor(accent) {
    this.accent = new THREE.Color(accent);
    this.css = accent;
    this.scene = new THREE.Scene();
    this.scene.environment = studioEnv(accent);
    this.scene.environmentIntensity = 0.66;
    const key = (this.key = new THREE.DirectionalLight(0xfff8ef, 2.5));
    key.position.set(-4.2, 7, 7.5);
    key.castShadow = true;
    key.shadow.mapSize.set(1536, 1536);
    Object.assign(key.shadow.camera, { left: -5, right: 5, top: 4.2, bottom: -2.4, near: 1, far: 22 });
    key.shadow.bias = -0.0006;
    key.shadow.normalBias = 0.025;
    key.shadow.radius = 5;
    const back = (this.back = new THREE.DirectionalLight(this.accent, 5.5));
    back.position.set(5.5, 3.2, -5);
    const back2 = new THREE.DirectionalLight(0xffffff, 1.6);
    back2.position.set(-6, 2.4, -4.5);
    this.scene.add(key, key.target, back, back2, new THREE.HemisphereLight(0xffffff, 0x8d8aa0, 0.62));
  }
  add(...o) {
    this.scene.add(...o);
    return o[0];
  }
}

// the camera operator: the whole picture, letters included, moves by x, y (px), turns by r and grows by s about the point at
const CALM = { x: 0, y: 0, r: 0, s: 1, at: [W / 2, FLOOR] };
function aim(view) {
  const { x, y, r, s, at } = { ...CALM, ...view },
    c = s * Math.cos(-r),
    q = s * Math.sin(-r),
    fx = at[0] - W / 2,
    fy = H / 2 - at[1];
  const tx = fx + x - (c * fx - q * fy),
    ty = fy - y - (q * fx + c * fy);
  cam.projectionMatrix.set(c, (-q * H) / W, 0, tx / (W / 2), (q * W) / H, c, 0, ty / (H / 2), 0, 0, 1, 0, 0, 0, 0, 1).multiply(lens);
  cam.projectionMatrixInverse.copy(cam.projectionMatrix).invert();
}
function follow(ctx, view) {
  const { x, y, r, s, at } = { ...CALM, ...view };
  ctx.translate(at[0] + x, at[1] + y);
  ctx.rotate(r);
  ctx.scale(s, s);
  ctx.translate(-at[0], -at[1]);
}

const paths = new Map();
const glyph = (d) => {
  if (!paths.has(d)) paths.set(d, new Path2D(d));
  return paths.get(d);
};

// one language of one moment: black field, the word, the soft shadow of the 3-D things on the word, the 3-D things
export function compose(ctx, key, lang, type = {}) {
  const k = ctx.canvas.width / W;
  ctx.setTransform(k, 0, 0, k, 0, 0);
  ctx.fillStyle = '#000';
  ctx.fillRect(0, 0, W, H);
  type.under?.(ctx);
  if (type.rear) ctx.drawImage(type.rear, 0, 0, W, H);
  const T = TITLES[key][lang],
    x0 = 46,
    base = FLOOR + 150;
  ctx.save();
  follow(ctx, type.cam);
  // when something stands behind the word, the word throws a soft shadow on it: white on white would melt together
  for (const deep of type.rear ? [true, false] : [false])
    T.glyphs.forEach((g, i) => {
      const cx = x0 + g.x + g.w / 2,
        b = type.letters?.(cx, i, T.glyphs.length);
      ctx.save();
      ctx.translate(cx + (b?.x ?? 0), base + (b?.y ?? 0));
      ctx.rotate(b?.r ?? 0);
      ctx.scale(b?.sx ?? 1, b?.sy ?? 1);
      ctx.translate(-g.w / 2, 0);
      if (deep) Object.assign(ctx, { shadowColor: 'rgba(4,4,24,.85)', shadowBlur: 34 * k, shadowOffsetY: -5 * k });
      ctx.scale(T.k, -T.k);
      ctx.fillStyle = type.tint?.(cx, i) ?? type.color ?? '#fff';
      ctx.fill(glyph(g.d));
      ctx.restore();
    });
  ctx.restore();
}
export const title = (key, lang) => TITLES[key][lang].glyphs.map((g) => 46 + g.x + g.w / 2);
export function render(ctxs, set, key, type = {}) {
  R.setClearColor(0x000000, 0);
  aim(type.cam);
  let rear = null;
  if (set.behind?.length) {
    // these stand behind the letters
    const front = set.scene.children.filter((o) => (o.isMesh || o.isGroup) && !set.behind.includes(o)),
      was = front.map((o) => o.visible);
    front.forEach((o) => {
      o.visible = false;
    });
    R.render(set.scene, cam);
    front.forEach((o, i) => {
      o.visible = was[i];
    });
    rear = rearc ??= document.createElement('canvas');
    rear.width = R.domElement.width;
    rear.height = R.domElement.height;
    rear.getContext('2d').drawImage(R.domElement, 0, 0);
    const b = set.behind.map((o) => o.visible);
    set.behind.forEach((o) => {
      o.visible = false;
    });
    R.render(set.scene, cam);
    set.behind.forEach((o, i) => {
      o.visible = b[i];
    });
  } else R.render(set.scene, cam);
  const sh = shadowOf(R.domElement, type);
  for (const [lang, ctx] of Object.entries(ctxs)) {
    compose(ctx, key, lang, { ...type, rear });
    const k = ctx.canvas.width / W;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    if (sh) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, (FLOOR - 30) * k, W * k, H * k);
      ctx.clip();
      ctx.globalAlpha = type.shadow ?? 0.62;
      ctx.drawImage(sh, 0, 0, W * k, H * k);
      ctx.restore();
    }
    ctx.drawImage(R.domElement, 0, 0, W * k, H * k);
  }
}
let shc = null,
  rearc = null;
function shadowOf(cv, type) {
  if (type.shadow === 0) return null;
  shc ??= document.createElement('canvas');
  shc.width = W / 2;
  shc.height = H / 2;
  const c = shc.getContext('2d');
  c.clearRect(0, 0, W / 2, H / 2);
  c.filter = 'brightness(0) blur(9px)';
  c.drawImage(cv, 5, 12, W / 2, H / 2);
  c.filter = 'none';
  return shc;
}
// some points of everything that is seen, in px: a frame is blurred by how far they go
const probe = new THREE.Vector3();
export function points(set, look = {}) {
  aim(look.cam);
  set.scene.updateMatrixWorld(true);
  const all = [];
  const see = (o, shown) => {
    shown &&= o.visible;
    if (o.isMesh) {
      const at = o.geometry.attributes.position,
        n = at?.count ?? 0,
        step = Math.max(1, Math.floor(n / 24));
      for (let i = 0; i < 24; i++) {
        if (!shown || i * step >= n) {
          all.push(null);
          continue;
        }
        probe
          .fromBufferAttribute(at, i * step)
          .applyMatrix4(o.matrixWorld)
          .project(cam);
        all.push(Math.abs(probe.x) < 1.15 && Math.abs(probe.y) < 1.15 ? [(probe.x * W) / 2, (-probe.y * H) / 2] : null);
      }
    }
    o.children.forEach((c) => see(c, shown));
  };
  see(set.scene, true);
  return all;
}
