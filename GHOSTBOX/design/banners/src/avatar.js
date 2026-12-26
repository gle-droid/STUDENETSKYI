// The avatar of the bot: a sheet over a parcel, a ghost and a box at once.
// window.shot(name, size) -> a square picture; Telegram cuts a circle out of it.
import * as S from './stage.js';
import { Ghost } from './ghost.js';

const { THREE } = S;
const VIOLET = '#7a4dff';
const LOOKS = { avatar: {}, sly: { lid: 0.2, lookX: 1 } };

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
function dress(set, ghost, face) {
  // the side of the box is lavender: darker than the front, but still far from the background
  set.back.color.set('#8f6bff');
  set.back.intensity = 1.6;
  const soft = new THREE.DirectionalLight('#d9ccff', 1.15);
  soft.position.set(7, 1.5, 3);
  set.add(soft);
  ghost.body.receiveShadow = false;
  ghost.dye.value = 0;
  ghost.rim.value = 0.3;
  ghost.css = '#12101c'; // plain black eyes: a colour in them is only dirt at 40 px
  ghost.pose(
    { y: 0.03, scale: 0.98, turn: -0.5, tilt: -0.05, squash: 0.88, hideL: true, hideR: true, wave: 0.6 },
    { eye: 'open', eyeSize: 1.68, gap: 0.37, lookX: 0.5, faceX: 0.02, faceY: 0.03, mouth: 'none', blush: 0, ...face },
  );
  tape(ghost.skin, '#ffa800', 0.82);
  boxy(ghost.bodyGeo, 7);
  boxy(ghost.faceGeo, 7);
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
  c.drawImage(S.R.domElement, 0, 0, size, size);
  return cv.toDataURL('image/png').split(',')[1];
};
window.ready = true;
