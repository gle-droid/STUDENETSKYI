"""`.pikmi`: what the owner writes turns cute right in the chat, by an edit of the message itself.

No AI: some words become cuter, some get a stutter or a long vowel, and at the end there is a little face or what the cat does
about such a message (a question, a laugh, a swear word, a good night). Links, names, numbers, commands and formatted
words stay as they are. If Telegram refuses an edit, the message stays the way it was typed.
"""

from __future__ import annotations

import logging
import random
import re
from collections.abc import Sequence

from aiogram.types import Message, MessageEntity

from app.integrations.telegram import SEND_ERRORS, ChatSender
from app.utils.formatting import TELEGRAM_CAPTION_LIMIT
from app.utils.recent import RecentDict

logger = logging.getLogger(__name__)

TEXT_LIMIT = 4096
FLOOD_WAIT = 5  # seconds: later than that the message has been read
HEARTS = ("🎀", "🍓", "🐾", "🌷", "🧸", "🍡", "🫧", "💗", "🐱", "✨")
FACES = ("(=^･ω･^=)", "(づ๑•ᴗ•๑)づ", "(｡>﹏<｡)", "(•ㅅ•)", "ʕ•ᴥ•ʔ", "(๑˃ᴗ˂)ﻭ", "₍ᐢ. .ᐢ₎", "ня~", "мур~")
FACES_EN = (*FACES[:-2], "nya~", "purr~")

# What the message is about -> what the cat does. The first one that fits is taken.
Mood = tuple[re.Pattern[str], tuple[str, ...], tuple[str, ...]]


def _mood(pattern: str, russian: tuple[str, ...], english: tuple[str, ...], flags: int = re.IGNORECASE) -> Mood:
    return re.compile(pattern, flags), russian, english


