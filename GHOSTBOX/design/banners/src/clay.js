// Clay of the emoji: soft paint that is lighter above and deeper below, and organic shapes that flow into one another.
import { THREE } from './stage.js';
import { mesh } from './props.js';

const range = { lo: { value: -1.2 }, hi: { value: 1.2 } }; // how low and how high the thing on the stage reaches
export function spread(root) {
  root.updateMatrixWorld(true);
  const b = new THREE.Box3().setFromObject(root);
  range.lo.value = b.min.y;
  range.hi.value = b.max.y;
}

const paints = new Map();
// low: the colour at the bottom of the thing, when it is another one
export function paint(color, { rough = 0.4, metal = 0, clear = 0.45, glow, low = '', side = THREE.FrontSide, own = false } = {}) {
  const key = [color, rough, metal, clear, glow, low, side].join();
  if (!own && paints.has(key)) return paints.get(key);
  const c = new THREE.Color(color),
    warm = c.r > 0.75 && c.g > 0.3 && c.b < 0.25, // yellow goes brown in the shade: it shines a little itself
    m = new THREE.MeshPhysicalMaterial({
      color: c,
      roughness: rough,
      metalness: metal,
      clearcoat: clear,
      clearcoatRoughness: 0.28,
      side,
      emissive: c.clone().multiplyScalar(glow ?? (warm ? 0.3 : 0.05)),
      envMapIntensity: 0.95,
    });
  const deep = low ? new THREE.Color(low) : null;
  m.onBeforeCompile = (s) => {
    Object.assign(s.uniforms, { uLo: range.lo, uHi: range.hi, uDeep: { value: deep ?? c } });
    s.vertexShader = s.vertexShader
      .replace('#include <common>', '#include <common>\nvarying float vHeight;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvHeight = (modelMatrix * vec4(transformed, 1.0)).y;');
    s.fragmentShader = s.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying float vHeight;\nuniform float uLo, uHi;\nuniform vec3 uDeep;')
      .replace(
        '#include <lights_physical_fragment>',
        `{
          float h = clamp((vHeight - uLo) / max(uHi - uLo, 0.01), 0.0, 1.0);
          vec3 c = diffuseColor.rgb;
          ${
            deep
              ? 'c = mix(uDeep, c, smoothstep(0.1, 0.75, h));'
              : `float pale = smoothstep(0.35, 0.8, min(c.r, min(c.g, c.b)));
                 vec3 low = mix(c * pow(max(c, vec3(0.002)), vec3(0.3)) * 0.93, c * vec3(0.72, 0.79, 0.95), pale);
                 vec3 high = 1.0 - (1.0 - c) * vec3(0.86, 0.84, 0.88);
                 c = mix(low, mix(c, high, smoothstep(0.55, 1.0, h)), smoothstep(-0.15, 0.7, h));`
          }
          float edge = pow(1.0 - clamp(abs(dot(normalize(vViewPosition), normal)), 0.0, 1.0), 2.6);
          diffuseColor.rgb = c * (1.0 - 0.38 * edge); // a thing keeps its outline on a white and on a black background
        }
        #include <lights_physical_fragment>`,
      );
  };
  m.customProgramCacheKey = () => `clay${deep ? 2 : 1}`;
  if (!own) paints.set(key, m);
  return m;
}

