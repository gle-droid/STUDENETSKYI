"""Russian (and a little English) swear-word detection for `.antimat`.

Works word by word on roots, after undoing the usual disguises: Latin look-alike letters
(xyй), digits (3 → з, 0 → о), stretched letters (хуууй) and ё. Ordinary words that contain
the same letters (себе, хлебать, страховка, сабля, мудрый) are not matched.
"""

from __future__ import annotations

import re

_LOOKALIKES = str.maketrans(
    {"a": "а", "e": "е", "o": "о", "p": "р", "c": "с", "x": "х", "y": "у", "k": "к", "m": "м", "t": "т", "h": "н",
     "b": "в", "u": "и", "3": "з", "0": "о", "@": "а", "ё": "е"}
)  # fmt: skip
_WORD = re.compile(r"[^\W_]+")
_REPEATS = re.compile(r"(\w)\1+")
_EB_PREFIX = r"(за|по|на|вы|у|о|от|до|при|про|пере|недо|раз|рас|из|въ|вз|подъ|съ|разъ|отъ|изъ)?[ъь]?"

_RU = [
    re.compile(r"ху[йяеию]"),  # хуй, хуя, нахуя, хуета, хуило
    re.compile(r"пизд"),
    re.compile(r"^" + _EB_PREFIX + r"еб(?!я)"),  # ебать, заебал, уебок, отъебись (not себе/хлеб/небо)
    re.compile(r"(долбо|дол[ба]о)еб"),
    re.compile(r"бля[дт]|^бля$"),
    re.compile(r"^муда[кч]|^мудил|^мудо"),
    re.compile(r"пид[оа]р|^пидр"),
    re.compile(r"залуп"),
    re.compile(r"шлюх"),
    re.compile(r"^су(к|ч)(а|и|у|е|ой|ам|ами|ах|ин|ины|ка|ки|ке|ку|кой|ара|ары)$"),
    re.compile(r"г[ао]ндон"),
    re.compile(r"^манд[аеуы]$"),
    re.compile(r"херн|^(на|по)хер"),
]
_RU_EXCEPTIONS = re.compile(r"страх|скипидар|^мудр")
_EN = re.compile(r"fuck|shit|bitch|cunt|asshole|whore|motherf")


def _variants(word: str) -> set[str]:
    cyr = word.translate(_LOOKALIKES)
    return {cyr, _REPEATS.sub(r"\1", cyr)}


def has_profanity(text: str | None) -> bool:
    if not text:
        return False
    lowered = text.lower()
    if _EN.search(lowered):
        return True
    for raw in _WORD.findall(lowered.replace("@", "а")):
        for word in _variants(raw):
            if _RU_EXCEPTIONS.search(word):
                continue
            if any(pattern.search(word) for pattern in _RU):
                return True
    return False
