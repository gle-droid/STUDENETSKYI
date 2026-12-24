// The ghost peeps through its hands, sees us, and is behind the letters before the lock has shut.
import { THREE, Set3, px } from '../stage.js';
import { Ghost } from '../ghost.js';
import { act } from '../actor.js';
import { E, SAG, between, blink, cl, dent, hop, hz, kf, letters, mix, osc, pulse, quake, ramp, ring, thud } from '../motion.js';
import { ball, box, cyl, gloss, mesh } from '../props.js';

const X = px(930),
  LOCK = px(540),
  PEEP = 1.22,
  SEEN = 2.0,
  JUMP = 2.1,
  TOP = 2.32,
  HID = 2.56,
  RISE = 3.5,
  OVER = 3.78,
  BACK = 4.04,
  SNAP = 2.36,
  K = 0.98,
  LOW = -1.16;
// the height of the hem: on the letters, over them, behind them, over them, on them
const foot = (t) =>
  t < TOP
    ? kf(t, [
        [JUMP, -0.16],
        [TOP, 0.42, E.out],
      ])
    : t < HID + 0.3
      ? kf(t, [
          [TOP, 0.42],
          [HID, LOW, E.fall],
        ]) -
        0.16 * dent(t - HID, 2.4, 7)
      : t < OVER
        ? kf(t, [
            [RISE, LOW],
            [OVER, 0.36, E.out],
          ])
        : kf(t, [
            [OVER, 0.36],
            [BACK, -0.16, E.fall],
          ]);
