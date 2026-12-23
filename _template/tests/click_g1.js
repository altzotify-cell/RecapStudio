// G1 click-through (the standing "click every button" rule): roles, layout row, add form, build-requested-sheets, dismiss.
// Needs a running Studio (python studio.py) with a project called g1demo that has screen + face sources, a layout item and edit/need_sheets.json.
const { chromium } = require('playwright'); const fs = require('fs');
const P = process.env.G1_PROJECT || '/home/claude/sr/Projects/g1demo/';
let pass = 0, fail = 0; const ok = (n, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS ' : 'FAIL ') + n + (c ? '' : '  -> ' + x)); };
const ed = () => JSON.parse(fs.readFileSync(P + 'edit/edit.json', 'utf8'));
(async () => {
  const b = await chromium.launch(); const page = await (await b.newContext({ viewport: { width: 1500, height: 1200 } })).newPage();
  const errs = []; page.on('pageerror', (e) => errs.push(e.message)); page.on('dialog', (d) => d.accept());
  const wait = (ms) => page.waitForTimeout(ms);
  await page.goto('http://127.0.0.1:7860'); await wait(800);
  await page.locator('text=g1demo >> visible=true').first().click(); await wait(1200);
  await page.click('#tabEdit'); await wait(1500);
  const roles = page.locator('.ed-role');
  ok('every source has role checkboxes', (await roles.count()) >= 4);
  const scr = ed().sources.find((s) => s.name.startsWith('screen')).id;
  await page.locator('.ed-role[data-src="' + scr + '"][data-r="screen"]').check(); await wait(1200);
  ok('ticking "screen" saves the role', (ed().sources.find((s) => s.id === scr).role || '').includes('screen'));
  await page.locator('.ed-role[data-src="' + scr + '"][data-r="broll"]').check(); await wait(1200);
  ok('two roles can be ticked', (ed().sources.find((s) => s.id === scr).role || '') === 'screen,broll');
  await page.locator('.ed-role[data-src="' + scr + '"][data-r="broll"]').uncheck(); await wait(1200);
  ok('unticking removes one', ed().sources.find((s) => s.id === scr).role === 'screen');
  const row = page.locator('tr[data-id="i_020"]');
  ok('the layout item has its own row with layout / screen / shape / corner fields', (await row.locator('select[data-f="layout"]').count()) === 1 && (await row.locator('select[data-f="shape"]').count()) === 1 && (await row.locator('select[data-f="corner"]').count()) === 1);
  await row.locator('select[data-f="layout"]').selectOption('split'); await wait(1200);
  ok('changing the layout kind saves', ed().items.find((i) => i.id === 'i_020').layout === 'split');
  await page.locator('tr[data-id="i_020"] select[data-f="corner"]').selectOption('tl'); await wait(1200);
  ok('corner saves', ed().items.find((i) => i.id === 'i_020').corner === 'tl');
  await page.locator('tr[data-id="i_020"] input[data-f="screen_in"]').fill('2.5'); await page.locator('tr[data-id="i_020"] input[data-f="screen_in"]').press('Tab'); await wait(1200);
  ok('screen_in saves', ed().items.find((i) => i.id === 'i_020').screen_in === 2.5);
  await page.locator('tr[data-id="i_020"] input[data-f="bubble"]').fill('0.3'); await page.locator('tr[data-id="i_020"] input[data-f="bubble"]').press('Tab'); await wait(1200);
  ok('bubble size saves', ed().items.find((i) => i.id === 'i_020').bubble === 0.3);
  // add form
  await page.selectOption('#edNewKind', 'layout'); await wait(300);
  ok('the add form shows layout fields', (await page.locator('#nfLay').count()) === 1 && (await page.locator('#nfScr option').count()) >= 1);
  const n0 = ed().items.filter((i) => i.kind === 'layout').length;
  await page.selectOption('#nfLay', 'screen_face'); await page.fill('#edNewAt', '6'); await page.click('#edNewAdd'); await wait(1300);
  ok('Add makes a new layout item', ed().items.filter((i) => i.kind === 'layout').length === n0 + 1);
  // requested sheets
  ok('the pending request is shown with its buttons', (await page.locator('#edNeedBuild').count()) === 1 && (await page.locator('#edNeedClear').count()) === 1);
  await page.click('#edNeedBuild'); await wait(6000);
  ok('Build the sheets it asked for makes the image', fs.existsSync(P + 'edit/sheets/edit_need_' + scr + '_1-5.jpg'));
  await page.click('#tabEdit'); await wait(1200);
  if (await page.locator('#edNeedClear').count()) { await page.click('#edNeedClear'); await wait(1200); }
  ok('Dismiss removes the request', (await page.locator('#edNeedClear').count()) === 0 && JSON.parse(fs.readFileSync(P + 'edit/need_sheets.json', 'utf8')).requests.length === 0);
  // delete a layout row
  const n1 = ed().items.filter((i) => i.kind === 'layout').length;
  await page.locator('tr[data-id="i_021"] button[data-rm]').click(); await wait(1200);
  ok('the ✕ button removes a layout', ed().items.filter((i) => i.kind === 'layout').length === n1 - 1);
  ok('no page errors: ' + errs.join(' | '), errs.length === 0);
  console.log('G1 click-through: ' + pass + ' passed, ' + fail + ' failed'); await b.close(); process.exit(fail ? 1 : 0);
})();
