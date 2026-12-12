import React from 'react';
import {AbsoluteFill, random, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {Finish} from '../types';

// R6: the film finish. One look over the whole picture (footage + scenes), below the captions:
//   gradeFilter()   a CSS filter string for the picture container (saturate / contrast / brightness); '' when neutral
//   FinishOverlay   warmth tint, vignette and film grain drawn on top of the picture
// With no `finish` in timeline.json nothing is filtered and nothing is drawn, so older films render as before.

export const gradeFilter = (f?: Finish | null): string => {
  const g = f?.grade;
  if (!g) return '';
  const parts: string[] = [];
  if (g.saturate !== undefined && g.saturate !== 1) parts.push(`saturate(${g.saturate})`);
  if (g.contrast !== undefined && g.contrast !== 1) parts.push(`contrast(${g.contrast})`);
  if (g.brightness !== undefined && g.brightness !== 1) parts.push(`brightness(${g.brightness})`);
  return parts.join(' ');
};

export const hasOverlay = (f?: Finish | null): boolean =>
  !!f && (!!f.vignette || (!!f.grain && !!f.grainFile) || (!!f.grade && !!f.grade.warmth));

export const FinishOverlay: React.FC<{finish?: Finish | null}> = ({finish}) => {
  const frame = useCurrentFrame();
  const {width, height} = useVideoConfig();
  if (!finish || !hasOverlay(finish)) return null;
  const warmth = finish.grade?.warmth ?? 0;
  const scale = Math.max(1, Math.round((Math.min(width, height) / 1080) * 1.5));
  const tile = (finish.grainSize ?? 256) * scale;
  // the tile jumps to a new place every frame so the grain moves like film, not like a fixed texture
  const jx = Math.floor(random(`grain-x-${frame}`) * tile);
  const jy = Math.floor(random(`grain-y-${frame}`) * tile);
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      {warmth !== 0 ? (
        <AbsoluteFill
          style={{
            background: warmth > 0 ? '#ff9a3c' : '#3c8bff',
            opacity: Math.min(1, Math.abs(warmth)) * 0.3,
            mixBlendMode: 'soft-light',
          }}
        />
      ) : null}
      {finish.vignette ? (
        <AbsoluteFill
          style={{
            background: `radial-gradient(ellipse at center, rgba(0,0,0,0) 52%, rgba(0,0,0,${Math.min(1, finish.vignette) * 0.75}) 100%)`,
          }}
        />
      ) : null}
      {finish.grain && finish.grainFile ? (
        <AbsoluteFill
          style={{
            backgroundImage: `url(${staticFile(finish.grainFile)})`,
            backgroundSize: `${tile}px ${tile}px`,
            backgroundPosition: `${jx}px ${jy}px`,
            opacity: Math.min(1, finish.grain) * 0.5,
            mixBlendMode: 'overlay',
          }}
        />
      ) : null}
    </AbsoluteFill>
  );
};
