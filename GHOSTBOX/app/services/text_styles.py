"""Letters that look different: ordinary Unicode symbols, so they are seen in any app without a font."""

from __future__ import annotations

import random
import re
import string
from collections.abc import Callable
from dataclasses import dataclass

MAX_TEXT = 500  # of what is typed: .zalgo and .morze make it several times longer, and a message has 4096

# ---------------------------------------------------------------------- upside down
_FLIPPED = {
    **dict(zip("абвгдеёжзийклмнопрстуфхцчшщъьэяіїєґ", "ɐƍʚɹɓǝǝжεиņʞvwноudɔ⊥ʎфхǹҺmmqqєʁᴉᴉэɹ", strict=True)),
    "ы": "ıq",
    "ю": "oı",
    **dict(zip(string.ascii_lowercase, "ɐqɔpǝɟƃɥᴉɾʞlɯuodbɹsʇnʌʍxʎz", strict=True)),
    **dict(zip("123456789.,!?'\"()[]{}<>_&", "⇂ᘔƐㄣϛ9ㄥ86˙ʻ¡¿,„)(][}{><‾⅋", strict=True)),
}


def flip(text: str) -> str:
    return "".join(_FLIPPED.get(c, c) for c in reversed(text.lower()))


# ---------------------------------------------------------------------- the cursed text
_ABOVE = [chr(c) for c in range(0x0300, 0x0315)]
_BELOW = [chr(c) for c in range(0x0316, 0x0334)]
_THROUGH = [chr(c) for c in range(0x0334, 0x0339)]


def zalgo(text: str) -> str:
    """Few marks on each letter: more of them would cover the messages above and below."""
    marks = (_ABOVE, _ABOVE, _BELOW, _THROUGH)
    return "".join(c + "".join(random.choice(kind) for kind in marks) if c.isalnum() else c for c in text)


# ---------------------------------------------------------------------- Morse code
_LATIN = dict(
    zip(
        string.ascii_lowercase,
        ".- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. --.- .-. ... - ..- ...- .-- -..- -.-- --..".split(),
        strict=True,
    )
)
_RUSSIAN = dict(
    zip(
        "абвгдежзийклмнопрстуфхцчшщъыьэюя",
        (
            ".- -... .-- --. -.. . ...- --.. .. .--- -.- .-.. -- -. --- .--. .-. ... - ..- ..-. .... "
            "-.-. ---. ---- --.- --.-- -.-- -..- ..-.. ..-- .-.-"
        ).split(),
        strict=True,
    )
)
_SIGNS = {
    **{str(n): ("." * n + "-" * (5 - n)) if n <= 5 else ("-" * (n - 5) + "." * (10 - n)) for n in range(10)},
    **{".": ".-.-.-", ",": "--..--", "?": "..--..", "!": "-.-.--", "-": "-....-", "/": "-..-.", "@": ".--.-.", ":": "---..."},
}
_TO_MORSE = {**_LATIN, **_RUSSIAN, **_SIGNS, "ё": ".", "і": "..", "ї": ".---.", "є": "..-..", "ґ": "--."}
_TO_RUSSIAN = {code: c for c, code in (_SIGNS | _RUSSIAN).items()}
_TO_LATIN = {code: c for c, code in (_SIGNS | _LATIN).items()}
# What phones and Telegram make of dots and dashes while they are typed.
_TYPED = str.maketrans({"—": "--", "…": "...", "–": "-", "−": "-", "•": ".", "·": ".", "|": "/"})


def to_morse(text: str) -> str:
    """Letters are separated by spaces and words by a slash. What Morse code does not have is left out."""
    words = (" ".join(_TO_MORSE[c] for c in word if c in _TO_MORSE) for word in text.lower().split())
    return " / ".join(filter(None, words))


def from_morse(text: str) -> tuple[str, str] | None:
    """Read as Russian and as Latin letters: the code does not say which. None = this is not Morse code."""
    code = text.translate(_TYPED).strip()
    if not re.fullmatch(r"[.\-/\s]+", code):
        return None
    words = [word.split() for word in re.split(r"/|\s{3,}|\n", code) if word.strip()]
    signs = [sign for word in words for sign in word]
    if not signs or not all(sign in _TO_RUSSIAN or sign in _TO_LATIN for sign in signs):
        return None
    russian, latin = (" ".join("".join(table.get(s, "?") for s in word) for word in words) for table in (_TO_RUSSIAN, _TO_LATIN))
    return russian, latin


# ---------------------------------------------------------------------- fonts
@dataclass(frozen=True)
class Style:
    ru: str
    en: str
    write: Callable[[str], str]
    latin_only: bool = False


def _table(letters: str, look: str) -> Callable[[str], str]:
    table = str.maketrans(letters, look)
    return lambda text: text.translate(table)


def _math(upper: int, lower: int) -> Callable[[str], str]:
    """A whole alphabet of Unicode, by its first letters."""
    letters = string.ascii_uppercase + string.ascii_lowercase
    return _table(letters, "".join(chr(upper + i) for i in range(26)) + "".join(chr(lower + i) for i in range(26)))


def _marked(mark: str) -> Callable[[str], str]:
    return lambda text: "".join(c if c == "\n" else c + mark for c in text)


_small_letters = _table("абвгеклмпрстф" + string.ascii_lowercase, "ᴀбʙᴦᴇᴋᴧʍᴨᴩᴄᴛɸ" + "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ")

STYLES = (
    Style("мини", "mini", lambda text: _small_letters(text.lower())),
    Style("зачерк", "strike", _marked("\u0336")),
    Style("подчерк", "underline", _marked("\u0332")),
    Style("широкий", "wide", lambda text: "\n".join(" ".join(line) for line in text.split("\n"))),
    Style("готика", "gothic", _math(0x1D56C, 0x1D586), latin_only=True),
    Style("пропись", "script", _math(0x1D4D0, 0x1D4EA), latin_only=True),
    Style("круги", "circles", _math(0x24B6, 0x24D0), latin_only=True),
)
BY_NAME = {name: style for style in STYLES for name in (style.ru, style.en)}


def has_latin(text: str) -> bool:
    return any(c in string.ascii_letters for c in text)
