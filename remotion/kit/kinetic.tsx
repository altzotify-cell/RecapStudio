import React from 'react';
import {spring, useCurrentFrame, useVideoConfig, random} from 'remotion';
import {ease, progress, springs, wobble} from './motion';
import {spokenIndex} from './text';
import type {Word} from './types';

// Kinetic typography helpers (kit version 3). RevealText (text.tsx) stays the basic "words pop in" tool.

// One big word that slams in with overshoot and a short shake: the one-word punch of a scene.
export const SlamWord: React.FC<{
  text: string;
  at?: number; // frame it lands (use wordStart(words, 'phrase', fallback))
  size: number; // px
  color: string;
  font?: string;
  weight?: number | string;
  from?: number; // starting scale (default 2.6)
  shake?: number; // px of shake when it lands (default 10)
  uppercase?: boolean;
  letterSpacing?: number | string;
  shadow?: string; // CSS text-shadow
  style?: React.CSSProperties;
}> = ({text, at = 0, size, color, font, weight = 900, from = 2.6, shake = 10, uppercase = true, letterSpacing, shadow, style}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = frame - at;
  if (t < -1) return null;
  const k = spring({frame: t, fps, config: springs.bouncy});
  const s = from + (1 - from) * Math.min(k, 1.15);
  const decay = Math.max(0, 1 - t / 10);
  const sx = wobble(t, 3.1, shake) * decay;
  const sy = wobble(t, 2.3, shake * 0.6, 7) * decay;
  return (
    <div
      style={{
        fontFamily: font,
        fontWeight: weight as any,
        fontSize: size,
        lineHeight: 0.95,
        color,
        textTransform: uppercase ? 'uppercase' : undefined,
        letterSpacing,
        textShadow: shadow,
        whiteSpace: 'pre',
        opacity: Math.min(1, Math.max(0, t + 1) / 2),
        transform: `translate(${sx}px, ${sy}px) scale(${s})`,
        ...style,
      }}
    >
      {text}
    </div>
  );
};

// The narration as live text: a sliding window of the words around the one being spoken, the current word big and in colour.
// The tool already draws the captions: use this as a design element (huge, off-centre, one or two words), not a second caption bar.
export const SpokenText: React.FC<{
  words: Word[];
  size: number;
  color: string;
  activeColor: string;
  dimColor?: string;
  font?: string;
  weight?: number | string;
  window?: number; // words shown at once (default 5)
  grow?: number; // scale of the active word (default 1.25)
  uppercase?: boolean;
  align?: 'left' | 'center' | 'right';
  style?: React.CSSProperties;
}> = ({words, size, color, activeColor, dimColor, font, weight = 900, window: win = 5, grow = 1.25, uppercase = true, align = 'center', style}) => {
  const frame = useCurrentFrame();
  const idx = spokenIndex(words, frame);
  if (idx < 0 || !words.length) return null;
  const first = Math.max(0, Math.min(idx - Math.floor(win / 2), words.length - win));
  const shown = words.slice(first, first + win);
  return (
    <div
      style={{
        fontFamily: font,
        fontWeight: weight as any,
        fontSize: size,
        lineHeight: 1.1,
        textAlign: align,
        textTransform: uppercase ? 'uppercase' : undefined,
        display: 'flex',
        flexWrap: 'wrap',
        justifyContent: align === 'left' ? 'flex-start' : align === 'right' ? 'flex-end' : 'center',
        alignItems: 'baseline',
        columnGap: size * 0.28,
        ...style,
      }}
    >
      {shown.map((w, i) => {
        const gi = first + i;
        const active = gi === idx;
        const k = active ? progress(frame, w.startFrame, w.startFrame + 5, ease.back) : 1;
        return (
          <span
            key={gi}
            style={{
              display: 'inline-block',
              color: active ? activeColor : gi < idx ? color : dimColor ?? color,
              opacity: gi > idx ? 0.35 : 1,
              transform: `scale(${active ? 1 + (grow - 1) * Math.min(1, k) : 1})`,
              transformOrigin: 'center bottom',
              whiteSpace: 'pre',
            }}
          >
            {w.word}
          </span>
        );
      })}
    </div>
  );
};

