// The avatar of the bot: the ghost of the banners; there is also one with a sheet over a parcel, a ghost and a box at once.
// window.shot(name, size) -> a square picture; Telegram cuts a circle out of it.
import * as S from './stage.js';
import { Ghost, SheetGeometry } from './ghost.js';

const { THREE } = S;
const VIOLET = '#7a4dff';
const LOOKS = {
  // the round ghost of the banners
  avatar: { round: true, pose: { x: 0, y: 0.04, scale: 1.0 } },
  newyear: { round: true, hat: true, snow: true, pose: { x: -0.05, y: -0.33, scale: 0.9 }, face: { eyeSize: 1.5, faceY: 0.1 } },
  // the same sheet over a parcel
  box: {},
  boxsly: { face: { lid: 0.2, lookX: 1 } },
  boxnewyear: { hat: true, snow: true, tapeEnd: 0.6, pose: { x: -0.07, y: -0.37, scale: 0.83 }, face: { faceY: 0.15 } },
};

// no seam where the crown meets the sides: the light changes there slowly
function smooth(geo) {
  const P = geo.attributes.position.array,
    N = geo.attributes.normal.array,
    w = geo.nu + 1;
  const row = w * 3,
    near = (y) => Math.max(0, 1 - Math.abs(y - 0.3) / 0.32);
  for (let n = 0; n < 90; n++) {
    const was = N.slice();
    for (let i = row; i < N.length - row; i++) {
      const k = 0.5 * near(P[i - (i % 3) + 1]);
      if (k) N[i] = was[i] * (1 - k) + ((was[i - row] + was[i + row]) / 2) * k;
    }
  }
}

// the sheet pulled over a cube: the crown and the sides lose their roundness, the hem stays
function boxy(geo, n = 4.2) {
  const P = geo.attributes.position.array,
    R = 0.94,
    norm = (a, b) => (a ** n + b ** n) ** (1 / n);
  for (let i = 0; i < P.length; i += 3) {
    let x = P[i],
      y = P[i + 1],
      z = P[i + 2];
    if (y > 0.3) {
      const r = Math.hypot(x, z) / R,
        h = (y - 0.3) / 0.98,
        k = 1 / Math.max(0.001, norm(r, h));
      const m = Math.hypot(r, h);
      x *= k * m;
      z *= k * m;
      y = 0.3 + (y - 0.3) * k * m;
    }
    const r = Math.hypot(x, z) || 1e-6,
      k = 0.93 / Math.max(1e-6, norm(Math.abs(x) / r, Math.abs(z) / r));
    P[i] = x * k;
    P[i + 1] = y;
    P[i + 2] = z * k;
  }
  geo.computeVertexNormals();
  const N = geo.attributes.normal.array,
    w = geo.nu + 1;
  if (geo.v0 === 0) for (let i = 0; i < w * 2; i++) N.set([0, 1, 0], i * 3); // the crown is one point
  if (geo.th1 - geo.th0 > 6)
    for (let j = 0; j <= geo.nv; j++)
      for (let q = 0; q < 3; q++) {
        const a = j * w * 3 + q,
          b = a + geo.nu * 3;
        N[a] = N[b] = (N[a] + N[b]) / 2;
      }
  smooth(geo);
}

// parcel tape over the top of the cube: the thing under the sheet is a box
function tape(mat, color, end) {
  const old = mat.onBeforeCompile;
  mat.onBeforeCompile = (s) => {
    old(s);
    s.uniforms.tapeColor = { value: new THREE.Color(color) };
    s.vertexShader =
      'varying vec3 vAt;\n' + s.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n vAt = position;\n');
    s.fragmentShader =
      'uniform vec3 tapeColor; varying vec3 vAt;\n' +
      s.fragmentShader.replace(
        '#include <color_fragment>',
        `#include <color_fragment>
         float across = smoothstep(0.006, -0.006, abs(vAt.x) - 0.21);
         float along = smoothstep(-0.006, 0.006, vAt.y - ${end} - 0.02 * abs(fract(vAt.x * 12.5) * 2.0 - 1.0));
         diffuseColor.rgb = mix(diffuseColor.rgb, tapeColor, across * along);\n`,
      );
  };
  mat.customProgramCacheKey = () => 'tape';
}
// ---------------------------------------------------------------- New Year
// tufts of wool: soft bumps with a finer nap on them
const wool = (x, y, z) => {
  const bumps = (k, s) =>
    Math.sin(x * k + s + 1.9 * Math.sin(y * k * 0.6 + s)) * Math.sin(y * k + 1.7 * Math.sin(z * k * 0.7 + s)) +
    Math.sin(z * k + 1.8 * Math.sin(x * k * 0.6));
  return 0.62 * bumps(9, 0) + 0.3 * bumps(21, 2) + 0.13 * bumps(52, 4) + 0.06 * bumps(105, 1);
};
const fur = new THREE.MeshPhysicalMaterial({
  color: '#ffffff',
  roughness: 1,
  envMapIntensity: 0.8,
  sheen: 1,
  sheenColor: new THREE.Color('#ffffff'),
});
const felt = new THREE.MeshPhysicalMaterial({
  color: '#e8152b',
  roughness: 0.62,
  envMapIntensity: 0.8,
  sheen: 1,
  sheenRoughness: 0.5,
  sheenColor: new THREE.Color('#ff8a80'),
});

