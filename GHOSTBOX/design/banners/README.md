# Баннеры меню

Призрак и предметы собраны в three.js, каждый баннер — короткий зацикленный ролик 1280×640 без звука. Готовые файлы лежат в `app/assets/banners`, боту этой папки не нужно.

Нужны Node.js, ffmpeg и Chromium (`npx playwright install chromium`).

```bash
npm ci
npm run build
npm run render -- out 30 main ai            # out/main.ru.mp4, out/main.en.mp4, out/ai.ru.mp4 …
```

Готовый ролик скопируй в `app/assets/banners`. Если он одинаковый на обоих языках, хватит одного файла без языка: `main.mp4`.

- Сцены — `src/scenes_*.js`: `build()` ставит предметы, `update()` двигает их по времени. Последний кадр должен сойтись с первым.
- Призрак и его лица — `src/ghost.js`, предметы — `src/props.js`, свет и надпись — `src/stage.js`.
- Надписи — список `TITLES` в `titles.py`. После правки: `pip install fonttools brotli uharfbuzz`, `npm run titles`, `npm run build`.

Шрифт надписей — Roboto Flex, лицензия SIL OFL 1.1 (`LICENSE-RobotoFlex.txt`).
