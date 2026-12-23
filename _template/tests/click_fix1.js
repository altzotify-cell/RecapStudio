// Fix-1 browser check (headless Chromium): verifies Out-of-date overlay + Update now button, red cut-off segment pill,
// Voice tab "Film is out of date / Update film" banner, AND auto-retry when a concurrent job finishes.
// Run:  node _template/tests/click_fix1.js <Studio folder> <project name> [port = 7860]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const ROOT = process.argv[2];
const NAME = process.argv[3] || '_fix1_browser';
const PORT = process.argv[4] || '7860';
const BASE = `http://127.0.0.1:${PORT}`;
const P = path.join(ROOT, 'Projects', NAME);

let pass = 0, fail = 0;
const ok = (label, cond, extra) => {
  if (cond) pass++; else fail++;
  console.log((cond ? 'PASS ' : 'FAIL ') + label + (cond ? '' : '  -> ' + (extra || '')));
};

const readJson = (rel) => JSON.parse(fs.readFileSync(path.join(P, rel), 'utf8'));
const writeJson = (rel, obj) => fs.writeFileSync(path.join(P, rel), JSON.stringify(obj, null, 2));
const makeTone = (rel, dur, freq) => {
  execFileSync('ffmpeg', [
    '-y', '-loglevel', 'error', '-f', 'lavfi',
    '-i', `sine=frequency=${freq}:duration=${dur}`,
    '-c:a', 'libmp3lame', '-b:a', '64k', path.join(P, rel),
  ]);
};

(async () => {
  const b = await chromium.launch();
  const page = await (await b.newContext({ viewport: { width: 1500, height: 1000 } })).newPage();
  const errs = [];
  page.on('pageerror', (e) => errs.push('pageerror: ' + e.message));
  page.on('console', (m) => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
  page.on('dialog', (d) => d.accept());
  const wait = (ms) => page.waitForTimeout(ms);

  // 1. Open Studio and the comic project (auto=false initially so stale/cutoff UI stays visible to inspect)
  await page.goto(BASE);
  await wait(800);
  await page.locator('text=' + NAME + ' >> visible=true').first().click();
  await page.waitForSelector('#pvStaleBar:not(.hidden)', { timeout: 15000 });
  await wait(400);

  const staleText = await page.locator('#pvStaleMsg').innerText();
  ok('Out-of-date overlay banner visible over preview pane', staleText.includes('Out of date') && staleText.includes('c_01'), staleText);
  ok('Overlay banner has has-cutoff red styling', await page.locator('#pvStaleBar.has-cutoff').count() === 1);
  ok('Update now button is visible', await page.locator('#pvUpdateNow').isVisible());

  const cutPill = page.locator('#pvSegStrip .pv-seg-pill.cutoff[data-id="c_01"]');
  ok('Red cut-off marker on segment c_01 in segment strip', await cutPill.count() === 1);
  const cutTitle = await cutPill.getAttribute('title');
  ok('Cut-off pill tooltip explains audio vs segment length', (cutTitle || '').includes('CUT OFF'), cutTitle);

  const noteText = await page.locator('#pvNote').innerText();
  ok('Preview note warns about cut-off segment', noteText.includes('c_01'), noteText);

  // 2. Voice tab: "Film is out of date" warning + "Update film" button
  await page.locator('.tab', { hasText: 'Voice' }).first().click();
  await page.waitForSelector('#voiceTimelineStale', { timeout: 10000 });
  const vText = await page.locator('#voiceTimelineStale').innerText();
  ok('Voice tab shows Film is out of date banner for c_01', vText.includes('Film is out of date') && vText.includes('c_01'), vText);
  ok('Voice tab has Update film button', await page.locator('#voiceUpdateFilmBtn').isVisible());

  // Click Update film -> timeline.json rebuilds with new 4.5s length and banner disappears
  await page.click('#voiceUpdateFilmBtn');
  await page.waitForFunction(() => !document.getElementById('voiceTimelineStale'), null, { timeout: 60000 });
  const tlFin = readJson('timeline.json');
  const finFrames = Object.fromEntries(tlFin.segments.map((s) => [s.id, s.durationFrames]));
  ok('Update film rebuilt timeline.json to new longer frame count', finFrames.c_01 >= 100, JSON.stringify(finFrames));

  // 3. Click Update now on the preview pane -> timeline_preview.json updates & stale bar hides
  await page.click('#pvUpdateNow');
  await page.waitForFunction(() => {
    const el = document.getElementById('pvStaleBar');
    return el && el.classList.contains('hidden');
  }, null, { timeout: 60000 });
  const tlPv1 = readJson('timeline_preview.json');
  const pvFrames1 = Object.fromEntries(tlPv1.segments.map((s) => [s.id, s.durationFrames]));
  ok('Update now rebuilt timeline_preview.json to new longer frame count', pvFrames1.c_01 >= 100, JSON.stringify(pvFrames1));
  ok('Red cut-off marker cleared after Update now', await page.locator('#pvSegStrip .pv-seg-pill.cutoff').count() === 0);

  // 4. Auto-retry test: enable preview.auto=true, re-record c_01 to 5.5s, start a concurrent job so the first
  //    auto-update collides with a running job, and assert the pane retries automatically once idle!
  const cfg = readJson('config.json');
  cfg.preview = Object.assign({}, cfg.preview || {}, { auto: true, auto_retry: true, stale_warnings: true });
  writeJson('config.json', cfg);
  makeTone('audio/c_01.mp3', 5.5, 600);

  // Start a concurrent 'timeline' job via API right before reloading the project view, so preview_status sees busy=true
  await page.evaluate(async (name) => {
    await fetch('/api/projects/' + encodeURIComponent(name) + '/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ step: 'timeline', flags: {} }),
    });
    if (window.pvSync) await window.pvSync();
  }, NAME);

  // Do NOT click Refresh or Update now — wait for the pane to auto-retry when idle and finish rebuilding!
  await page.waitForFunction((prevFrames) => {
    const el = document.getElementById('pvStaleBar');
    const chip = document.getElementById('pvChip');
    return el && el.classList.contains('hidden') && chip && chip.textContent.includes('real voice timing');
  }, pvFrames1.c_01, { timeout: 90000 });

  const tlPv2 = readJson('timeline_preview.json');
  const pvFrames2 = Object.fromEntries(tlPv2.segments.map((s) => [s.id, s.durationFrames]));
  ok('Auto-retry after concurrent job rebuilt timeline_preview.json to 5.5s (~132 frames)', pvFrames2.c_01 >= 125 && pvFrames2.c_01 > pvFrames1.c_01, JSON.stringify(pvFrames2));

  // Ignore 409/400 only if none occurred; expect 0 page/console errors
  ok('No page or console errors', errs.length === 0, errs.join(' | '));
  console.log(pass + ' passed, ' + fail + ' failed');
  await b.close();
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
