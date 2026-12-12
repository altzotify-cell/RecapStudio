// Real 9:16 layouts, Remotion side. Pure functions, no React: all decisions are made by portrait_layouts.py, which writes
// them into timeline.json (Timeline.portrait for the film, SegmentTimeline.portrait for each segment). This file only turns
// those rectangles into the Layout a scene sees and says where the scene is drawn. Absent data (a 16:9 film, a 9:16 film
// built with "portrait_layouts": {"enabled": false}) returns exactly what makeLayout() gave before.

import {Layout, makeLayout} from './layout';

export type Rect = {left: number; top: number; width: number; height: number};

export type PortraitFilm = {
  v: number;
  layout: 'stacked' | 'full';
  safe: {top: number; bottom: number; side: number}; // px at the render size
  captions: {bottom: number; side: number}; // px from the bottom edge / the sides
};

export type PortraitSeg = {
  layout: 'stacked' | 'full';
  framing?: string | null;
  focus?: [number, number] | null;
  picture?: Rect; // stacked: the picture window
  panel?: Rect; // stacked: the area for the graphic and the captions
  pic?: string | null; // stacked: picture-only clip (relative to remotion_public/)
};

export type Comp = 'overlay' | 'inset' | 'replace';

export type Placement = {
  rect: Rect | null; // where the scene is drawn (null = the whole frame)
  base: boolean; // draw the segment's baked frame underneath (stacked: the picture window and backdrop)
  layout: Layout; // what the scene is told about its box
};

const px = (n: unknown, d: number): number => (typeof n === 'number' && isFinite(n) ? n : d);

const validRect = (r?: Rect | null): r is Rect => !!r && r.width > 0 && r.height > 0 && isFinite(r.left) && isFinite(r.top);

// The captions' box (px from the bottom edge, px from each side), or null when the film has no 9:16 layout data.
export const captionBox = (film: PortraitFilm | null | undefined, width: number, height: number): {bottom: number; side: number} | null =>
  film && height > width && film.captions ? {bottom: px(film.captions.bottom, 0), side: px(film.captions.side, 0)} : null;

// The layout of the whole frame with the Shorts / TikTok safe zones from the film (9:16 only).
export const frameLayout = (film: PortraitFilm | null | undefined, width: number, height: number): Layout => {
  const base = makeLayout(width, height);
  if (!film || !film.safe || height <= width) return base;
  return {
    ...base,
    safeTop: Math.round(px(film.safe.top, base.safeTop)),
    safeBottom: Math.round(px(film.safe.bottom, base.safeBottom)),
    safeSide: Math.round(px(film.safe.side, base.safeSide)),
    captionBottom: Math.round(px(film.captions?.bottom, base.captionBottom)),
  };
};

// Where a scene goes and what layout it gets.
//   stacked, replace  -> the panel under the picture (the scene is the graphic; the picture window stays visible above it)
//   stacked, overlay  -> the picture window (the scene draws on the picture, as a 16:9 scene would)
//   stacked, inset    -> the whole frame (the scene places the picture itself)
//   full / no data    -> the whole frame
export const placeScene = (
  film: PortraitFilm | null | undefined,
  seg: PortraitSeg | null | undefined,
  comp: Comp,
  width: number,
  height: number
): Placement => {
  const whole: Placement = {rect: null, base: false, layout: frameLayout(film, width, height)};
  if (!film || !seg || height <= width || seg.layout !== 'stacked') return whole;
  if (comp === 'replace' && validRect(seg.panel)) {
    const r = seg.panel;
    const l = makeLayout(r.width, r.height);
    const capIn = Math.max(0, px(film.captions?.bottom, 0) - px(film.safe?.bottom, 0)); // caption band, measured from the panel's bottom edge
    return {
      rect: r,
      base: true,
      layout: {...l, safeSide: Math.round(px(film.safe?.side, l.safeSide)), safeTop: Math.round(r.height * 0.04), safeBottom: 0, captionBottom: capIn},
    };
  }
  if (comp === 'overlay' && validRect(seg.picture)) {
    const r = seg.picture;
    const l = makeLayout(r.width, r.height);
    return {rect: r, base: true, layout: {...l, captionBottom: 0}};
  }
  return whole;
};

// How a scene's composition is read from timeline.json (same rule as SceneHost always used).
export const compositionOf = (scene: {type: string; composition?: Comp} | null | undefined): Comp =>
  scene && scene.type === 'generated' ? scene.composition ?? 'replace' : 'replace';