SCHOOL = _mood(
    r"\b(школ|класс(е|ный руководитель)?\b|училк|учител|урок|домашк|контрольн|учёб|учеб|экзамен|school|homework|exam)",
    (
        "рисует сердечки на полях тетрадки",
        "теряет ручку в третий раз за день",
        "списывает блестящей ручкой",
        "засыпает на учебнике",
    ),
    (
        "draws hearts in the notebook",
        "loses the pen for the third time",
        "falls asleep on the textbook",
    ),
)  # comes first: nothing flirty about it
MOODS: tuple[Mood, ...] = (
    SCHOOL,
    _mood(
        r"\b(бля|нах|ху[йеёяи]|пизд|еба|ёб|сук[аи]\b|fuck|shit)",
        (
            "ой, вырвалось, закрывает ротик лапками",
            "ругается, но очень мило",
            "сердито пыхтит, как ёжик",
            "краснеет от собственных слов",
            "идёт мыть рот земляничным мылом",
            "шепчет «простите» и делает реверанс",
        ),
        (
            "oops, covers the mouth with paws",
            "swears, but very cutely",
            "puffs like an angry hedgehog",
            "blushes at such words",
        ),
    ),
    _mood(
        r"\b(а?ха(ха)+|а?хах|лол|ржу|lol|haha)",
        (
            "хихикает в рукавчик",
            "катается по полу от смеха",
            "смеётся и роняет печеньку",
            "хрюкает от смеха и прячется под стол",
            "смеётся громче всех, чтобы заметили",
            "вытирает слезинку бантиком",
        ),
        (
            "giggles into the sleeve",
            "rolls on the floor laughing",
            "laughs and drops a cookie",
            "laughs the loudest to be noticed",
        ),
    ),
    _mood(
        r"\b(привет|здаров|ку\b|хай\b|доброе утро|hi\b|hello|hey\b)",
        (
            "выглядывает из-за угла",
            "бежит обниматься со всех лапок",
            "радостно подпрыгивает на месте",
            "машет обеими ручками сразу",
            "случайно заходит именно сейчас",
            "роняет рюкзак от радости",
            "делает вид, что совсем не ждёт этого сообщения",
            "улыбается уголком губ",
        ),
        (
            "peeks around the corner",
            "runs in for a hug",
            "hops with joy",
            "walks in totally by accident",
        ),
    ),
    _mood(
        r"\b(спокойной|сладких|пока\b|спать|сплю|bye\b|good night|sleep)",
        (
            "сворачивается клубочком",
            "зевает и уносит с собой подушку",
            "засыпает прямо в тапках",
            "уходит медленно-медленно, вдруг остановят",
            "ставит будильник на «доброе утро» от тебя",
            "укрывает телефон одеялком",
            "надеется кое-кому присниться",
            "шлёт воздушный поцелуй и выключает свет",
        ),
        (
            "curls up into a ball",
            "yawns and takes the pillow along",
            "falls asleep in slippers",
            "leaves very slowly, just in case",
        ),
    ),
    _mood(
        r"\b(спасиб|спс|пасиб|благодар|thank|thx)",
        (
            "дарит самую красивую пуговицу",
            "кланяется и теряет равновесие",
            "делится последней клубничкой",
            "записывает этот день в дневничок",
            "пищит от благодарности",
            "шлёт воздушный поцелуй",
        ),
        (
            "gives you the prettiest button",
            "bows and loses balance",
            "shares the last strawberry",
            "writes this day down in a diary",
        ),
    ),
    _mood(
        r"\b(люблю|обожаю|скучаю|love|miss you)",
        (
            "прячет красные щёчки в шарф",
            "рисует сердечко на запотевшем окне",
            "тает, как мороженка",
            "делает вид, что ничего не говорит",
            "пишет ваши имена в тетрадке",
            "забывает, как дышать",
            "ловит взгляд и не отводит",
            "просит повторить, но помедленнее",
        ),
        (
            "hides red cheeks in a scarf",
            "draws a heart on a foggy window",
            "melts like ice cream",
            "pretends to have said nothing",
        ),
    ),
    _mood(
        r"\b(пж|плиз|пожалуйста|прошу|please|pls)",
        (
            "смотрит глазками кота из Шрека",
            "складывает лапки домиком",
            "предлагает взятку печеньками",
            "дёргает за краешек рукава",
            "хлопает ресничками со скоростью света",
            "знает, что отказать невозможно",
        ),
        (
            "makes puppy eyes",
            "puts the paws together",
            "offers a bribe of cookies",
            "tugs at your sleeve",
        ),
    ),
    _mood(
        r"\b(груст|плохо|устал|заеб|болит|обидно|sad\b|tired)",
        (
            "заворачивается в плед, как роллик",
            "грустно жуёт рукав",
            "просится на ручки",
            "смотрит в окно под грустную песенку",
            "вздыхает так, чтобы все услышали",
        ),
        (
            "wraps up in a blanket like a roll",
            "sadly chews the sleeve",
            "asks to be held",
            "sighs so that everyone hears",
        ),
    ),
    _mood(
        r"\b(есть хочу|голод|кушать|еда|пицц|чай\b|кофе|hungry|food|pizza|tea\b|coffee)",
        (
            "уже повязывает салфетку",
            "гипнотизирует холодильник",
            "ворует кусочек со стола",
            "ест как птичка, третью порцию",
            "пачкает носик сливками",
        ),
        (
            "is already putting on a napkin",
            "hypnotizes the fridge",
            "steals a bite from the table",
            "eats like a bird, a third plate",
        ),
    ),
    _mood(
        r"\b(игра|катк|кс\b|дот|роблокс|майн|войс|дискорд|game|play\b|voice|discord|roblox)",
        (
            "надевает наушники с ушками",
            "берёт в игру самого милого персонажа",
            "умирает первым делом и говорит «упс»",
            "случайно нажимает не ту кнопку",
            "просит нести на ручках всю катку",
        ),
        (
            "puts on headphones with cat ears",
            "picks the cutest character",
            "presses the wrong button and says oops",
        ),
    ),
    _mood(
        r"[^\W\d_a-zа-яё]{4,}",
        (
            "топает ножкой",
            "пищит на весь дом",
            "стучит лапкой по столу",
            "кричит в подушку, чтобы никого не разбудить",
        ),
        (
            "stomps a foot",
            "squeaks through the whole house",
            "bangs a paw on the table",
        ),
        0,
    ),
    _mood(
        r"\?",
        (
            "наклоняет голову набок",
            "надевает очки детектива",
            "ждёт ответа и грызёт карандаш",
            "накручивает прядку на пальчик",
            "делает вид, что спрашивает просто так",
            "прищуривается с хитрой улыбкой",
            "ждёт только один правильный ответ",
            "обновляет чат каждую секунду",
        ),
        (
            "tilts the head",
            "puts on detective glasses",
            "waits and chews a pencil",
            "pretends to ask for no reason",
        ),
    ),
    _mood(
        r"",
        (
            "поправляет бантик",
            "ловит свой хвостик",
            "чихает блёстками",
            "топчется на клавиатуре",
            "спотыкается о свои ушки",
            "ой, роняет всё из рук",
            "натягивает рукава до кончиков пальцев",
            "фоткает небо",
            "поправляет чёлку в отражении экрана",
            "пьёт какао из огромной кружки",
            "танцует, пока никто не видит",
            "заклеивает коленку пластырем с мишкой",
            "подмигивает и делает вид, что показалось",
            "смотрит чуть дольше, чем надо",
            "загадочно улыбается и молчит",
            "поправляет волосы, зная, что на них смотрят",
            "проходит мимо, но медленно",
        ),
        (
            "fixes the bow",
            "chases the tail",
            "sneezes glitter",
            "walks over the keyboard",
            "trips over the ears",
            "drops everything, oops",
            "takes a picture of the sky",
            "drinks cocoa from a huge mug",
            "winks and pretends nothing happened",
            "looks a bit longer than needed",
            "smiles mysteriously",
        ),
    ),
)
# What a pick-me adds about itself
TAILS_RU = (
    "я не как все",
    "ой, я такое чудо",
    "только не смейся",
    "это я случайно, если что",
    "ну вот такое я солнышко",
    "никто меня не понимает",
    "я вообще-то стесняюсь",
    "мне просто больше по душе дождик",
    "упс, опять я милашка",
    "я просто очень ранимый цветочек",
    "не обращай внимания (обрати)",
    "у меня лапки",
)
TAILS_EN = (
    "i'm not like the others",
    "oops, i'm such a mess",
    "don't laugh at me",
    "it was an accident, by the way",
    "nobody gets me",
    "i'm actually very shy",
    "i just like the rain",
    "don't mind me (please do)",
)
# A little flirt
FLIRT_RU = (
    "ну и кто тут краснеет?",
    "признавайся, ждали меня?",
    "осторожно, ко мне привыкают",
    "это был намёк, если что",
    "угадай, о ком я думаю",
    "ещё одно такое сообщение, и я влюблюсь",
    "я слежу за тем, как быстро мне отвечают",
    "так, не смотри на меня так",
    "со мной опасно, я слишком милашка",
    "спорим, ты сейчас улыбаешься?",
    "скажи что-нибудь приятное, я подожду",
    "тебе повезло, что я пишу первым делом тебе",
)
FLIRT_EN = (
    "so who is blushing now?",
    "careful, people get used to me",
    "that was a hint, by the way",
    "guess who i'm thinking about",
    "bet you are smiling now",
    "say something nice, i'll wait",
)
CUTER = {
    "привет": "приветики", "пока": "покасики", "спасибо": "спасибочки", "спс": "спасибки", "да": "дя", "нет": "неть", "ок": "окиси",
    "окей": "окиси", "хорошо": "хорошечно", "пожалуйста": "пожалуйстики", "пж": "пожалуйстики", "лол": "хихи", "тебя": "тебю", "друг":
    "дружочек", "друзья": "дружочки", "кот": "котик", "собака": "собачуля", "немного": "чуточку", "спокойной": "спокойненькой",
    "вкусно": "вкусняшно", "сейчас": "сейчасик", "щас": "щасик", "ладно": "ладненько", "круто": "крутяшно", "прикольно":
    "прикольненько", "конечно": "конечненько", "давай": "давайки", "утро": "утречко", "утром": "утречком", "вечер": "вечерочек",
    "вечером": "вечерочком", "ночь": "ноченька", "ночи": "ноченьки", "день": "денёчек", "дождь": "дождик", "солнце": "солнышко",
    "чай": "чаёк", "кофе": "кофеёк", "еда": "вкусняшки", "мама": "мамочка", "телефон": "телефончик", "фото": "фоточка", "видео":
    "видосик", "песня": "песенка", "музыка": "музычка", "игра": "игрулька", "люблю": "люблюнькаю", "обнимаю": "обнимашкаю", "скучаю":
    "скучашкаю", "голова": "головушка", "погода": "погодка", "минуту": "минуточку", "секунду": "секундочку", "красиво": "красивенько",
    "бля": "блинчик", "блять": "блинский", "нахуй": "нафиг", "пиздец": "капец-капец", "хуйня": "фигнюшка", "сука": "бука", "yes":
    "yus", "love": "wuv", "you": "chu", "hello": "hewwo", "hi": "hii", "ok": "okie", "okay": "okie", "please": "pwease", "thanks":
    "thankies", "friend": "fwiend", "sorry": "sowwy", "cute": "kyoot", "night": "nighty", "tired": "sweepy",
}  # fmt: skip
VOWELS = "аеёиоуыэюяaeiouy"
WORD = re.compile(r"([«\"(]*)([^\W\d_]+)([!?.,…:;)»\"]*)")  # one word and the signs around it, nothing else inside


