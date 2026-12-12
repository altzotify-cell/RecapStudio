// D1: the preset actions and the baseline (idle blink, plain speech rhythm). Pure functions from a frame to a pose: no
// random, no wall clock, no easing between swaps (cut-out style). The LLM / performance.json only names an action and a start
// frame; lip sync, blinks and facing stay the engine's job. Priority, highest first (section 22.3a):
//   explicit pose in the entry  >  running action  >  baseline (speech rhythm, blink, idle).
// A higher layer wins only for the props it sets, so a held expression never gets a generic blink swapped in.
// ACTIONS below must match character_perf.ACTIONS in character_perf.py (tests/test_d1.py compares the two lists).

import type {Pose} from './vendor/CharacterRig';
import type {Word} from '../types';
import {bobPose, lipMouth, rhythmMouth, speechMode} from './lipsync';
import {customActions} from '../generated/rigActions'; // D3: the project's accepted custom actions (empty when there are none)

export type Caps = {heads: string[]; eyes: string[]; mouths: string[]; hands: string[]; legs: string[]};

export type CharDef = {
  name: string;
  folder: string; // inside remotion_public/
  ext: 'png' | 'svg';
  hasBandana: boolean;
  look: Record<string, unknown>;
  archetype?: string;
  rig?: any;
  caps?: Caps | null; // the pose names this kit really has (an unknown one would be a missing image)
  speech?: 'mouth' | 'bob' | 'none' | null; // D2 chooses per character; D1 treats `bob` like `mouth`'s fallback rhythm
};

export type Cue = {action: string; at: number; until?: number | null; opts?: Record<string, unknown>};

// D2 face cues: an expression (eyes held from `at` until `until`), a look (pupils), a one-off mouth override (`hold` frames).
export type FaceCue = {at: number; until?: number | null; eyes?: string; pupilX?: number; pupilY?: number; mouth?: string; hold?: number};

export type Entry = {
  id: string;
  pos: 'left' | 'center' | 'right' | null; // null = by order (see placement.defaultPositions)
  size: 's' | 'm' | 'l';
  flip: boolean | null; // null = face the middle of the frame
  speaker: boolean;
  visible: boolean;
  cues: Cue[];
  face?: FaceCue[];
  pose?: Partial<Pose> | null; // a fixed pose (also used by the Check characters sheet)
  enter?: 'none' | 'slide' | 'pop' | 'fade';
  exit?: 'none' | 'slide' | 'pop' | 'fade';
  place?: 'free'; // the sheet only: ignore the safe zones and fill the frame
  zoom?: number; // the sheet only: magnify the head (eyes / mouths cells)
};

export type Fx = {pose: Partial<Pose>; dx: number; dy: number; scale: number; opacity: number; hidden: boolean};

type Ctx = {f: number; fps: number; opts: Record<string, unknown>; flipSign: number};
type ActionDef = {frames: number; run: (c: Ctx) => Partial<Pose>}; // frames: default length (0 = until the next cue)

const tri = (f: number, period: number) => {
  const p = (f % period) / period;
  return 1 - Math.abs(2 * p - 1);
};
const sc = (c: Ctx, n: number) => Math.max(1, Math.round((n * c.fps) / 24)); // frame counts are written for 24 fps
const o = (c: Ctx, k: string, d: string) => (typeof c.opts[k] === 'string' ? (c.opts[k] as string) : d);

