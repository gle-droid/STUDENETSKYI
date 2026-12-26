// npm run icons -- <folder> [name ...]: the emoji of the bot, <folder>/<name>.webm (100 px, two seconds, transparent) and icons.json
// DRAFT=1: one picture of each, 200 px
import fs from 'node:fs';
import os from 'node:os';
import { spawn } from 'node:child_process';
import { chromium } from 'playwright';

const [folder, ...chosen] = process.argv.slice(2);
const DRAFT = Boolean(process.env.DRAFT),
  FRAMES = 60,
  LIMIT = 64 * 1024; // bytes in a file
fs.mkdirSync(folder, { recursive: true });
const open = async () => {
  // a browser each: the pages of one browser would wait for each other to draw
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM || undefined,
    args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--allow-file-access-from-files'],
  });
  const page = await browser.newPage();
  page.on('pageerror', (error) => console.error(error.message));
  await page.goto(new URL('icons.html', import.meta.url).href);
  await page.waitForFunction(() => window.ready);
  return { browser, page };
};
const first = await open();
const list = await first.page.evaluate(() => window.list());
const names = chosen.length ? chosen : Object.keys(list);
const queue = [...names];
function encode(frames, crf, file) {
  const args = `-y -loglevel error -f image2pipe -c:v png -framerate 30 -i - -an -c:v libvpx-vp9 -pix_fmt yuva420p -b:v 0 -crf ${crf} -g 60 -row-mt 1 ${file}`;
  const ffmpeg = spawn('ffmpeg', args.split(' '), { stdio: ['pipe', 'inherit', 'inherit'] });
  ffmpeg.stdin.end(Buffer.concat(frames));
  return new Promise((resolve, reject) => ffmpeg.on('close', (code) => (code ? reject(new Error(`ffmpeg: ${code}`)) : resolve())));
}
async function work({ browser, page }) {
  for (let name; (name = queue.shift()); ) {
    await page.evaluate((n) => window.open_(n), name);
    const shot = async (p, size) => Buffer.from(await page.evaluate(([a, b]) => window.frame(a, b), [p, size]), 'base64');
    if (DRAFT) {
      fs.writeFileSync(`${folder}/${name}.png`, await shot(0.2, 200));
      continue;
    }
    const frames = [];
    for (let i = 0; i < FRAMES; i++) frames.push(await shot(i / FRAMES, 100));
    const file = `${folder}/${name}.webm`;
    for (let crf = 24; crf < 60; crf += 4) {
      await encode(frames, crf, file);
      if (fs.statSync(file).size <= LIMIT) break;
    }
  }
  await browser.close();
}
const hands = Math.min(names.length, Math.max(1, Math.min(6, os.cpus().length)));
await Promise.all([work(first), ...Array.from({ length: hands - 1 }, async () => work(await open()))]);
if (!DRAFT) fs.writeFileSync(`${folder}/icons.json`, `${JSON.stringify(list, null, 2)}\n`);