def _units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2  # the way Telegram counts


def _cute_word(word: str, rng: random.Random) -> str:
    if (cuter := CUTER.get(word.lower())) is not None and rng.random() < 0.8:
        return cuter.upper() if word.isupper() and len(word) > 1 else cuter.capitalize() if word[0].isupper() else cuter
    chance = rng.random()
    if chance < 0.18 and len(word) >= 3:
        return f"{word[0]}-{word}"
    if chance < 0.36 and len(word) >= 3:
        last = max((i for i, letter in enumerate(word) if letter.lower() in VOWELS), default=None)
        if last is not None:
            return word[:last] + word[last] * 3 + word[last + 1 :]
    return word


def cute(
    text: str, entities: Sequence[MessageEntity], rng: random.Random, limit: int = TEXT_LIMIT
) -> tuple[str, list[MessageEntity]] | None:
    """The new text with its formatting, or None: there are no words in it, or it would get too long."""
    if not re.search(r"[^\W\d_]", text):
        return None
    made: list[str] = []
    pieces: list[tuple[int, int, int]] = []  # where a piece was, how long it was, where it is now
    was = now = 0
    total = _units(text)
    russian = re.search("[а-яё]", text, re.IGNORECASE) is not None
    faces = FACES if russian else FACES_EN
    for piece in re.findall(r"\s+|\S+", text):
        size = _units(piece)
        pieces.append((was, size, now))
        kept = any(entity.offset < was + size and entity.offset + entity.length > was for entity in entities)
        word = None if kept else WORD.fullmatch(piece)
        if word is not None:
            piece = word[1] + _cute_word(word[2], rng) + word[3]
            if was + size < total and rng.random() < 0.12:
                piece += f" {rng.choice(HEARTS)}"
        made.append(piece)
        was += size
        now += _units(piece)
    end = rng.random()
    mood = next(mood for mood in MOODS if mood[0].search(text))
    if end < 0.45 or (end < 0.75 and mood is SCHOOL):
        made.append(f" {rng.choice(HEARTS)}\n*{rng.choice(mood[1] if russian else mood[2])}*")
    elif end < 0.75:
        made.append(
            f" {rng.choice(HEARTS)}\n{rng.choice((*TAILS_RU, *FLIRT_RU) if russian else (*TAILS_EN, *FLIRT_EN))} {rng.choice(faces)}"
        )
    elif end < 0.88:
        made.append(f" {rng.choice(faces)}")
    else:
        made.append(f"~ {rng.choice(HEARTS)}")
    full = "".join(made)
    if _units(full) > limit:
        return None

    def place(point: int, *, is_end: bool) -> int:
        for start, size, moved in pieces:
            if (start < point <= start + size) if is_end else (start <= point < start + size):
                return moved + point - start
        return now

    shifted = []
    for entity in entities:
        offset = place(entity.offset, is_end=False)
        length = place(entity.offset + entity.length, is_end=True) - offset
        shifted.append(entity.model_copy(update={"offset": offset, "length": length}))
    return full, shifted


