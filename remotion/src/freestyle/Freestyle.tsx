import React from 'react';
import {AbsoluteFill, interpolate, OffthreadVideo, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {ease} from '../../kit/motion';
import {bubbleRect, Corner, faceCover, FULL, Rect, Region, regionAt, speaking, splitRects, zoomTransform} from './geometry';

// G1 Freestyle (gameplan section 37): layouts for a facecam + a screen recording. The segment's own picture (seg.video) is the
// FACECAM with your original voice (seg.audio plays as usual); seg.freestyle.screen is the screen recording, already cut,
// sped up / held and fitted to this segment's length by the engine. Nothing here touches the sound.

export type FreestyleSpec = {
  layout: 'screen_face' | 'screen_zoom' | 'split' | 'face_only';
  screen: string; // relative to remotion_public/
  shape: 'circle' | 'rounded' | 'box';
  corner: Corner;
  bubble: number;
  border: boolean;
  faceX: number; // 0..1: the centre of the facecam crop (found by the subject finder, or set by hand)
  hideSilent: boolean;
  highlight: boolean;
  t0: number; // frames between the start of the layout item and the start of this segment
  itemFrames: number; // length of the whole layout item (animations follow the item, not the segment)
  zoom?: Region | null;
  zoomTo?: Region | null;
  clicks?: {x: number; y: number; frame: number}[];
};

type W = {startFrame: number; endFrame: number};

const Screen: React.FC<{src: string; box: Rect}> = ({src, box}) => (
  <div style={{position: 'absolute', left: box.left, top: box.top, width: box.width, height: box.height, overflow: 'hidden', background: '#05070b'}}>
    <OffthreadVideo src={staticFile(src)} muted style={{width: '100%', height: '100%', objectFit: 'cover'}} />
  </div>
);

export const FaceVideo: React.FC<{video: string; box: {width: number; height: number}; faceX: number}> = ({video, box, faceX}) => {
  const {width, height} = useVideoConfig();
  const c = faceCover(box, width, height, faceX);
  return <OffthreadVideo src={staticFile(video)} muted style={{position: 'absolute', left: c.left, top: c.top, width: c.width, height: c.height, maxWidth: 'none'}} />;
};

// The face in a bubble: pops in at the start of its layout item, leaves at the end; optional "hide when not speaking".
export const FaceBubble: React.FC<{video: string; spec: FreestyleSpec; words: W[]; accent: string}> = ({video, spec, words, accent}) => {
  const f = useCurrentFrame();
  const {width, height, fps} = useVideoConfig();
  const rect = bubbleRect(width, height, spec.corner, spec.bubble, spec.shape);
  const itemF = spec.t0 + f;
  const inP = interpolate(itemF, [0, Math.round(fps * 0.5)], [0, 1], {extrapolateRight: 'clamp', easing: ease.back});
  const outP = interpolate(itemF, [spec.itemFrames - Math.round(fps * 0.4), spec.itemFrames], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: ease.in});
  const hide = spec.hideSilent && !speaking(words, f, Math.round(fps * 0.35)) ? 0.0 : 1;
  const v = Math.max(0, inP) * (1 - outP) * hide;
  if (v <= 0.001) return null;
  const radius = spec.shape === 'circle' ? '50%' : spec.shape === 'rounded' ? Math.round(rect.width * 0.14) : 6;
  return (
    <div style={{position: 'absolute', left: rect.left, top: rect.top, width: rect.width, height: rect.height, opacity: Math.min(1, v * 1.4), transform: `scale(${0.7 + 0.3 * Math.min(1, v)})`, transformOrigin: 'center', borderRadius: radius, boxShadow: '0 14px 40px rgba(0,0,0,0.55)', background: '#0b0e13'}}>
      <div style={{position: 'absolute', inset: 0, overflow: 'hidden', borderRadius: radius}}>
        <FaceVideo video={video} box={rect} faceX={spec.faceX} />
      </div>
      {spec.border ? <div style={{position: 'absolute', inset: 0, borderRadius: radius, boxShadow: `inset 0 0 0 ${Math.max(3, Math.round(rect.width * 0.02))}px ${accent}`}} /> : null}
    </div>
  );
};

// The screen recording, optionally zoomed into a region, with a highlight box and click ripples drawn ON the screen (so they scale with it).
export const ScreenZoom: React.FC<{spec: FreestyleSpec}> = ({spec}) => {
  const f = useCurrentFrame();
  const {width: W, height: H, fps} = useVideoConfig();
  const itemF = spec.t0 + f;
  const hold = spec.highlight && spec.zoom ? Math.round(fps * 0.45) : 0;
  const r = regionAt(itemF, spec.itemFrames, spec.zoom, spec.zoomTo, hold, Math.round(fps * 0.7), Math.round(fps * 0.5), ease.inOut);
  const z = zoomTransform(r, W, H);
  const box = spec.zoom ?? FULL;
  const boxIn = spec.highlight && spec.zoom ? Math.min(1, itemF / (fps * 0.2)) * (1 - Math.min(1, Math.max(0, (itemF - hold) / (fps * 0.4)))) : 0;
  return (
    <AbsoluteFill style={{background: '#05070b', overflow: 'hidden'}}>
      <div style={{position: 'absolute', left: 0, top: 0, width: W, height: H, transformOrigin: '0 0', transform: `translate(${z.tx}px, ${z.ty}px) scale(${z.scale})`}}>
        <OffthreadVideo src={staticFile(spec.screen)} muted style={{width: '100%', height: '100%', objectFit: 'cover'}} />
        {boxIn > 0.01 ? <div style={{position: 'absolute', left: box.x * W, top: box.y * H, width: box.w * W, height: box.h * H, borderRadius: 10, boxShadow: '0 0 0 4px #ffd23f, 0 0 0 9999px rgba(0,0,0,0.35)', opacity: boxIn}} /> : null}
        {(spec.clicks ?? []).map((c, i) => {
          const k = (itemF - c.frame) / (fps * 0.6);
          if (k < 0 || k > 1) return null;
          const d = 30 + 90 * ease.out(k);
          return <div key={i} style={{position: 'absolute', left: c.x * W - d / 2, top: c.y * H - d / 2, width: d, height: d, borderRadius: '50%', border: `${Math.max(2, 6 * (1 - k))}px solid #ffd23f`, opacity: 1 - k}} />;
        })}
      </div>
    </AbsoluteFill>
  );
};

export const FreestyleStage: React.FC<{video: string; spec: FreestyleSpec; words: W[]; accent: string}> = ({video, spec, words, accent}) => {
  const {width, height} = useVideoConfig();
  if (spec.layout === 'split') {
    const s = splitRects(width, height);
    return (
      <AbsoluteFill style={{background: '#0b0e13'}}>
        <Screen src={spec.screen} box={s.screen} />
        <div style={{position: 'absolute', left: s.face.left, top: s.face.top, width: s.face.width, height: s.face.height, overflow: 'hidden', background: '#0b0e13'}}>
          <FaceVideo video={video} box={s.face} faceX={spec.faceX} />
        </div>
      </AbsoluteFill>
    );
  }
  return (
    <AbsoluteFill>
      <ScreenZoom spec={spec} />
      <FaceBubble video={video} spec={spec} words={words} accent={accent} />
    </AbsoluteFill>
  );
};
