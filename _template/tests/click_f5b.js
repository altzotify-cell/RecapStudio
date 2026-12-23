const { chromium } = require('playwright'); const fs = require('fs');
const P = '/home/claude/proj/Projects/f5bdemo/';
let pass = 0, fail = 0; const ok = (n, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS ' : 'FAIL ') + n + (c ? '' : '  -> ' + x)); };
const items = () => JSON.parse(fs.readFileSync(P + 'edit/edit.json', 'utf8')).items;
const it = (id) => items().find((i) => i.id === id);
(async () => {
  const b = await chromium.launch(); const page = await (await b.newContext({ viewport: { width: 1500, height: 1100 } })).newPage();
  const errs = []; page.on('pageerror', (e) => errs.push(e.message)); page.on('dialog', (d) => d.accept());
  const wait = (ms) => page.waitForTimeout(ms);
  await page.goto('http://127.0.0.1:7860'); await wait(800);
  await page.locator('text=f5bdemo >> visible=true').first().click(); await wait(1200);
  await page.click('#tabEdit'); await page.waitForSelector('#tlOn', { timeout: 15000 }); await wait(800);
  await page.waitForSelector('.tlb', { timeout: 15000 });
  ok('timeline shows blocks and the edit toolbar', (await page.locator('.tlb').count()) >= 9 && (await page.locator('#tlUndo').count()) === 1 && (await page.locator('.tlh').count()) > 0);
  ok('undo/redo start disabled', await page.locator('#tlUndo').isDisabled() && await page.locator('#tlRedo').isDisabled());
  const dragBy = async (sel, dx, from) => { const el = page.locator(sel).first(); const bb = await el.boundingBox(); const x = from === 'right' ? bb.x + bb.width - 3 : from === 'left' ? bb.x + 3 : bb.x + bb.width / 2; const y = bb.y + bb.height / 2; await page.mouse.move(x, y); await page.mouse.down(); await page.mouse.move(x + dx / 2, y, { steps: 4 }); await page.mouse.move(x + dx, y, { steps: 4 }); await page.mouse.up(); await wait(1200); };
  await page.waitForSelector('.tlb[data-id="i_010"]'); await page.evaluate(() => document.querySelector('#tlSnap').click()); // snap off for exact numbers
  // move b-roll right by ~40 px (1 s at 40 px/s)
  const a0 = it('i_010').at;
  await dragBy('.tlb[data-id="i_010"]', 80);
  ok('dragging the b-roll block moved it (at ' + a0 + ' -> ' + it('i_010').at + ') and locked it', it('i_010').at > a0 + 1 && it('i_010').lock === true);
  ok('undo button is enabled now', !(await page.locator('#tlUndo').isDisabled()));
  await page.click('#tlUndo'); await wait(1200);
  ok('Undo button puts it back', it('i_010').at === a0);
  await page.click('#tlRedo'); await wait(1200);
  ok('Redo button moves it again', it('i_010').at > a0 + 1);
  await page.keyboard.press('Control+z'); await wait(1200);
  ok('Ctrl+Z undoes too', it('i_010').at === a0);
  // trim end of a talking clip by dragging its right handle left
  const out0 = it('i_001').out;
  await dragBy('.tlb[data-id="i_001"][data-lane="V1"]', -60, 'right');
  ok('right handle trims the clip (out ' + out0 + ' -> ' + it('i_001').out + ')', it('i_001').out < out0 - 1);
  // refused trim: past the end of the source
  const before = JSON.stringify(items());
  await dragBy('.tlb[data-id="i_002"][data-lane="V1"]', 400, 'right');
  ok('a trim past the end of the source is refused and nothing changes', JSON.stringify(items()) === before);
  ok('the block snapped back (no dragging class left)', (await page.locator('.tlb.dragging').count()) === 0);
  // Escape cancels a drag
  const bb = await page.locator('.tlb[data-id="i_010"]').first().boundingBox();
  await page.mouse.move(bb.x + bb.width / 2, bb.y + bb.height / 2); await page.mouse.down(); await page.mouse.move(bb.x + 120, bb.y + 5, { steps: 5 }); await page.evaluate(() => { window.__k = []; window.addEventListener('keydown', (e) => window.__k.push(e.key + '@' + (e.target.tagName)), true); }); console.log('pre-esc at', it('i_010').at, 'drag tip', await page.locator('#tlTip').count()); await page.keyboard.press('Escape'); console.log('keys seen', JSON.stringify(await page.evaluate(() => window.__k)), 'active', await page.evaluate(() => document.activeElement && document.activeElement.tagName)); console.log('post-esc tip', await page.locator('#tlTip').count()); await page.mouse.up(); await wait(600); console.log('after up at', it('i_010').at);
  ok('Escape cancels a drag: edit unchanged', JSON.stringify(items()) === before, JSON.stringify(items().filter((x,i)=>JSON.stringify(x)!==JSON.stringify(JSON.parse(before)[i]))) + ' bb=' + JSON.stringify(bb));
  // select, split at playhead
  await page.evaluate((q) => document.querySelector(q).click(), '.tlb[data-id="i_002"][data-lane="V1"]'); await wait(500);
  ok('clicking selects: inspector shows id and the lock/speed controls', (await page.locator('#tlInsp').textContent()).includes('i_002') && (await page.locator('#tlSpeed').count()) === 1 && (await page.locator('#tlLock').count()) === 1);
  const v1 = () => items().filter((i) => i.track === 'V1').length;
  const n0 = v1();
  const rb = await page.locator('.tlb[data-id="i_002"][data-lane="V1"]').boundingBox(); const ruler = await page.locator('.tlrk').boundingBox();
  await page.mouse.click(rb.x + rb.width / 2, ruler.y + ruler.height / 2); await wait(600);
  await page.click('#tlSplit'); await wait(1300);
  ok('Split at playhead cut the picture block in two', v1() === n0 + 1);
  await page.keyboard.press('Control+z'); await wait(1200);
  ok('...and Ctrl+Z puts it together again', v1() === n0);
  // speed field
  await page.evaluate((q) => document.querySelector(q).click(), '.tlb[data-id="i_002"][data-lane="V1"]'); await wait(500);
  await page.fill('#tlSpeed', '2'); await page.press('#tlSpeed', 'Tab'); await wait(1300);
  ok('speed field writes speed 2 (via set_item)', it('i_002').speed === 2);
  // pin / unpin
  await page.evaluate((q) => document.querySelector(q).click(), '.tlb[data-id="i_012"]'); await wait(500);
  await page.click('#tlPin'); await wait(1300);
  ok('Pin to nearest word sets an anchor', it('i_012').anchor && it('i_012').anchor.word.startsWith('s1:'));
  await page.click('#tlUnpin'); await wait(1300);
  ok('Unpin removes it', !it('i_012').anchor);
  // delete with the button
  await page.evaluate((q) => document.querySelector(q).click(), '.tlb[data-id="i_010"]'); await wait(500);
  await page.click('#tlDel'); await wait(1300);
  ok('Delete removes the block', !it('i_010'));
  await page.click('#tlUndo'); await wait(1200);
  ok('...and Undo brings it back', !!it('i_010'));
  // voice lane drag is explained, not done
  if (await page.locator('.tll[data-lane="A1"] .tlb').count()) {
    const b2 = await page.locator('.tll[data-lane="A1"] .tlb').first().boundingBox(); const snap = JSON.stringify(items());
    await page.mouse.move(b2.x + 10, b2.y + 5); await page.mouse.down(); await page.mouse.move(b2.x + 80, b2.y + 5, { steps: 4 }); await page.mouse.up(); await wait(600);
    ok('dragging a voice block changes nothing', JSON.stringify(items()) === snap);
  }
  // switch off
  await page.evaluate(() => document.querySelector('#tlEditOn').click()); await wait(1500);
  ok('"Allow editing here" off: handles gone and buttons disabled, config written', (await page.locator('.tlh').count()) === 0 && await page.locator('#tlSplit').isDisabled() && JSON.parse(fs.readFileSync(P + 'config.json', 'utf8')).edit.timeline_edit === false);
  const s2 = JSON.stringify(items());
  await dragBy('.tlb[data-id="i_010"]', 80);
  ok('with editing off a drag changes nothing', JSON.stringify(items()) === s2);
  await page.evaluate(() => document.querySelector('#tlEditOn').click()); await wait(1500);
  ok('switched on again', JSON.parse(fs.readFileSync(P + 'config.json', 'utf8')).edit.timeline_edit === true && (await page.locator('.tlh').count()) > 0);
  await page.screenshot({ path: '/tmp/claude-0/-home-claude/af643b91-ec41-598d-9cfa-c185bf39e062/scratchpad/f5b.png', fullPage: false });
  ok('no page errors: ' + errs.join(' | '), errs.length === 0);
  console.log(`F5b click-through: ${pass} passed, ${fail} failed`); await b.close(); process.exit(fail ? 1 : 0);
})();
