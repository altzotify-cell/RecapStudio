// D1: where a rig character stands. Pure functions, no React. Placement is semantic (left / center / right + a size class),
// never pixels: the box comes from the layout's safe zones, so a character is never inside the 9:16 red zone, never
// straddles the picture window, and in 16:9 stays beside the captions. The rig draws in a square box with the feet at about
// 95 % of the box height, the head top at about 4 % and the body about 56 % of the box wide, centred.

import type {PortraitFilm, PortraitSeg} from '../portraitLayout';

export type Pos = 'left' | 'center' | 'right';
export type SizeClass = 's' | 'm' | 'l';
export const POSITIONS: Pos[] = ['left', 'center', 'right'];
export const SIZES: SizeClass[] = ['s', 'm', 'l'];

export type Box = {x: number; y: number; size: number; flip: boolean};

const FEET = 0.95; // feet line, as a share of the box height
const HEAD = 0.04; // head top
const HALF_BODY = 0.3; // half of the visible body width, as a share of the box (a little generous)

const num = (n: unknown, d: number): number => (typeof n === 'number' && isFinite(n) ? n : d);

// Which side each of n characters stands on when the script does not say (1: right, 2: left + right, 3: left + centre + right).
export const defaultPositions = (n: number): Pos[] => (n <= 1 ? ['right'] : n === 2 ? ['left', 'right'] : ['left', 'center', 'right']);

// Facing: the art faces the camera, so `flip` only matters for asymmetric details; automatic = face the middle of the frame.
export const autoFlip = (pos: Pos): boolean => pos === 'right';

export const placeCharacter = (
  film: PortraitFilm | null | undefined,
  seg: PortraitSeg | null | undefined,
  width: number,
  height: number,
  pos: Pos,
  sizeClass: SizeClass,
  count: number,
  captionsOn: boolean
): {x: number; y: number; size: number} => {
  const portrait = height > width;
  if (!portrait) film = null; // like frameLayout(): a 16:9 frame ignores the 9:16 film data
  const shrink = count >= 3 ? 0.82 : 1;
  let top: number, bottom: number, side: number, size: number;
  if (portrait) {
    const safeBottom = num(film?.safe?.bottom, height * 0.2);
    const capBottom = num(film?.captions?.bottom, height * 0.24);
    side = num(film?.safe?.side, width * 0.07);
    // feet end above the caption band (and so above the red zone); the head stays under the picture window
    const clearBottom = captionsOn ? Math.max(safeBottom, capBottom + height * 0.05) : safeBottom;
    bottom = height - clearBottom;
    const panelTop = seg && seg.layout === 'stacked' && seg.panel && seg.panel.height > 0 ? seg.panel.top : num(film?.safe?.top, height * 0.1);
    top = Math.max(panelTop, num(film?.safe?.top, height * 0.1)) + height * 0.01;
    const want = width * (sizeClass === 's' ? 0.42 : sizeClass === 'l' ? 0.8 : 0.6) * shrink;
    const fit = (bottom - top) / (FEET - HEAD) / 1; // the biggest box whose head top is under `top` and feet on `bottom`
    size = Math.max(60, Math.min(want, fit, width * 0.9));
  } else {
    side = num(film?.safe?.side, width * 0.06);
    const centre = pos === 'center';
    bottom = height * (centre && captionsOn ? 0.80 : 0.985); // beside the captions is free; in the middle stand above them
    top = height * 0.06;
    const want = height * (sizeClass === 's' ? 0.42 : sizeClass === 'l' ? 0.86 : 0.62) * shrink;
    const fit = (bottom - top) / (FEET - HEAD);
    size = Math.max(60, Math.min(want, fit, width * 0.5));
  }
  const cx =
    pos === 'left' ? side + HALF_BODY * size : pos === 'right' ? width - side - HALF_BODY * size : width / 2;
  const y = bottom - FEET * size; // feet on the bottom line
  return {x: Math.round(cx - size / 2), y: Math.round(y), size: Math.round(size)};
};

// The Check characters sheet only: one big box, no safe zones, so every part of the art can be looked at.
// With a zoom the head (about 22 % down the box) is put in the upper middle of the frame and magnified around itself.
export const HEAD_CENTRE = 0.22;
export const placeFree = (width: number, height: number, zoom?: number): {x: number; y: number; size: number} => {
  const size = Math.round(Math.min(width * 0.98, height));
  const y = zoom ? height * 0.36 - HEAD_CENTRE * size : height * 0.99 - FEET * size;
  return {x: Math.round((width - size) / 2), y: Math.round(y), size};
};
