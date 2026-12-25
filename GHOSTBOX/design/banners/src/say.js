// The ghosts of `.say`: round films without sound in which every moment is drawn with every mouth, so that the bot can pick the mouth
// that fits the voice. window.boot(look), then window.frame(moment, mouth) -> a picture.
import * as S from './stage.js';
import { Ghost } from './ghost.js';
import { act } from './actor.js';
import { LOOP, blink, mix, osc, pulse } from './motion.js';
import { ball, cyl, extrude, gloss, group } from './props.js';

const { THREE } = S;
const SIZE = 480;
// how the mouth looks from silence to a shout, then the round ones for "o" and "u"
const MOUTHS = [
  null,
  { mouth: 'open', say: 0.12, mouthW: 0.1 },
  { mouth: 'open', say: 0.5, mouthW: 0.14 },
  { mouth: 'open', say: 1, mouthW: 0.18 },
  { mouth: 'o', say: 0.35 },
  { mouth: 'o', say: 1 },
];

function horn(side) {
  const red = gloss('#3a0710', { rough: 0.35 }),
    g = new THREE.Group();
  const path = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0, -0.1, 0),
    new THREE.Vector3(side * 0.16, 0.2, 0),
    new THREE.Vector3(side * 0.18, 0.46, 0.03),
    new THREE.Vector3(side * 0.05, 0.7, 0.08),
  ]);
  for (let i = 0; i <= 26; i++) {
    const k = i / 26,
      p = path.getPoint(k);
    g.add(ball(0.17 * (1 - k) ** 0.8 + 0.015, red, p.x, p.y, p.z));
  }
  g.position.set(side * 0.5, 0.98, 0.1);
  return g;
}
function bow() {
  const pink = gloss('#ff3d97', { rough: 0.3 }),
    g = new THREE.Group();
  for (const k of [-1, 1]) {
    const s = new THREE.Shape();
    s.moveTo(0, 0);
    s.bezierCurveTo(k * 0.2, 0.34, k * 0.52, 0.36, k * 0.5, 0.05);
    s.bezierCurveTo(k * 0.52, -0.28, k * 0.2, -0.26, 0, 0);
    g.add(extrude(s, 0.12, 0.05, pink));
  }
  g.add(ball(0.13, pink, 0, 0, 0.1));
  g.position.set(0.42, 1.1, 0.45);
  g.rotation.set(-0.15, 0.2, -0.32);
  return g;
}
function robot() {
  const steel = gloss('#8fa3b8', { rough: 0.22, metal: 0.9 }),
    lamp = gloss('#ff5a3c', { rough: 0.2, glow: 0.9 }),
    g = group(cyl(0.035, 0.035, 0.42, steel, 0, 1.44, 0), cyl(0.13, 0.17, 0.1, steel, 0, 1.24, 0), ball(0.115, lamp, 0, 1.7, 0));
  for (const k of [-1, 1]) {
    const ear = cyl(0.23, 0.23, 0.2, steel, k * 1.0, 0.3, 0.05);
    ear.rotation.z = Math.PI / 2;
    const bolt = cyl(0.11, 0.11, 0.14, lamp, k * 1.12, 0.3, 0.05);
    bolt.rotation.z = Math.PI / 2;
    g.add(ear, bolt);
  }
  return g;
}

export const LOOKS = {
  plain: { accent: '#7a4dff', back: ['#8a5cff', '#3b1bb0'], quiet: { mouth: 'smile' }, face: {} },
  squeak: {
    accent: '#ff5fa8',
    back: ['#ffc2dd', '#ff6fae'],
    wear: bow,
    quiet: { mouth: 'cat' },
    face: { eyeSize: 1.2, blush: 2.4 },
    quick: 2,
  },
  demon: {
    accent: '#ff2a2a',
    back: ['#a80f1b', '#230308'],
    skin: '#d8323c',
    wear: () => group(horn(-1), horn(1)),
    quiet: { mouth: 'smirk' },
    face: { brow: 0.42, browY: -0.05, lid: 0.2, blush: 0 },
  },
  robot: {
    accent: '#12c4ff',
    back: ['#4fd8ff', '#0b5c96'],
    skin: '#b9c6d3',
    metal: 0.55,
    wear: robot,
    quiet: { mouth: 'flat' },
    face: { blush: 0 },
    steps: 10,
  },
};

