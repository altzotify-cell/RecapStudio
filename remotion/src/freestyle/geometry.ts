// G1 Freestyle: the numbers behind the layouts. Pure functions (no React), so they can be checked without a render.

export type Region = {x: number; y: number; w: number; h: number}; // fractions of the screen recording
export type Rect = {left: number; top: number; width: number; height: number};
export type Corner = 'tl' | 'tr' | 'bl' | 'br';

export const FULL: Region = {x: 0, y: 0, w: 1, h: 1};

// The face bubble: `size` is its width as a share of the frame width (landscape) or of the shorter side's width (portrait);
// a circle and a rounded box are square, a 'box' keeps 4:3. `margin` is a share of the shorter side. Portrait frames keep
// the bubble out of the Shorts / TikTok caption zone by lifting the bottom corners.
export const bubbleRect = (W: number, H: number, corner: Corner, size: number, shape: 'circle' | 'rounded' | 'box'): Rect => {
  const portrait = H > W;
  const w = Math.round(W * Math.min(0.6, Math.max(0.08, size)) * (portrait ? 1.35 : 1));
  const h = shape === 'box' ? Math.round((w * 3) / 4) : w;
  const m = Math.round(Math.min(W, H) * 0.045);
  const lift = Math.round(H * (portrait ? 0.18 : 0.14)); // bottom corners sit above the caption line (9:16: above the Shorts / TikTok UI)
  const left = corner === 'tl' || corner === 'bl' ? m : W - w - m;
  const top = corner === 'tl' || corner === 'tr' ? m + (portrait ? Math.round(H * 0.06) : 0) : H - h - m - lift;
  return {left, top, width: w, height: h};
};

// Where the face video sits inside its box so that `faceX` (0..1 of the picture's width) is in the middle of the box
// (object-fit: cover done by hand). The clip is W x H already, so the source aspect is W / H.
export const faceCover = (box: {width: number; height: number}, W: number, H: number, faceX: number) => {
  const ar = W / H;
  let vw = box.height * ar;
  let vh = box.height;
  if (vw < box.width) {
    vw = box.width;
    vh = box.width / ar;
  }
  const left = -Math.min(Math.max(0, faceX * vw - box.width / 2), vw - box.width);
  const top = -(vh - box.height) / 2;
  return {width: vw, height: vh, left, top};
};

// Zoom into a region of the screen: a CSS transform (origin 0 0) on a W x H layer. The region keeps its aspect (the smaller
// scale wins, so the whole region is visible) and is centred; the layer never moves past the screen's edges.
export const zoomTransform = (r: Region, W: number, H: number) => {
  const s = Math.min(1 / r.w, 1 / r.h);
  const cx = (r.x + r.w / 2) * W;
  const cy = (r.y + r.h / 2) * H;
  const tx = Math.min(0, Math.max(W - W * s, W / 2 - cx * s));
  const ty = Math.min(0, Math.max(H - H * s, H / 2 - cy * s));
  return {scale: s, tx, ty};
};

export const lerpRegion = (a: Region, b: Region, t: number): Region => ({
  x: a.x + (b.x - a.x) * t,
  y: a.y + (b.y - a.y) * t,
  w: a.w + (b.w - a.w) * t,
  h: a.h + (b.h - a.h) * t,
});

// The split layout: landscape = screen left (62%), you right; portrait = you on top (38% of the height), screen below.
export const splitRects = (W: number, H: number): {screen: Rect; face: Rect} => {
  if (H > W) {
    const fh = Math.round(H * 0.38);
    return {face: {left: 0, top: 0, width: W, height: fh}, screen: {left: 0, top: fh, width: W, height: H - fh}};
  }
  const sw = Math.round(W * 0.62);
  return {screen: {left: 0, top: 0, width: sw, height: H}, face: {left: sw, top: 0, width: W - sw, height: H}};
};

// The region of the screen shown right now. Enter: full screen -> region over `inF` frames (after `holdF` frames of full screen
// that a highlight box may use); exit: back to full over `outF` frames at the end of the whole layout item; zoomTo moves the
// region slowly across the item. `f` = frame since the layout item started.
export const regionAt = (f: number, itemFrames: number, zoom: Region | null | undefined, zoomTo: Region | null | undefined, holdF: number, inF: number, outF: number, ease: (t: number) => number): Region => {
  if (!zoom) return FULL;
  const t = (x: number, a: number, b: number) => Math.max(0, Math.min(1, (x - a) / Math.max(1, b - a)));
  let r = zoom;
  if (zoomTo) r = lerpRegion(zoom, zoomTo, ease(t(f, holdF + inF, itemFrames - outF)));
  const enter = ease(t(f, holdF, holdF + inF));
  const exit = ease(t(f, itemFrames - outF, itemFrames));
  return lerpRegion(FULL, lerpRegion(FULL, r, enter), 1 - exit);
};

// A bubble may hide while nobody speaks (hideSilent): visible when a word is on screen or within `pad` frames of one.
export const speaking = (words: {startFrame: number; endFrame: number}[], f: number, pad: number): boolean => {
  if (!words.length) return true; // no word timing: never hide
  return words.some((w) => f >= w.startFrame - pad && f <= w.endFrame + pad);
};
