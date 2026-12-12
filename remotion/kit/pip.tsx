import React from 'react';
import {spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {useSceneSize} from './context';
import {Footage} from './Footage';
import {contentBox} from './SceneFrame';
import {ease, progress, springs} from './motion';
import type {Layout} from './types';

// Picture-in-picture (kit version 3): a window with the footage (or a still) that enters, floats and leaves, beside a graphic.
// Place it with pipRect(layout, ...) so it works in 16:9 and 9:16, then:
//
//   <PipFrame rect={pipRect(layout, {side: 'right'})} start={10} shape="rounded" label="BEFORE">
//     <Still id="ref" grade="faded" />
//   </PipFrame>
//
// With no children it shows the segment's own clip (<Footage />): in `inset` that is the usual "window with the film in it".
// In `overlay` the clip is already underneath, so give it a <Still> or a differently graded / zoomed <Footage> instead.

export type Rect = {left: number; top: number; width: number; height: number};
export type PipSide = 'left' | 'right' | 'top' | 'bottom' | 'center';

// Where a window goes. 16:9: at the left / right / top / bottom of the safe box, `size` = its share of the box width.
// 9:16: left / right / top all become "top of the box, nearly full width", bottom stays at the bottom (the stack the style guide asks for).
export const pipRect = (
  layout: Layout,
  o?: {side?: PipSide; size?: number; aspect?: number; margin?: number}
): Rect => {
  const box = contentBox(layout);
  const side = o?.side ?? 'right';
  const aspect = o?.aspect ?? 16 / 9;
  const margin = (o?.margin ?? 0) * layout.u;
  if (layout.portrait) {
    const w = box.width * Math.min(1, (o?.size ?? 0.9) + (side === 'center' ? 0 : 0.1));
    const h = w / aspect;
    const left = box.left + (box.width - w) / 2;
    const top = side === 'bottom' ? box.bottom - h - margin : side === 'center' ? box.top + (box.height - h) / 2 : box.top + margin;
    return {left, top, width: w, height: h};
  }
  const w = box.width * (o?.size ?? 0.4);
  const h = w / aspect;
  const left = side === 'left' ? box.left + margin : side === 'right' ? box.right - w - margin : box.left + (box.width - w) / 2;
  const top = side === 'top' ? box.top + margin : side === 'bottom' ? box.bottom - h - margin : box.top + (box.height - h) / 2;
  return {left, top, width: w, height: h};
};

export const PipFrame: React.FC<{
  rect: Rect;
  start?: number; // frame it starts to appear
  end?: number; // frame it starts to leave (default: 14 frames before the end of the scene; use a big number to never leave)
  enter?: 'pop' | 'slide' | 'wipe' | 'drop';
  from?: 'left' | 'right' | 'top' | 'bottom'; // direction a 'slide' comes from (default: the nearest edge)
  shape?: 'rect' | 'rounded' | 'circle' | 'slant';
  radius?: number; // px for 'rounded'
  borderColor?: string;
  borderWidth?: number;
  shadow?: boolean; // default true
  tilt?: number; // degrees, e.g. -3
  float?: number; // px of slow up-and-down drift (default 0)
  label?: string; // small caption chip on the window
  labelColor?: string;
  labelBg?: string;
  labelFont?: string;
  children?: React.ReactNode;
}> = ({
  rect,
  start = 0,
  end,
  enter = 'pop',
  from,
  shape = 'rounded',
  radius = 26,
  borderColor,
  borderWidth = 0,
  shadow = true,
  tilt = 0,
  float = 0,
  label,
  labelColor = '#0b0d14',
  labelBg = '#ffd23f',
  labelFont,
  children,
}) => {
  const frame = useCurrentFrame();
  const {fps, durationInFrames} = useVideoConfig();
  const {width, height} = useSceneSize();
  const leaveAt = end ?? durationInFrames - 14;
  const inP = spring({frame: frame - start, fps, config: enter === 'wipe' ? springs.soft : springs.snappy});
  const outP = progress(frame, leaveAt, leaveAt + 10, ease.in);
  const v = Math.max(0, Math.min(1.2, inP)) * (1 - outP);
  if (v <= 0.001) return null;

  // the edge a slide comes from: the nearest one unless told
  const cx = rect.left + rect.width / 2;
  const cy = rect.top + rect.height / 2;
  const side = from ?? (Math.abs(cx - width / 2) / width > Math.abs(cy - height / 2) / height ? (cx < width / 2 ? 'left' : 'right') : cy < height / 2 ? 'top' : 'bottom');
  const dist = (1 - v) * 1.1;
  let tx = 0;
  let ty = 0;
  let scale = 1;
  let rot = tilt;
  let clip: string | undefined;
  if (enter === 'pop') scale = 0.78 + 0.22 * v;
  else if (enter === 'slide') {
    tx = side === 'left' ? -dist * (rect.left + rect.width) : side === 'right' ? dist * (width - rect.left) : 0;
    ty = side === 'top' ? -dist * (rect.top + rect.height) : side === 'bottom' ? dist * (height - rect.top) : 0;
  } else if (enter === 'drop') {
    ty = -(1 - v) * rect.height * 0.6;
    rot = tilt + (1 - v) * -8;
  } else clip = `inset(0 ${Math.max(0, (1 - v) * 100)}% 0 0)`;
  ty += float ? Math.sin(((frame - start) / 70) * Math.PI * 2) * float : 0;

  const radiusCss = shape === 'circle' ? '50%' : shape === 'rounded' ? radius : 0;
  const slant = shape === 'slant';
  const outerFilter = slant && shadow ? 'drop-shadow(0 18px 28px rgba(0,0,0,0.5))' : undefined;
  return (
    <div
      style={{
        position: 'absolute',
        left: rect.left,
        top: rect.top,
        width: rect.width,
        height: rect.height,
        opacity: Math.min(1, v * 1.5),
        transform: `translate(${tx}px, ${ty}px) rotate(${rot}deg) scale(${scale})`,
        transformOrigin: 'center center',
        filter: outerFilter,
        boxShadow: !slant && shadow ? '0 18px 44px rgba(0,0,0,0.5)' : undefined,
        borderRadius: radiusCss,
      }}
    >
      <div
        style={{
          position: 'absolute',
          inset: 0,
          overflow: 'hidden',
          borderRadius: radiusCss,
          clipPath: slant ? 'polygon(9% 0, 100% 0, 91% 100%, 0 100%)' : clip,
          background: '#0b0e13',
        }}
      >
        {children ?? <Footage />}
        {borderWidth > 0 && !slant ? (
          <div style={{position: 'absolute', inset: 0, borderRadius: radiusCss, boxShadow: `inset 0 0 0 ${borderWidth}px ${borderColor ?? '#ffffff'}`}} />
        ) : null}
      </div>
      {label ? (
        <div
          style={{
            position: 'absolute',
            left: slant ? '12%' : 14,
            top: 14,
            padding: '6px 14px',
            borderRadius: 8,
            background: labelBg,
            color: labelColor,
            fontFamily: labelFont,
            fontWeight: 800,
            fontSize: Math.max(18, Math.round(rect.width * 0.045)),
            letterSpacing: '0.08em',
            textTransform: 'uppercase',
            opacity: Math.min(1, Math.max(0, (v - 0.5) * 3)),
          }}
        >
          {label}
        </div>
      ) : null}
    </div>
  );
};
