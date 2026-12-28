"""Frames for `.anim` made of Braille symbols: each holds 2 x 4 dots, so 24 x 12 symbols are a 48 x 48 picture.

An empty place is a Braille symbol without dots, not a space: all symbols are equally wide, and Telegram cuts nothing.
`t` is the time of a frame in steps of 0.4 seconds; the frames come more often than that.
"""

# ruff: noqa: B023 - every shape is drawn at once, in the same turn of the loop

from __future__ import annotations

import math
import random
from collections.abc import Callable, Iterable, Iterator
from functools import cache

STEP = 0.75  # of `t` in a frame
COLUMNS, ROWS = 24, 12
Grid = list[list[int]]
Shape = Callable[[float, float], bool]
Point = tuple[float, float, float]
N = 48
BITS = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))
BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))
C = (N - 1) / 2


def times(count: int) -> Iterator[float]:
    """From 0 to `count` - 1, the last one included."""
    frames_number = math.ceil((count - 1) / STEP)
    return (min(i * STEP, count - 1) for i in range(frames_number + 1))


def blank() -> Grid:
    return [[0] * N for _ in range(N)]


def dot(g: Grid, x: float, y: float, on: int = 1) -> None:
    x, y = round(x), round(y)
    if 0 <= x < N and 0 <= y < N:
        g[y][x] = on


def fill(g: Grid, inside: Shape, on: int = 1) -> None:
    for y in range(N):
        for x in range(N):
            if inside(x, y):
                g[y][x] = on


def line(g: Grid, x1: float, y1: float, x2: float, y2: float, on: int = 1) -> None:
    n = int(max(abs(x2 - x1), abs(y2 - y1))) + 1
    for i in range(n + 1):
        dot(g, x1 + (x2 - x1) * i / n, y1 + (y2 - y1) * i / n, on)


def disc(cx: float, cy: float, rx: float, ry: float | None = None) -> Shape:
    ry = ry or rx
    return lambda x, y: ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1


def poly(points: list[tuple[float, float]]) -> Shape:
    def inside(x, y):
        c = False
        for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1], strict=True):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                c = not c
        return c

    return inside


def shade(x: int, y: int, light: float) -> bool:
    return light * 16 > BAYER[y % 4][x % 4] + 0.5


def text(g: Grid) -> str:
    return "\n".join(
        "".join(chr(0x2800 + sum(BITS[r][c] for r in range(4) for c in range(2) if g[y + r][x + c])) for x in range(0, N, 2))
        for y in range(0, N, 4)
    )


FONT = {"0": "111101101101111", "1": "010110010010111", "2": "111001111100111", "3": "111001111001111"}


