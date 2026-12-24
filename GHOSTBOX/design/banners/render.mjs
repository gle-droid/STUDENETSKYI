// npm run render -- <folder> <scene> ... — every scene becomes <scene>.ru.mp4 and <scene>.en.mp4
// DRAFT=1: half the size and no motion blur, for a quick look at the movement
import fs from 'node:fs';
import { spawn } from 'node:child_process';
import { chromium } from 'playwright';

const LANGS = ['ru', 'en'];
const DRAFT = Boolean(process.env.DRAFT);
const WIDTH = DRAFT ? 640 : 1280;
const [folder, ...scenes] = process.argv.slice(2);
// H.264 High of level 4.0: any phone plays it without effort
const ffmpegOptions = (fps) =>
  [
    `-y -loglevel error -f image2pipe -c:v mjpeg -framerate ${fps} -i - -an`,
    '-vf scale=out_color_matrix=bt709:out_range=tv,format=yuv420p -colorspace bt709 -color_primaries bt709 -color_trc bt709',
    `-c:v libx264 -profile:v high -level 4.0 -refs 4 -bf 3 -preset ${DRAFT ? 'veryfast' : 'veryslow'} -tune animation -crf ${process.env.CRF ?? 22}`,
    '-movflags +faststart',
  ]
    .join(' ')
    .split(' ');

function encoder(file, fps) {
  const ffmpeg = spawn('ffmpeg', [...ffmpegOptions(fps), file], { stdio: ['pipe', 'inherit', 'inherit'] });
  const finished = new Promise((resolve, reject) =>
    ffmpeg.on('close', (code) => (code ? reject(new Error(`ffmpeg: ${code}`)) : resolve())),
  );
  const write = (jpeg) => ffmpeg.stdin.write(jpeg) || new Promise((resolve) => ffmpeg.stdin.once('drain', resolve));
  return {
    write,
    end: () => {
      ffmpeg.stdin.end();
      return finished;
    },
  };
}

fs.mkdirSync(folder, { recursive: true });
const browser = await chromium.launch({
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--allow-file-access-from-files'],
});
for (const scene of scenes) {
  const started = Date.now();
  const page = await browser.newPage();
  page.on('pageerror', (error) => console.error(scene, error.message));
  await page.goto(new URL('index.html', import.meta.url).href);
  await page.waitForFunction(() => window.ready);
  await page.evaluate((width) => window.boot(width, width / 1280), WIDTH);
  const { seconds, fps } = await page.evaluate(() => window.film);
  const films = LANGS.map((lang) => encoder(`${folder}/${scene}.${lang}.mp4`, fps));
  for (let n = 0; n < seconds * fps; n++) {
    const pictures = await page.evaluate(
      ([key, t, langs, blur]) => window.frame(key, t, langs, 'image/jpeg', 0.97, blur),
      [scene, n / fps, LANGS, !DRAFT],
    );
    for (const [i, picture] of pictures.entries()) {
      const jpeg = Buffer.from(picture, 'base64');
      if (!n) fs.writeFileSync(`${folder}/${scene}.${LANGS[i]}.jpg`, jpeg);
      await films[i].write(jpeg);
    }
  }
  await Promise.all(films.map((film) => film.end()));
  const sizes = LANGS.map((lang) => `${Math.round(fs.statSync(`${folder}/${scene}.${lang}.mp4`).size / 1024)} KiB`);
  console.log(scene, `${Math.round((Date.now() - started) / 1000)} s`, sizes.join(' '));
  await page.close();
}
await browser.close();
