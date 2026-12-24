// How the ghost moves. A scene says where the hem stands and how the body leans; the weight comes from here: hem and hands are late, the skirt opens in a turn.
import { LOOP, TAU, cl, trail, wrap } from './motion.js';

const LEG = 1.3; // from the middle of the body down to the hem
// foot: the height of the hem. tilt turns the body about the hem, flip about its middle
function stand(p) {
  const k = p.scale ?? 1,
    q = p.squash ?? 1,
    a = p.tilt ?? 0,
    h = LEG * q * k;
  return { ...p, x: p.x - Math.sin(a) * h, y: p.foot + Math.cos(a) * h, tilt: a + (p.flip ?? 0) };
}
const hem = (p) => {
  const h = LEG * (p.squash ?? 1) * (p.scale ?? 1);
  return [p.x + Math.sin(p.tilt) * h, p.y - Math.cos(p.tilt) * h, p.turn ?? 0];
};
// the top of the head, where hats and other things stand; up: how far above it
export const crown = (q, up = 0) => {
  const h = (1.28 * (q.squash ?? 1) + up) * (q.scale ?? 1);
  return [q.x - Math.sin(q.tilt) * h, q.y + Math.cos(q.tilt) * h];
};
// path(seconds, now): the pose at any time; what only the picture needs (where the hands hold on) may be left out unless now is true
export function act(ghost, t, path, face, { weight = 1, waves = 3 } = {}) {
  const at = (q) => stand(path(wrap(q, LOOP), false)),
    p = stand(path(t, true)),
    k = p.scale ?? 1;
  // over the end of the loop a full turn is the same as none
  const spin = p.turn ?? 0,
    late = trail((q) => {
      const h = hem(at(q));
      h[2] = spin + wrap(h[2] - spin + Math.PI, TAU) - Math.PI;
      return h;
    }, t).map((v) => v * weight);
  const c = Math.cos(p.tilt),
    s = Math.sin(p.tilt),
    lx = (c * late[0] + s * late[1]) / k,
    ly = (c * late[1] - s * late[0]) / k;
  const cy = Math.cos(spin),
    sy = Math.sin(spin),
    hand = (h) => (h ? [h[0] + cl(lx * cy, -0.5, 0.5) * 0.4, h[1] + cl(ly, -0.6, 0.6) * 0.45, h[2] ?? 0.3] : h);
  const q = {
    wave: (t / LOOP) * TAU * waves,
    ...p,
    handL: hand(p.handL),
    handR: hand(p.handR),
    dragX: (p.dragX ?? 0) + cl((lx * cy) / 1.5, -0.42, 0.42),
    dragZ: (p.dragZ ?? 0) + cl((lx * sy) / 1.4, -0.4, 0.4),
    dragY: (p.dragY ?? 0) + cl(ly * 0.5, -0.3, 0.3),
    twist: (p.twist ?? 0) + cl(late[2] * 0.5, -0.8, 0.8),
    flare: (p.flare ?? 0) + cl(Math.abs(late[2]) * 0.16, 0, 0.16),
  };
  ghost.pose(q, face);
  return q;
}