def digit(g: Grid, ch: str, x: int, y: int, k: int = 1) -> None:
    for i, b in enumerate(FONT[ch]):
        if b == "1":
            for dx in range(k):
                for dy in range(k):
                    dot(g, x + i % 3 * k + dx, y + i // 3 * k + dy)


def in_heart(cx: float, cy: float, s: float) -> Shape:
    def f(x, y):
        a, b = (x - cx) / s, (cy - y) / s
        return (a * a + b * b - 1) ** 3 - a * a * b**3 <= 0

    return f


def heart() -> Iterable[Grid]:
    for t in times(41):
        g = blank()
        b = t % 8 / 8
        s = 14.5 + 3.8 * max(math.exp(-(((b - 0.13) / 0.12) ** 2)), 0.7 * math.exp(-(((b - 0.5) / 0.12) ** 2)))
        fill(g, in_heart(C, 25, s))
        fill(g, lambda x, y: disc(C - 0.55 * s, 25 - 0.62 * s, 0.26 * s)(x, y) and not disc(C - 0.42 * s, 25 - 0.46 * s, 0.3 * s)(x, y), 0)
        for x, st in ((3, 0), (44, 6), (8, 13), (39, 19)):
            y = 46 - (t * 1.6 + st * 2) % 52
            if y > 0:
                fill(g, in_heart(x, y, 2.4))
        yield g


def turn(p: Point, spin: float, tilt: float) -> Point:
    x, y, z = p
    x, z = x * math.cos(spin) + z * math.sin(spin), z * math.cos(spin) - x * math.sin(spin)
    return x, y * math.cos(tilt) - z * math.sin(tilt), z * math.cos(tilt) + y * math.sin(tilt)


def donut() -> Iterable[Grid]:
    pts = [
        (math.cos(a * math.pi / 32), math.sin(a * math.pi / 32), math.cos(b * math.pi / 72), math.sin(b * math.pi / 72))
        for a in range(64)
        for b in range(144)
    ]
    for t in times(41):
        g = blank()
        near = [[-9.0] * N for _ in range(N)]
        w = t * math.pi / 20
        sp, ti = 0.85 * math.sin(w), 0.75 + 0.3 * math.cos(w)
        for ca, sa, cb, sb in pts:
            r = 2 + 0.95 * ca
            x, y, z = turn((r * cb, r * sb, 0.95 * sa), sp, ti)
            nx, ny, nz = turn((ca * cb, ca * sb, sa), sp, ti)
            X, Y = round(C + 7.7 * x), round(C - 7.7 * y)
            if 0 <= X < N and 0 <= Y < N and z > near[Y][X]:
                near[Y][X] = z
                g[Y][X] = int(shade(X, Y, 0.27 + 0.85 * max(0, -0.45 * nx + 0.6 * ny + 0.66 * nz) ** 1.4))
        yield g


def cube() -> Iterable[Grid]:
    pips = {
        1: [(0, 0)],
        2: [(-0.5, -0.5), (0.5, 0.5)],
        3: [(-0.55, -0.55), (0, 0), (0.55, 0.55)],
        4: [(-0.5, -0.5), (0.5, 0.5), (-0.5, 0.5), (0.5, -0.5)],
        5: [(-0.55, -0.55), (0.55, 0.55), (-0.55, 0.55), (0.55, -0.55), (0, 0)],
    }
    sides = {(0, 1, 0): 1, (1, 0, 0): 2, (0, 0, 1): 3, (-1, 0, 0): 4, (0, 0, -1): 5}
    for t in times(41):
        g = blank()
        sp, ti = t * math.pi / 20 + math.pi / 4, 0.6
        k = 13.6
        for s, n in sides.items():
            if turn(s, sp, ti)[2] <= 0.02:
                continue
            for i in range(61):
                for j in range(61):
                    p, q = i / 30 - 1, j / 30 - 1
                    x, y, _ = turn((p, 1, q) if s[1] else ((s[0], q, p) if s[0] else (p, q, s[2])), sp, ti)
                    edge = max(abs(p), abs(q)) > 0.95
                    hole = any((p - a) ** 2 + (q - b) ** 2 < 0.05 for a, b in pips[n])
                    if not edge and not hole:
                        dot(g, C + k * x, C - k * y)
            for i in range(61):
                for j in range(61):
                    p, q = i / 30 - 1, j / 30 - 1
                    if max(abs(p), abs(q)) > 0.95 or any((p - a) ** 2 + (q - b) ** 2 < 0.04 for a, b in pips[n]):
                        x, y, _ = turn((p, 1, q) if s[1] else ((s[0], q, p) if s[0] else (p, q, s[2])), sp, ti)
                        dot(g, C + k * x, C - k * y, 0)
        yield g


def fire() -> Iterable[Grid]:
    r = random.Random(4)
    sparks = [(r.uniform(10, 38), r.randrange(30), r.uniform(1.2, 2)) for _ in range(7)]

    def flame(cx: float, base: float, h: float, w: float, t: float, ph: float) -> Shape:
        def f(x, y):
            u = (base - y) / h
            if not 0 <= u <= 1:
                return False
            sway = 3.2 * u * math.sin(t * 0.8 + ph + u * 3.2)
            half = w * (math.sin(math.pi * min(1, u * 0.82 + 0.18) ** 0.8) ** 0.9) * (1 - u) ** 0.35
            return abs(x - cx - sway) <= half

        return f

    for t in times(41):
        g = blank()

        def f(a, p, t=t):
            return 1 + a * math.sin(t * 1.1 + p)

        for cx, h, w, p in ((C, 38 * f(0.06, 0), 11, 0), (C - 9, 22 * f(0.14, 2), 6, 1.7), (C + 9, 25 * f(0.12, 4), 6, 3.6)):
            fill(g, flame(cx, 40, h, w, t, p))
        fill(g, flame(C, 40, 24 * f(0.1, 1), 7, t, 0.6), 0)
        fill(g, flame(C, 40, 13 * f(0.12, 3), 3.6, t, 1.2))
        for x, st, v in sparks:
            y = 34 - (t * v + st) % 34
            X = x + 2 * math.sin(t * 0.7 + st)
            if y < 22 and not g[max(0, round(y))][min(47, round(X))]:
                dot(g, X, y)
                dot(g, X, y + 1)
        for x1, y1, x2, y2 in ((7, 41, 40, 46), (7, 46, 40, 41)):
            for d in (-1, 0, 1):
                line(g, x1, y1 + d, x2, y2 + d)
        yield g


def matrix() -> Iterable[Grid]:
    r = random.Random(5)
    drops = [(r.randrange(20), r.choice((1, 1, 2)), r.randint(3, 6)) for _ in range(10)]
    for t in times(41):
        g = blank()
        for c, (st, v, ln) in enumerate(drops):
            head = int(st + t * v) % (8 + ln)
            for k in range(ln):
                row = head - k
                if 0 <= row < 8:
                    x, y = 1 + c * 5 - (c > 8), row * 6
                    if k == 0:
                        fill(g, lambda a, b, x=x, y=y: x <= a < x + 3 and y <= b < y + 5)
                    else:
                        digit(g, "01"[(c * 7 + row * 5 + c * row) % 3 % 2], x, y)
        yield g


def fireworks() -> Iterable[Grid]:
    shots = ((0, 11, 13, 12), (7, 36, 12, 12), (14, 23, 25, 12), (21, 37, 22, 14), (24, 11, 17, 18))
    for t in times(41):
        g = blank()
        for n, (st, x, top, rays) in enumerate(shots):
            a = t - st if t < 34 else None
            if t >= 34:
                a = min(4.6 + (t - 34) * 0.5, 7) if n in (0, 1, 2) else -1
            if 0 <= a < 4:
                y = 47 - (47 - top) * a / 4
                for d in range(5):
                    dot(g, x + (d % 2) * (d > 2), y + d)
            elif 4 <= a < 13:
                b = a - 4
                R = 13.5 * (1 - math.exp(-(b + 0.6) / 2.2))
                fall = 0.16 * b * b if t < 34 else 0
                for k in range(rays):
                    an = k * 2 * math.pi / rays
                    for q in (R, R * 0.8, R * 0.6) + ((R * 0.9, R * 0.7, R * 0.5) if b < 4 else ()):
                        if b > 5 and t < 34 and (k + int(q + t)) % 3:
                            continue
                        dot(g, x + q * math.cos(an), top + q * math.sin(an) + fall * q / max(R, 1))
                if b < 2:
                    fill(g, disc(x, top, 2.2 - b * 0.6))
        for x in range(N):  # a sleeping town below
            h = (3, 3, 5, 5, 5, 2, 2, 4, 4, 6, 6, 6, 3, 3, 2, 4)[x // 3]
            for y in range(N - h, N):
                g[y][x] = 0 if h > 3 and x % 3 == 1 and y == N - h + 2 else 1
        yield g


def rocket() -> Iterable[Grid]:
    r = random.Random(3)
    stars = [(r.randrange(N), r.randrange(N)) for _ in range(16)]
    for t in times(43):
        g = blank()
        fl = max(0, t - 12)
        cx = C + ((round(t / STEP) % 2 - 0.5) if 9 <= t < 16 else 0)
        for x, y in stars:
            Y = (y + fl * 2.2) % N
            if fl or Y < 38:
                dot(g, x, Y)
                (fl > 6) and dot(g, x, Y - 1)
                (fl > 14) and dot(g, x, Y - 2)
        top = max(5, 14 - fl * 0.8)

        def body(x, y):
            return 0 <= y - top <= 26 and abs(x - cx) <= 5.6 * min(1, ((y - top + 0.5) / 9) ** 0.7)

        fill(g, lambda x, y: abs(x - cx) < 7.5 and top <= y < top + 27, 0)
        fill(g, poly([(cx - 7, top + 17), (cx - 11.6, top + 22), (cx - 11.6, top + 31), (cx - 7, top + 26)]))
        fill(g, poly([(cx + 7, top + 17), (cx + 11.6, top + 22), (cx + 11.6, top + 31), (cx + 7, top + 26)]))
        fill(g, body)
        fill(g, disc(cx, top + 11, 3.2), 0)
        fill(g, disc(cx, top + 11, 1.3))
        fill(g, lambda x, y: abs(x - cx) <= 5.6 and round(top + 18) == y, 0)
        if t < 9:
            digit(g, "321"[int(t // 3)], 2, 3, 3)
        else:
            L = (7 + (t % 3) * 1.5) if fl else 4
            fill(
                g,
                lambda x, y: (
                    top + 26.5 < y < top + 27 + L
                    and abs(x - cx) <= 4.4 * max(0, 1 - (y - top - 26.5) / L) ** 0.6
                    and not (y < top + 27 + L * 0.45 and abs(x - cx) < 1.8)
                ),
            )
            if fl:
                for k in range(3):
                    fill(g, disc(cx + 2 * math.sin(t * 2 + k * 2), top + 39 + k * 4, 1.2 + k * 0.5))
        if fl < 5:
            for x in range(N):
                g[47][x] = g[46][x] = 1
            if t >= 9:
                sp = (t - 8) * 1.5
                for k in range(4):
                    for sd in (-1, 1):
                        fill(g, disc(cx + sd * (9 + k * 3.2 + sp * 0.5), 44 - (k % 2) * 2, 3 - k * 0.2))
        yield g


def cat() -> Iterable[Grid]:
    for t in times(41):
        g = blank()
        happy = t >= 31
        tw = 3 if int(t) % 13 in (4, 6) else 0
        wag = math.sin(t * 0.75)
        cx = 20
        for i in range(60):  # tail
            u = i / 59
            X = 30 + 11 * math.sin(u * 1.9) + wag * 5 * u * u
            Y = 44 - 25 * u
            if i % 3 == 0:
                fill(g, disc(X, Y, 2.1))
        fill(g, disc(cx, 41, 12.5, 11))
        fill(g, disc(cx, 19, 16.5, 13.2), 0)
        fill(g, poly([(5, 17), (5.5 - tw * 0.6, 1 + tw), (18, 9)]))
        fill(g, poly([(35, 17), (34.5, 1), (22, 9)]))
        fill(g, disc(cx, 19, 15.4, 12.2))
        fill(g, poly([(8, 12), (8 - tw * 0.4, 5 + tw), (13, 9)]), 0)
        fill(g, poly([(32, 12), (32, 5), (27, 9)]), 0)
        look = 1.6 * math.sin(t * 0.33)
        for sx in (-6.5, 6.5):
            ex = cx + sx
            if happy:
                for d in (0, 1):
                    line(g, ex - 3, 19 + d, ex, 15.6 + d, 0)
                    line(g, ex, 15.6 + d, ex + 3, 19 + d, 0)
            elif int(t) % 11 == 8:
                for d in (0, 1):
                    line(g, ex - 3, 17 + d, ex + 3, 17 + d, 0)
            else:
                fill(g, disc(ex, 17, 3.7, 4.2), 0)
                fill(g, disc(ex + look, 17, 1.4, 3))
        fill(g, poly([(cx - 2, 22), (cx + 2.6, 22), (cx + 0.3, 25)]), 0)
        line(g, cx, 24, cx, 26, 0)
        line(g, cx, 26, cx - 3, 27.4, 0)
        line(g, cx, 26, cx + 3, 27.4, 0)
        for sd in (-1, 1):
            for dy in (-1.8, 1.6):
                line(g, cx + sd * 8, 24 + dy * 0.3, cx + sd * 15, 24 + dy, 0)
                line(g, cx + sd * 16, 24 + dy, cx + sd * 20, 24 + dy * 1.7)
        line(g, cx, 36, cx, 47, 0)
        for sx in (-6, 6):
            fill(g, disc(cx + sx, 46, 5, 2.6), 0)
            fill(g, disc(cx + sx, 46.4, 4.2, 2))
        if happy:
            for k, x in enumerate((40, 44)):
                fill(g, in_heart(x, 15 - (t - 31 + k * 4) % 10 * 1.2, 2.6))
        yield g


ANIMATIONS: dict[str, Callable[[], Iterable[Grid]]] = {
    "❤": heart,
    "🍩": donut,
    "🧊": cube,
    "🔥": fire,
    "💻": matrix,
    "🎆": fireworks,
    "🚀": rocket,
    "🐈": cat,
}


@cache
def frames(emoji: str) -> tuple[str, ...]:
    """Takes up to a second the first time: call it in a thread."""
    return tuple(text(g) for g in ANIMATIONS[emoji]())
