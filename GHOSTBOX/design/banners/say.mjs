// npm run say -- <folder> [look ...]: the ghosts of `.say`, one film per look: all the moments with the mouth shut, then all with the next mouth …
// DRAFT=1: only a few pictures of every look, to see what it is like
import fs from 'node:fs';
import { spawn } from 'node:child_process';
import { chromium } from 'playwright';

const [folder, ...chosen] = process.argv.slice(2);
const LOOKS = chosen.length ? chosen : ['plain', 'squeak', 'demon', 'robot'];
const DRAFT = Boolean(process.env.DRAFT);
fs.mkdirSync(folder, { recursive: true });
await Promise.all(
  LOOKS.map(async (look) => {
    // a browser each: the pages of one browser would wait for each other to draw
    const browser = await chromium.launch({
      executablePath: process.env.CHROMIUM || undefined,
      args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--allow-file-access-from-files'],
    });
    const page = await browser.newPage();
    page.on('pageerror', (error) => console.error(look, error.message));
    await page.goto(new URL('say.html', import.meta.url).href);
    await page.waitForFunction(() => window.ready);
    await page.evaluate((name) => window.boot(name), look);
    const { frames, mouths } = await page.evaluate(() => window.film);
    const shot = async (n, m) => Buffer.from(await page.evaluate(([a, b]) => window.frame(a, b), [n, m]), 'base64');
    if (DRAFT) {
      for (let m = 0; m < mouths; m++) fs.writeFileSync(`${folder}/${look}.${m}.png`, await shot(5 + m * 21, m));
      await browser.close();
      return;
    }
    const args = `-y -loglevel error -f image2pipe -c:v png -framerate 25 -i - -an -vf format=yuv420p -c:v libx264 -preset veryslow -tune animation -crf ${process.env.CRF ?? 20} -movflags +faststart ${folder}/${look}.mp4`;
    const ffmpeg = spawn('ffmpeg', args.split(' '), { stdio: ['pipe', 'inherit', 'inherit'] });
    const done = new Promise((resolve, reject) => ffmpeg.on('close', (code) => (code ? reject(new Error(`ffmpeg: ${code}`)) : resolve())));
    for (let m = 0; m < mouths; m++)
      for (let n = 0; n < frames; n++) if (!ffmpeg.stdin.write(await shot(n, m))) await new Promise((r) => ffmpeg.stdin.once('drain', r));
    ffmpeg.stdin.end();
    await done;
    await browser.close();
    console.log(look, `${Math.round(fs.statSync(`${folder}/${look}.mp4`).size / 1024)} KiB`);
  }),
);
