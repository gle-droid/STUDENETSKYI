# Баннеры меню

Призрак и предметы собраны в three.js. Каждый баннер — сценка на пять секунд по кругу: 1280×640, 30 кадров в секунду, без звука. Готовые файлы лежат в `app/assets/banners`, боту этой папки не нужно.

Нужны Node.js, ffmpeg и Chromium (`npx playwright install chromium`).

```bash
npm ci
npm run build
DRAFT=1 npm run render -- draft main ai     # посмотреть движение: вдвое меньше и без смаза
npm run render -- out main ai               # out/main.ru.mp4, out/main.en.mp4, out/ai.ru.mp4 … и первый кадр каждого
```

Чистовой ролик считается несколько минут. Скопируй его в `app/assets/banners`. Если он одинаковый на обоих языках, хватит одного файла без языка: `main.mp4`.

## Призраки для `.say`

`src/say.js` рисует говорящих призраков: пять секунд движения по кругу, и так с каждым из шести ртов. Бот сам выбирает рот под голос.

```bash
DRAFT=1 npm run say -- draft        # по шесть картинок каждого
npm run say -- out                  # plain.mp4, squeak.mp4, demon.mp4, robot.mp4 → app/assets/say
```

Число кадров и порядок ртов бот знает наизусть (`MOMENTS` и `MOUTHS` в `app/services/say_service.py`), тест это сверяет.

## Аватарка бота

Круглый призрак из баннеров: `avatar.png`, на Новый год `avatar.newyear.png`. Исходник `src/avatar.js`. Telegram вырезает из картинки круг.

```bash
npm run avatar -- out 1280 avatar newyear   # ещё есть призрак-посылка: box boxsly boxnewyear
```

## Эмодзи

Значки кнопок: `src/icons.js`, по две секунды по кругу, 100×100, прозрачный фон, не больше 64 КБ. Готовые лежат в `app/assets/icons`; `icons.json` говорит, какой обычный эмодзи каждый заменяет.

```bash
npm run icons -- ../../app/assets/icons            # все, несколько минут
npm run icons -- ../../app/assets/icons ghost pro  # только эти
DRAFT=1 npm run icons -- draft                     # по одной картинке
```

Новый значок бот сам добавит в набор. Если изменилась картинка старого, смени номер в `SET_NAME` (`app/ui/icons.py`): бот создаст новый набор.

## Правила

- Длина у всех одна, пять секунд (`LOOP` в `src/motion.js`). Столько же ждёт бот, прежде чем второй раз незаметно обновить меню, чтобы ролик пошёл на айфоне (`WAKE_AFTER` в `app/ui/screen.py`). Тест сверяет эти числа.
- Первая секунда и последние полсекунды спокойные. Пока ролик не пошёл, человек видит первый кадр, а на Android ролик после обновления меню начинается сначала.
- Последний кадр сходится с первым.
- Файл меньше мегабайта, лучше до 500 КБ: баннер должен появиться сразу. Вышло больше — подними `CRF` (по умолчанию 22): `CRF=24 npm run render -- out ai`.

## Где что

- `src/scenes/` — сценки, по файлу на раздел: `build()` ставит предметы, `update()` двигает их по времени в секундах.
- `src/motion.js` — движение: пружины, прыжок, удар, что делают буквы и камера.
- `src/actor.js` — призрак как актёр: сцена задаёт путь тела, подол и руки отстают сами.
- `src/ghost.js` — призрак и его лица, `src/props.js` — предметы, `src/stage.js` — свет, тени и надпись, `src/main.js` — кадр и смаз движения.
- Надписи — список `TITLES` в `titles.py`. После правки: `pip install fonttools brotli uharfbuzz`, `npm run titles`, `npm run build`.

Шрифт надписей — Roboto Flex, лицензия SIL OFL 1.1 (`LICENSE-RobotoFlex.txt`).
