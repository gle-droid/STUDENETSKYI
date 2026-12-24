// Time helpers. No clocks, no Math.random: a frame depends on its time only.
export const LOOP = 5; // seconds, the same for every film: WAKE_AFTER in app/ui/screen.py counts on it
export const FPS = 30;
export const TAU = Math.PI * 2;
export const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const mix = (a, b, k) => (Array.isArray(a) ? a.map((v, i) => v + (b[i] - v) * k) : a + (b - a) * k);
export const wrap = (x, n) => ((x % n) + n) % n;
export const between = (t, a, b) => t >= a && t < b;
export const E = {
  lin: (x) => x,
  io: (x) => (x < 0.5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2),
  in: (x) => x * x * x,
  out: (x) => 1 - (1 - x) ** 3,
  fall: (x) => x * x,
  back: (x) => 1 + 2.4 * (x - 1) ** 3 + 1.4 * (x - 1) ** 2,
  inBack: (x) => 2.6 * x ** 3 - 1.6 * x * x,
  soft: (x) => (1 - Math.cos(Math.PI * x)) / 2,
};
// keyframes: [[time, value, ease into this key], ...]
export function kf(t, keys) {
  if (t <= keys[0][0]) return keys[0][1];
  for (let i = 1; i < keys.length; i++)
    if (t <= keys[i][0]) {
      const [a, va] = keys[i - 1],
        [b, vb, e = E.io] = keys[i];
      return mix(va, vb, e((t - a) / (b - a || 1)));
    }
  return keys[keys.length - 1][1];
}
// a spring that is given new targets: [[time, value, hertz, damping], ...]; it never jumps and passes the target a little
const settle = (dt, f, z) => {
  if (dt <= 0) return 0;
  const w = TAU * f,
    d = w * Math.sqrt(1 - z * z);
  return 1 - Math.exp(-z * w * dt) * (Math.cos(d * dt) + ((z * w) / d) * Math.sin(d * dt));
};
export function sp(t, keys, f = 2.6, z = 0.55) {
  let v = keys[0][1];
  for (let i = 1; i < keys.length; i++) {
    const k = settle(t - keys[i][0], keys[i][2] ?? f, keys[i][3] ?? z),
      a = keys[i - 1][1],
      b = keys[i][1];
    v = Array.isArray(v) ? v.map((q, n) => q + (b[n] - a[n]) * k) : v + (b - a) * k;
  }
  return v;
}
export const ramp = (t, a, b, e = E.io) => e(cl((t - a) / (b - a))); // 0 before a, 1 after b
export const pulse = (t, a, b, c, d, e = E.io) => ramp(t, a, b, e) * (1 - ramp(t, c, d, e));
export const osc = (t, n = 1, ph = 0) => Math.sin(TAU * ((t * n) / LOOP + ph)); // n whole waves in a loop
export const hz = (t, f, ph = 0) => Math.sin(TAU * (t * f + ph));
export const hop = (x) => (x <= 0 || x >= 1 ? 0 : 4 * x * (1 - x));
export const ring = (dt, f = 3, d = 5) => (dt < 0 ? 0 : Math.exp(-d * dt) * Math.sin(TAU * f * dt)); // a push that dies away
export const dent = (dt, f = 2.6, d = 7) => (dt < 0 ? 0 : Math.exp(-d * dt) * Math.cos(TAU * f * dt) * cl(dt / 0.035)); // a weight that lands: deepest at once
export const blink = (t, ...at) => at.reduce((m, a) => Math.min(m, cl((Math.abs(t - a) - 0.02) / 0.075)), 1);
// the picture stands still for a moment on a hard hit; the time that is lost is made up for by the end of the film
export const freeze = (t, at, d) => (t < at ? t : t < at + d ? at : at + ((t - at - d) * (LOOP - at)) / (LOOP - at - d));

