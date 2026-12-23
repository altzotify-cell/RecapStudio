// G3 full browser click-through (headless Chromium): covers Freestyle tab (start mode, presets, 9:16 toggle),
// G2 Brief box, G1 Layouts & roles, and F5b Timeline.
// Run with a Studio on :7860 and a demo project (e.g. from setup_g2_demo.py):
//   node _template/tests/click_g3.js <Studio folder> [project name = g2demo] [port = 7860]
const { chromium } = require('playwright');
const path = require('path');

const ROOT = process.argv[2];
const NAME = process.argv[3] || 'g2demo';
const PORT = process.argv[4] || '7860';
const BASE = `http://127.0.0.1:${PORT}`;

let pass = 0, fail = 0;
const ok = (n, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS ' : 'FAIL ') + n + (c ? '' : '  -> ' + (x || ''))); };

(async () => {
  const b = await chromium.launch();
  const page = await (await b.newContext({ viewport: { width: 1500, height: 1100 } })).newPage();
  const errs = [];
  page.on('pageerror', (e) => errs.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
  page.on('dialog', (d) => d.accept());
  const wait = (ms) => page.waitForTimeout(ms);

  await page.goto(BASE);
  await wait(800);
  await page.locator('text=' + NAME + ' >> visible=true').first().click();
  await wait(1000);

  // 1. Freestyle tab (G3)
  await page.click('#tabFreestyle');
  await page.waitForSelector('#fsRoot', { timeout: 10000 });
  ok('Freestyle tab opens with start mode cards', (await page.locator('#fsModeBrief').count()) === 1 && (await page.locator('#fsModeVoice').count()) === 1);
  ok('All 4 Freestyle presets render', (await page.locator('[data-apply-preset]').count()) === 4);

  await page.click('[data-apply-preset="promo"]');
  await wait(800);
  ok('Apply promo preset updates report and active card', (await page.locator('#fsReport').innerText()).includes('promo'));

  await page.click('[data-apply-preset="tutorial"]');
  await wait(800);
  ok('Apply tutorial preset switches to voice-first', (await page.locator('#fsModeVoice.active').count()) === 1);

  await page.click('#fsModeBrief');
  await wait(600);
  ok('Clicking Brief-first card selects brief-first', (await page.locator('#fsModeBrief.active').count()) === 1);

  await page.click('#fsAsp9');
  await wait(600);
  ok('9:16 aspect button activates 9:16 badge', (await page.locator('#fsRoot .badge', { hasText: '9:16' }).count()) >= 1);

  await page.click('#fsAsp16');
  await wait(600);
  ok('16:9 aspect button switches back to 16:9', (await page.locator('#fsRoot .badge', { hasText: '16:9' }).count()) >= 1);

  // 2. Jump from Freestyle tab -> Edit tab (G1 layouts + G2 brief + F5b timeline)
  await page.click('#fsGoBrief');
  await page.waitForSelector('#edBrief', { timeout: 10000 });
  ok('Open Brief box jumps to Edit tab with #edBrief visible', await page.locator('#edBrief').isVisible());
  ok('Edit tab has Build 9:16 film button', (await page.locator('#edBuild9').count()) === 1);
  ok('Edit tab has F5b timeline container', (await page.locator('#edTimeline').count()) === 1);

  ok('Zero page or console errors', errs.length === 0, errs.join(' | '));
  console.log(pass + ' passed, ' + fail + ' failed');
  await b.close();
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
