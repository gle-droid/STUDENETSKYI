// npm run avatar -- <folder> [size] [name ...]: the avatar of the bot, <folder>/<name>.png
import fs from 'node:fs';
import { chromium } from 'playwright';

const [folder, size = '1280', ...names] = process.argv.slice(2);
fs.mkdirSync(folder, { recursive: true });
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM || undefined,
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--allow-file-access-from-files'],
});
const page = await browser.newPage();
page.on('pageerror', (error) => console.error(error.message));
await page.goto(new URL('avatar.html', import.meta.url).href);
await page.waitForFunction(() => window.ready);
for (const name of names.length ? names : ['avatar'])
  fs.writeFileSync(
    `${folder}/${name}.png`,
    Buffer.from(await page.evaluate(([n, s]) => window.shot(n, s), [name, Number(size)]), 'base64'),
  );
await browser.close();