class PikmiService:
    def __init__(self) -> None:
        self.random = random.Random()
        self._wrote: RecentDict[tuple[str, int, int], str] = RecentDict(5_000)  # (connection, chat, message) -> the new text

    def is_own_edit(self, message: Message) -> bool:
        """Telegram may report the edit of the bot like one of the owner."""
        key = (str(message.business_connection_id), message.chat.id, message.message_id)
        return self._wrote.get(key) == (message.text or message.caption or "")

    async def on_outgoing(self, sender: ChatSender, message: Message) -> Message | None:
        """Returns the message as it is now, None if it has not changed."""
        if message.forward_origin is not None or message.via_bot is not None:
            return None  # somebody else's words: they cannot be edited
        text, entities = message.text, message.entities
        if caption := not text:
            text, entities = message.caption, message.caption_entities
        done = cute(text or "", entities or (), self.random, TELEGRAM_CAPTION_LIMIT if caption else TEXT_LIMIT)
        if done is None:
            return None
        key = (str(message.business_connection_id), message.chat.id, message.message_id)
        self._wrote[key] = done[0]
        try:
            await (sender.edit_caption if caption else sender.edit_text)(message.message_id, *done)
        except SEND_ERRORS as exc:
            del self._wrote[key]
            logger.info(".pikmi: the message stays as it is: %s", exc)
            return None
        names = ("caption", "caption_entities") if caption else ("text", "entities")
        return message.model_copy(update=dict(zip(names, done, strict=True)))
