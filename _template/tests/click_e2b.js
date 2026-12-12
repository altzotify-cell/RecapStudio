// E2b browser click-through: effects level sliders (Sound tab) and the "with sound effects" box of the mix preview (Voice tab).
// Needs a running Studio on :7860 and the project "e2demo" (same as click_e2.js); run from the Recap Studio folder.
const { chromium } = require('playwright'); const fs = require('fs');
let pass = 0, fail = 0; const ok = (n, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS ' : 'FAIL ') + n + (c ? '' : '  -> ' + x)); };
(async () => {
  const b = await chromium.launch(); const page = await (await b.newContext({ viewport: { width: 1500, height: 1000 } })).newPage();
  const errs = []; page.on('pageerror', (e) => errs.push(e.message)); page.on('dialog', (d) => d.accept());
  const wait = (ms) => page.waitForTimeout(ms);
  await page.goto('http://127.0.0.1:7860'); await wait(800);
  await page.locator('text=e2demo >> visible=true').first().click(); await wait(1200);
  await page.click('#tabSound'); await page.waitForSelector('#scRoot'); await wait(800);
  await page.waitForFunction(() => document.querySelector('#scVolV') && document.querySelector('#scVolV').textContent !== '', null, { timeout: 15000 }).catch(() => {});
  ok('sliders show the defaults 1.00 / 0.40', (await page.textContent('#scVolV')) === '1.00' && (await page.textContent('#scBusV')) === '0.40', (await page.textContent('#scVolV')) + ' / ' + (await page.textContent('#scBusV')) + ' cfg=' + JSON.stringify(JSON.parse(fs.readFileSync('Projects/e2demo/config.json', 'utf8')).sfx));
  await page.evaluate(() => { const v = document.querySelector('#scVol'); v.value = 1.5; v.dispatchEvent(new Event('input')); v.dispatchEvent(new Event('change')); });
  await wait(600);
  ok('label follows the slider', (await page.textContent('#scVolV')) === '1.50');
  let cfg = JSON.parse(fs.readFileSync('Projects/e2demo/config.json', 'utf8'));
  ok('level saved to config.json sfx.volume', cfg.sfx && cfg.sfx.volume === 1.5, JSON.stringify(cfg.sfx));
  await page.evaluate(() => { const v = document.querySelector('#scBus'); v.value = 0.8; v.dispatchEvent(new Event('input')); v.dispatchEvent(new Event('change')); });
  await wait(600);
  cfg = JSON.parse(fs.readFileSync('Projects/e2demo/config.json', 'utf8'));
  ok('bus saved to config.json sfx.bus', cfg.sfx.bus === 0.8 && cfg.sfx.volume === 1.5);
  await page.reload(); await wait(1000);
  await page.locator('text=e2demo >> visible=true').first().click(); await wait(1000); await page.click('#tabSound'); await page.waitForSelector('#scRoot'); await wait(600);
  ok('sliders keep their values after a reload', (await page.textContent('#scVolV')) === '1.50' && (await page.textContent('#scBusV')) === '0.80');
  // put it back
  await page.evaluate(() => { for (const [id, val] of [['#scVol', 1], ['#scBus', 0.4]]) { const v = document.querySelector(id); v.value = val; v.dispatchEvent(new Event('input')); v.dispatchEvent(new Event('change')); } }); await wait(500);
  // one cue so the preview has something to count (a segment cue through the real API)
  const cat = await (await page.request.get('http://127.0.0.1:7860/api/soundlib')).json().catch(() => ({}));
  const id = (cat.sounds && cat.sounds[0] && cat.sounds[0].id) || null;
  const sounds = id || (await page.evaluate(() => { const r = document.querySelector('#slList .sl-row'); return r && r.dataset && r.dataset.id; }));
  ok('library has a sound to use', !!sounds, JSON.stringify(Object.keys(cat)));
  await page.request.post('http://127.0.0.1:7860/api/projects/e2demo/soundcues', { data: { action: 'set', segment: 'd_01', cues: [{ id: sounds, at: 2 }] } });
  await page.request.post('http://127.0.0.1:7860/api/projects/e2demo/soundcues', { data: { action: 'update' } }).catch(() => {});
  // Update film sound through the real button (re-places the cues into timeline.json)
  await page.reload(); await wait(1000); await page.locator('text=e2demo >> visible=true').first().click(); await wait(1000); await page.click('#tabSound'); await page.waitForSelector('#scRoot'); await wait(600);
  await page.click('#scUpdate');
  for (let i = 0; i < 60; i++) { await wait(500); try { if (JSON.parse(fs.readFileSync('Projects/e2demo/timeline.json', 'utf8')).sfx.length) break; } catch (e) { /* retry */ } }
  ok('Update film sound placed the cue in timeline.json', JSON.parse(fs.readFileSync('Projects/e2demo/timeline.json', 'utf8')).sfx.length === 1);
  await page.click('button[data-tab=voice]'); await page.waitForSelector('#mxFx', { timeout: 20000 }); await wait(600);
  ok('mix preview has the "with sound effects" box, ticked', await page.isChecked('#mxFx'));
  await page.fill('#mxStart', '0'); await page.fill('#mxLen', '6');
  await page.evaluate(() => { document.querySelector('#mxInfo').textContent = ''; }); await page.click('#mxBuild'); await page.waitForFunction(() => /in this part/.test(document.querySelector('#mxInfo').textContent), null, { timeout: 60000 }).catch(() => {});
  const on = await page.textContent('#mxInfo');
  ok('preview with effects says 1 sound effect in this part', /1 sound effect in this part/.test(on), on);
  await page.uncheck('#mxFx'); await page.evaluate(() => { document.querySelector('#mxInfo').textContent = ''; }); await page.click('#mxBuild');
  await page.waitForFunction(() => /in this part/.test(document.querySelector('#mxInfo').textContent), null, { timeout: 60000 }).catch(() => {});
  const off = await page.textContent('#mxInfo');
  ok('preview with the box unticked says no sound effects', /no sound effects in this part/.test(off), off);
  ok('no page errors', errs.length === 0, errs.join(' | '));
  console.log(`\nE2b click-through: ${pass} passed, ${fail} failed`); await b.close(); process.exit(fail ? 1 : 0);
})().catch((e) => { console.log('SCRIPT ERROR', e.message); process.exit(1); });
