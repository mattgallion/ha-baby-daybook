// Renders the brand icon (and the README hero) from the SVG/HTML sources.
// Usage: node scripts/render-brand.js   (needs Playwright with Chromium)
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '..');
const svg = fs.readFileSync(path.join(root, 'assets/icon.svg'), 'utf8');

async function renderIcon(page, size, out) {
  await page.setViewportSize({ width: size, height: size });
  await page.setContent(
    `<html><body style="margin:0;background:transparent">` +
      svg.replace('width="512" height="512"', `width="${size}" height="${size}"`) +
      `</body></html>`,
  );
  await page.locator('svg').screenshot({ path: out, omitBackground: true });
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ deviceScaleFactor: 1 });
  const brand = path.join(root, 'custom_components/baby_daybook/brand');
  await renderIcon(page, 256, path.join(brand, 'icon.png'));
  await renderIcon(page, 512, path.join(brand, 'icon@2x.png'));
  // The logo is the same square artwork; ship it explicitly so Home Assistant
  // doesn't show "logo not available" on the device and integration pages.
  fs.copyFileSync(path.join(brand, 'icon.png'), path.join(brand, 'logo.png'));
  fs.copyFileSync(path.join(brand, 'icon@2x.png'), path.join(brand, 'logo@2x.png'));

  const heroHtml = path.join(root, 'assets/hero.html');
  if (fs.existsSync(heroHtml)) {
    const hero = await browser.newPage({ deviceScaleFactor: 2 });
    await hero.setViewportSize({ width: 960, height: 340 });
    await hero.goto('file://' + heroHtml);
    await hero.locator('#hero').screenshot({ path: path.join(root, 'docs/hero.png'), omitBackground: true });
  }
  await browser.close();
})();
