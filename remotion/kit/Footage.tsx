import React from 'react';
import {Img, interpolate, OffthreadVideo, useCurrentFrame, useVideoConfig} from 'remotion';
import {SceneContext} from './context';
import {ease} from './motion';
import {withAlpha} from './theme';
import type {Grade, GradeSpec} from './types';

// The two approved handles to pictures (Phase 3.5). Scenes cannot open files or import Img / OffthreadVideo themselves;
// they draw the segment's own clip with <Footage> and the stills the script asked for with <Still id="...">.
// Both fill their parent box (give the parent a size; in 'overlay' composition the footage is already underneath, so a
// <Footage> inside the scene is a SECOND copy: use it for insets, masks and picture-in-picture, not for the base layer).
// Each one draws a stand-in in Remotion Studio / the test render, where there is no real media.

const GRADES: Record<Grade, GradeSpec> = {
  none: {},
  noir: {gray: 1, contrast: 1.25, brightness: 0.92},
  warm: {sepia: 0.28, saturate: 1.15, contrast: 1.05, hue: -8},
  cold: {saturate: 0.85, hue: 12, contrast: 1.08, brightness: 0.95},
  faded: {saturate: 0.6, contrast: 0.9, brightness: 1.06},
  vivid: {saturate: 1.4, contrast: 1.12},
  dream: {saturate: 1.15, contrast: 0.92, brightness: 1.08, sepia: 0.12},
  night: {brightness: 0.72, contrast: 1.18, saturate: 0.8, hue: 8},
};

export const gradeFilter = (grade?: Grade | GradeSpec, blur?: number): string => {
  const g: GradeSpec = typeof grade === 'string' ? GRADES[grade] ?? {} : grade ?? {};
  const parts: string[] = [];
  if (g.gray) parts.push(`grayscale(${g.gray})`);
  if (g.sepia) parts.push(`sepia(${g.sepia})`);
  if (g.brightness !== undefined && g.brightness !== 1) parts.push(`brightness(${g.brightness})`);
  if (g.contrast !== undefined && g.contrast !== 1) parts.push(`contrast(${g.contrast})`);
  if (g.saturate !== undefined && g.saturate !== 1) parts.push(`saturate(${g.saturate})`);
  if (g.hue) parts.push(`hue-rotate(${g.hue}deg)`);
  if (blur && blur > 0) parts.push(`blur(${Math.min(blur, 60)}px)`);
  return parts.join(' ') || 'none';
};

export type FootageProps = {
  // camera: a number is a constant zoom; [from, to] eases between the two over `from..to` frames (default: the whole scene)
  zoom?: number | [number, number];
  // pan in fractions of the frame: [x, y] constant, or [x0, y0, x1, y1] eased over the same window. 0.05 = 5 %.
  pan?: [number, number] | [number, number, number, number];
  focus?: [number, number]; // zoom origin as fractions of the frame (default centre)
  start?: number; // first frame of the move (default 0)
  end?: number; // last frame of the move (default: the end of the scene)
  grade?: Grade | GradeSpec;
  blur?: number; // px on the picture (slow on a laptop: use sparingly, counts as cost 'medium')
  dim?: number; // 0..1 black wash on top of the picture
  tint?: string; // colour wash (a theme colour), strength tintAmount 0..1
  tintAmount?: number;
  fit?: 'cover' | 'contain';
  shape?: 'rect' | 'rounded' | 'circle' | 'slant'; // the frame's outline
  radius?: number; // px, for 'rounded'
  frameColor?: string; // outline colour
  frameWidth?: number; // outline width in px
  opacity?: number;
  style?: React.CSSProperties; // size / position of the frame itself (default: fills the parent)
};

type Frame2 = FootageProps & {kind: 'footage' | 'still'; assetId?: string};

const num = (v: number | undefined, d: number) => (typeof v === 'number' && isFinite(v) ? v : d);

const Placeholder: React.FC<{label: string; quiet?: boolean}> = ({label, quiet}) => (
  <div
    style={{
      position: 'absolute',
      inset: 0,
      background: quiet
        ? 'linear-gradient(135deg, #1d232c 0%, #0b0e13 100%)'
        : 'repeating-linear-gradient(135deg, rgba(255,255,255,0.05) 0 36px, rgba(0,0,0,0) 36px 72px), linear-gradient(135deg, #34414f 0%, #121820 100%)',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      color: 'rgba(255,255,255,0.28)',
      fontFamily: 'Arial, sans-serif',
      fontWeight: 700,
      fontSize: 42,
      letterSpacing: '0.2em',
      textTransform: 'uppercase',
    }}
  >
    {quiet ? null : label}
  </div>
);

