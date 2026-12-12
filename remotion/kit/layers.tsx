import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'remotion';
import {useSceneSize} from './context';
import {Still} from './Footage';
import type {FootageProps} from './Footage';
import {ease, progress, wobble} from './motion';

// Layered pictures (kit version 3): parallax depth, animated masks and cut-outs. Pictures still come ONLY from <Still> / <Footage>.

// A layer that drifts with the scene. depth 0 = far away (barely moves), 1 = close (moves most). Stack several, back to front:
//   <ParallaxLayer depth={0.15}><Still id="hero" /></ParallaxLayer>
//   <ParallaxLayer depth={0.7}><CutOut id="subject" .../></ParallaxLayer>
// It fills its parent and is scaled up just enough that its edges never show.
export const ParallaxLayer: React.FC<{
  depth?: number; // 0..1 (default 0.5)
  travel?: number; // fraction of the frame width the NEAREST layer moves over the whole scene (default 0.06)
  dir?: [number, number]; // direction of the drift (default [-1, 0] = to the left)
  start?: number; // frame the drift starts (default 0)
  end?: number; // frame it ends (default: the end of the scene)
  style?: React.CSSProperties;
  children?: React.ReactNode;
}> = ({depth = 0.5, travel = 0.06, dir = [-1, 0], start = 0, end, style, children}) => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const {width, height} = useSceneSize();
  const d = Math.max(0, Math.min(1, depth));
  const t = progress(frame, start, end ?? durationInFrames, ease.linear) - 0.5; // -0.5 .. 0.5
  const len = Math.hypot(dir[0], dir[1]) || 1;
  const dx = (dir[0] / len) * t * travel * d * width;
  const dy = (dir[1] / len) * t * travel * d * width;
  const cover = 1 + travel * d * 1.05 * (width / Math.min(width, height));
  return (
    <div style={{position: 'absolute', inset: 0, overflow: 'visible', transform: `translate(${dx}px, ${dy}px) scale(${cover})`, ...style}}>
      {children}
    </div>
  );
};

export type MaskKind = 'wipe-left' | 'wipe-right' | 'wipe-up' | 'wipe-down' | 'circle' | 'diagonal' | 'split';

// The clip-path of a mask at progress p (0 = nothing visible, 1 = all visible).
export const maskPath = (kind: MaskKind, p: number, origin: [number, number] = [0.5, 0.5]): string => {
  const q = Math.max(0, Math.min(1, p));
  const rest = (1 - q) * 100;
  switch (kind) {
    case 'wipe-left': // reveals from the right edge towards the left
      return `inset(0 0 0 ${rest}%)`;
    case 'wipe-right':
      return `inset(0 ${rest}% 0 0)`;
    case 'wipe-up': // reveals from the bottom edge upwards
      return `inset(${rest}% 0 0 0)`;
    case 'wipe-down':
      return `inset(0 0 ${rest}% 0)`;
    case 'circle':
      return `circle(${q * 150}% at ${origin[0] * 100}% ${origin[1] * 100}%)`;
    case 'diagonal': {
      const s = q * 200 - 50;
      return `polygon(0 0, ${s + 50}% 0, ${s}% 100%, 0 100%)`;
    }
    case 'split': // opens from the horizontal middle line
      return `inset(${rest / 2}% 0 ${rest / 2}% 0)`;
  }
};

// Reveals its children through a moving mask. `exit` (frame) makes it close again the same way.
export const MaskReveal: React.FC<{
  kind?: MaskKind;
  start?: number;
  duration?: number;
  exit?: number;
  origin?: [number, number]; // for 'circle'
  style?: React.CSSProperties;
  children?: React.ReactNode;
}> = ({kind = 'wipe-right', start = 0, duration = 18, exit, origin, style, children}) => {
  const frame = useCurrentFrame();
  let p = progress(frame, start, start + duration, ease.inOut);
  if (exit !== undefined) p *= 1 - progress(frame, exit, exit + duration, ease.inOut);
  return (
    <div style={{position: 'absolute', inset: 0, clipPath: maskPath(kind, p, origin), ...style}}>
      {children}
    </div>
  );
};

// A cut-out: a still with transparency (a PNG the script supplied as an asset), drawn like a sticker: an outline, a shadow, a gentle float.
// `style` places it (left, top, width, height). Missing asset = nothing visible, so check assets.<id>?.ok if the scene needs it.
export const CutOut: React.FC<
  FootageProps & {
    id: string;
    outline?: string; // colour of the sticker outline (default none)
    outlineWidth?: number; // px
    shadow?: boolean;
    float?: number; // px of up-and-down drift
    start?: number;
  }
> = ({id, outline, outlineWidth = 6, shadow = true, float = 0, style, start = 0, ...rest}) => {
  const frame = useCurrentFrame();
  const w = outlineWidth;
  const parts: string[] = [];
  if (outline) {
    [
      [w, 0],
      [-w, 0],
      [0, w],
      [0, -w],
    ].forEach(([x, y]) => parts.push(`drop-shadow(${x}px ${y}px 0 ${outline})`));
  }
  if (shadow) parts.push('drop-shadow(0 16px 24px rgba(0,0,0,0.55))');
  const bob = float ? wobble(frame - start, 90, float) : 0;
  return (
    <div style={{position: 'absolute', filter: parts.length ? parts.join(' ') : undefined, transform: `translateY(${bob}px)`, ...style}}>
      <Still id={id} zoom={1} fit="contain" {...rest} />
    </div>
  );
};
