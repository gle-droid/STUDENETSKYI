// Three shots for the profile: every flash catches another face. Then the frame turns over and the show is over.
import { THREE, Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, TAU, between, blink, dent, hop, letters, mix, osc, pulse, quake, ramp, ring, sp, thud } from '../motion.js';
import { extrude, gloss, group, roundRect } from '../props.js';

const X = px(885),
  SHOTS = [1.5, 2.2, 2.9],
  SPIN = [3.52, 4.12];
// the poses: how the frame hangs, where the body is, how it turns
const POSES = [
    { tl: 0.03, tr: -0.12, dx: 0, up: 0 },
    { tl: 0.17, tr: -0.34, dx: -0.12, up: 0.02 },
    { tl: -0.18, tr: 0.32, dx: 0.12, up: 0.06 },
    { tl: 0.06, tr: 0.02, dx: 0, up: -0.12 },
    { tl: 0.03, tr: -0.12, dx: 0, up: 0 },
  ],
  WHEN = [0, SHOTS[0] - 0.17, SHOTS[1] - 0.3, SHOTS[2] - 0.3, SPIN[0] - 0.06];
const pose = (t, key, f = 3, z = 0.5) =>
  sp(
    t,
    POSES.map((p, i) => [WHEN[i], p[key]]),
    f,
    z,
  );
export default {
  build() {
    const set = new Set3('#ff7a59'),
      g = new Ghost('#ff7a59'),
      sh = roundRect(2.72, 2.92, 0.1),
      hole = new THREE.Path(),
      w = 1.17,
      y0 = -0.98,
      y1 = 1.27;
    hole.moveTo(-w, y0);
    hole.lineTo(-w, y1);
    hole.lineTo(w, y1);
    hole.lineTo(w, y0);
    hole.closePath();
    sh.holes.push(hole);
    const f = group(extrude(sh, 0.09, 0.025, gloss('#ffffff', { rough: 0.42, clear: 0.5 })));
    set.add(g.root, f);
    return { set, g, f };
  },
  update(s, t) {
    const n = WHEN.filter((a) => t >= a).length - 1,
      shot = SHOTS.findLast((a) => t >= a) ?? -9,
      light = Math.exp(-10 * (t - shot)) * (t - shot < 1 ? 1 : 0),
      spin = ramp(t, ...SPIN, E.lin),
      over = hop(spin);
    s.set.key.intensity = 2.5 + 9 * light;
    s.set.scene.environmentIntensity = 0.66 + 1.1 * light;
    const tl = pose(t, 'tl'),
      dx = pose(t, 'dx'),
      pop = SHOTS.reduce((m, a) => m + ring(t - a, 2.6, 7), 0),
      land = dent(t - SPIN[1], 2.6, 7);
    s.f.scale.setScalar(0.87 * (1 + 0.07 * pop));
    s.f.position.set(X + dx * 0.55, 1.24 + 0.015 * osc(t, 2) + pose(t, 'up') * 0.3 + 0.34 * over - 0.07 * land, 0.95 + 0.7 * over);
    s.f.rotation.set(-0.04, pose(t, 'tr') * 0.16 + TAU * E.soft(spin), 0.012 * osc(t, 1) + tl * 0.7 + 0.12 * Math.sin(TAU * spin));
    const free = pulse(t, SPIN[0] - 0.02, SPIN[0] + 0.1, SPIN[1] - 0.1, SPIN[1]),
      c = Math.cos(s.f.rotation.z),
      q = Math.sin(s.f.rotation.z),
      hold = (side) => [X + dx * 0.55 + side * 1.07 * c + 0.74 * q, 1.24 - 0.74 * c + side * 1.07 * q, 1.08];
    const face = [
      { eye: 'open', mouth: 'open', say: 0.7, lookX: 0.1 },
      { eyeL: 'closed', eye: 'open', mouth: 'smirk', fang: 1, brow: 0.14 },
      { eye: 'star', eyeSize: 1.1, mouth: 'o', say: 0.5, brow: -0.2, browY: 0.04 },
      {
        eye: 'squint',
        mouth: 'open',
        say: 1,
        over: (g) => {
          g.fillStyle = '#ff5a76';
          g.strokeStyle = '#12101c';
          g.lineWidth = 0.02;
          g.beginPath();
          g.roundRect(-0.075, 0.36, 0.15, 0.24, 0.075);
          g.fill();
          g.stroke();
          g.beginPath();
          g.moveTo(0, 0.38);
          g.lineTo(0, 0.5);
          g.stroke();
        },
      },
      { eye: between(t, SPIN[0], 4.5) ? 'happy' : 'open', mouth: 'open', say: 0.85 - 0.15 * ramp(t, 4.55, 4.95), lookX: 0.1 },
    ][n];
    act(
      s.g,
      t,
      (z, now) => {
        const j = SHOTS.reduce((m, a) => m + 0.1 * hop((z - a + 0.3) / 0.26), 0),
          sh = SHOTS.reduce((m, a) => m + ring(z - a + 0.06, 2.6, 7), 0),
          sp0 = ramp(z, ...SPIN, E.lin),
          l = dent(z - SPIN[1], 2.4, 6.5),
          get = pulse(z, 1.12, 1.24, 1.3, 1.4);
        return {
          x: X + pose(z, 'dx'),
          foot: -0.12 + j * (z > 1.2 ? 1 : 0),
          scale: 0.86,
          turn: pose(z, 'tr') + 0.03 * osc(z, 1),
          tilt: pose(z, 'tl') + 0.01 * osc(z, 2),
          nod: 0.08 * get,
          squash:
            1 +
            0.012 * osc(z, 2) +
            0.13 * sh -
            0.07 * get -
            0.09 * pulse(z, SPIN[0] - 0.16, SPIN[0] - 0.02, SPIN[0], SPIN[0] + 0.05) +
            0.07 * hop(sp0) -
            0.2 * l,
          ...(now
            ? {
                grabL: mix(hold(-1), [X - 1.2, 1.75, 0.6], free),
                grabR: mix(hold(1), [X + 1.2, 1.75, 0.6], free),
                elbowL: [-0.3, -0.2, 0.05],
                elbowR: [0.3, -0.2, 0.05],
              }
            : {}),
        };
      },
      { open: blink(t, 0.7, 4.65), ...face },
    );
    const zoom = SHOTS.reduce((m, a, i) => m + (t >= a ? (0.055 + 0.012 * i) * Math.exp(-7 * (t - a)) : 0), 0),
      end = quake(t, SPIN[1], 0.6);
    // the flash lights the room for a moment
    const flash = 0.7 * Math.exp(-24 * (t - shot)) * (t - shot < 0.3 ? 1 : 0),
      under = (c) => {
        if (flash < 0.01) return;
        const q = c.createRadialGradient(885, 300, 60, 885, 300, 980);
        q.addColorStop(0, `rgba(255,250,244,${flash})`);
        q.addColorStop(0.45, `rgba(255,246,238,${0.5 * flash})`);
        q.addColorStop(1, 'rgba(255,244,236,0)');
        c.fillStyle = q;
        c.fillRect(0, 0, 1280, 640);
      };
    return {
      under,
      cam: { ...end, s: 1 + zoom, at: [885, 420] },
      letters: letters(
        ...SHOTS.map((a) => thud(t, a, 885, { k: 0.45, reach: 420, toss: 12 })),
        thud(t, SPIN[1], 885, { k: 0.7, toss: 26 }),
      ),
    };
  },
};