// a tube along a line, as thick at each point as asked; `closed`: a ring
function tube(points, thick, material, { closed = false, tufts = 0, rings = 260, sides = 90 } = {}) {
  const line = new THREE.CatmullRomCurve3(
      points.map((q) => new THREE.Vector3(...q)),
      closed,
      'centripetal',
    ),
    at = [],
    index = [];
  const o = new THREE.Vector3(),
    d = new THREE.Vector3(),
    n = new THREE.Vector3(0, 0, 1),
    b = new THREE.Vector3();
  for (let j = 0; j <= rings; j++) {
    const k = j / rings;
    line.getPointAt(k, o);
    line.getTangentAt(k, d);
    if (closed) n.set(0, 1, 0);
    n.addScaledVector(d, -n.dot(d)).normalize();
    b.crossVectors(d, n);
    for (let i = 0; i <= sides; i++) {
      const a = (i / sides) * Math.PI * 2,
        r = thick(k, a),
        x = n.x * Math.cos(a) + b.x * Math.sin(a),
        y = n.y * Math.cos(a) + b.y * Math.sin(a),
        z = n.z * Math.cos(a) + b.z * Math.sin(a);
      const q = r + tufts * wool(o.x + x * r, o.y + y * r, o.z + z * r);
      at.push(o.x + x * q, o.y + y * q, o.z + z * q);
      if (i < sides && j < rings) {
        const m = j * (sides + 1) + i,
          w = m + sides + 1;
        index.push(m, m + 1, w, w, m + 1, w + 1);
      }
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(at, 3));
  g.setIndex(index);
  g.computeVertexNormals();
  const m = new THREE.Mesh(g, material);
  m.castShadow = m.receiveShadow = true;
  m.frustumCulled = false;
  return m;
}
function pompon(r, ...p) {
  const g = new THREE.SphereGeometry(r, 300, 200),
    at = g.attributes.position;
  for (let i = 0; i < at.count; i++) {
    const [x, y, z] = [at.getX(i), at.getY(i), at.getZ(i)],
      k = 1 + 0.07 * wool(x * 1.6, y * 1.6, z * 1.6);
    at.setXYZ(i, x * k, y * k, z * k);
  }
  g.computeVertexNormals();
  const m = new THREE.Mesh(g, fur);
  m.position.set(...p);
  m.castShadow = m.receiveShadow = true;
  return m;
}
// made to measure: the hat of a square head, down to the forehead; the end of the tape looks out from under the fur
function santaHat(n) {
  const g = new THREE.Group(),
    square = (a) => (Math.abs(Math.cos(a)) ** n + Math.abs(Math.sin(a)) ** n) ** (-1 / n),
    ring = Array.from({ length: 48 }, (_, i) => {
      const a = (i / 48) * Math.PI * 2,
        r = 0.95 * square(a);
      return [r * Math.cos(a), 0, r * Math.sin(a)];
    });
  g.add(
    tube(ring, () => 0.17, fur, { closed: true, tufts: 0.022, rings: 1100, sides: 160 }),
    tube(
      [
        [0, -0.05, 0],
        [0, 0.14, 0],
        [0.05, 0.28, 0.02],
        [0.38, 0.42, 0.16],
        [0.86, 0.32, 0.42],
        [1.12, 0.02, 0.62],
        [1.17, -0.22, 0.68],
      ],
      (k, a) => 0.95 * (1 - k) ** 0.78 * (1 + (square(a) - 1) * (1 - k) ** 3) * (1 + 0.025 * Math.sin(k * 20 + Math.cos(a))) + 0.07,
      felt,
    ),
    // the crown of the head under the fold is covered too
    tube(
      [
        [0, -0.02, 0],
        [0, 0.2, 0],
        [0, 0.38, 0],
      ],
      (k, a) => 0.99 * (1 - k ** 4) ** 0.25 * square(a),
      felt,
    ),
    pompon(0.23, 1.18, -0.36, 0.7),
  );
  g.position.set(0, n === 2 ? 0.88 : 0.98, 0);
  if (n === 2) g.scale.set(0.97, 0.86, 0.97);
  return g;
}
// flat round flakes, big ones near; none on the face of the ghost
function snow(c, size) {
  c.fillStyle = '#fff';
  for (const [x, y, r] of [
    [0.2, 0.2, 13],
    [0.1, 0.42, 9],
    [0.16, 0.68, 12],
    [0.3, 0.09, 8],
    [0.9, 0.44, 11],
    [0.87, 0.68, 8],
    [0.85, 0.8, 11],
    [0.19, 0.83, 8],
    [0.07, 0.56, 6],
    [0.93, 0.57, 6],
    [0.38, 0.955, 6],
  ]) {
    c.beginPath();
    c.arc(x * size, y * size, (r * size) / 1000, 0, Math.PI * 2);
    c.fill();
  }
}

function dress(set, ghost, { face = {}, pose = {}, hat, round, tapeEnd = 0.82 }) {
  // finer than in the films: a still is looked at closely
  ghost.bodyGeo = ghost.body.geometry = ghost.inner.geometry = new SheetGeometry(640, 220, 0, Math.PI * 2, 0, 1);
  // the side of the box is lavender: darker than the front, but still far from the background
  set.back.color.set('#8f6bff');
  set.back.intensity = 1.6;
  const soft = new THREE.DirectionalLight('#d9ccff', 1.15);
  soft.position.set(7, 1.5, 3);
  set.add(soft);
  ghost.body.receiveShadow = false;
  ghost.dye.value = 0;
  ghost.rim.value = 0.3;
  if (round) {
    // the ghost of the banners as it is there
    ghost.pose(
      { turn: -0.14, tilt: -0.05, squash: 0.9, hideL: true, hideR: true, wave: 0.6, ...pose },
      {
        eye: 'open',
        eyeSize: 1.45,
        gap: 0.36,
        lookX: 0.4,
        faceY: 0.02,
        mouth: 'open',
        say: 0.55,
        mouthS: 1.35,
        mouthY: 0.05,
        blush: 1.4,
        ...face,
      },
    );
    smooth(ghost.bodyGeo);
  } else {
    ghost.css = '#12101c'; // plain black eyes: a colour in them is only dirt at 40 px
    ghost.pose(
      { y: 0.03, scale: 0.98, turn: -0.5, tilt: -0.05, squash: 0.88, hideL: true, hideR: true, wave: 0.6, ...pose },
      { eye: 'open', eyeSize: 1.68, gap: 0.37, lookX: 0.5, faceX: 0.02, faceY: 0.03, mouth: 'none', blush: 0, ...face },
    );
    tape(ghost.skin, '#ffa800', tapeEnd);
    boxy(ghost.bodyGeo, 7);
    boxy(ghost.faceGeo, 7);
  }
  if (hat) ghost.turn.add(santaHat(round ? 2 : 5));
}

window.shot = (name, size) => {
  if (!S.R) S.initGL(1);
  S.R.setSize(size * 2, size * 2, false);
  const [x, y, z, tx, ty] = [0, 2.2, 8.3, 0, -0.13],
    cam = new THREE.PerspectiveCamera(22, 1, 1, 60);
  cam.position.set(x, y, z);
  cam.lookAt(tx, ty, 0);
  const set = new S.Set3(VIOLET),
    ghost = new Ghost(VIOLET);
  set.key.shadow.mapSize.set(4096, 4096);
  set.add(ghost.root);
  dress(set, ghost, LOOKS[name]);
  S.R.setClearColor(0x000000, 0);
  S.R.render(set.scene, cam);
  const cv = document.createElement('canvas');
  cv.width = cv.height = size;
  const c = cv.getContext('2d');
  c.imageSmoothingQuality = 'high';
  c.fillStyle = '#6a3df2';
  c.fillRect(0, 0, size, size);
  if (LOOKS[name].snow) snow(c, size);
  c.drawImage(S.R.domElement, 0, 0, size, size);
  return cv.toDataURL('image/png').split(',')[1];
};
window.ready = true;
