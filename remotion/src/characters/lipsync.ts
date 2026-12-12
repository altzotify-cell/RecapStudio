// D2: lip sync from what is said. Pure functions: the same words and frame always give the same mouth. No random, no wall
// clock, no easing: a mouth swap is instant (cut-out style).
//
// A word becomes a short list of mouth shapes from its letters (rules below), spread over the word's frames, each held for
// at least MIN_HOLD frames. Between words the mouth is closed. If the words are an estimate (`wordMethod` "even") or missing,
// `speechMode` says "rhythm" and the caller uses the plain open / shut rhythm instead (the contact sheet says so).
//
// The shape names are the rig's own: closed mbp_pressed ah_open ee_teeth oh_round woo_small fv_bite lth_tongue smile shock_scream.
import type {Word} from '../types';

export const MIN_HOLD = 2; // frames a shape stays before it may change

export type Shape = 'closed' | 'mbp_pressed' | 'ah_open' | 'ee_teeth' | 'oh_round' | 'woo_small' | 'fv_bite' | 'lth_tongue';

// Letter groups, checked longest first. A letter that is not listed (t d s n k g r h j c z q x) shows no shape of its own:
// it takes the shape of the vowel beside it, so "stop" is not a flutter of consonant shapes.
const RULES: Array<[RegExp, Shape]> = [
  [/^th/, 'lth_tongue'],
  [/^(oo|ou|ew|ue|ui)/, 'woo_small'],
  [/^(oa|ow|oi|oy)/, 'oh_round'],
  [/^(ee|ea|ie|ey|ei)/, 'ee_teeth'],
  [/^(ai|ay|au|aw)/, 'ah_open'],
  [/^[mbp]/, 'mbp_pressed'],
  [/^[fv]/, 'fv_bite'],
  [/^[lw]/, 'lth_tongue'],
  [/^[aä]/, 'ah_open'],
  [/^[eiy]/, 'ee_teeth'],
  [/^o/, 'oh_round'],
  [/^u/, 'woo_small'],
];
// "w" is a rounded mouth, not a tongue; fixed after the table so the table reads in one pass.
const W_ROUND = /^w/;

// Which shapes matter most when a short word has fewer frames than shapes (higher = kept first).
const WEIGHT: Record<string, number> = {mbp_pressed: 5, fv_bite: 5, lth_tongue: 3, oh_round: 4, woo_small: 4, ah_open: 3, ee_teeth: 3};

export const wordShapes = (raw: string): Shape[] => {
  let s = raw.toLowerCase().replace(/[^a-zä']/g, '').replace(/'/g, '');
  if (!s) return [];
  if (s.length > 3 && /[^aeiouy]e$/.test(s)) s = s.slice(0, -1); // a silent final e ("made", "like")
  const out: Shape[] = [];
  let i = 0;
  while (i < s.length) {
    const rest = s.slice(i);
    let hit: Shape | null = null;
    let len = 1;
    if (W_ROUND.test(rest)) {
      hit = 'woo_small';
    } else {
      for (const [re, shape] of RULES) {
        const m = re.exec(rest);
        if (m) {
          hit = shape;
          len = m[0].length;
          break;
        }
      }
    }
    if (hit && out[out.length - 1] !== hit) out.push(hit);
    i += len;
  }
  if (!out.length) out.push('ah_open'); // only silent consonants ("hm", "sh"): a plain half-open mouth
  return out;
};

// Shorten a list until each shape can be held MIN_HOLD frames inside n frames (drop the least important, keep the order).
const fit = (shapes: Shape[], n: number): Shape[] => {
  let s = shapes.slice();
  const room = Math.max(1, Math.floor(n / MIN_HOLD));
  while (s.length > room) {
    let worst = 0;
    for (let i = 1; i < s.length; i++) if ((WEIGHT[s[i]] ?? 1) < (WEIGHT[s[worst]] ?? 1)) worst = i;
    s.splice(worst, 1);
    s = s.filter((x, i) => i === 0 || x !== s[i - 1]);
  }
  return s;
};

export type Speech = 'lip' | 'rhythm';

// "lip" when the words are real timings, "rhythm" when they are an estimate or missing.
export const speechMode = (words: Word[], wordMethod?: string | null): Speech => (words.length > 0 && wordMethod !== 'even' ? 'lip' : 'rhythm');

// The plain open / shut rhythm (the fallback): the mouth opens on every word and shuts between words, a swap every 3 frames
// (24 fps). With no words at all it runs over the whole segment.
export const rhythmMouth = (f: number, words: Word[], fps: number, segFrames: number): Shape => {
  const cyc = Math.max(2, Math.round((3 * fps) / 24));
  if (!words.length) return Math.floor(f / cyc) % 2 === 0 && f < segFrames ? 'ah_open' : 'closed';
  const w = words.find((x) => f >= x.startFrame && f < Math.max(x.endFrame, x.startFrame + 1));
  if (!w) return 'closed';
  return Math.floor((f - w.startFrame) / cyc) % 2 === 0 ? 'ah_open' : 'closed';
};

// The mouth for frame f from the letters of the word being said (closed between words).
export const lipMouth = (f: number, words: Word[]): Shape => {
  const w = words.find((x) => f >= x.startFrame && f < Math.max(x.endFrame, x.startFrame + 1));
  if (!w) return 'closed';
  const n = Math.max(1, w.endFrame - w.startFrame);
  const shapes = fit(wordShapes(w.word), n);
  if (!shapes.length) return 'closed';
  const idx = Math.min(shapes.length - 1, Math.floor(((f - w.startFrame) * shapes.length) / n));
  return shapes[idx];
};

// What is said at frame f, for the contact strip: the word and its index (or null in a pause).
export const wordAt = (f: number, words: Word[]): {word: string; index: number} | null => {
  const i = words.findIndex((x) => f >= x.startFrame && f < Math.max(x.endFrame, x.startFrame + 1));
  return i < 0 ? null : {word: words[i].word, index: i};
};

// `bob` style (the mouth is covered by art): a head kick at every word start, stepped back to rest over 4 frames, and a small
// torso lean that alternates from word to word. Numbers are pose props (rig units / degrees). Nothing is drawn on the mouth.
export const bobPose = (f: number, words: Word[], fps: number): {headBobY: number; torsoLean: number} => {
  const w = words.findIndex((x) => f >= x.startFrame && f < Math.max(x.endFrame, x.startFrame + 1));
  if (w < 0) return {headBobY: 0, torsoLean: 0};
  const step = Math.max(1, Math.round(fps / 24)); // frames per bob step
  const t = Math.floor((f - words[w].startFrame) / step);
  const kick = [-12, -9, -5, -2][t] ?? 0;
  const lean = w % 2 === 0 ? 1.5 : -1.5;
  return {headBobY: kick * (words[w].emphasis ? 1.3 : 1), torsoLean: lean};
};
