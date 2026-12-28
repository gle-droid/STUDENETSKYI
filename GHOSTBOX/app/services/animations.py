"""Frames for `.anim`: moving pixel pictures made of emoji.

Every cell is an emoji of one code point, the background too: they are all equally wide, so the lines stay straight
on any phone, and there are no spaces for Telegram to cut. 10 x 10, because phones draw only the first 100 emoji of
a message (the weak ones 50) in the style of Telegram, and here both limits fall on the end of a line.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Iterable
from functools import cache

SIZE = 10
MIDDLE = (SIZE - 1) / 2
BLACK, WHITE, RED, ORANGE, YELLOW, GREEN, BLUE, PURPLE, BROWN = "⬛⬜🟥🟧🟨🟩🟦🟪🟫"
COLORS = {"w": WHITE, "r": RED, "o": ORANGE, "y": YELLOW, "g": GREEN, "b": BLUE, "p": PURPLE, "n": BROWN, "k": BLACK}
Canvas = list[list[str]]
Point = tuple[float, float, float]


def _canvas(color: str = BLACK) -> Canvas:
    return [[color] * SIZE for _ in range(SIZE)]


def _put(canvas: Canvas, x: float, y: float, cell: str) -> None:
    column, row = round(x), round(y)
    if 0 <= row < SIZE and 0 <= column < SIZE:
        canvas[row][column] = cell


def _draw(canvas: Canvas, x: float, y: float, sprite: Iterable[str]) -> None:
    """A dot of the sprite leaves what is under it."""
    for row, line in enumerate(sprite):
        for column, letter in enumerate(line):
            if letter != ".":
                _put(canvas, x + column, y + row, COLORS[letter])


BIG_HEART = (".rrr..rrr.", "rrrrrrrrrr", "rrrrrrrrrr", "rrrrrrrrrr", "rrrrrrrrrr", ".rrrrrrrr.", "..rrrrrr..", "...rrrr...", "....rr....")
SMALL_HEART = ("..........", "..rr..rr..", ".rrrrrrrr.", ".rrrrrrrr.", ".rrrrrrrr.", "..rrrrrr..", "...rrrr...", "....rr....")


def heart() -> Iterable[Canvas]:
    for step in range(41):
        canvas = _canvas()
        big = step % 6 in (0, 1, 3)  # two beats and a rest
        _draw(canvas, 0, 0, BIG_HEART if big else SMALL_HEART)
        _draw(canvas, 2, 1 if big else 2, ("ww", "w"))
        for x, start in ((0, 0), (9, 5), (1, 9), (8, 13)):  # small hearts fly up at the sides
            y = SIZE - 1 - (step + start) % 16
            if y >= 0 and canvas[y][x] == BLACK:
                canvas[y][x] = "💗"
        yield canvas


def donut() -> Iterable[Canvas]:
    bites = ((26, 8.6, 1.2), (31, 9.2, 4.2), (36, 5.4, 0.0))  # from which frame, where
    for step in range(41):
        canvas = _canvas()
        for row in range(SIZE):
            for column in range(SIZE):
                x, y = column - MIDDLE, row - MIDDLE
                far = math.hypot(x, y)
                if not 1.5 < far < 5.1 or any(step >= start and math.hypot(column - bx, row - by) < 2.1 for start, bx, by in bites):
                    continue
                canvas[row][column] = BROWN if far > 4.5 else PURPLE
        for number in range(10):  # the sprinkles go around with the donut
            angle, far = number * math.pi / 5 + step * math.pi / 20, 3.8 if number % 2 else 2.6
            x, y = round(MIDDLE + far * math.cos(angle)), round(MIDDLE + far * math.sin(angle))
            if canvas[y][x] == PURPLE:
                canvas[y][x] = (YELLOW, WHITE, BLUE, GREEN, RED)[number % 5]
        yield canvas


def _turn(point: Point, spin: float, tilt: float) -> Point:
    """Around the vertical axis, then towards the viewer."""
    x, y, z = point
    x, z = x * math.cos(spin) + z * math.sin(spin), z * math.cos(spin) - x * math.sin(spin)
    return x, y * math.cos(tilt) - z * math.sin(tilt), z * math.cos(tilt) + y * math.sin(tilt)


def cube() -> Iterable[Canvas]:
    sides: dict[Point, str] = {(1, 0, 0): RED, (0, 0, 1): BLUE, (-1, 0, 0): ORANGE, (0, 0, -1): GREEN, (0, 1, 0): WHITE}
    for step in range(41):
        spin, tilt = step * math.pi / 20 + math.pi / 4, 0.6
        canvas = _canvas()
        for side, color in sides.items():
            if _turn(side, spin, tilt)[2] <= 0.02:  # looks away
                continue
            for i in range(31):
                for j in range(31):
                    p, q = i / 15 - 1, j / 15 - 1
                    x, y, _ = _turn((p, 1, q) if side[1] else (side[0] or p, q, side[2] or p), spin, tilt)
                    _put(canvas, MIDDLE + 2.9 * x, MIDDLE - 2.9 * y, color)
        yield canvas


def fire() -> Iterable[Canvas]:
    dice = random.Random(7)
    ground = SIZE - 1
    for step in range(41):
        canvas = _canvas()
        for column in range(SIZE):
            side = abs(column - MIDDLE + 0.7 * math.sin(step * 0.9))
            height = 8.6 - 1.75 * side + 1.1 * math.sin(step * 1.3 + column * 2.1) + dice.uniform(-0.7, 0.7)
            for up in range(ground):
                depth = height - up
                if depth > 0:
                    canvas[ground - 1 - up][column] = RED if depth < 2 else ORANGE if depth < 4.6 else YELLOW if depth < 7.4 else WHITE
        for number in range(2):  # sparks
            spark = (step + number * 4) % 8
            x, y = 1 + number * 7 + (spark // 2) % 2, 7 - spark
            if canvas[y][x] == BLACK:
                canvas[y][x] = "✨"
        _draw(canvas, 1, ground, ("nnnnnnnn",))
        yield canvas


def matrix() -> Iterable[Canvas]:
    dice = random.Random(5)
    drops = [(dice.randrange(SIZE * 2), dice.choice((1, 1, 2)), dice.randint(3, 6)) for _ in range(SIZE)]
    for step in range(41):
        canvas = _canvas()
        for column, (start, speed, length) in enumerate(drops):
            head = (start + step * speed) % (SIZE + length)
            for tail in range(length):
                _put(canvas, column, head - tail, GREEN if tail else WHITE)
        yield canvas


def fireworks() -> Iterable[Canvas]:
    shots = ((0, 3, 3, RED), (8, 7, 3, YELLOW), (16, 4, 4, BLUE), (24, 6, 3, PURPLE))  # frame, column, height, color
    for step in range(41):
        canvas, last = _canvas(), step >= 36
        for number, (begin, x, top, color) in enumerate(shots):
            age = step - 33 - number % 2 if last else step - begin  # at the end all of them are in the sky at once
            if 0 <= age < 3 and not last:
                _put(canvas, x, SIZE - 1 - (SIZE - 1 - top) * age / 3, ORANGE)
            elif 3 <= age < 11:
                far = min(age - 2, 4)
                _put(canvas, x, top, WHITE if age < 5 else BLACK)
                for ray in range(8):
                    dx, dy = math.cos(ray * math.pi / 4), math.sin(ray * math.pi / 4)
                    fall = max(0, age - 7) * 0.7
                    _put(canvas, x + far * dx, top + far * dy + fall, color if age < 8 else "✨")
                    if far > 1 and age < 7:
                        _put(canvas, x + (far - 1) * dx, top + (far - 1) * dy, color)
        yield canvas


ANIMATIONS: dict[str, Callable[[], Iterable[Canvas]]] = {
    "❤": heart, "🍩": donut, "🧊": cube, "🔥": fire, "💻": matrix, "🎆": fireworks,
}  # fmt: skip


@cache
def frames(emoji: str) -> tuple[str, ...]:
    return tuple("\n".join("".join(row) for row in canvas) for canvas in ANIMATIONS[emoji]())
