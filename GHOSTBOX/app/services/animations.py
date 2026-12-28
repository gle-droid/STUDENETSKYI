"""Frames for `.anim`: moving pictures made of Japanese characters, drawn by formulas.

Every symbol is full-width, the space too: then the columns stand straight on any phone, because all of them come
from the same font. Every frame has the same size, or the message would jump while it is being edited. Telegram
cuts the spaces at the edges of a message, so the four corners are dots.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Iterable
from functools import cache

WIDTH, HEIGHT = 14, 12  # a longer line wraps on a phone
ASPECT = 1.2  # a line is a little taller than a symbol is wide
MIDDLE_X, MIDDLE_Y = (WIDTH - 1) / 2, (HEIGHT - 1) / 2
SPACE, DOT = "\u3000", "・"
SHADES = "一二三王田国園議魔鬱"  # from light to dark: the more strokes, the brighter it looks
KANA = "アイウエオカキクケコサシスセソタチツテナニヌネノハヒフヘホマミムメモヤユヨラリルレロワン"
Canvas = list[list[str]]
Point = tuple[float, float, float]


def _canvas() -> Canvas:
    return [[SPACE] * WIDTH for _ in range(HEIGHT)]


def _put(canvas: Canvas, x: float, y: float, text: str) -> None:
    """A space of `text` leaves what is under it."""
    column, row = round(x), round(y)
    for offset, symbol in enumerate(text):
        if symbol != SPACE and 0 <= row < HEIGHT and 0 <= column + offset < WIDTH:
            canvas[row][column + offset] = symbol


def _text(canvas: Canvas) -> str:
    for row in (0, -1):
        for column in (0, -1):
            if canvas[row][column] == SPACE:
                canvas[row][column] = DOT
    return "\n".join("".join(row) for row in canvas)


def _shade(light: float) -> str:
    return SHADES[min(len(SHADES) - 1, max(0, int(light * len(SHADES))))]


def _turn(point: Point, spin: float, tilt: float) -> Point:
    """Around the vertical axis, then towards the viewer."""
    x, y, z = point
    x, z = x * math.cos(spin) + z * math.sin(spin), z * math.cos(spin) - x * math.sin(spin)
    return x, y * math.cos(tilt) - z * math.sin(tilt), z * math.cos(tilt) + y * math.sin(tilt)


def heart() -> Iterable[Canvas]:
    for step in range(43):
        beat = step % 12 / 12  # two quick beats and a rest, like a real one
        size = 4.7 + 0.9 * max(math.exp(-(((beat - 0.22) / 0.13) ** 2)), 0.75 * math.exp(-(((beat - 0.55) / 0.13) ** 2)))
        canvas = _canvas()
        for row in range(HEIGHT):
            for column in range(WIDTH):
                x, y = (column - MIDDLE_X) / size, (MIDDLE_Y - row) * ASPECT / size + 0.12
                depth = (x * x + y * y - 1) ** 3 - x * x * y**3
                notch = abs(x) < 0.3 and y > 0.72  # on so few symbols the formula alone loses it
                if depth <= 0 and not notch:
                    canvas[row][column] = "愛" if depth < -0.12 else "心"
        yield canvas


def donut() -> Iterable[Canvas]:
    for step in range(40):
        turn = step * 2 * math.pi / 20
        spin, tilt = 0.75 * math.sin(turn), 0.45 * math.cos(turn)  # it sways, so the hole is always seen
        canvas, nearest = _canvas(), [[-9.0] * WIDTH for _ in range(HEIGHT)]
        for i in range(48):
            around = i * 2 * math.pi / 48
            for j in range(120):
                along = j * 2 * math.pi / 120
                ring = 2 + 0.75 * math.cos(around)
                x, y, z = _turn((ring * math.cos(along), ring * math.sin(along), 0.75 * math.sin(around)), spin, tilt)
                flat = math.cos(around)
                nx, ny, nz = _turn((flat * math.cos(along), flat * math.sin(along), math.sin(around)), spin, tilt)
                column, row = round(MIDDLE_X + 2.4 * x), round(MIDDLE_Y - 2.4 * y / ASPECT)
                if 0 <= row < HEIGHT and 0 <= column < WIDTH and z > nearest[row][column]:
                    nearest[row][column] = z
                    canvas[row][column] = _shade(0.15 + 0.85 * max(0.0, -0.4 * nx + 0.6 * ny + 0.69 * nz))
        yield canvas


def cube() -> Iterable[Canvas]:
    sides: list[Point] = [(1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1), (0, 1, 0)]
    for step in range(40):
        spin, tilt = step * math.pi / 40 + 0.4, 0.6
        canvas = _canvas()
        for side in sides:
            nx, _, nz = _turn(side, spin, tilt)
            if nz <= 0.02:  # looks away
                continue
            symbol = "一" if side[1] else "鬱" if nx < 0 else "田"
            for i in range(41):
                for j in range(41):
                    p, q = i / 20 - 1, j / 20 - 1
                    x, y, _ = _turn((p, 1, q) if side[1] else (side[0] or p, q, side[2] or p), spin, tilt)
                    _put(canvas, MIDDLE_X + 3.9 * x, MIDDLE_Y - 3.9 * y / ASPECT, symbol)
        yield canvas


def fire() -> Iterable[Canvas]:
    dice = random.Random(7)
    ground = HEIGHT - 1
    heat = [[0.0] * WIDTH for _ in range(ground + 1)]
    for step in range(54):
        for column in range(WIDTH):
            middle = 1 - abs(column - MIDDLE_X) / 6
            heat[ground][column] = max(0.0, min(1.0, middle * 2.2)) * dice.uniform(0.75, 1.0)
        for row in range(ground):
            below = heat[row + 1]
            for column in range(WIDTH):
                near = [below[min(max(column + shift, 0), WIDTH - 1)] for shift in (-1, 0, 0, 0, 1)]
                heat[row][column] = max(0.0, sum(near) / 5 - dice.uniform(0.0, 0.13))
        if step >= 14:  # the fire is burning by now
            canvas = _canvas()
            for row in range(ground):
                for column in range(WIDTH):
                    canvas[row][column] = f"{SPACE}{DOT}人火火炎炎燃燃"[min(8, int(heat[row][column] * 10))]
            _put(canvas, 2, ground, "木" * 10)
            yield canvas


def matrix() -> Iterable[Canvas]:
    dice = random.Random(5)
    drops = [(dice.randrange(HEIGHT * 2), dice.choice((1, 1, 2)), dice.randint(4, 8)) for _ in range(WIDTH)]
    for step in range(40):
        canvas = _canvas()
        for column, (start, speed, length) in enumerate(drops):
            head = (start + step * speed // 2) % (HEIGHT + length)
            for tail in range(length):
                row = head - tail
                _put(canvas, column, row, KANA[(column * 7 + row * 5 + column * row) % len(KANA)] if tail else "電")
        yield canvas


def fireworks() -> Iterable[Canvas]:
    shots = ((0, 4, 4, "花"), (5, 9, 4, "星"), (10, 6, 5, "光"))  # first frame, column, height of the burst, symbol
    for step in range(39):
        canvas, last = _canvas(), step == 38
        for begin, x, top, symbol in shots:
            age = 6.5 if last else step / 2 - begin  # at the end all of them are in the sky at once
            if 0 <= age < 4:
                _put(canvas, x, HEIGHT - 1 - (HEIGHT - 1 - top) * age / 4, "火")
            elif 4 <= age < 11:
                radius, fall = min(4.6, (age - 3) * 1.2), max(0.0, age - 8) * 0.6
                if age < 6:
                    _put(canvas, x, top, "火")
                for ray in range(8):
                    angle = ray * math.pi / 4
                    for back, sign in ((3, DOT), (1.5, "火" if age < 8 else DOT), (0, symbol if age < 9 else DOT)):
                        far = radius - back
                        if far > 0.5:
                            _put(canvas, x + far * math.cos(angle), top + far * math.sin(angle) / ASPECT + fall, sign)
        yield canvas


ROCKET = ("　　山　　", "　鉄鉄鉄　", "　鉄窓鉄　", "　鉄鉄鉄　", "翼鉄鉄鉄翼", "翼　　　翼")


def rocket() -> Iterable[Canvas]:
    dice = random.Random(3)
    stars = [(dice.randrange(WIDTH), dice.randrange(HEIGHT)) for _ in range(8)]
    ground = HEIGHT - 1
    for frame in range(43):
        step = frame / 2
        canvas, flight = _canvas(), max(0.0, step - 5)
        for x, y in stars:
            _put(canvas, x, (y + flight) % HEIGHT if flight else y, DOT if (x + frame // 2) % 3 else "星")
        top = ground - len(ROCKET) - flight * 0.3
        if step < 3:
            _put(canvas, 6, 1, "三二一"[int(step)])
        else:
            for row in range(min(int(step) - 2, 5)):
                flame = ("火炎火", "炎火炎", SPACE + "火" + SPACE, SPACE + "煙" + SPACE, SPACE + DOT + SPACE)[row]
                _put(canvas, 5 + (dice.choice((-1, 0, 1)) if row > 2 else 0), top + 5 + row, flame)
        for row, line in enumerate(ROCKET):
            _put(canvas, 4, top + row, line)
        if flight < 3:
            _put(canvas, 0, ground, "地" * WIDTH)
            if step >= 3:
                _put(canvas, 1 - min(flight, 1), ground - 1, "煙煙")
                _put(canvas, 11 + min(flight, 1), ground - 1, "煙煙")
        yield canvas


CAT = (
    "猫　　　　　　猫　",
    "猫猫　　　　猫猫　",
    "猫猫猫猫猫猫猫猫　",
    "猫　　猫猫　　猫　",
    "猫　　猫猫　　猫　",
    "猫猫猫口口猫猫猫　",
    "　猫猫猫猫猫猫　　",
    "　　猫猫猫猫　　　",
    "　猫猫猫猫猫猫　　",
    "　猫猫猫猫猫猫　　",
    "　足足　　足足　　",
)


def cat() -> Iterable[Canvas]:
    tails = (
        ((9, 9), (10, 9), (11, 8), (11, 7), (11, 6)),
        ((9, 9), (10, 9), (11, 8), (12, 7), (12, 6)),
        ((9, 9), (10, 9), (11, 9), (12, 8), (13, 7)),
    )
    for frame in range(40):
        canvas, happy = _canvas(), frame >= 30
        for row, line in enumerate(CAT):
            _put(canvas, 1, 1 + row, line)
        look = 0 if frame % 20 < 10 else 1
        for eye in (2, 6):
            if happy or frame % 13 == 9:  # smiles or blinks
                _put(canvas, eye, 5, "へへ" if happy else "一一")
            else:
                _put(canvas, eye + look, 4, "目")
                _put(canvas, eye + look, 5, "目")
        if frame % 16 in (12, 13):  # an ear twitches
            canvas[1][1] = SPACE
        for x, y in tails[(0, 1, 2, 1)[frame % 4]]:
            _put(canvas, x, y, "尾")
        if happy:
            _put(canvas, 10, 2, "ニャー")
        yield canvas


ANIMATIONS: dict[str, Callable[[], Iterable[Canvas]]] = {
    "❤": heart, "🍩": donut, "🧊": cube, "🔥": fire, "💻": matrix, "🎆": fireworks, "🚀": rocket, "🐈": cat,
}  # fmt: skip


@cache
def frames(emoji: str) -> tuple[str, ...]:
    """Telegram refuses an edit that changes nothing, so the same picture never comes twice in a row."""
    found: list[str] = []
    for canvas in ANIMATIONS[emoji]():
        text = _text(canvas)
        if not found or found[-1] != text:
            found.append(text)
    return tuple(found)
