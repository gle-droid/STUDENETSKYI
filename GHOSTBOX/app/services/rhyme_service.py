"""`.рифма`: every message of the other person gets a silly rhyme to its last word. No AI, no requests spent.

First the word itself ("да", "кто"), then its ending ("-ать"), otherwise the old school trick: "работа-хуябота",
or "работа-шмабота" when swearing is switched off.
"""

from __future__ import annotations

import random
import re

from app.services.chat_modes import RHYME
from app.services.context_cache import CachedMessage
from app.services.notify import TaskTarget
from app.services.sokrat_service import SokratService

WORDS = {
    "да": ("борода", "лебеда", "ерунда"),
    "нет": ("пистолет", "винегрет", "в кустах сидит скелет"),
    "что": ("конь в пальто",),
    "кто": ("конь в пальто", "дед Пихто"),
    "че": ("через плечо", "ничё"),
    "где": ("в Караганде", "на сковороде"),
    "как": ("лбом об косяк", "кверху каком"),
    "куда": ("в никуда", "туда, где лебеда"),
    "когда": ("когда придут холода", "когда в кране кончится вода"),
    "почему": ("потому что потому", "по кочану"),
    "зачем": ("затем, что пельмени ем",),
    "привет": ("от старых штиблет", "съешь паштет"),
    "пока": ("подои быка", "намни себе бока"),
    "ок": ("на стенку скок", "надень носок"),
    "окей": ("лысый воробей", "налей соплей"),
    "ладно": ("жуй шоколадно", "в штанах прохладно"),
    "спасибо": ("тухлая рыба",),
    "норм": ("жуй комбикорм",),
    "я": ("три воробья", "свинья"),
    "ты": ("трусы в цветы", "ешь болты"),
    "мы": ("объелись хурмы",),
    "пять": ("иди гулять",),
    "триста": ("поцелуй тракториста",),
    "давай": ("на ёлку залезай", "дрова таскай"),
    "кино": ("в штанах темно",),
    "давно": ("упало в суп пшено",),
    "дома": ("в голове солома",),
}
SWEAR_WORDS = {
    "да": ("пизда",),
    "нет": ("минет",),
    "что": ("хуй в пальто",),
    "че": ("хуй через плечо",),
    "где": ("в пизде",),
    "куда": ("в пизду, туда",),
    "я": ("головка от хуя",),
    "триста": ("отсоси у тракториста",),
}
ENDINGS = {
    "ался": ("а сам в кустах остался",),
    "ился": ("с дуба ты свалился",),
    "ение": ("бабушкино варение",),
    "ание": ("тараканье собрание",),
    "ость": ("в горле кость",),
    "ашка": ("а в кармане какашка",),
    "ушка": ("лысая старушка", "квакает лягушка"),
    "очка": ("катится бочка",),
    "ать": ("козу за рога держать", "в носу ковырять", "картошку копать"),
    "ять": ("козу доить и гулять", "в носу ковырять"),
    "ить": ("носки сушить", "слона кормить"),
    "ишь": ("сам кряхтишь", "громче всех храпишь"),
    "ешь": ("сам себя не съешь",),
    "аешь": ("а сам носки жуёшь и таешь",),
    "аю": ("козу в сарае обнимаю", "бабку за ухо кусаю"),
    "ала": ("а бабка всё видала",),
    "ила": ("козла доила",),
    "ил": ("козла доил",),
    "ал": ("дед носки украл", "в трусах бежал"),
    "ина": ("деревянная дубина",),
    "ец": ("солёный огурец",),
}
LONGEST_ENDING = max(map(len, ENDINGS))

VOWELS = "аеёиоуыэюяіїєaeiouy"
AFTER_HU = {"а": "я", "о": "ё", "у": "ю", "ы": "и", "э": "е"}
_WORD = re.compile(r"[a-zа-яёіїєґ]+", re.IGNORECASE)
_LINK = re.compile(r"\S*(?:://|www\.|@)\S*|\S+\.\w{2,}\S*")
_CYRILLIC = re.compile("[а-яёіїєґ]")
# A rhyme to these would be cruel, not funny.
_SAD = re.compile(
    r"\b(?:умер\w*|умира\w*|смерт\w*|похорон\w*|погиб\w*|больниц\w*|реанимац\w*|суицид\w*|самоуб\w*|онколог\w*|помоги\w*"
    r"|скор(?:ую|ая)|авари\w*|не хочу жить|died|dead|funeral|hospital|suicide|help)\b",
    re.IGNORECASE,
)


def is_sad(text: str) -> bool:
    return _SAD.search(text) is not None


def last_word(text: str) -> str | None:
    words = _WORD.findall(_LINK.sub(" ", text).lower())
    return words[-1][:40] if words else None


def tease(word: str, swear: bool) -> str | None:
    """ "работа" -> "работа-хуябота" or "работа-шмабота"."""
    start = next((index for index, letter in enumerate(word) if letter in VOWELS), None)
    if start is None:
        return None
    rest = word[start:]
    if not _CYRILLIC.search(word):
        return f"{word}-shm{rest}"
    if swear and not word.startswith("ху"):
        return f"{word}-ху{AFTER_HU.get(rest[0], rest[0])}{rest[1:]}"
    return f"{word}-шм{rest}"


def rhymes(word: str, swear: bool) -> list[str]:
    """Every answer that fits the word."""
    plain = word.replace("ё", "е")
    found = [*WORDS.get(plain, ()), *(SWEAR_WORDS.get(plain, ()) if swear else ())]
    if not found:
        for length in range(min(LONGEST_ENDING, len(plain) - 1), 1, -1):
            if ending := ENDINGS.get(plain[-length:]):
                found = list(ending)
                break
        if teased := tease(word, swear):
            found.append(teased)
    return found


class RhymeMode(SokratService):
    mode = RHYME
    name = "rhyme"

    def __init__(self, *args, settings) -> None:  # type: ignore[no-untyped-def]
        super().__init__(*args)
        self.settings = settings
        self.debounce = 0.3
        self.cooldown = 2.0

    def on_incoming(self, target: TaskTarget, message: CachedMessage) -> None:
        word = last_word(message.text)
        if word is not None and not is_sad(message.text) and rhymes(word, swear=False):
            super().on_incoming(target, message)

    async def _generate(self, user_id: int, key: tuple[int, int], batch: list[CachedMessage]) -> str:
        prefs = await self.settings.prefs(user_id)
        found = rhymes(last_word(batch[-1].text) or "", bool(prefs.get("ai.profanity")))
        fresh = [rhyme for rhyme in found if rhyme not in self._openers.get(key, ())]
        return random.choice(fresh or found)
