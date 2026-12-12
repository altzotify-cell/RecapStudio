import React from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig} from 'remotion';
import {useSceneSize} from './context';
import {clamp01, ease, progress} from './motion';

// Transitions authored INSIDE a scene (kit version 3): the scene opens or closes itself with a wipe, an iris, a flash, bars or a dip.
// Put <TransitionIn .../> and / or <TransitionOut .../> as the LAST children of the scene (they draw on top).
//
// The tool also draws a transition between segments. To avoid two at once, ask for "transition": "cut" on that segment in the script,
// or keep these short (6 to 12 frames). A scene that needs a hard, designed entrance (a flash on an impact, a wipe that matches its
// own shapes) is the reason to use them; ordinary scenes should leave transitions to the tool.

export type EdgeKind = 'wipe-left' | 'wipe-right' | 'wipe-up' | 'wipe-down' | 'iris' | 'flash' | 'dip' | 'bars';

// clip-path of the cover for a wipe. p = how much of the frame is covered (0..1). mode 'out' = the cover arrives, 'in' = it leaves.
// The kind names the direction the cover TRAVELS ('wipe-left' = it moves to the left).
const coverClip = (kind: EdgeKind, p: number, mode: 'in' | 'out'): string => {
  const rest = (1 - clamp01(p)) * 100;
  switch (kind) {
    case 'wipe-left':
      return mode === 'out' ? `inset(0 0 0 ${rest}%)` : `inset(0 ${rest}% 0 0)`;
    case 'wipe-right':
      return mode === 'out' ? `inset(0 ${rest}% 0 0)` : `inset(0 0 0 ${rest}%)`;
    case 'wipe-up':
      return mode === 'out' ? `inset(${rest}% 0 0 0)` : `inset(0 0 ${rest}% 0)`;
    default: // wipe-down
      return mode === 'out' ? `inset(0 0 ${rest}% 0)` : `inset(${rest}% 0 0 0)`;
  }
};

const Cover: React.FC<{kind: EdgeKind; p: number; mode: 'in' | 'out'; color: string}> = ({kind, p, mode, color}) => {
  const {width, height} = useSceneSize();
  if (p <= 0.001) return null;
  if (kind === 'flash' || kind === 'dip') {
    return <AbsoluteFill style={{background: color, opacity: kind === 'flash' ? Math.pow(clamp01(p), 1.6) : clamp01(p)}} />;
  }
  if (kind === 'iris') {
    const diag = Math.hypot(width, height) / 2;
    const r = (1 - clamp01(p)) * diag;
    return <AbsoluteFill style={{background: `radial-gradient(circle at 50% 50%, rgba(0,0,0,0) ${r}px, ${color} ${r + 1.5}px)`}} />;
  }
  if (kind === 'bars') {
    const n = 6;
    return (
      <AbsoluteFill style={{display: 'flex', flexDirection: 'row'}}>
        {Array.from({length: n}).map((_, i) => {
          const lp = clamp01(p * 1.7 - (i / n) * 0.7);
          return (
            <div key={i} style={{flex: 1, position: 'relative'}}>
              <div style={{position: 'absolute', left: 0, right: -1, top: 0, height: `${lp * 100}%`, background: color}} />
            </div>
          );
        })}
      </AbsoluteFill>
    );
  }
  return <AbsoluteFill style={{background: color, clipPath: coverClip(kind, p, mode)}} />;
};

// The scene opens: starts covered and clears over `frames`.
export const TransitionIn: React.FC<{kind?: EdgeKind; frames?: number; start?: number; color?: string}> = ({kind = 'wipe-right', frames = 10, start = 0, color = '#000000'}) => {
  const frame = useCurrentFrame();
  const p = 1 - progress(frame, start, start + Math.max(2, frames), kind === 'flash' ? ease.out : ease.inOut);
  return <Cover kind={kind} p={p} mode="in" color={kind === 'flash' && color === '#000000' ? '#ffffff' : color} />;
};

// The scene closes: covers the frame over the last `frames` frames (or from `start`).
export const TransitionOut: React.FC<{kind?: EdgeKind; frames?: number; start?: number; color?: string}> = ({kind = 'wipe-left', frames = 10, start, color = '#000000'}) => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const f = Math.max(2, frames);
  const from = start ?? durationInFrames - f;
  const p = progress(frame, from, from + f, ease.inOut);
  return <Cover kind={kind} p={p} mode="out" color={kind === 'flash' && color === '#000000' ? '#ffffff' : color} />;
};
