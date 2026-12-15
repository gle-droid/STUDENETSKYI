# Tyre Service — демо-лендінг

Статичний сайт (HTML/CSS/JS) без збірки. Vercel сам віддає папку `public/`.

- Деплой: імпортуйте репозиторій у Vercel, Root Directory = `tyre-service`, Framework = Other.
- Фото: покладіть у `public/images/` файли `building.jpg` (будівля з воротами боксів) і `address.jpg` (табличка з адресою). Поки їх немає, показуються плейсхолдери.
- Форма запису нічого не відправляє — це демо.
- Телефони навмисно не дзвонять (`data-demo-call`). Для запуску замініть `href="#" data-demo-call` на `href="tel:+380664263392"` або `href="tel:+380503041118"`.