export const ACTIONS: Record<string, ActionDef> = {
  idle: {frames: 0, run: () => ({})},
  waddle: {
    frames: 0,
    run: (c) => {
      const p = sc(c, 6);
      const hop = Math.floor(c.f / p);
      return {hopY: Math.round(-26 * tri(c.f, p)), hopRot: hop % 2 ? 4 : -4, legs: hop % 2 ? 'step_right' : 'step_left'};
    },
  },
  shock: {
    frames: 36,
    run: () => ({hopY: -30, eyes: 'wide_shock', mouth: 'shock_scream', bandana: 'down', handL: 'open_fingers', handR: 'open_fingers', armL: 30, armR: -30}),
  },
  point: {
    frames: 48,
    run: (c) =>
      o(c, 'hand', 'right') === 'left' ? {handL: 'point', armL: 80, torsoLean: -3} : {handR: 'point', armR: -80, torsoLean: 3},
  },
  wave: {
    frames: 48,
    run: (c) => ({handL: 'open_fingers', armL: Math.round(112 + Math.sin((c.f * 2 * Math.PI) / sc(c, 12)) * 14)}),
  },
  shrug: {
    frames: 36,
    run: () => ({armL: 40, armR: -40, armLenL: 60, armLenR: 60, handL: 'open_palm', handR: 'open_palm', headTilt: 6, eyes: 'unimpressed'}),
  },
  turn: {
    frames: 0,
    run: (c) => {
      const side = o(c, 'side', 'l') === 'r' ? 'r' : 'l';
      const seq = ['three_quarter_' + side, 'profile_' + side].concat(o(c, 'to', 'profile') === 'back' ? ['back_view'] : []);
      return {head: seq[Math.min(seq.length - 1, Math.floor(c.f / sc(c, 4)))] as Pose['head']};
    },
  },
  look: {
    frames: 0,
    run: (c) => {
      const t = o(c, 'target', 'right');
      return {pupilX: t === 'left' ? -20 : t === 'right' ? 20 : 0, pupilY: t === 'up' ? -24 : t === 'down' ? 24 : 0};
    },
  },
};
export const ACTION_NAMES = Object.keys(ACTIONS);
const actionDef = (name: string): ActionDef | undefined => ACTIONS[name] ?? (customActions[name] as ActionDef | undefined);

const POSE_ENUMS: Record<string, string[] | null> = {bandana: ['up', 'down'], board: ['hand', 'ride', 'hidden']};
const POSE_LISTS: Record<string, keyof Caps> = {head: 'heads', eyes: 'eyes', mouth: 'mouths', handL: 'hands', handR: 'hands', legs: 'legs'};

// Drop any pose value the kit does not have (it would be a missing image) and anything that is not a finite number / known word.
export const cleanPose = (pose: Record<string, unknown>, caps?: Caps | null): Partial<Pose> => {
  const out: Record<string, unknown> = {};
  for (const k of Object.keys(pose)) {
    const v = pose[k];
    if (k in POSE_LISTS) {
      const list = caps ? caps[POSE_LISTS[k]] : null;
      if (typeof v === 'string' && (!list || list.includes(v))) out[k] = v;
    } else if (k in POSE_ENUMS) {
      if (typeof v === 'string' && POSE_ENUMS[k]!.includes(v)) out[k] = v;
    } else if (typeof v === 'number' && isFinite(v)) out[k] = v;
  }
  return out as Partial<Pose>;
};

const hash = (s: string) => {
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return h;
};

const EDGE = 8; // frames of an entrance / exit (written for 24 fps)

