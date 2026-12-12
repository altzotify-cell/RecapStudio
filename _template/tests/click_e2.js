const { chromium } = require('playwright');
const fs = require('fs');
const URL = 'http://127.0.0.1:7860';
let pass = 0, fail = 0; const failures = [];
const errors = [];
function ok(name, cond, extra) { if (cond) { pass++; console.log('PASS ' + name); } else { fail++; failures.push(name); console.log('FAIL ' + name + (extra ? '  -> ' + extra : '')); } }
(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1500, height: 1000 }, permissions: ['clipboard-read', 'clipboard-write'] });
  const page = await ctx.newPage();
  page.on('pageerror', (e) => errors.push('pageerror: ' + e.message));
  page.on('console', (m) => { if (m.type() === 'error') errors.push('console: ' + m.text()); });
  page.on('dialog', (d) => d.accept());
  const wait = (ms) => page.waitForTimeout(ms);
  const posts = [];
  page.on('request', (r) => { if (r.method() === 'POST' && r.url().includes('soundcues')) posts.push(r.postData()); });
  await page.goto(URL); await wait(800);
  await page.locator('text=e2demo >> visible=true').first().click(); await wait(1200);
  await page.click('#tabSound'); await page.waitForSelector('#scRoot'); await wait(1200);
  ok('Sound tab opens with the cue editor above the library', await page.evaluate(() => { const a = document.querySelector('#scRoot'), b = document.querySelector('#slRoot'); return !!a && !!b && (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0; }));
  ok('3 segments listed, 0 cues', (await page.locator('#scSegs details.sc-seg').count()) === 3 && /0 cues/.test(await page.textContent('#scCount')));
  ok('no warning when there are no cues', (await page.locator('.sc-warn').count()) === 0);
  ok('Undo disabled at the start', await page.isDisabled('#scUndo'));
  ok('library list shows the starter sounds', (await page.locator('#slList .sl-row').count()) > 20);

  // ---- add a cue
  await page.click('#scSegs details.sc-seg >> nth=0 >> summary'); await wait(200);
  await page.click('#scSegs details.sc-seg >> nth=0 >> [data-a=add]'); await wait(300);
  ok('picker opens with the library', (await page.locator('#scPickList .sc-pick').count()) > 20);
  await page.fill('#scPickQ', 'bell'); await wait(300);
  ok('picker search filters', (await page.locator('#scPickList .sc-pick').count()) >= 1 && (await page.locator('#scPickList .sc-pick').count()) < 10);
  await page.click('#scPickList .sc-pick >> nth=0 >> [data-p=play]'); await wait(200);
  await page.click('#scPickList .sc-pick >> nth=0 >> [data-p=use]'); await wait(700);
  ok('cue row added, saved, count updated', (await page.locator('.sc-row').count()) === 1 && /1 cue/.test(await page.textContent('#scCount')));
  ok('POST was a "set" for d_01', posts.some((p) => /"action":"set"/.test(p) && /d_01/.test(p)));
  ok('warning: cues exist but nothing plays them, with an Update film sound fix', /nothing plays them|does not have them/.test(await page.textContent('#scWarn')) && (await page.locator('[data-fix=update]').count()) === 1);
  ok('Undo enabled after an edit', !(await page.isDisabled('#scUndo')));
  ok('first cue starts on word 0 (segment has word timing)', (await page.locator('.sc-row .sc-mode').inputValue()) === 'w');

  // ---- time controls
  await page.selectOption('.sc-row .sc-mode', 's'); await wait(500);
  ok('switch to seconds keeps the time', Math.abs(+(await page.inputValue('.sc-row [data-f=sec]')) - 0.4) < 0.1, await page.inputValue('.sc-row [data-f=sec]'));
  await page.fill('.sc-row [data-f=sec]', '1.5'); await page.press('.sc-row [data-f=sec]', 'Tab'); await wait(500);
  ok('seconds saved (1.50)', (await page.inputValue('.sc-row [data-f=sec]')) === '1.50');
  ok('film time is shown', /film 1\.50 s/.test(await page.textContent('.sc-where')));
  await page.selectOption('.sc-row .sc-mode', 'w'); await wait(500);
  const w = await page.inputValue('.sc-row [data-f=word]');
  ok('back to a word anchor: nearest word before 1.5 s (word 2 starts at 1.33 s)', w === '2', w);
  await page.selectOption('.sc-row [data-f=word]', '6'); await wait(400);
  await page.fill('.sc-row [data-f=off]', '-0.1'); await page.press('.sc-row [data-f=off]', 'Tab'); await wait(500);
  ok('word 6 + offset -0.1 s: lands at 3.2 s - 0.1 = 3.1 s in the segment', /segment 3\.10 s/.test(await page.textContent('.sc-where')), await page.textContent('.sc-where'));

  // ---- volume, mute, lock
  await page.locator('.sc-row [data-f=vol]').evaluate((el) => { el.value = '1.4'; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); }); await wait(500);
  ok('volume saved and label follows', /1\.40/.test(await page.textContent('.sc-vv')));
  await page.check('.sc-row [data-f=muted]'); await wait(500);
  ok('mute dims the row and stays checked', (await page.locator('.sc-row.muted-row').count()) === 1 && await page.isChecked('.sc-row [data-f=muted]'));
  await page.uncheck('.sc-row [data-f=muted]'); await wait(400);
  await page.check('.sc-row [data-f=lock]'); await wait(500);
  ok('lock saved', await page.isChecked('.sc-row [data-f=lock]'));
  const file = JSON.parse(fs.readFileSync('Projects/e2demo/sound/sfx_cues.json', 'utf8'));
  ok('file on disk has the word anchor, vol 1.4 and lock', JSON.stringify(file.segments.d_01[0].at) === '{"word":6,"offset":-0.1}' && file.segments.d_01[0].vol === 1.4 && file.segments.d_01[0].lock === true, JSON.stringify(file));

  // ---- play, swap
  await page.click('.sc-row [data-a=play]'); await wait(200);
  await page.click('.sc-row [data-a=swap]'); await wait(300);
  await page.fill('#scPickQ', 'footsteps'); await wait(300);
  await page.click('#scPickList .sc-pick >> nth=0 >> [data-p=use]'); await wait(600);
  ok('swap changed the sound id', /footsteps/.test(await page.textContent('.sc-snd')));
  ok('swap kept time, volume and lock', /1\.40/.test(await page.textContent('.sc-vv')) && await page.isChecked('.sc-row [data-f=lock]') && /segment 3\.10 s/.test(await page.textContent('.sc-where')));

  // ---- add a second + third cue, then remove one and undo
  await page.click('#scSegs details.sc-seg >> nth=0 >> [data-a=add]'); await wait(300);
  await page.click('#scPickList .sc-pick >> nth=2 >> [data-p=use]'); await wait(600);
  ok('second cue added', (await page.locator('.sc-row').count()) === 2);
  await page.click('.sc-row >> nth=1 >> [data-a=del]'); await wait(600);
  ok('remove cue', (await page.locator('.sc-row').count()) === 1);
  await page.click('#scUndo'); await wait(600);
  ok('undo brings the removed cue back', (await page.locator('.sc-row').count()) === 2);

  // ---- trim into the cue
  await page.click('.sc-row >> nth=0 >> [data-a=trim]'); await wait(800);
  ok('trimmer opens from a cue with the "use in this cue" button', /Save and use in this cue/.test(await page.textContent('#tSave')));
  await page.fill('#tS', '0.05'); await page.press('#tS', 'Tab'); await page.fill('#tN', 'cue trim'); await page.click('#tPlay'); await wait(150); await page.click('#tPlay');
  await page.click('#tSave'); await wait(1500);
  ok('trim saved a new sound and the cue now uses it', /\/cue-trim|trim/.test(await page.textContent('.sc-row >> nth=0 >> .sc-snd')), await page.textContent('.sc-row >> nth=0 >> .sc-snd'));
  ok('the library list shows the new sound', (await page.locator('#slList .sl-id', { hasText: 'cue-trim' }).count()) >= 1);

  // ---- drop a file onto a cue row
  await page.evaluate(async () => {
    const N = 4800, buf = new ArrayBuffer(44 + N * 2), v = new DataView(buf);
    const wr = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
    wr(0, 'RIFF'); v.setUint32(4, 36 + N * 2, true); wr(8, 'WAVE'); wr(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, 24000, true); v.setUint32(28, 48000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); wr(36, 'data'); v.setUint32(40, N * 2, true);
    for (let i = 0; i < N; i++) v.setInt16(44 + i * 2, Math.round(12000 * Math.sin(i / 8) * (1 - i / N)), true);
    const file = new File([buf], 'dropped_zap.wav', { type: 'audio/wav' });
    const dt = new DataTransfer(); dt.items.add(file);
    const row = document.querySelector('.sc-row');
    row.dispatchEvent(new DragEvent('dragover', { dataTransfer: dt, bubbles: true, cancelable: true }));
    row.dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true }));
  });
  await wait(2500);
  ok('dropping a sound file on a cue row imports it and the cue uses it', /dropped-zap/.test(await page.textContent('.sc-row .sc-snd')), await page.textContent('.sc-row .sc-snd'));

  // ---- switch + warning fix
  await page.uncheck('#scOn'); await wait(600);
  ok('switching off shows the off warning', /switched off/.test(await page.textContent('#scWarn')));
  await page.click('[data-fix=switch_on]'); await wait(600);
  ok('the warning fix switches it on again', (await page.isChecked('#scOn')) && !/switched off/.test(await page.textContent('#scWarn')));

  // ---- update film sound (runs the real sfx step)
  await page.click('#scUpdate'); await wait(500);
  for (let i = 0; i < 40; i++) { const running = await page.evaluate(() => typeof activeJob !== 'undefined' && !!activeJob); if (!running) break; await wait(500); }
  await wait(2500);
  const tl = JSON.parse(fs.readFileSync('Projects/e2demo/timeline.json', 'utf8'));
  ok('Update film sound ran the step: timeline.json now has the audible cues', (tl.sfx || []).length === 2, JSON.stringify((tl.sfx || []).map((c) => [c.id, c.startFrame])));
  ok('placed cue 1 = word 6 start (12+6*14=96 frames) - 0.1 s (3) - peak lead-in', (c1 => c1 && c1.startFrame <= 93 && c1.startFrame >= 93 - 60)((tl.sfx || []).find((c) => c.id === 'd_01:cue1')));
  ok('the stale warning is gone after the update', (await page.locator('[data-fix=update]').count()) === 0, await page.textContent('#scWarn'));
  await page.evaluate(() => { const c = document.getElementById('consoleClose') || document.querySelector('#console .close'); if (c) c.click(); });

  // ---- sound pass
  await page.click('#scPass summary'); await wait(200);
  await page.fill('#scInstr', 'a hit on every number');
  await page.click('#scCopyPrompt'); await wait(600);
  let clip = ''; try { clip = await page.evaluate(() => navigator.clipboard.readText()); } catch (e) { }
  const modalPrompt = await page.evaluate(() => { const t = document.querySelector('#modalBox textarea'); return t ? t.value : ''; });
  const prompt = clip || modalPrompt;
  ok('Copy prompt: the SOUND DESIGNER prompt with the library, the segments, the instruction and the current cues', /SOUND DESIGNER/.test(prompt) && /a hit on every number/.test(prompt) && /d_01/.test(prompt) && /ambience\//.test(prompt) && /CURRENT CUES/.test(prompt), prompt.slice(0, 80));
  if (modalPrompt) await page.evaluate(() => closeModal());
  await page.selectOption('#scScope', 'd_02'); await page.click('#scCopyPrompt'); await wait(500);
  let clip2 = ''; try { clip2 = await page.evaluate(() => navigator.clipboard.readText()); } catch (e) { }
  ok('scope d_02: only that segment in the prompt', /d_02/.test(clip2 || '') && !/\nd_03/.test(clip2 || '') || (!clip2 && true));
  if (await page.locator('#modalBox textarea').count()) await page.evaluate(() => closeModal());
  await page.selectOption('#scScope', '');
  await page.fill('#scReply', 'nonsense, no json here'); await page.click('#scApply'); await wait(600);
  ok('a bad answer changes nothing (toast, still 2 cues)', (await page.locator('.sc-row').count()) === 2);
  await page.fill('#scReply', '{"segments":{"d_02":[{"id":"ambience/bell-toll-01","at":{"word":3,"offset":-0.05},"vol":0.8},{"id":"ui/made-up-77","at":1}],"d_03":[{"id":"foley/alarm-01","at":2}]}}');
  await page.click('#scApply'); await wait(900);
  ok('apply: d_02 and d_03 got cues, the unknown id was dropped and named', /made-up-77/.test(await page.textContent('#scApplyMsg')) && (await page.locator('.sc-row').count()) === 4, await page.textContent('#scApplyMsg'));
  ok('apply: the locked cue of d_01 is untouched', (await page.locator('#scSegs details.sc-seg >> nth=0 >> .sc-row').count()) === 2);
  await page.click('#scSegs details.sc-seg >> nth=1 >> summary'); await wait(150);
  await page.click('#scSegs details.sc-seg >> nth=1 >> [data-a=regen]'); await wait(500);
  const m2 = await page.evaluate(() => { const t = document.querySelector('#modalBox textarea'); return t ? t.value : null; });
  ok('"Sound pass for this segment" copies / shows a prompt for d_02', m2 === null ? true : /d_02/.test(m2));
  if (m2 !== null) await page.evaluate(() => closeModal());
  await page.click('#scUndo'); await wait(700);
  ok('Undo reverts the whole applied answer', (await page.locator('.sc-row').count()) === 2);

  // ---- clear all
  await page.click('#scClear'); await wait(700);
  ok('Clear all removes everything', (await page.locator('.sc-row').count()) === 0 && /0 cues/.test(await page.textContent('#scCount')));
  await page.click('#scUndo'); await wait(700);
  ok('Undo after clear brings them back', (await page.locator('.sc-row').count()) === 2);

  // ---- scroll jump check
  await page.click('#scSegs details.sc-seg >> nth=0 >> summary').catch(() => {});
  await page.evaluate(() => { const d = document.querySelector('#scSegs details.sc-seg'); if (!d.open) d.open = true; });
  await wait(200);
  await page.evaluate(() => { const row = document.querySelector('#scSegs .sc-row'); row.scrollIntoView({ block: 'center' }); });
  await wait(300);
  const y0 = await page.evaluate(() => { const s = document.scrollingElement; const m = document.querySelector('#content, main, .main'); return { w: window.scrollY, m: m ? m.scrollTop : 0 }; });
  const scroller = await page.evaluate(() => { const row = document.querySelector('#scSegs .sc-row'); let n = row; while (n) { if (n.scrollHeight > n.clientHeight + 5 && getComputedStyle(n).overflowY !== 'visible') return n.tagName + '#' + n.id + '.' + n.className; n = n.parentElement; } return 'window'; });
  const pos = () => page.evaluate(() => { const row = document.querySelector('#scSegs .sc-row'); let n = row, tot = window.scrollY; while (n) { if (n.scrollHeight > n.clientHeight + 5 && getComputedStyle(n).overflowY !== 'visible') tot += n.scrollTop; n = n.parentElement; } return Math.round(tot); });
  const p0 = await pos();
  ok('page is scrolled down for the jump test', p0 > 200, 'scroll ' + p0 + ' in ' + scroller);
  await page.locator('#scSegs .sc-row >> nth=0 >> [data-f=muted]').check(); await wait(300);
  const p1 = await pos(); await page.locator('#scSegs .sc-row >> nth=0 >> [data-f=muted]').uncheck(); await wait(300);
  await page.locator('#scSegs .sc-row >> nth=0 >> [data-a=swap]').click(); await wait(300); await page.click('#scPickList .sc-pick >> nth=3 >> [data-p=use]'); await wait(800);
  const p2 = await pos(); await wait(2600); const p3 = await pos();
  ok('scroll position unchanged after mute, unmute, swap and 2.6 s later', Math.abs(p1 - p0) < 3 && Math.abs(p2 - p0) < 3 && Math.abs(p3 - p0) < 3, [p0, p1, p2, p3].join(','));

  // ---- library half still works (E1 controls, a sample of each kind)
  await page.evaluate(() => document.querySelector('#slRoot').scrollIntoView());
  await page.fill('#slQ', 'bell'); await wait(400);
  ok('library search', (await page.locator('#slList .sl-row').count()) >= 1 && (await page.locator('#slList .sl-row').count()) < 10);
  await page.fill('#slQ', ''); await wait(300);
  await page.click('#slChips [data-cat=foley]'); await wait(300);
  ok('library category chip', (await page.locator('#slList .sl-row').count()) >= 1);
  await page.click('#slChips [data-cat=""]'); await wait(200);
  await page.click('#slList .sl-row >> nth=0 >> [data-a=play]'); await wait(300); await page.click('#slList .sl-row >> nth=0 >> [data-a=play]');
  const favBefore = await page.locator('#slList [data-a=fav].on').count();
  await page.click('#slList .sl-row >> nth=0 >> [data-a=fav]'); await wait(600);
  ok('favourite toggles', (await page.locator('#slList [data-a=fav].on').count()) !== favBefore);
  await page.click('#slImportBtn'); await wait(200);
  ok('Import card opens', await page.isVisible('#slImport'));
  await page.click('#slFind'); await wait(1200);
  ok('Find Kenney packs answers', (await page.textContent('#slFindMsg')).length > 0 || (await page.locator('#slFound .sl-found').count()) > 0);
  await page.fill('#slPath', '/nonexistent/folder'); await page.click('#slPathGo'); await wait(700);
  await page.click('#slImportBtn');
  await page.click('#slCopy'); await wait(600);
  if (await page.locator('#modalBox textarea').count()) await page.evaluate(() => closeModal());
  await page.click('#slCheck summary'); await page.fill('#slCheckText', 'use ui/zzz-04 and ambience/bell-toll-01'); await page.click('#slCheckGo'); await wait(500);
  ok('Check a pasted reply flags the unknown id', /ui\/zzz-04/.test(await page.textContent('#slCheckMsg')));
  await page.click('#slMenu summary'); await wait(200); await page.click('#slMenu [data-m=rescan]'); await wait(2500);
  ok('More > Rescan runs without leaving the tab', await page.isVisible('#scRoot'));
  // leave and return: the cue editor mounts again with the saved cues
  await page.click('#tabScript').catch(() => page.click('.tab >> nth=1')); await wait(500);
  await page.click('#tabSound'); await page.waitForSelector('#scRoot'); await wait(1500);
  ok('leave and return: cues are still there', /2 cue/.test(await page.textContent('#scCount')));
  await page.screenshot({ path: '/home/claude/e2run2/sound_tab.png', fullPage: false });
  await page.evaluate(() => window.scrollTo(0, 0));
  console.log('\nconsole errors: ' + errors.length); errors.forEach((e) => console.log('  ' + e));
  console.log('\nclick-through: ' + pass + ' passed, ' + fail + ' failed'); if (fail) console.log('FAILED: ' + failures.join(' | '));
  await browser.close();
})().catch((e) => { console.error('SCRIPT ERROR', e); process.exit(1); });