// Typewriter: characters appear one by one with a blinking caret. Deterministic (no timers).
export const TypeOn: React.FC<{
  text: string;
  start?: number;
  framesPerChar?: number; // default 2
  size: number;
  color: string;
  font?: string;
  weight?: number | string;
  caret?: string; // caret colour (default: the text colour); '' = no caret
  align?: 'left' | 'center' | 'right';
  style?: React.CSSProperties;
}> = ({text, start = 0, framesPerChar = 2, size, color, font, weight = 700, caret, align = 'left', style}) => {
  const frame = useCurrentFrame();
  const n = Math.max(0, Math.min(text.length, Math.floor((frame - start) / Math.max(0.5, framesPerChar))));
  if (frame < start) return null;
  const done = n >= text.length;
  const blink = Math.floor(frame / 12) % 2 === 0;
  const showCaret = caret !== '' && (!done || blink);
  return (
    <div style={{fontFamily: font, fontWeight: weight as any, fontSize: size, color, textAlign: align, whiteSpace: 'pre-wrap', lineHeight: 1.2, ...style}}>
      {text.slice(0, n)}
      {showCaret ? <span style={{display: 'inline-block', width: size * 0.09, height: size * 0.95, marginLeft: size * 0.06, background: caret ?? color, verticalAlign: 'text-bottom'}} /> : null}
    </div>
  );
};

export type StackLine = {text: string; size?: number; color?: string; weight?: number | string; at?: number};

// Stacked lines of different size: the first line is the biggest by default. Each enters differently
// (left, right, up, scale) so the block never moves "all from the same side". `at` per line (e.g. wordStart) overrides the rhythm.
export const StackedWords: React.FC<{
  lines: StackLine[];
  size: number; // px of the biggest line
  color: string;
  font?: string;
  start?: number;
  step?: number; // frames between lines
  align?: 'left' | 'center' | 'right';
  gap?: number;
  uppercase?: boolean;
  seed?: string;
  style?: React.CSSProperties;
}> = ({lines, size, color, font, start = 0, step = 8, align = 'left', gap = 0.06, uppercase = true, seed = 'stack', style}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dirs = ['left', 'right', 'up', 'scale'] as const;
  return (
    <div style={{display: 'flex', flexDirection: 'column', alignItems: align === 'left' ? 'flex-start' : align === 'right' ? 'flex-end' : 'center', rowGap: size * gap, ...style}}>
      {lines.map((ln, i) => {
        const sz = ln.size ?? size * Math.max(0.3, 1 - i * 0.28);
        const at = ln.at ?? start + i * step;
        const k = spring({frame: frame - at, fps, config: springs.snappy});
        const dir = dirs[Math.floor(random(`${seed}-${i}`) * 4 + i) % 4];
        const off = (1 - k) * sz * 1.4;
        const tf =
          dir === 'left' ? `translateX(${-off}px)` : dir === 'right' ? `translateX(${off}px)` : dir === 'up' ? `translateY(${off * 0.6}px)` : `scale(${0.6 + 0.4 * k})`;
        return (
          <div
            key={i}
            style={{
              fontFamily: font,
              fontWeight: (ln.weight ?? 900) as any,
              fontSize: sz,
              lineHeight: 0.98,
              color: ln.color ?? color,
              textTransform: uppercase ? 'uppercase' : undefined,
              whiteSpace: 'pre',
              opacity: Math.min(1, Math.max(0, k * 1.5)),
              transform: tf,
              transformOrigin: align === 'right' ? 'right center' : align === 'center' ? 'center' : 'left center',
            }}
          >
            {ln.text}
          </div>
        );
      })}
    </div>
  );
};
