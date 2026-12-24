// The page that renders one moment of one film: window.frame(scene, seconds) -> a picture for each language
import * as S from './stage.js';
import { FPS, LOOP, calm } from './motion.js';
import { SCENES } from './scenes.js';

const SHUTTER = 0.5 / FPS,
  STEP = 5,
  MOST = 14; // the shutter is open for half of a frame; a frame is a sum of pictures no further than STEP px from each other
const cvs = {},
  ctxs = {},
  sets = {};
window.boot = async (size = 1280, ss = 1) => {
  for (const l of ['ru', 'en']) {
    const c = document.createElement('canvas');
    c.width = size;
    c.height = size / 2;
    document.body.append(c);
    cvs[l] = c;
    ctxs[l] = c.getContext('2d', { willReadFrequently: true });
    ctxs[l].imageSmoothingQuality = 'high';
  }
  return S.initGL(ss);
};
window.scenes = () => Object.keys(SCENES);
window.film = { seconds: LOOP, fps: FPS };
// what a film costs: how many pictures each of its frames is made of
window.cost = (key, langs = ['ru', 'en']) => {
  sets[key] ??= SCENES[key].build();
  return Array.from({ length: LOOP * FPS }, (_, i) => Math.max(1, Math.min(MOST, Math.ceil(way(key, i / FPS, langs) / STEP))));
};

const at = (key, t) => calm(SCENES[key].update(sets[key], t) ?? {}, t);
const paint = (key, t, langs) => S.render(Object.fromEntries(langs.map((l) => [l, ctxs[l]])), sets[key].set, key, at(key, t));
// how far (px) the fastest thing goes while the shutter is open
function way(key, t, langs) {
  const points = (q) => {
    const look = at(key, q);
    return [
      ...S.points(sets[key].set, look),
      ...langs.flatMap((l) =>
        S.title(key, l).map((x, i, all) => {
          const b = look.letters?.(x, i, all.length) ?? {};
          return [x + (b.x ?? 0) + 75 * (b.r ?? 0), (b.y ?? 0) + 150 * (1 - (b.sy ?? 1)) + 75 * (b.r ?? 0)];
        }),
      ),
    ];
  };
  const a = points(t),
    b = points(t + SHUTTER);
  return a.reduce((m, p, i) => (p && b[i] ? Math.max(m, Math.hypot(p[0] - b[i][0], p[1] - b[i][1])) : m), 0);
}
window.frame = (key, t, langs = ['ru', 'en'], type = 'image/jpeg', q = 0.97, blur = true) => {
  sets[key] ??= SCENES[key].build();
  const n = blur ? Math.min(MOST, Math.ceil(way(key, t, langs) / STEP)) : 1;
  if (n < 2) paint(key, t, langs);
  else {
    const sum = {}; // light adds up as light: squares, not the numbers of the screen
    for (let i = 0; i < n; i++) {
      paint(key, t + (SHUTTER * i) / n, langs);
      for (const l of langs) {
        const d = ctxs[l].getImageData(0, 0, cvs[l].width, cvs[l].height).data,
          a = (sum[l] ??= new Float32Array(d.length));
        for (let j = 0; j < d.length; j++) a[j] += d[j] * d[j];
      }
    }
    for (const l of langs) {
      const out = ctxs[l].createImageData(cvs[l].width, cvs[l].height);
      for (let j = 0; j < out.data.length; j++) out.data[j] = Math.sqrt(sum[l][j] / n);
      ctxs[l].putImageData(out, 0, 0);
    }
  }
  window.samples = n;
  return langs.map((l) => cvs[l].toDataURL(type, q).split(',')[1]);
};
window.ready = true;
