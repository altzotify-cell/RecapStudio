// D1: runs the pure TypeScript of the character layer (placement.ts, actions.ts) in node. Called by test_d1.py.
// usage: node d1_ts_check.mjs <path to remotion dir>   -> prints "PASS ..." / "FAIL ..." lines, exit 1 on a failure
import {createRequire} from 'module';
import path from 'path';
import fs from 'fs';
import os from 'os';
import {pathToFileURL} from 'url';
const rem = process.argv[2];
const require = createRequire(path.join(rem, 'package.json'));
const esbuild = require('esbuild');
const out = fs.mkdtempSync(path.join(os.tmpdir(), 'd1ts-'));
const build = async (name) => {
  const f = path.join(out, name + '.mjs');
  await esbuild.build({entryPoints: [path.join(rem, 'src', 'characters', name + '.ts')], bundle: true, format: 'esm', outfile: f, logLevel: 'silent'});
  return import(pathToFileURL(f).href);
};
const P = await build('placement');
const A = await build('actions');
let bad = 0;
const check = (n, c) => { console.log((c ? 'PASS ' : 'FAIL ') + n); if (!c) bad++; };
const film = {safe: {top: 190, bottom: 420, side: 76}, captions: {bottom: 470}};
const stacked = {layout: 'stacked', panel: {top: 700, height: 1220}};

// ---- placement
for (const pos of ['left', 'center', 'right']) for (const sz of ['s', 'm', 'l']) {
  const b = P.placeCharacter(film, stacked, 1080, 1920, pos, sz, 1, true);
  const feet = b.y + 0.95 * b.size, head = b.y + 0.04 * b.size;
  check(`9:16 stacked ${pos}/${sz}: head below the picture window, feet above the caption band and the red zone, its body (60 % of the box) inside the width`,
    head >= 700 && feet <= 1920 - 470 - 1920 * 0.05 + 1 && feet <= 1920 - 420 && b.x + b.size / 2 - 0.3 * b.size >= 0 && b.x + b.size / 2 + 0.3 * b.size <= 1080 + 1);
}
const full = P.placeCharacter(film, {layout: 'full'}, 1080, 1920, 'right', 'l', 1, false);
check('9:16 full, captions off: feet on the red-zone line, never below it', Math.abs(full.y + 0.95 * full.size - (1920 - 420)) <= 2);
const r16 = P.placeCharacter(film, null, 1920, 1080, 'right', 'm', 1, true), l16 = P.placeCharacter(film, null, 1920, 1080, 'left', 'm', 1, true);
check('16:9 right / left stand in the outer corners, mirror-symmetric', Math.abs((r16.x + r16.size / 2) - (1920 - (l16.x + l16.size / 2))) <= 2 && r16.x > 1920 / 2);
check('16:9 ignores the 9:16 film data', JSON.stringify(P.placeCharacter(film, null, 1920, 1080, 'left', 'm', 1, true)) === JSON.stringify(P.placeCharacter(null, null, 1920, 1080, 'left', 'm', 1, true)));
const c16 = P.placeCharacter(null, null, 1920, 1080, 'center', 'l', 1, true);
check('16:9 centre with captions: feet above the caption band (80 % of the height)', c16.y + 0.95 * c16.size <= 1080 * 0.80 + 1);
const m3 = P.placeCharacter(null, null, 1920, 1080, 'center', 'm', 3, true), m1 = P.placeCharacter(null, null, 1920, 1080, 'center', 'm', 1, true);
check('three characters share the frame: each a little smaller', m3.size < m1.size);
check('default sides by count: 1 right, 2 left+right, 3 left+centre+right', JSON.stringify([P.defaultPositions(1), P.defaultPositions(2), P.defaultPositions(3)]) === '[["right"],["left","right"],["left","center","right"]]');
check('auto flip faces the middle: only the right side flips', P.autoFlip('right') && !P.autoFlip('left') && !P.autoFlip('center'));
check('degenerate film data (missing / NaN) still gives a finite box', Object.values(P.placeCharacter({safe: {bottom: NaN}}, {layout: 'stacked', panel: null}, 1080, 1920, 'left', 's', 1, true)).every(Number.isFinite));

