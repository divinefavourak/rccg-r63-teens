// Renders og-image.html to public/og-image.jpg (1200x630 JPEG: chat apps do
// not decode AVIF and are unreliable with WebP). Playwright is a dev dependency;
// its Chromium comes from `npx playwright install chromium` once.
//   npm run og-image
import { chromium } from 'playwright';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1200, height: 630 }, deviceScaleFactor: 1 });
await page.goto(pathToFileURL(path.join(here, 'og-image.html')).href, { waitUntil: 'networkidle' });
await page.evaluate(() => document.fonts.ready);
await page.screenshot({
  path: path.join(here, '..', '..', 'public', 'og-image.jpg'),
  type: 'jpeg',
  quality: 88,
});
await browser.close();
console.log('public/og-image.jpg -> 1200x630');