export default {
  build() {
    const set = new Set3('#5b6cff'),
      g = new Ghost('#5b6cff'),
      gold = gloss('#ffc22e', { rough: 0.24 }),
      steel = gloss('#dfe3ee', { rough: 0.16, metal: 1 }),
      dark = gloss('#1a1626', { rough: 0.5 }),
      l = new THREE.Group(),
      sh = new THREE.Group();
    const eye = ball(0.13, dark, 0, 0.62, 0.26);
    eye.scale.z = 0.25;
    l.add(box(1.32, 1.08, 0.52, 0.17, gold, 0, 0.54, 0), eye, box(0.1, 0.3, 0.06, 0.03, dark, 0, 0.44, 0.255));
    sh.add(
      mesh(new THREE.TorusGeometry(0.4, 0.095, 20, 48, Math.PI), steel, 0, 0.36, 0),
      cyl(0.095, 0.095, 0.4, steel, 0.4, 0.17, 0),
      cyl(0.095, 0.095, 0.6, steel, -0.4, 0.07, 0),
    );
    sh.position.set(0, 1.04, 0);
    l.add(sh);
    const mitts = [0, 1].map(() => {
      const m = ball(0.222, g.materials[1]);
      m.scale.set(1, 0.92, 0.95);
      return m;
    }); // the fingers stay in front of the letters
    set.add(g.root, l, ...mitts);
    return { set, g, l, sh, mitts };
  },
  update(s, t) {
    s.set.behind = between(t, TOP, OVER) ? [s.g.root] : null; // changes places while the hem is over the letters
    // the lock opens out of curiosity and shuts with a bang
    const open = kf(t, [
        [1.32, 0],
        [1.6, 1, E.back],
        [SNAP - 0.1, 1.15, E.soft],
        [SNAP, 0, E.in],
      ]),
      hopL = 0.34 * hop((t - SNAP) / 0.34),
      land = SNAP + 0.34,
      sq = 1 + 0.12 * ring(t - SNAP, 3, 8) - 0.16 * dent(t - land, 2.6, 7);
    s.l.position.set(LOCK, hopL - SAG * 0.8 * dent(t - land), 0);
    s.l.scale.set(1.1 / Math.sqrt(sq), 1.1 * sq, 1.1 / Math.sqrt(sq));
    s.l.rotation.set(0, 0.28 + 0.1 * osc(t, 1), -0.04 + 0.14 * ring(t - SNAP, 3.2, 6));
    s.sh.position.y = 1.04 + 0.27 * open;
    s.sh.rotation.y = -0.55 * open;
    const hidden = between(t, HID - 0.1, RISE + 0.1),
      slide = (q) =>
        kf(q, [
          [HID + 0.1, 0],
          [2.86, -0.34, E.io],
          [3.06, -0.34],
          [3.32, 0.3, E.io],
          [RISE - 0.02, 0.3],
          [OVER, 0, E.soft],
        ]),
      peep = pulse(t, PEEP, PEEP + 0.2, JUMP - 0.02, JUMP + 0.06);
    const cover = (side, k) => mix([side * 0.32, 0.46, 1.02], [side * 0.5, -0.1, 1.06], k),
      alarm = pulse(t, JUMP, JUMP + 0.08, TOP + 0.1, HID),
      hang = pulse(t, HID, HID + 0.08, RISE - 0.05, RISE + 0.08),
      shut = ramp(t, BACK + 0.02, BACK + 0.2, E.out);
    act(
      s.g,
      t,
      (q, now) => {
        const at = X + slide(q),
          l = dent(q - BACK, 2.4, 6.5),
          crouch = pulse(q, SEEN, JUMP - 0.03, JUMP, JUMP + 0.05) + pulse(q, RISE - 0.16, RISE - 0.02, RISE, RISE + 0.06),
          giggle = pulse(q, BACK + 0.3, BACK + 0.4, 4.6, 4.9);
        const r = {
          x: at,
          foot: foot(q),
          z: q > TOP && q < OVER ? -0.7 * pulse(q, TOP, HID, RISE, OVER) : 0,
          scale: K,
          turn:
            -0.16 +
            0.03 * osc(q, 1) -
            0.08 * pulse(q, PEEP, PEEP + 0.3, 2.0, 2.1) +
            0.3 * pulse(q, HID, HID + 0.1, RISE, OVER) * Math.sign(slide(q) || 1) * Math.min(1, Math.abs(slide(q)) * 4),
          tilt: 0.015 * osc(q, 1) - 0.07 * pulse(q, PEEP, PEEP + 0.3, 2.0, 2.1),
          squash:
            1 +
            0.012 * osc(q, 2) -
            0.12 * crouch +
            0.16 * pulse(q, JUMP, JUMP + 0.05, TOP - 0.05, TOP + 0.05) +
            0.12 * pulse(q, RISE, RISE + 0.06, OVER - 0.08, OVER) -
            0.24 * l +
            0.015 * giggle * hz(q, 6),
          handR0: 0.225,
          armR: 0.23,
        };
        if (!now) return r;
        // before the eyes, up in the air, and before the eyes again
        const up = ramp(t, JUMP, JUMP + 0.09, E.soft) * (1 - shut);
        let hands = [-1, 1].map((side) => mix(cover(side, side > 0 ? peep : 0), [side * 1.2, 0.95, 0.4], up));
        // the fingers hang on to the edge of the letters
        if (hang > 0) hands = hands.map((h, i) => mix(h, [i ? 1.04 : -1.04, (0.1 - r.foot) / K - 1.3 * r.squash, 0.9], hang));
        return {
          ...r,
          handL: hands[0],
          handR: hands[1],
          elbowL: mix([-0.68, -0.34, 0.42], [-0.3, -0.1, 0.1], up),
          elbowR: mix([0.68, -0.34, 0.42], [0.3, -0.1, 0.1], up),
        };
      },
      {
        eye: 'open',
        eyeSize: alarm > 0.3 || (t > SEEN && t < JUMP) ? 1.2 : 1.04,
        open: blink(t, 1.72, 2.72, 3.2),
        lookX: hidden
          ? cl(slide(t) * 4, -1, 1)
          : kf(t, [
              [PEEP, -1],
              [1.62, -1],
              [1.76, 0.9],
              [1.94, 0.9],
              [SEEN, 0],
            ]),
        lookY: hidden ? 0 : 0.1,
        brow: alarm > 0.3 || hidden ? -0.3 : undefined,
        browY: 0.03,
        mouth:
          alarm > 0.3 || between(t, SEEN, JUMP) ? 'o' : between(t, BACK, 4.6) ? 'wavy' : between(t, PEEP + 0.1, SEEN) ? 'cat' : 'smile',
        say: 1,
        blush: t > SEEN ? 1.9 - 0.9 * ramp(t, 4.6, 5) : 1,
      },
    );
    s.mitts.forEach((m, i) => {
      m.visible = hang > 0.5;
      const a = s.g.arms[i].geometry.attributes.position,
        n = a.count - 1;
      m.position.set(a.getX(n), a.getY(n), a.getZ(n));
      s.g.turn.localToWorld(m.position);
      m.position.y -= 0.17;
      m.position.z += 0.5;
    });
    const bang = quake(t, SNAP, 0.5),
      down = quake(t, BACK, 0.7);
    return {
      cam: { x: bang.x + down.x, y: bang.y + down.y, r: bang.r + down.r },
      letters: letters(
        thud(t, land, 540, { k: 0.8, toss: 14 }),
        thud(t, HID, 930, { k: 0.35, toss: 24 }),
        thud(t, BACK, 930, { k: 0.9, toss: 26 }),
      ),
    };
  },
};