const Media: React.FC<Frame2> = (p) => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const ctx = React.useContext(SceneContext);

  // ---- where does the picture come from?
  let src: string | null = null;
  let stand: {label: string; quiet: boolean} | null = null;
  if (p.kind === 'footage') {
    src = ctx.clipSrc;
    if (!src) {
      // replace mode or a segment without footage: the scene is the whole picture, <Footage> draws nothing
      if (ctx.placeholder && ctx.composition !== 'replace') stand = {label: 'footage', quiet: false};
      else return null;
    }
  } else {
    const a = p.assetId ? ctx.assets[p.assetId] : undefined;
    src = a && a.info.ok ? a.src : null;
    if (!src) stand = {label: p.assetId ? `still: ${p.assetId}` : 'still', quiet: !ctx.placeholder};
  }

  // ---- the camera move
  const a = num(p.start, 0);
  const b = Math.max(a + 1, num(p.end, durationInFrames));
  const t = interpolate(frame, [a, b], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: ease.inOut});
  const defZoom: number | [number, number] = p.kind === 'still' ? [1, 1.07] : 1;
  const zoomSpec = p.zoom ?? defZoom;
  let z = typeof zoomSpec === 'number' ? zoomSpec : zoomSpec[0] + (zoomSpec[1] - zoomSpec[0]) * t;
  let px = 0;
  let py = 0;
  if (p.pan) {
    if (p.pan.length === 2) {
      px = p.pan[0];
      py = p.pan[1];
    } else {
      px = p.pan[0] + (p.pan[2] - p.pan[0]) * t;
      py = p.pan[1] + (p.pan[3] - p.pan[1]) * t;
    }
  }
  px = Math.max(-0.5, Math.min(0.5, px));
  py = Math.max(-0.5, Math.min(0.5, py));
  // never pan past the edge of the picture: zoom in just enough to cover
  z = Math.max(z, 1 + 2 * Math.max(Math.abs(px), Math.abs(py)));
  z = Math.max(0.2, Math.min(6, z));
  const [fx, fy] = p.focus ?? [0.5, 0.5];

  const shape = p.shape ?? 'rect';
  const filter = gradeFilter(p.grade, p.blur);
  const frameW = p.frameWidth ?? 0;
  const outer: React.CSSProperties = {
    position: 'relative',
    width: '100%',
    height: '100%',
    overflow: 'hidden',
    opacity: p.opacity ?? 1,
    borderRadius: shape === 'circle' ? '50%' : shape === 'rounded' ? p.radius ?? 28 : 0,
    clipPath: shape === 'slant' ? 'polygon(9% 0, 100% 0, 91% 100%, 0 100%)' : undefined,
    ...(p.style ?? {}),
  };
  const media: React.CSSProperties = {
    position: 'absolute',
    inset: 0,
    width: '100%',
    height: '100%',
    objectFit: p.fit ?? 'cover',
    transform: `translate(${px * 100}%, ${py * 100}%) scale(${z})`,
    transformOrigin: `${fx * 100}% ${fy * 100}%`,
    filter: filter === 'none' ? undefined : filter,
    willChange: 'transform',
  };

  return (
    <div style={outer}>
      {src ? (
        p.kind === 'footage' ? (
          <OffthreadVideo src={src} style={media} />
        ) : (
          <Img src={src} style={media} />
        )
      ) : (
        <div style={{position: 'absolute', inset: 0, transform: media.transform, transformOrigin: media.transformOrigin as string}}>
          <Placeholder label={stand?.label ?? ''} quiet={stand?.quiet} />
        </div>
      )}
      {p.dim ? <div style={{position: 'absolute', inset: 0, background: withAlpha('#000000', p.dim)}} /> : null}
      {p.tint && p.tintAmount ? <div style={{position: 'absolute', inset: 0, background: withAlpha(p.tint, p.tintAmount)}} /> : null}
      {frameW > 0 && shape !== 'slant' ? (
        <div style={{position: 'absolute', inset: 0, borderRadius: outer.borderRadius, boxShadow: `inset 0 0 0 ${frameW}px ${p.frameColor ?? '#ffffff'}`}} />
      ) : null}
    </div>
  );
};

// The segment's own clip (already fitted to the voice-over length, picture only; its sound is handled by the tool).
export const Footage: React.FC<FootageProps> = (p) => <Media {...p} kind="footage" />;

// A named still: a frame from the film (motion.assets: [{id, at: "00:12:31"}]) or a project image
// (motion.assets: [{id, image: "poster.png"}]). Slow push-in by default (zoom={1} to hold still).
export const Still: React.FC<FootageProps & {id: string}> = ({id, ...p}) => <Media {...p} kind="still" assetId={id} />;
