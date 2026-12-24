import * as S from './stage.js';
import { SCENES } from './scenes.js';
const cvs = {}, ctxs = {}; let sets = {};
// Telegram shows the first frame while the film loads, so each loop starts at its most telling moment
const START = { ai: 0.34, messages: 0.62, business: 0.45, ai_settings: 0.57 };
window.boot = async (size = 1280, ss = 1) => {
  for (const l of ['ru', 'en']) { const c = document.createElement('canvas'); c.width = size; c.height = size / 2; document.body.append(c); cvs[l] = c; ctxs[l] = c.getContext('2d'); ctxs[l].imageSmoothingQuality = 'high'; }
  return S.initGL(ss);
};
window.info = () => Object.fromEntries(Object.entries(SCENES).map(([k, v]) => [k, v.dur]));
// phase p: 0..1 of the loop
window.frame = (key, p, langs = ['ru', 'en'], type = 'image/jpeg', q = 0.96) => {
  const sc = SCENES[key]; sets[key] ??= sc.build();
  p = (p + (START[key] ?? 0)) % 1;
  const t = p * sc.dur, look = sc.update(sets[key], t, p, sc.dur) ?? {};
  S.render(Object.fromEntries(langs.map((l) => [l, ctxs[l]])), sets[key].set, key, look);
  return langs.map((l) => cvs[l].toDataURL(type, q).split(',')[1]);
};
window.ready = true;
