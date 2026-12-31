"""What `.pikmi` says: cuter words, little faces, and reactions by topic."""

from __future__ import annotations

import re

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
FAMILY = _mood(
    r"\b(мама|папа|бабушк|брат|сестр|родител|mom\b|dad\b|brother|sister|grandma)",
    (
        "прячет дневничок под матрас",
        "уже пьёт чай с твоей бабушкой",
        "обещает быть паинькой",
    ),
    (
        "hides the diary under the mattress",
        "promises to be good",
    ),
)
SAD = re.compile(
    r"\b(груст|плохо|устал|болит|обидно|болею|заболел|температур|боюсь|страшн|sad\b|sick|scared|afraid)|😭|😢|💔", re.IGNORECASE
)  # no flirt
SERIOUS = re.compile(
    r"\b(умер(ла|ли)?\b|умира|погиб|похорон|соболезн|скорбл|авари|больниц|реанимац|суицид|died|funeral|condolence|hospital|suicide)",
    re.IGNORECASE,
)  # such a message stays exactly as it is
TOPICS: tuple[Mood, ...] = (
    _mood(
        r"\b(а?ха(ха)+|а?хах|лол|ржу|lol|haha)|😂|🤣|😹|\){3,}",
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
        r"\b(люблю|обожаю|скучаю|love|miss you)|❤|😍|🥰|😘|💋",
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
        r"😭|😢|🥺|💔|\b(груст|плохо|устал|заеб|болит|обидно|sad\b|tired)",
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
        r"\b(где|куда|откуда|where)\b",
        (
            "ищет тебя под подушкой",
            "рисует карту и сразу теряется",
            "высматривает тебя в окошко",
            "уже почти выходит искать",
        ),
        (
            "looks for you under the pillow",
            "draws a map and gets lost at once",
        ),
    ),
    _mood(
        r"\b(когда|во сколько|скоро|when|soon)\b",
        (
            "зачёркивает дни в календарике",
            "смотрит на часы в пятый раз за минуту",
            "считает на пальчиках и сбивается",
        ),
        (
            "crosses out days in the calendar",
            "checks the clock for the fifth time",
        ),
    ),
    _mood(
        r"\b(почему|зачем|why)\b",
        (
            "хмурит бровки, думает изо всех сил",
            "почемучкает без остановки",
            "ищет ответ в глазах напротив",
        ),
        (
            "frowns and thinks very hard",
            "looks for the answer in your eyes",
        ),
    ),
    _mood(
        r"\b(кто|с кем|who)\b",
        (
            "ревниво щурится",
            "делает вид, что ни капельки не ревнует",
            "записывает имя в секретный блокнотик",
        ),
        (
            "squints jealously",
            "pretends not to be jealous at all",
        ),
    ),
    _mood(
        r"\b(что делаешь|чем занят|чё делаешь|че делаешь|чд|wyd|what are you doing)",
        (
            "надеется услышать «думаю о тебе»",
            "совершенно случайно тоже ничего не делает",
            "уже накидывает план на двоих",
        ),
        (
            "hopes to hear “thinking of you”",
            "happens to be free too",
        ),
    ),
    _mood(
        r"\b(сколько|how (much|many))\b",
        (
            "считает на лапках, лапки кончились",
            "достаёт калькулятор со стразиками",
        ),
        (
            "counts on the paws and runs out of paws",
            "takes out a sparkly calculator",
        ),
    ),
    _mood(
        r"\b(как (дела|ты)|че как|чё как|how are you)",
        (
            "подвигается поближе и слушает",
            "спрашивает и правда хочет знать",
        ),
        (
            "moves closer to listen",
            "asks and really wants to know",
        ),
    ),
    _mood(
        r"^\W*(да|ага|угу|давай|ок|окей|хорошо|ладно|конечно|yes|yeah|ok|okay|sure)\W*$",
        (
            "соглашается подозрительно быстро",
            "кивает так, что слетает бантик",
            "уже собирает рюкзачок",
            "оттопыривает мизинчик: чур не передумывать",
        ),
        (
            "agrees suspiciously fast",
            "nods so hard the bow falls off",
            "pinky promise, no take-backs",
        ),
    ),
    _mood(
        r"^\W*(нет|не|неа|не хочу|не буду|no|nope)\W*$",
        (
            "надувает щёчки",
            "отворачивается, но подглядывает",
            "вредничает, потому что можно",
            "складывает ручки на груди",
        ),
        (
            "puffs up the cheeks",
            "turns away but peeks",
            "is naughty because it can",
        ),
    ),
    _mood(
        r"\b(извин|прости|сорян|сорри|sorry|my bad)",
        (
            "ковыряет носочком пол",
            "протягивает мизинчик мириться",
            "приносит мировую шоколадку",
            "прячет глазки в чёлку",
        ),
        (
            "draws circles with a toe",
            "offers a pinky to make up",
            "brings a peace chocolate",
        ),
    ),
    _mood(
        r"\b(жд[уиё]|подожди|щас|сейчас|скоро буду|минут|wait|brb|one sec)",
        (
            "уже бежит, теряя тапочек",
            "ждёт и болтает ножками",
            "сидит у двери, как котик",
        ),
        (
            "is already running, minus one slipper",
            "waits and swings the feet",
        ),
    ),
    _mood(
        r"\b(ид[уёе]|ед[уе]|выхожу|приехал|пришёл|пришел|пришла|гуля|on my way|coming|walk)",
        (
            "трижды возвращается за телефоном",
            "идёт вприпрыжку по бордюру",
            "поправляет чёлку в каждой витрине",
            "кружится под фонарём",
        ),
        (
            "goes back for the phone three times",
            "skips along the curb",
        ),
    ),
    _mood(
        r"\b(дома|домой|квартир|комнат|home\b)",
        (
            "надевает тапочки с ушками",
            "строит домик из одеял",
            "плюхается на кровать звёздочкой",
        ),
        (
            "puts on bunny slippers",
            "builds a blanket fort",
        ),
    ),
    _mood(
        r"\b(холод|замёрз|замерз|мороз|снег|зима|cold|snow|winter)",
        (
            "дышит на пальчики и ждёт, что их согреют",
            "ловит снежинку языком",
            "натягивает третий свитер",
            "прячет нос в шарфик",
        ),
        (
            "blows on cold fingers and waits",
            "catches a snowflake",
            "puts on a third sweater",
        ),
    ),
    _mood(
        r"\b(жар[ак]|солнц|лето|пляж|море|summer|beach|hot\b)",
        (
            "обмахивается веером",
            "тает и просит мороженку",
            "теряет солнечные очки у себя на голове",
        ),
        (
            "waves a fan",
            "melts and asks for ice cream",
        ),
    ),
    _mood(
        r"\b(дожд|гроз|ветер|туч|rain|storm|wind)",
        (
            "прыгает через лужу и не допрыгивает",
            "делит зонтик на двоих",
            "рисует смайлик на мокром стекле",
        ),
        (
            "jumps over a puddle, almost",
            "shares an umbrella for two",
        ),
    ),
    _mood(
        r"\b(работ|начальник|зарплат|смен[ауые]|офис|work\b|boss|job\b|office)",
        (
            "украшает отчёт наклейками",
            "пьёт третий латте за утро",
            "делает очень занятой вид",
            "прячет сериал за табличкой",
        ),
        (
            "decorates the report with stickers",
            "looks very busy",
        ),
    ),
    _mood(
        r"\b(ден(ьг|ег)|купи|куплю|стоит|цена|бабк[иа]|грив|рубл|доллар|money|buy|price|bought)",
        (
            "вытряхивает копилку-хрюшку",
            "кладёт в корзину ещё и заколочку",
            "делает вид, что это было со скидкой",
            "прижимает покупку к сердечку",
        ),
        (
            "shakes the piggy bank",
            "adds a hair clip to the cart",
            "pretends it was on sale",
        ),
    ),
    _mood(
        r"\b(песн|музык|трек|плейлист|песенк|слуша|song|music|track|playlist)",
        (
            "поёт в расчёску",
            "пританцовывает плечиками",
            "ставит эту песню на повтор и думает о ком-то",
        ),
        (
            "sings into a hairbrush",
            "puts this song on repeat",
        ),
    ),
    _mood(
        r"\b(фильм|кино|сериал|аниме|мульт|серию|movie|film|series|anime)",
        (
            "занимает место рядышком",
            "прячется за попкорном на страшном моменте",
            "плачет на первой же минуте",
        ),
        (
            "saves the seat next to you",
            "hides behind the popcorn",
        ),
    ),
    _mood(
        r"\b(фото|фотк|селфи|видео|кружок|скинь|photo|pic\b|selfie|video)",
        (
            "делает сорок дублей и удаляет все",
            "ищет свою удачную сторону",
            "случайно ставит на заставку",
        ),
        (
            "takes forty shots and deletes them all",
            "looks for the best angle",
        ),
    ),
    _mood(
        r"\b(скучно|нечего делать|делать нечего|bored)",
        (
            "плетёт косичку из проводка наушников",
            "вздыхает в потолок",
            "намекает, что готово к приключениям",
        ),
        (
            "braids the headphone wire",
            "hints at an adventure",
        ),
    ),
    _mood(
        r"\b(телефон|айфон|ноут|комп|зарядк|интернет|вайфай|phone|laptop|wifi|charger)",
        (
            "ищет телефон, держа его в руке",
            "клеит на чехол ещё одну наклейку",
            "сидит на одном проценте и не сдаётся",
        ),
        (
            "looks for the phone while holding it",
            "lives on one percent",
        ),
    ),
    _mood(
        r"\b(кот|кош|собак|пёс|пес\b|щен|питом|cat\b|dog\b|kitten|puppy)",
        (
            "мяукает в ответ",
            "гладит экран",
            "просит показать хвостик",
        ),
        (
            "meows back",
            "pets the screen",
        ),
    ),
    _mood(
        r"\b(красив|милый|милая|мило|симпат|классн|лучш|beautiful|cute|pretty|best\b)",
        (
            "смущается и просит сказать ещё раз",
            "делает скриншот на память",
            "крутится перед зеркалом",
        ),
        (
            "gets shy and asks to say it again",
            "takes a screenshot to keep",
        ),
    ),
    _mood(
        r"\b(дурак|дура|тупой|тупая|идиот|дебил|лох|stupid|idiot|dumb)",
        (
            "обижается ровно на пять секунд",
            "кидается подушкой",
            "показывает язык и убегает",
        ),
        (
            "is offended for exactly five seconds",
            "throws a pillow",
        ),
    ),
    _mood(
        r"\b(зл[оюи]|бесит|достал|ненавижу|angry|hate|annoy)",
        (
            "топает так, что звенят чашки",
            "злится, но выходит слишком мило",
            "рычит, как хомячок",
        ),
        (
            "stomps so the cups ring",
            "growls like a hamster",
        ),
    ),
    _mood(
        r"\b(бою?с|страшн|жутк|ужас|scar[ye]|afraid|fear)",
        (
            "хватает за рукав и не отпускает",
            "включает ночник с зайчиком",
            "прячется за чужую спину",
        ),
        (
            "grabs your sleeve and holds on",
            "turns on a bunny night light",
        ),
    ),
    _mood(
        r"\b(секрет|никому|между нами|тайн|secret)",
        (
            "закрывает рот на замочек",
            "придвигается и говорит шёпотом",
            "оглядывается, нет ли шпионов",
        ),
        (
            "zips the lips",
            "leans in and whispers",
        ),
    ),
    _mood(
        r"\b(поздравля|днём рождения|днем рождения|\bдр\b|новым годом|праздник|наступающ|birthday|congrat|new year|holiday)",
        (
            "взрывает хлопушку и пугается",
            "дует на свечки и загадывает кое-кого",
            "надевает праздничный колпачок котику",
        ),
        (
            "pops a cracker and gets scared",
            "blows out the candles and makes a wish",
        ),
    ),
    _mood(
        r"\b(вау|ого|офиге|ничего себе|жесть|капец|wow|omg|no way)",
        (
            "роняет челюсть вместе с леденцом",
            "хлопает глазками",
            "садится, чтобы не упасть",
        ),
        (
            "drops the jaw and the lollipop",
            "sits down not to fall",
        ),
    ),
    _mood(
        r"\b(спорт|трениров|качал|зал\b|футбол|бега[тюл]|gym|workout|football|sport)",
        (
            "поднимает гантельку весом с булочку",
            "устаёт завязывать кроссовки",
            "болеет громче всех с помпонами",
        ),
        (
            "lifts a dumbbell as heavy as a bun",
            "cheers the loudest with pompoms",
        ),
    ),
    _mood(
        r"\b(машин|мотик|мотоцикл|скутер|такси|автобус|метро|car\b|bike|taxi|bus\b)",
        (
            "занимает место у окошка",
            "крепко держится за куртку",
            "включает свою музыку без спроса",
        ),
        (
            "takes the window seat",
            "holds on to your jacket",
        ),
    ),
    _mood(
        r"\b(болею|заболел|температур|кашл|горло|врач|аптек|sick|fever|cough|doctor)",
        (
            "приносит чай с малинкой",
            "меряет температуру плюшевому мишке",
            "просит пожалеть три раза в день после еды",
        ),
        (
            "brings raspberry tea",
            "takes the teddy bear's temperature",
        ),
    ),
    _mood(
        r"\b(не знаю|хз|наверное|может быть|возможно|idk|maybe|dunno)",
        (
            "гадает на ромашке",
            "подбрасывает монетку и теряет её",
            "пожимает плечиками до ушей",
        ),
        (
            "plucks a daisy to decide",
            "flips a coin and loses it",
        ),
    ),
    _mood(
        r"\b(позвони|звон[ию]|набер|трубк|call\b|ring\b)",
        (
            "репетирует «алло» перед зеркалом",
            "берёт трубку с первого гудка, чисто случайно",
            "накручивает на пальчик невидимый провод",
        ),
        (
            "rehearses “hello” in the mirror",
            "picks up on the first ring by accident",
        ),
    ),
    _mood(
        r"\b(почему молч|ответь|игнор|прочитал|молчишь|answer me|ignor|left on read)",
        (
            "смотрит на две галочки с укором",
            "пишет и стирает, пишет и стирает",
            "обижается в сторонку, но так, чтобы видели",
        ),
        (
            "stares at the two ticks",
            "types and deletes, types and deletes",
        ),
    ),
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
)
# When the topic is not clear
GENERAL: tuple[Mood, ...] = (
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
            "смотрит на «печатает…» и не дышит",
            "загибает пальчики, пока ждёт",
            "подпирает щёчку кулачком",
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
            "рисует сердечко на полях",
            "накручивает прядку на карандаш",
            "кусает карандаш и думает, писать ли дальше",
            "покачивается на носочках",
            "нюхает цветочек и чихает",
            "пишет это с третьей попытки",
            "прижимает телефон к щёчке",
            "задумчиво грызёт леденец",
            "теряет мысль, увидев бабочку",
            "ждёт ответа чуть сильнее, чем надо",
            "наступает на свой же шнурок",
            "кутается в чужую толстовку",
            "листает переписку наверх и улыбается",
            "ставит будильник, чтобы ещё раз это перечитать",
            "нажимает «отправить» с закрытыми глазами",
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
            "draws a heart in the margin",
            "sniffs a flower and sneezes",
            "types this on the third try",
            "loses the thought because of a butterfly",
            "scrolls the chat up and smiles",
            "hits send with eyes closed",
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
    "привет": "приветики", "пока": "покасики", "спасибо": "спасибочки", "спс": "спасибки", "да": "дя", "нет": "неть",
    "ок": "окиси", "окей": "окиси", "хорошо": "хорошечно", "пожалуйста": "пожалуйстики", "пж": "пожалуйстики", "лол": "хихи",
    "тебя": "тебю", "друг": "дружочек", "друзья": "дружочки", "кот": "котик", "собака": "собачуля", "немного": "чуточку",
    "спокойной": "спокойненькой", "вкусно": "вкусняшно", "сейчас": "сейчасик", "щас": "щасик", "ладно": "ладненько",
    "круто": "крутяшно", "прикольно": "прикольненько", "конечно": "конечненько", "давай": "давайки", "утро": "утречко",
    "утром": "утречком", "вечер": "вечерочек", "вечером": "вечерочком", "ночь": "ноченька", "ночи": "ноченьки", "день": "денёчек",
    "дождь": "дождик", "солнце": "солнышко", "чай": "чаёк", "кофе": "кофеёк", "мама": "мамочка", "телефон": "телефончик",
    "песня": "песенка", "музыка": "музычка", "игра": "игрулька", "люблю": "люблюнькаю", "обнимаю": "обнимашкаю",
    "скучаю": "скучашкаю", "голова": "головушка", "погода": "погодка", "минуту": "минуточку", "секунду": "секундочку",
    "красиво": "красивенько", "бля": "блинчик", "блять": "блинский", "нахуй": "нафиг", "пиздец": "капец-капец",
    "хуйня": "фигнюшка", "сука": "бука", "yes": "yus", "love": "wuv", "you": "chu", "hello": "hewwo", "hi": "hii", "ok": "okie",
    "okay": "okie", "please": "pwease", "thanks": "thankies", "friend": "fwiend", "sorry": "sowwy", "cute": "kyoot",
    "night": "nighty", "tired": "sweepy",
}  # fmt: skip
