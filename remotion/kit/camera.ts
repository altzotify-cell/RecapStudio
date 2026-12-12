import type {CameraState} from './types';
import {clamp01, ease, progress} from './motion';

// Camera-move presets for the optional `export const camera` of an overlay scene (kit version 3).
// Each one is a PURE function of the frame (no hooks), returns a CameraState and can be mixed with the others:
//
//   export const camera: CameraFn = ({frame, durationInFrames, words}) =>
//     combineCamera(
//       camMoves.pushIn(frame, durationInFrames, {amount: 0.08}),
//       camMoves.punchIn(frame, wordStart(words, 'seventy', 30), {amount: 0.06}),
//       {grade: 'noir', dim: 0.2}
//     );

export type MoveOpts = {
  amount?: number; // how far: zoom fraction (0.08 = 8 % bigger) or pan fraction of the frame
  from?: number; // first frame of the move (default 0)
  to?: number; // last frame of the move (default: the end of the scene)
  focus?: [number, number]; // zoom origin as fractions of the frame
  easing?: (t: number) => number;
};

const span = (frame: number, total: number, o: MoveOpts | undefined, fallbackEase = ease.inOut) =>
  progress(frame, o?.from ?? 0, o?.to ?? total, o?.easing ?? fallbackEase);

// Merges several camera states: zooms multiply, pans add, dim / blur / tintAmount take the largest, the rest takes the last one given.
export const combineCamera = (...states: (CameraState | null | undefined)[]): CameraState => {
  const out: CameraState = {};
  let zoom = 1;
  let any = false;
  states.forEach((s) => {
    if (!s) return;
    if (s.zoom !== undefined) {
      zoom *= s.zoom;
      any = true;
    }
    if (s.panX !== undefined) out.panX = (out.panX ?? 0) + s.panX;
    if (s.panY !== undefined) out.panY = (out.panY ?? 0) + s.panY;
    if (s.focus !== undefined) out.focus = s.focus;
    if (s.grade !== undefined) out.grade = s.grade;
    if (s.tint !== undefined) out.tint = s.tint;
    if (s.blur !== undefined) out.blur = Math.max(out.blur ?? 0, s.blur);
    if (s.dim !== undefined) out.dim = Math.max(out.dim ?? 0, s.dim);
    if (s.tintAmount !== undefined) out.tintAmount = Math.max(out.tintAmount ?? 0, s.tintAmount);
  });
  if (any) out.zoom = zoom;
  return out;
};

export const camMoves = {
  // slow push towards the focus point (the classic "something is about to matter")
  pushIn: (frame: number, total: number, o?: MoveOpts): CameraState => ({
    zoom: 1 + (o?.amount ?? 0.08) * span(frame, total, o),
    focus: o?.focus,
  }),
  // starts close and eases out (reveals the wider scene)
  pullBack: (frame: number, total: number, o?: MoveOpts): CameraState => ({
    zoom: 1 + (o?.amount ?? 0.08) * (1 - span(frame, total, o)),
    focus: o?.focus,
  }),
  // sideways drift; the tool zooms in just enough that the picture edge never shows
  driftLeft: (frame: number, total: number, o?: MoveOpts): CameraState => ({panX: -(o?.amount ?? 0.03) * span(frame, total, o, ease.linear)}),
  driftRight: (frame: number, total: number, o?: MoveOpts): CameraState => ({panX: (o?.amount ?? 0.03) * span(frame, total, o, ease.linear)}),
  driftUp: (frame: number, total: number, o?: MoveOpts): CameraState => ({panY: -(o?.amount ?? 0.03) * span(frame, total, o, ease.linear)}),
  driftDown: (frame: number, total: number, o?: MoveOpts): CameraState => ({panY: (o?.amount ?? 0.03) * span(frame, total, o, ease.linear)}),
  // push-in plus a drift: feels like a camera on a dolly
  dolly: (frame: number, total: number, o?: MoveOpts & {dir?: 'left' | 'right'}): CameraState => {
    const t = span(frame, total, o);
    return {zoom: 1 + (o?.amount ?? 0.1) * t, panX: (o?.dir === 'right' ? 1 : -1) * 0.02 * t, focus: o?.focus};
  },
  // a quick zoom that lands on a beat: `at` = the frame it peaks (use wordStart), then it settles at `hold` of the peak
  punchIn: (frame: number, at: number, o?: {amount?: number; frames?: number; hold?: number; focus?: [number, number]}): CameraState => {
    const amount = o?.amount ?? 0.07;
    const frames = Math.max(2, o?.frames ?? 6);
    const hold = clamp01(o?.hold ?? 1);
    const up = progress(frame, at - frames, at, ease.out);
    const settle = progress(frame, at, at + frames * 3, ease.inOut);
    return {zoom: 1 + amount * up * (1 - (1 - hold) * settle), focus: o?.focus};
  },
  // a short deterministic shake that fades out (impact, explosion, a door slam). Counts as a pan, so the edge stays covered.
  shake: (frame: number, at: number, o?: {amount?: number; frames?: number}): CameraState => {
    const amount = o?.amount ?? 0.012;
    const frames = Math.max(3, o?.frames ?? 14);
    const t = frame - at;
    if (t < 0 || t > frames) return {};
    const decay = 1 - t / frames;
    return {panX: Math.sin(t * 2.7) * amount * decay, panY: Math.cos(t * 3.9 + 1) * amount * decay};
  },
  // colour and light follow a beat: after `at` the picture turns to `grade` and darkens by `dim`
  mood: (frame: number, at: number, o: {grade: CameraState['grade']; dim?: number; frames?: number}): CameraState => {
    const k = progress(frame, at - 4, at + (o.frames ?? 12), ease.out);
    return k > 0 ? {grade: o.grade, dim: (o.dim ?? 0.25) * k} : {};
  },
};