// ------------------------------------------------------------------ shapes that melt together
// a part: { e: [x, y, z], r: radius or [rx, ry, rz] }, { a: [..], b: [..], r, r2 } (a limb), { e, box: [w, h, d], round } or { fn };
// turn: [x, y, z]; k: how softly it joins what is there already; cut: it is taken out
const smooth = (a, b, k) => {
  if (k <= 0) return Math.min(a, b);
  const h = Math.max(k - Math.abs(a - b), 0) / k;
  return Math.min(a, b) - h * h * k * 0.25;
};
function part(o) {
  if (o.fn) return o.fn;
  if (o.a) {
    const [ax, ay, az] = o.a,
      [bx, by, bz] = [0, 1, 2].map((i) => o.b[i] - o.a[i]),
      l = bx * bx + by * by + bz * bz || 1e-6,
      r2 = o.r2 ?? o.r;
    return (x, y, z) => {
      const t = Math.min(1, Math.max(0, ((x - ax) * bx + (y - ay) * by + (z - az) * bz) / l));
      return Math.hypot(x - ax - bx * t, y - ay - by * t, z - az - bz * t) - o.r - (r2 - o.r) * t;
    };
  }
  const [ex, ey, ez] = o.e,
    q = new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(...(o.turn ?? [0, 0, 0]))).transpose().elements;
  const local = (f) => (x, y, z) => {
    const u = x - ex,
      v = y - ey,
      w = z - ez;
    return f(q[0] * u + q[4] * v + q[8] * w, q[1] * u + q[5] * v + q[9] * w, q[2] * u + q[6] * v + q[10] * w);
  };
  if (o.box) {
    const c = o.round ?? 0.1,
      [a, b, d] = o.box.map((s) => s / 2 - c);
    return local((x, y, z) => {
      const u = Math.abs(x) - a,
        v = Math.abs(y) - b,
        w = Math.abs(z) - d;
      return Math.hypot(Math.max(u, 0), Math.max(v, 0), Math.max(w, 0)) + Math.min(Math.max(u, v, w), 0) - c;
    });
  }
  if (typeof o.r === 'number') return local((x, y, z) => Math.hypot(x, y, z) - o.r);
  const [a, b, d] = o.r;
  return local((x, y, z) => {
    const k0 = Math.hypot(x / a, y / b, z / d),
      k1 = Math.hypot(x / (a * a), y / (b * b), z / (d * d)) || 1e-6;
    return (k0 * (k0 - 1)) / k1;
  });
}
export function clay(parts, mat, { k = 0.12, size = [1.7, 1.7, 1.2], step = 0.036 } = {}) {
  const fs = parts.map((o) => [part(o), o.k ?? k, o.cut]),
    f = (x, y, z) => {
      let d = 9;
      for (const [q, s, cut] of fs) d = cut ? -smooth(-d, q(x, y, z), s) : smooth(d, q(x, y, z), s);
      return d;
    },
    n = size.map((s) => Math.ceil((2 * s) / step) + 1),
    v = new Float32Array(n[0] * n[1] * n[2]),
    id = (i, j, l) => i + n[0] * (j + n[1] * l),
    cell = new Int32Array(v.length).fill(-1),
    pos = [],
    normals = [],
    index = [];
  for (let l = 0; l < n[2]; l++)
    for (let j = 0; j < n[1]; j++)
      for (let i = 0; i < n[0]; i++) v[id(i, j, l)] = f(i * step - size[0], j * step - size[1], l * step - size[2]);
  const E = [];
  for (let a = 0; a < 8; a++) for (const b of [1, 2, 4]) if (!(a & b)) E.push([a, a | b]);
  for (let l = 0; l < n[2] - 1; l++)
    for (let j = 0; j < n[1] - 1; j++)
      for (let i = 0; i < n[0] - 1; i++) {
        const at = (c) => v[id(i + (c & 1), j + ((c >> 1) & 1), l + (c >> 2))];
        let [x, y, z, m] = [0, 0, 0, 0];
        for (const [a, b] of E) {
          const p = at(a),
            q = at(b);
          if (p < 0 === q < 0) continue;
          const t = p / (p - q);
          x += (a & 1) + t * ((b & 1) - (a & 1));
          y += ((a >> 1) & 1) + t * (((b >> 1) & 1) - ((a >> 1) & 1));
          z += (a >> 2) + t * ((b >> 2) - (a >> 2));
          m++;
        }
        if (!m) continue;
        const w = [(i + x / m) * step - size[0], (j + y / m) * step - size[1], (l + z / m) * step - size[2]],
          e = step * 0.6,
          g = [
            f(w[0] + e, w[1], w[2]) - f(w[0] - e, w[1], w[2]),
            f(w[0], w[1] + e, w[2]) - f(w[0], w[1] - e, w[2]),
            f(w[0], w[1], w[2] + e) - f(w[0], w[1], w[2] - e),
          ],
          s = Math.hypot(...g) || 1;
        cell[id(i, j, l)] = pos.length / 3;
        pos.push(...w);
        normals.push(g[0] / s, g[1] / s, g[2] / s);
      }
  const axes = [
    [
      [1, 0, 0],
      [0, 1, 0],
      [0, 0, 1],
    ],
    [
      [0, 1, 0],
      [0, 0, 1],
      [1, 0, 0],
    ],
    [
      [0, 0, 1],
      [1, 0, 0],
      [0, 1, 0],
    ],
  ];
  for (let l = 1; l < n[2] - 1; l++)
    for (let j = 1; j < n[1] - 1; j++)
      for (let i = 1; i < n[0] - 1; i++) {
        const here = v[id(i, j, l)] < 0;
        for (const [d, a, b] of axes) {
          if (here === v[id(i + d[0], j + d[1], l + d[2])] < 0) continue;
          const c = (s, t) => cell[id(i - s * a[0] - t * b[0], j - s * a[1] - t * b[1], l - s * a[2] - t * b[2])],
            q = [c(0, 0), c(1, 0), c(1, 1), c(0, 1)];
          if (!here) q.reverse();
          index.push(q[0], q[1], q[2], q[0], q[2], q[3]);
        }
      }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  g.setIndex(index);
  return mesh(g, mat);
}
// a full heart
export const puffyHeart = (mat) =>
  clay(
    [
      {
        fn: (x, y, z) => {
          const [u, v, w] = [x / 1.03, (y + 0.12) / 1.0, z / 0.92],
            a = u * u + 1.75 * w * w + v * v - 1;
          return 0.5 * (a - v * Math.cbrt(u * u + 0.1 * w * w + 0.0004));
        },
      },
    ],
    mat,
    { step: 0.03, size: [1.35, 1.35, 1] },
  );

// ------------------------------------------------------------------ faces on a ball of the radius R
const out = (R, x, y, up = 0) => {
  const z = Math.sqrt(Math.max(0.0001, R * R - x * x - y * y)),
    k = 1 + up / R;
  return new THREE.Vector3(x * k, y * k, z * k);
};
export const spot = (R, x, y, rx, ry, mat, deep = 0.07, up = 0) => {
  const m = mesh(new THREE.SphereGeometry(1, 36, 24), mat);
  m.scale.set(rx, ry, deep);
  m.position.copy(out(R, x, y, up));
  m.lookAt(m.position.clone().multiplyScalar(2));
  m.castShadow = false;
  return m;
};
export const stroke = (R, pts, r, mat, up = 0.01) => {
  const c = new THREE.CatmullRomCurve3(pts.map(([x, y]) => out(R, x, y, up))),
    root = new THREE.Group();
  root.add(mesh(new THREE.TubeGeometry(c, 40, r, 14), mat));
  for (const p of [c.points[0], c.points.at(-1)]) root.add(mesh(new THREE.SphereGeometry(r, 18, 14), mat, ...p));
  for (const m of root.children) m.castShadow = false;
  return root;
};