export const evaluate = (
  entry: Entry,
  def: CharDef,
  segId: string,
  f: number,
  fps: number,
  segFrames: number,
  words: Word[],
  wordMethod: string | null | undefined,
  boxSize: number,
  side: 'left' | 'center' | 'right'
): Fx => {
  // --- baseline: speech (lip sync / rhythm / bob), then blink ---
  const base: Record<string, unknown> = {};
  const style = def.speech ?? 'mouth';
  if (entry.speaker && style !== 'none') {
    if (style === 'bob') Object.assign(base, bobPose(f, words, fps)); // the mouth is covered: nothing is drawn on it
    else {
      if (def.hasBandana) base.bandana = 'down'; // the rig draws a mouth only with the bandana down
      base.mouth = speechMode(words, wordMethod) === 'lip' ? lipMouth(f, words) : rhythmMouth(f, words, fps, segFrames);
    }
  }
  // --- face cues: a held expression, a look, a one-off mouth override ---
  const face = (entry.face ?? []).slice().sort((a, b) => a.at - b.at);
  let held: string | null = null;
  const faceP: Record<string, unknown> = {};
  face.forEach((c, i) => {
    if (c.eyes) {
      const nextEyes = face.slice(i + 1).find((x) => x.eyes);
      const end = Math.min(c.until != null ? c.until : Infinity, nextEyes ? nextEyes.at : Infinity);
      if (f >= c.at && f < end) {
        if (c.eyes !== 'neutral') {
          faceP.eyes = c.eyes; // neutral is the default face: it needs no swap and leaves the blink alone
          held = c.eyes;
        }
      }
    }
    if (c.pupilX !== undefined || c.pupilY !== undefined) {
      const nextLook = face.slice(i + 1).find((x) => x.pupilX !== undefined || x.pupilY !== undefined);
      const end = Math.min(c.until != null ? c.until : Infinity, nextLook ? nextLook.at : Infinity);
      if (f >= c.at && f < end) {
        if (c.pupilX !== undefined) faceP.pupilX = c.pupilX;
        if (c.pupilY !== undefined) faceP.pupilY = c.pupilY;
      }
    }
    if (c.mouth && f >= c.at && f < c.at + Math.max(1, c.hold ?? 6)) faceP.mouth = c.mouth; // lip sync resumes right after
  });
  // blink: only on a neutral face (a generic blink would pop held brows back to neutral for 3 frames)
  const interval = 70 + (hash(segId + ':' + entry.id) % 21);
  const blinkOk = !def.caps || def.caps.eyes.includes('blink');
  if (blinkOk && held === null && f % interval >= interval - Math.max(2, Math.round((3 * fps) / 24))) base.eyes = 'blink';

  // --- the running action (the last cue that has started and has not ended) ---
  const cues = entry.cues.slice().sort((a, b) => a.at - b.at);
  let act: Record<string, unknown> = {};
  for (let i = 0; i < cues.length; i++) {
    const c = cues[i];
    if (f < c.at) break;
    const def_ = actionDef(c.action);
    if (!def_) continue;
    const next = cues[i + 1] ? cues[i + 1].at : Infinity;
    const len = c.until != null ? c.until - c.at : def_.frames > 0 ? sc({f: 0, fps, opts: {}, flipSign: 1}, def_.frames) : Infinity;
    if (f < Math.min(next, c.at + len)) {
      act = def_.run({f: f - c.at, fps, opts: c.opts ?? {}, flipSign: 1}) as Record<string, unknown>;
      break;
    }
  }
  // an action's eyes / mouth are a held expression: they replace the blink and the rhythm instead of mixing with them
  // priority, highest first: explicit pose > running action > face cues > baseline
  const actHoldsEyes = typeof act.eyes === 'string' && act.eyes !== 'neutral';
  if (actHoldsEyes) delete base.eyes;
  const merged = {...base, ...faceP, ...act, ...(entry.pose ?? {})};
  const pose = cleanPose(merged, def.caps);

  // --- entrance / exit ---
  let dx = 0, scale = 1, opacity = 1, hidden = false;
  const n = Math.max(2, Math.round((EDGE * fps) / 24));
  const dir = side === 'left' ? -1 : 1;
  const fx = (kind: string | undefined, t: number) => {
    // t: 0 = away, 1 = in place (linear steps: cut-out style)
    if (kind === 'slide') dx += dir * boxSize * 1.1 * (1 - t);
    else if (kind === 'pop') scale *= t >= 1 ? 1 : t > 0.6 ? 1.1 : t > 0.3 ? 0.7 : 0.01;
    else if (kind === 'fade') opacity *= t;
  };
  if (entry.enter && entry.enter !== 'none' && f < n) fx(entry.enter, Math.max(0, Math.min(1, Math.floor(f) / n)));
  const left = segFrames - 1 - f;
  if (entry.exit && entry.exit !== 'none' && left < n) fx(entry.exit, Math.max(0, Math.min(1, left / n)));
  if (opacity <= 0 || scale <= 0.02) hidden = true;
  return {pose, dx, dy: 0, scale, opacity, hidden};
};