let look, set, ghost, wear, cam, ctx;
window.film = { frames: LOOP * 25, mouths: MOUTHS.length };
window.boot = (name) => {
  look = LOOKS[name];
  S.initGL(1);
  S.R.setSize(SIZE * 2, SIZE * 2, false);
  cam = new THREE.PerspectiveCamera(22, 1, 1, 60);
  cam.position.set(0, 0.32, 8.6);
  cam.lookAt(0, 0.12, 0);
  set = new S.Set3(look.accent);
  ghost = new Ghost(look.accent);
  set.add(ghost.root);
  if (look.skin)
    for (const m of [ghost.skin, ghost.arms[0].material]) {
      m.color.set(look.skin);
      m.metalness = look.metal ?? 0;
      m.roughness = look.metal ? 0.3 : 0.42;
    }
  if (look.wear) ghost.turn.add((wear = look.wear()));
  const cv = document.createElement('canvas');
  cv.width = cv.height = SIZE;
  document.body.append(cv);
  ctx = cv.getContext('2d');
  ctx.imageSmoothingQuality = 'high';
};
window.frame = (moment, mouth) => {
  let t = moment / 25;
  if (look.steps) t = Math.floor(t * look.steps) / look.steps; // the robot moves in jerks
  const n = look.quick ?? 1,
    say = MOUTHS[mouth],
    open = say ? (say.say ?? 0) : 0;
  const path = (q) => {
    const up = pulse(q, 0.5, 0.85, 1.7, 2.1),
      point = pulse(q, 2.7, 3.0, 3.8, 4.2),
      beat = Math.abs(osc(q, 5 * n));
    return {
      x: 0.05 * osc(q, 1),
      foot: (look.wear ? -1.72 : -1.56) + 0.035 * beat,
      scale: 1.02,
      turn: 0.16 * osc(q, 1, 0.1) + 0.1 * osc(q, 2),
      tilt: 0.045 * osc(q, 2, 0.2),
      nod: 0.03 * osc(q, 5),
      squash: 1 + 0.018 * osc(q, 5 * n, 0.15),
      handR: mix(mix([1.0, -0.44, 0.7], [0.98 + 0.09 * osc(q, 10), 0.34, 0.75], up), [0.7, -0.1 + 0.08 * osc(q, 10), 1.2], point),
      elbowR: [0.24, -0.26, 0.1],
      handL: mix([-1.0, -0.44, 0.7], [-0.72, -0.16 + 0.08 * osc(q, 10, 0.3), 1.15], up * 0.9),
      elbowL: [-0.24, -0.26, 0.1],
    };
  };
  const pose = act(
    ghost,
    t,
    (q) => path(q),
    {
      eye: 'open',
      open: blink(t, 1.2, 3.35, 3.6),
      lookX: 0.6 * osc(t, 1, 0.1),
      ...(say ?? look.quiet),
      mouthY: say ? -0.02 : 0.04,
      mouthS: say ? 1.35 : 1.15,
      ...look.face,
      browY: (look.face.browY ?? 0) + (look.face.brow === undefined ? 0 : 0.04 * open),
      faceY: -0.02 * open,
    },
  );
  if (wear) wear.scale.set(1 / Math.sqrt(pose.squash), pose.squash, 1 / Math.sqrt(pose.squash));
  S.R.setClearColor(0x000000, 0);
  S.R.render(set.scene, cam);
  const g = ctx.createRadialGradient(SIZE / 2, SIZE * 0.42, 20, SIZE / 2, SIZE / 2, SIZE * 0.62);
  g.addColorStop(0, look.back[0]);
  g.addColorStop(1, look.back[1]);
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, SIZE, SIZE);
  ctx.save();
  ctx.shadowColor = 'rgba(10,4,40,.45)';
  ctx.shadowBlur = 22;
  ctx.shadowOffsetY = 8;
  ctx.drawImage(S.R.domElement, 0, 0, SIZE, SIZE);
  ctx.restore();
  return ctx.canvas.toDataURL('image/png').split(',')[1];
};
window.ready = true;