// ---- actions
const caps = {heads: ['front', 'profile_l', 'three_quarter_l', 'back_view'], eyes: ['neutral', 'blink', 'wide_shock', 'unimpressed'], mouths: ['closed', 'ah_open', 'shock_scream'], hands: ['mitten', 'point', 'open_fingers', 'open_palm'], legs: ['idle', 'step_left', 'step_right']};
const def = {name: 'T', folder: 'rigchars/t', ext: 'png', hasBandana: true, look: {}, caps};
const ent = (o) => Object.assign({id: 't', pos: 'right', size: 'm', flip: null, speaker: false, visible: true, cues: []}, o);
const ev = (e, f, words = []) => A.evaluate(e, def, 'd_01', f, 24, 200, words, 'edge', 600, 'right');
check('ACTION_NAMES lists the eight presets', JSON.stringify(A.ACTION_NAMES) === JSON.stringify(['idle', 'waddle', 'shock', 'point', 'wave', 'shrug', 'turn', 'look']));
const idle = ev(ent({}), 5);
check('idle: nothing but the baseline (empty pose, no offset, full scale)', Object.keys(idle.pose).length === 0 && idle.dx === 0 && idle.scale === 1 && !idle.hidden);
const hs = []; for (let f = 0; f < 400; f++) if (ev(ent({}), f).pose.eyes === 'blink') hs.push(f);
check('idle blinks every 70 to 90 frames, a few frames at a time', hs.length >= 4 && hs.length <= 3 * 6 && (() => { const starts = hs.filter((f, i) => i === 0 || hs[i - 1] !== f - 1); const gaps = starts.slice(1).map((s, i) => s - starts[i]); return gaps.every((g) => g >= 70 && g <= 91); })());
check('a held expression is never replaced by a blink', (() => { const e = ent({pose: {eyes: 'wide_shock'}}); for (let f = 0; f < 400; f++) if (ev(e, f).pose.eyes !== 'wide_shock') return false; return true; })());
check('an action with eyes (shrug) replaces the blink too', (() => { const e = ent({cues: [{action: 'shrug', at: 0, until: 400}]}); for (let f = 0; f < 400; f++) if (ev(e, f).pose.eyes !== 'unimpressed') return false; return true; })());
const wd = ent({cues: [{action: 'waddle', at: 0}]});
check('waddle: hops (hopY < 0 mid-hop), rocks, and swaps legs every 6 frames', ev(wd, 3).pose.hopY < 0 && ev(wd, 0).pose.legs !== ev(wd, 6).pose.legs && ev(wd, 0).pose.hopRot === -ev(wd, 6).pose.hopRot);
check('waddle stays on until the next cue; a one-shot (wave) returns to idle after its length', ev(wd, 150).pose.legs !== undefined && ev(ent({cues: [{action: 'wave', at: 10}]}), 10 + 48 + 2).pose.armL === undefined && ev(ent({cues: [{action: 'wave', at: 10}]}), 20).pose.armL > 90);
check('before its frame a cue does nothing; the next cue takes over', ev(ent({cues: [{action: 'shock', at: 30}]}), 29).pose.mouth === undefined && ev(ent({cues: [{action: 'waddle', at: 0}, {action: 'point', at: 20}]}), 25).pose.handR === 'point');
check('turn steps front to three-quarter to profile and holds', (() => { const e = ent({cues: [{action: 'turn', at: 0}]}); return ev(e, 0).pose.head === 'three_quarter_l' && ev(e, 5).pose.head === 'profile_l' && ev(e, 100).pose.head === 'profile_l'; })());
check('turn with to:back ends on the back view', ev(ent({cues: [{action: 'turn', at: 0, opts: {to: 'back'}}]}), 100).pose.head === 'back_view');
check('look moves the pupils', ev(ent({cues: [{action: 'look', at: 0, opts: {target: 'left'}}]}), 3).pose.pupilX < 0);
check('a pose value the kit does not have is dropped, not drawn', ev(ent({pose: {eyes: 'laser', head: 'profile_l'}}), 3).pose.eyes === undefined && ev(ent({pose: {head: 'profile_l'}}), 3).pose.head === 'profile_l');
check('an unknown action name is ignored', Object.keys(ev(ent({cues: [{action: 'moonwalk', at: 0}]}), 5).pose).length === 0);
const words = [{word: 'hi', startFrame: 10, endFrame: 20}, {word: 'there', startFrame: 30, endFrame: 40}];
const sp = ent({speaker: true});
const evE = (e, f, w) => A.evaluate(e, def, 'd_01', f, 24, 200, w, 'even', 600, 'right'); // estimated timing = the plain rhythm (D1 behaviour)
check('a speaker: bandana down, mouth opens inside a word and shuts between words', evE(sp, 11, words).pose.bandana === 'down' && evE(sp, 11, words).pose.mouth === 'ah_open' && evE(sp, 25, words).pose.mouth === 'closed' && evE(sp, 5, words).pose.mouth === 'closed');
check('inside a long word the mouth keeps swapping (not stuck open)', new Set([10, 11, 12, 13, 14, 15, 16, 17].map((f) => evE(sp, f, words).pose.mouth)).size === 2);
check('a non-speaker keeps the bandana up and the mouth untouched', ev(ent({}), 11, words).pose.bandana === undefined && ev(ent({}), 11, words).pose.mouth === undefined);
check('speech "none" silences a speaker', (() => { const d2 = Object.assign({}, def, {speech: 'none'}); return A.evaluate(sp, d2, 'd_01', 11, 24, 200, words, 'edge', 600, 'right').pose.mouth === undefined; })());
const en = ent({enter: 'slide', exit: 'slide'});
check('enter slides in from its side then rests at 0; exit slides out at the end', ev(en, 0).dx > 0 && ev(en, 50).dx === 0 && ev(en, 199).dx > 0);
check('pop starts almost invisible and ends at scale 1; fade starts transparent', ev(ent({enter: 'pop'}), 0).hidden && ev(ent({enter: 'pop'}), 30).scale === 1 && ev(ent({enter: 'fade'}), 0).opacity === 0);
check('left side enters from the left (negative dx)', A.evaluate(en, def, 'd_01', 0, 24, 200, [], null, 600, 'left').dx < 0);
check('deterministic: the same frame gives the same result twice', JSON.stringify(ev(wd, 17, words)) === JSON.stringify(ev(wd, 17, words)));
fs.rmSync(out, {recursive: true, force: true});
process.exit(bad ? 1 : 0);
