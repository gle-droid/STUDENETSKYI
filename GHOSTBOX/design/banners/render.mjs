// npm run render -- <folder> <frames per second> <scene> ... — every scene becomes <scene>.ru.mp4 and <scene>.en.mp4
import fs from 'node:fs';
import { spawn } from 'node:child_process';
import { chromium } from 'playwright';

const LANGS = ['ru', 'en'];
const [folder, rate, ...scenes] = process.argv.slice(2);
const FFMPEG = ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', rate, '-i', '-', '-an',
  '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'slow', '-tune', 'animation', '-crf', process.env.CRF ?? '20',
  '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart'];

function encoder(file) {
  const ffmpeg = spawn('ffmpeg', [...FFMPEG, file], { stdio: ['pipe', 'inherit', 'inherit'] });
  const finished = new Promise((resolve, reject) => ffmpeg.on('close', (code) => (code ? reject(new Error(`ffmpeg: ${code}`)) : resolve())));
  const write = (jpeg) => ffmpeg.stdin.write(jpeg) || new Promise((resolve) => ffmpeg.stdin.once('drain', resolve));
  return { write, end: () => { ffmpeg.stdin.end(); return finished; } };
}

fs.mkdirSync(folder, { recursive: true });
const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--allow-file-access-from-files'] });
for (const scene of scenes) {
  const page = await browser.newPage();
  page.on('pageerror', (error) => console.error(scene, error.message));
  await page.goto(new URL('index.html', import.meta.url).href);
  await page.waitForFunction(() => window.ready);
  await page.evaluate(() => window.boot(1280, 1));
  const frames = Math.round((await page.evaluate(() => window.info()))[scene] * rate);
  const films = LANGS.map((lang) => encoder(`${folder}/${scene}.${lang}.mp4`));
  for (let n = 0; n < frames; n++) {
    const pictures = await page.evaluate(([key, phase, langs]) => window.frame(key, phase, langs, 'image/jpeg', 0.97), [scene, n / frames, LANGS]);
    for (const [i, picture] of pictures.entries()) await films[i].write(Buffer.from(picture, 'base64'));
  }
  await Promise.all(films.map((film) => film.end()));
  console.log(scene, frames, 'frames');
  await page.close();
}
await browser.close();
