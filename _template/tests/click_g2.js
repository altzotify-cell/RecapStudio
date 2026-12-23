// G2 browser check of the Brief box (headless Chromium). Run with a Studio on :7860 and a demo project made by the setup script:
//   python tests/setup_g2_demo.py <Studio folder>   (makes Projects/g2demo + demo_media), start the Studio, then:
//   node tests/click_g2.js <Studio folder> [project name = g2demo]
const { chromium } = require('playwright'); const fs = require('fs'); const path = require('path');
const ROOT = process.argv[2]; const NAME = process.argv[3] || 'g2demo'; const P = path.join(ROOT, 'Projects', NAME) + '/'; const M = path.join(ROOT, 'demo_media') + '/';
let pass = 0, fail = 0; const ok = (n, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS ' : 'FAIL ') + n + (c ? '' : '  -> ' + x)); };
const brief = () => JSON.parse(fs.readFileSync(P + 'edit/brief.json', 'utf8'));
const shot = (id) => brief().sections.flatMap((s) => s.shots).find((s) => s.id === id);
const items = () => JSON.parse(fs.readFileSync(P + 'edit/edit.json', 'utf8')).items;
const ANS = { say: 'bees in three steps', title: 'Bees', voice: 'tts:tone', sections: [{ id: 'b1', title: 'Hook', shots: [
  { id: 'b1a', say: 'Every jar of honey starts with a single bee.', need: 'a bee on a flower', kind: 'footage', queries: ['bee on flower'], dur: 4 },
  { id: 'b1b', say: 'She visits thousands of flowers.', need: 'a field of flowers', kind: 'image', queries: ['wildflower field'] },
  { id: 'b1c', say: 'Then she flies home.', need: 'a bee flying', kind: 'footage', queries: ['bee flying home'] }] },
  { id: 'b2', title: 'You', shots: [{ id: 'b2a', original: { src: 's1', words: 's1:2-9' } }] }] };
(async () => {
  const b = await chromium.launch(); const page = await (await b.newContext({ viewport: { width: 1500, height: 1200 } })).newPage();
  const errs = []; page.on('pageerror', (e) => errs.push(e.message)); page.on('console', (m) => { if (m.type() === 'error') errs.push('console: ' + m.text()); }); page.on('dialog', (d) => d.accept());
  const wait = (ms) => page.waitForTimeout(ms);
  await page.goto('http://127.0.0.1:7860'); await wait(800);
  await page.locator('text=' + NAME + ' >> visible=true').first().click(); await wait(1200);
  await page.click('#tabEdit'); await page.waitForSelector('#edBrief', { timeout: 15000 }); await wait(500);
  ok('Brief box is on the Edit tab, empty at first', (await page.locator('#edBrief [data-shot]').count()) === 0 && (await page.locator('#bCopy').count()) === 1);
  await page.click('#bCopy'); await wait(600);
  ok('Copy prompt with an empty brief is refused with a plain 400 (no page error)', !errs.some((e) => !e.includes('status of 400')));
  await page.fill('#bText', 'A 60 second explainer about how bees make honey. Use my intro s1 as it is.'); await page.fill('#bVoice', 'tts:tone');
  await page.click('#bCopy'); await wait(1200);
  ok('Copy brief prompt: message and the prompt box show', (await page.locator('#bPromptMsg').innerText()).includes('characters') && (await page.locator('#bPromptTxt').count()) === 1);
  const ptxt = await page.locator('#bPromptTxt').inputValue();
  ok('the prompt carries the brief, the source and the answer format', ptxt.includes('bees make honey') && ptxt.includes('mine.mp4') && ptxt.includes('"queries"'));
  ok('the brief text survived the redraw', (await page.locator('#bText').inputValue()).startsWith('A 60 second'));
  await page.fill('#bAns', 'sorry, no json'); await page.click('#bCheck'); await wait(600);
  ok('Check with a bad answer: nothing saved', !fs.existsSync(P + 'edit/brief.json') || brief().sections.length === 0);
  await page.fill('#bAns', '```json\n' + JSON.stringify(ANS) + '\n```'); await page.click('#bCheck'); await wait(900);
  ok('Check: report shown, nothing saved', (await page.locator('#edBrief .warn').first().innerText()).includes('nothing changed') && brief().sections.length === 0);
  await page.click('#bApply'); await wait(1200);
  ok('Apply: four shot cards appear, answer box emptied', (await page.locator('#edBrief [data-shot]').count()) === 4 && (await page.locator('#bAns').inputValue()) === '');
  ok('the saved shot list has the LLM voice and statuses', brief().voice === 'tts:tone' && shot('b1a').status === 'wanted' && shot('b2a').status === 'approved');
  ok('search links are on the cards', (await page.locator('[data-shot="b1a"] a').count()) >= 2 && (await page.locator('[data-shot="b1b"] a').first().getAttribute('href')).includes('tbm=isch'));
  const card = (id) => page.locator('#edBrief [data-shot="' + id + '"]');
  await card('b1a').locator('.b-f[data-f="say"]').fill('Every jar of honey starts with one tiny bee.'); await card('b1a').locator('.b-f[data-f="say"]').blur(); await wait(900);
  ok('editing the narration by hand is saved', shot('b1a').say.includes('tiny bee') && brief().log.some((e) => e.by === 'you' && e.desc.includes('narration')));
  await card('b1a').locator('.b-f[data-f="queries"]').fill('bee close up | honey bee'); await card('b1a').locator('.b-f[data-f="queries"]').blur(); await wait(900);
  ok('editing search words is saved (separated by |)', JSON.stringify(shot('b1a').queries) === JSON.stringify(['bee close up', 'honey bee']));
  await card('b1a').locator('.b-path').fill(M + 'clipA.mp4'); await card('b1a').locator('[data-bfile]').click(); await wait(1500);
  ok('Attach file: shot is found, Approve button appears', shot('b1a').status === 'found' && (await card('b1a').locator('[data-bact="brief_approve"]').count()) === 1);
  await card('b1b').locator('.b-url').fill('file://' + M + 'pic.png'); await card('b1b').locator('[data-bdl]').click(); await wait(4000);
  ok('Download button runs the job: image link fetched and attached', shot('b1b').status === 'found', JSON.stringify(shot('b1b')));
  await page.waitForSelector('#edBrief [data-shot="b1b"]'); await wait(500);
  await card('b1c').locator('.b-src').selectOption({ index: 1 }); await wait(1200);
  ok('Pick an imported source from the list', shot('b1c').status === 'found' && !!shot('b1c').src);
  await card('b1a').locator('[data-bact="brief_approve"]').click(); await wait(900);
  ok('Approve button', shot('b1a').status === 'approved');
  await card('b1c').locator('[data-bact="brief_reject"]').click(); await wait(900);
  ok('Pick another puts the shot back to wanted', shot('b1c').status === 'wanted' && !shot('b1c').src);
  await card('b1c').locator('[data-bact="brief_skip"]').click(); await wait(900);
  ok('Skip this shot', shot('b1c').status === 'skipped' && (await card('b1c').locator('[data-bact="brief_unskip"]').count()) === 1);
  await card('b1c').locator('[data-bact="brief_unskip"]').click(); await wait(900);
  ok('Unskip', shot('b1c').status === 'wanted');
  await page.click('#bApproveAll'); await wait(900);
  ok('Approve all: found pictures approved', shot('b1b').status === 'approved');
  await page.click('#bBuild'); await wait(1800);
  const v1 = items().filter((i) => i.track === 'V1');
  ok('Build into the edit: V1 items tagged with their shots (b1c still waits)', JSON.stringify(v1.map((i) => i.shot).sort()) === JSON.stringify(['b1a', 'b1b', 'b2a']), JSON.stringify(v1.map((i) => i.shot)));
  ok('the build report is shown with voices to make and what waits', (await page.locator('#edBrief .ok').last().innerText()).includes('Make voices') && (await page.locator('#edBrief .ok').last().innerText()).includes('b1c'));
  ok('built cards say which item they are in the edit as', (await card('b1a').innerText()).toLowerCase().includes('in the edit as'));
  await page.click('#bBuild').catch(() => {}); await wait(600);
  ok('Build is greyed when nothing is new', await page.locator('#bBuild').isDisabled());
  await page.locator('#edBrief details summary').first().click(); await wait(300);
  ok('brief history lists your changes for the LLM', (await page.locator('#edBrief details li').count()) >= 4);
  await page.screenshot({ path: path.join(ROOT, 'g2_brief.png'), clip: await page.locator('#edBrief').boundingBox() });
  // every visible button of the box clicked at least once above except Clear: click it
  await page.fill('#bAns', 'x'); await page.click('#bAnsClear'); await wait(400);
  ok('Clear empties the answer box', (await page.locator('#bAns').inputValue()) === '');
  ok('no page errors; the only console errors are the 2 plain 400 refusals (empty brief, bad answer)', errs.filter((e) => !e.includes('status of 400')).length === 0 && errs.length === 2, errs.join(' | '));
  console.log(pass + ' passed, ' + fail + ' failed'); await b.close(); process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