// a jump that leaves at a and lands at b: a crouch before, a stretch on the way, a give on landing
export function leap(t, a, b, { h = 0.5, crouch = 0.24, deep = 0.17, air = 0.14, hard = 0.24 } = {}) {
  const u = (t - a) / (b - a),
    low = deep * ramp(t, a - crouch, a - crouch * 0.2, E.soft) * (1 - ramp(t, a - 0.03, a + 0.05, E.lin));
  const long = air * Math.cos(Math.PI * cl(u)) ** 2 * cl(Math.min(t - a, b - t) / 0.05); // nothing grows in no time: a frame would show it twice
  return { up: h * hop(u), squash: 1 - low + long - hard * dent(t - b, 2.3, 6.5), u: cl(u) };
}
export const leaps = (t, ...all) =>
  all.reduce(
    (s, [a, b, o]) => {
      const q = leap(t, a, b, o);
      return { up: s.up + q.up, squash: s.squash + q.squash - 1 };
    },
    { up: 0, squash: 1 },
  );

// where a weight on a spring, pulled along by f, is behind f at the time t
export function trail(f, t, { k = 150, c = 15, span = 1, dt = 1 / 100 } = {}) {
  const at = f(t - span),
    x = [...at],
    v = at.map(() => 0);
  for (let q = t - span; q < t; q += dt) {
    const to = f(q);
    for (let i = 0; i < x.length; i++) {
      v[i] += (k * (to[i] - x[i]) - c * v[i]) * dt;
      x[i] += v[i] * dt;
    }
  }
  const now = f(t);
  return x.map((q, i) => q - now[i]);
}

// ---------------------------------------------------------------- the letters of the title: what each one does at its place cx (px)
const STILL = { x: 0, y: 0, r: 0, sx: 1, sy: 1 };
export const letters =
  (...f) =>
  (cx, i, n) =>
    f.reduce((a, q) => {
      const b = { ...STILL, ...q(cx, i, n) };
      return { x: a.x + b.x, y: a.y + b.y, r: a.r + b.r, sx: a.sx * b.sx, sy: a.sy * b.sy };
    }, STILL);
// something lands at t0: the letters under it are pressed like cushions (as deep as SAG says), the others are thrown up one after another
export const SAG = 0.17;
export const thud =
  (t, t0, x, { k = 1, reach = 250, toss = 0, speed = 2300, far = 700 } = {}) =>
  (cx) => {
    const d = Math.abs(cx - x),
      dt = t - t0;
    if (dt < 0) return STILL;
    const w = Math.exp(-((d / reach) ** 2)),
      p = k * w * dent(dt),
      late = dt - 0.05 - d / speed,
      fly = toss * Math.exp(-((d / far) ** 2)) * (hop(late / 0.4) + 0.22 * hop((late - 0.4) / 0.24)),
      soft = Math.min(1, toss / 40) * Math.exp(-((d / far) ** 2)) * dent(late - 0.4);
    return {
      y: -fly,
      r: 0.05 * w * k * ring(dt, 2.3, 6) * Math.sign(cx - x) + 0.0022 * fly * Math.sign(cx - x),
      sx: 1 + 0.07 * p + 0.05 * soft,
      sy: 1 - SAG * p - 0.1 * soft,
    };
  };
// whatever still trembles in the letters and in the camera comes to rest before the film starts again
export function calm(look, t) {
  const k = 1 - ramp(t, LOOP - 0.6, LOOP - 0.1, E.soft),
    { letters: f, cam } = look;
  if (k === 1) return look;
  const still = (b) => ({ ...b, x: (b.x ?? 0) * k, y: (b.y ?? 0) * k, r: (b.r ?? 0) * k });
  return {
    ...look,
    ...(cam && { cam: { ...still(cam), s: 1 + ((cam.s ?? 1) - 1) * k } }),
    ...(f && {
      letters: (...a) => {
        const b = f(...a);
        return { ...still(b), sx: 1 + (b.sx - 1) * k, sy: 1 + (b.sy - 1) * k };
      },
    }),
  };
}
export const quake = (t, t0, k = 1) => {
  const d = t - t0;
  return d < 0
    ? { x: 0, y: 0, r: 0 }
    : {
        x: 2.4 * k * Math.exp(-8 * d) * Math.sin(TAU * 8.5 * d),
        y: 7 * k * Math.exp(-8 * d) * Math.cos(TAU * 7 * d),
        r: 0.0022 * k * Math.exp(-8 * d) * Math.sin(TAU * 6 * d),
      };
};
