"""Frames for `.anim`: moving pictures made of symbols, drawn by formulas.

Every frame has the same size, or the message would jump while it is being edited. Telegram cuts the spaces at
the edges of a message, so the four corners are dots.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Iterable
from functools import cache

WIDTH, HEIGHT = 26, 13  # a longer line wraps on a phone
ASPECT = 2.0  # a symbol is about twice as tall as it is wide
SHADES = ".,-~:;=!*#$@"
Canvas = list[list[str]]


def _canvas() -> Canvas:
    return [[" "] * WIDTH for _ in range(HEIGHT)]


def _put(canvas: Canvas, x: float, y: float, text: str) -> None:
    column, row = round(x), round(y)
    for offset, symbol in enumerate(text):
        if 0 <= row < HEIGHT and 0 <= column + offset < WIDTH:
            canvas[row][column + offset] = symbol


def _text(canvas: Canvas) -> str:
    for row in (0, -1):
        for column in (0, -1):
            canvas[row][column] = "."
    return "\n".join("".join(row) for row in canvas)


def heart() -> Iterable[Canvas]:
    for step in range(43):
        beat = step % 12 / 12  # two quick beats and a rest, like a real one
        size = 0.76 + 0.3 * max(math.exp(-(((beat - 0.22) / 0.13) ** 2)), 0.75 * math.exp(-(((beat - 0.55) / 0.13) ** 2)))
        canvas = _canvas()
        for row in range(HEIGHT):
            for column in range(WIDTH):
                x = (column - (WIDTH - 1) / 2) / (ASPECT * 4.7 * size)
                y = ((HEIGHT - 1) / 2 - row + 0.4) / (4.7 * size)
                depth = (x * x + y * y - 1) ** 3 - x * x * y**3
                if depth <= 0:
                    canvas[row][column] = "@" if depth < -0.25 else "#" if depth < -0.06 else "*"
        yield canvas


def donut() -> Iterable[Canvas]:
    frames = 44
    for step in range(frames):
        a, b = 1.0 + step * 2 * math.pi / frames, step * 2 * math.pi / frames
        canvas, nearest = _canvas(), [[0.0] * WIDTH for _ in range(HEIGHT)]
        for i in range(90):
            theta = i * 2 * math.pi / 90
            for j in range(240):
                phi = j * 2 * math.pi / 240
                ring = 2 + math.cos(theta)
                x = ring * (math.cos(b) * math.cos(phi) + math.sin(a) * math.sin(b) * math.sin(phi)) - math.sin(theta) * math.cos(
                    a
                ) * math.sin(b)
                y = ring * (math.sin(b) * math.cos(phi) - math.sin(a) * math.cos(b) * math.sin(phi)) + math.sin(theta) * math.cos(
                    a
                ) * math.cos(b)
                near = 1 / (5 + math.cos(a) * ring * math.sin(phi) + math.sin(theta) * math.sin(a))
                column, row = int(WIDTH / 2 + 15 * near * x), int(HEIGHT / 2 - 7.6 * near * y)
                light = (
                    math.cos(phi) * math.cos(theta) * math.sin(b)
                    - math.cos(a) * math.cos(theta) * math.sin(phi)
                    - math.sin(a) * math.sin(theta)
                    + math.cos(b) * (math.cos(a) * math.sin(theta) - math.cos(theta) * math.sin(a) * math.sin(phi))
                )
                if 0 <= row < HEIGHT and 0 <= column < WIDTH and near > nearest[row][column]:
                    nearest[row][column] = near
                    canvas[row][column] = SHADES[max(0, int(light * 8))]
        yield canvas


def cube() -> Iterable[Canvas]:
    corners = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    edges = [(p, q) for p in corners for q in corners if p < q and sum(m != n for m, n in zip(p, q, strict=True)) == 1]
    for step in range(40):
        a, b = step * math.pi / 40, step * math.pi / 20

        def turned(point: tuple[float, float, float], a: float = a, b: float = b) -> tuple[float, float]:
            x, y, z = point
            x, z = x * math.cos(b) + z * math.sin(b), z * math.cos(b) - x * math.sin(b)
            y, z = y * math.cos(a) - z * math.sin(a), z * math.cos(a) + y * math.sin(a)
            size = 13.5 / (4.5 + z)
            return (WIDTH - 1) / 2 + ASPECT * size * x, (HEIGHT - 1) / 2 + size * y

        canvas = _canvas()
        for start, end in edges:
            (x1, y1), (x2, y2) = turned(start), turned(end)
            for part in range(25):
                _put(canvas, x1 + (x2 - x1) * part / 24, y1 + (y2 - y1) * part / 24, "+")
        for corner in corners:
            _put(canvas, *turned(corner), "@")
        yield canvas


def fire() -> Iterable[Canvas]:
    dice = random.Random(7)
    heat = [[0.0] * WIDTH for _ in range(HEIGHT + 1)]
    for step in range(54):
        for column in range(WIDTH):
            middle = 1 - abs(column - (WIDTH - 1) / 2) / (WIDTH / 2)
            heat[HEIGHT][column] = min(1.0, middle * 1.7) * dice.uniform(0.65, 1.0)
        for row in range(HEIGHT):
            below = heat[row + 1]
            for column in range(WIDTH):
                near = [below[min(max(column + shift, 0), WIDTH - 1)] for shift in (-1, 0, 0, 1)]
                heat[row][column] = max(0.0, sum(near) / 4 - dice.uniform(0.0, 0.11))
        if step >= 14:  # the fire is burning by now
            canvas = _canvas()
            for row in range(HEIGHT):
                for column in range(WIDTH):
                    canvas[row][column] = " .:^*%#@"[min(7, int(heat[row][column] * 9))]
            yield canvas


def matrix() -> Iterable[Canvas]:
    dice = random.Random(5)
    drops = [(dice.randrange(HEIGHT * 2), dice.choice((1, 1, 2)), dice.randint(4, 9)) for _ in range(WIDTH)]
    for step in range(40):
        canvas = _canvas()
        for column, (start, speed, length) in enumerate(drops):
            if column % 2:
                continue
            head = (start + step * speed // 2) % (HEIGHT + length)
            for tail in range(length):
                _put(
                    canvas,
                    column,
                    head - tail,
                    "01"[(column * 7 + (head - tail) * 5 + column * (head - tail)) % 3 % 2] if tail else dice.choice("#$%&@"),
                )
        yield canvas


def fireworks() -> Iterable[Canvas]:
    shots = ((0, 7, 4, "*"), (5, 18, 3, "o"), (10, 12, 5, "+"))  # first frame, column, height of the burst, symbol
    for step in range(39):
        canvas, last = _canvas(), step == 38
        for begin, x, top, symbol in shots:
            age = 7 if last else step / 2 - begin  # at the end all of them are in the sky at once
            if 0 <= age < 4:
                _put(canvas, x, HEIGHT - 1 - (HEIGHT - 1 - top) * age / 4, "|")
            elif 4 <= age < 11:
                radius = (age - 3) * 0.95
                for ray in range(12):
                    angle = ray * math.pi / 6
                    for back in (0, 1.2):
                        if radius > back:
                            fall = max(0, age - 8) * 0.5
                            sign = symbol if age < 9 and not back else "."
                            _put(
                                canvas, x + ASPECT * (radius - back) * math.cos(angle), top + (radius - back) * math.sin(angle) + fall, sign
                            )
        yield canvas


ROCKET = ("  /\\  ", " /  \\ ", " |()| ", " |  | ", "/|/\\|\\")


def rocket() -> Iterable[Canvas]:
    dice = random.Random(3)
    stars = [(dice.randrange(WIDTH), dice.randrange(HEIGHT)) for _ in range(9)]
    for frame in range(43):
        step = frame / 2
        canvas, flight = _canvas(), max(0, step - 5)
        for x, y in stars:
            _put(canvas, x, (y + flight) % HEIGHT if flight else y, "." if (x + frame // 2) % 3 else "*")
        top = HEIGHT - 1 - len(ROCKET) - flight * 0.4
        for row, line in enumerate(ROCKET):
            _put(canvas, 10, top + row, line)
        if step < 3:
            _put(canvas, 12, 1, f"{3 - int(step)}!")
        else:
            for row in range(min(int(step) - 2, 5)):
                _put(
                    canvas,
                    11,
                    top + len(ROCKET) + row,
                    "".join(dice.choice("*^'V") for _ in range(4)) if row < 2 else dice.choice((" '. ", " .' ")),
                )
        if flight < 2:
            _put(canvas, 0, HEIGHT - 1, "=" * 10)
            _put(canvas, 16, HEIGHT - 1, "=" * 10)
        yield canvas


def cat() -> Iterable[Canvas]:
    for frame in range(40):
        step = frame // 2
        canvas, x = _canvas(), step - 11  # it stops when the whole of it is on the screen
        eyes = "^ ^" if step >= 17 else "- -" if step % 7 == 5 else "o o"
        tail = ("~", "/", "|", "\\")[frame // 2 % 4]
        legs = ("/| /|", "|\\ |\\")[frame % 2]
        _put(canvas, x + 6, 4, "/\\_/\\")
        _put(canvas, x + 5, 5, f"( {eyes} )")
        _put(canvas, x - 1, 6, tail)
        _put(canvas, x, 6, "_____")
        _put(canvas, x + 5, 6, " > ^ <")
        _put(canvas, x - 1, 7, "(")
        _put(canvas, x + 9, 7, ")")
        _put(canvas, x, 8, "\\")
        _put(canvas, x + 1, 8, "_______/")
        _put(canvas, x + 1, 9, legs)
        for column in range(WIDTH):
            _put(canvas, column, 10, "_" if (column + step) % 5 else "'")
        if step >= 14:
            _put(canvas, x + 12, 3, "meow!")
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
