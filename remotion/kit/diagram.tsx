import React from 'react';
import {useCurrentFrame} from 'remotion';
import {useSceneSize} from './context';
import {ease, lerp, progress, clamp01} from './motion';
import {withAlpha} from './theme';
import type {Layout, Theme} from './types';

// Annotations that live ON the picture (kit version 3): a ping on a spot, an arrow, a callout pinned to it, a marker drawn round something,
// a route with a travelling dot. Positions are in PIXELS of the whole frame; get them from fractions with pt(layout, 0.62, 0.4)
// so a scene works in 16:9 and 9:16. Each component draws into a full-frame layer: place it directly inside <SceneFrame>'s
// backdrop or in a position:absolute wrapper that covers the frame (left 0, top 0, right 0, bottom 0).

export type XY = {x: number; y: number};
export type XYWH = {x: number; y: number; width: number; height: number};

// Fractions of the frame -> pixels. fx 0 = left edge, 1 = right edge.
export const pt = (layout: Layout, fx: number, fy: number): XY => ({x: layout.width * fx, y: layout.height * fy});

const Layer: React.FC<{children?: React.ReactNode}> = ({children}) => {
  const {width, height} = useSceneSize();
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      style={{position: 'absolute', left: 0, top: 0, width: '100%', height: '100%', overflow: 'visible', pointerEvents: 'none'}}
    >
      {children}
    </svg>
  );
};

// A pulsing ring and dot on a spot: "look here".
export const Ping: React.FC<{at: XY; start?: number; color: string; size?: number; rings?: number; period?: number; exit?: number}> = ({
  at,
  start = 0,
  color,
  size = 60,
  rings = 2,
  period = 36,
  exit,
}) => {
  const frame = useCurrentFrame();
  const born = progress(frame, start, start + 8, ease.back);
  const gone = exit !== undefined ? 1 - progress(frame, exit, exit + 8, ease.in) : 1;
  const vis = born * gone;
  if (vis <= 0.001) return null;
  return (
    <Layer>
      {Array.from({length: rings}).map((_, i) => {
        const ph = ((frame - start) / period + i / rings) % 1;
        const ph2 = ph < 0 ? ph + 1 : ph;
        return <circle key={i} cx={at.x} cy={at.y} r={size * (0.4 + ph2 * 1.2)} fill="none" stroke={color} strokeWidth={Math.max(2, size * 0.06)} opacity={(1 - ph2) * 0.9 * vis} />;
      })}
      <circle cx={at.x} cy={at.y} r={size * 0.2 * vis} fill={color} />
    </Layer>
  );
};

// A curved arrow from one point to another that draws itself and then shows its head. `curve` bends it (0 = straight, 0.3 = clear arc, negative = other side).
export const Arrow: React.FC<{
  from: XY;
  to: XY;
  start?: number;
  duration?: number;
  color: string;
  width?: number;
  curve?: number;
  head?: number; // arrow head size in px
  exit?: number;
}> = ({from, to, start = 0, duration = 18, color, width = 8, curve = 0.2, head = 34, exit}) => {
  const frame = useCurrentFrame();
  const p = progress(frame, start, start + duration, ease.inOut);
  const gone = exit !== undefined ? 1 - progress(frame, exit, exit + 8, ease.in) : 1;
  if (p <= 0 || gone <= 0.001) return null;
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const len = Math.hypot(dx, dy) || 1;
  const c = {x: (from.x + to.x) / 2 - (dy / len) * len * curve, y: (from.y + to.y) / 2 + (dx / len) * len * curve};
  // direction at the end of a quadratic curve = (to - control)
  const ex = to.x - c.x;
  const ey = to.y - c.y;
  const el = Math.hypot(ex, ey) || 1;
  const ux = ex / el;
  const uy = ey / el;
  const d = `M ${from.x} ${from.y} Q ${c.x} ${c.y} ${to.x} ${to.y}`;
  const hp = clamp01((p - 0.82) / 0.18);
  const back = {x: to.x - ux * head, y: to.y - uy * head};
  const left = {x: back.x - uy * head * 0.5, y: back.y + ux * head * 0.5};
  const right = {x: back.x + uy * head * 0.5, y: back.y - ux * head * 0.5};
  return (
    <Layer>
      <g opacity={gone}>
        <path d={d} pathLength={1} fill="none" stroke={color} strokeWidth={width} strokeLinecap="round" strokeDasharray={1} strokeDashoffset={1 - p} />
        <polygon points={`${to.x},${to.y} ${left.x},${left.y} ${right.x},${right.y}`} fill={color} opacity={hp} />
      </g>
    </Layer>
  );
};

// A label pinned to a point with a leader line. The side is chosen so the label stays on screen unless you set it.
export const Callout: React.FC<{
  at: XY;
  label: string;
  sub?: string; // a smaller second line
  theme: Theme;
  layout: Layout;
  start?: number;
  exit?: number;
  side?: 'auto' | 'left' | 'right' | 'up' | 'down';
  distance?: number; // px from the point to the label (default 150 * layout.u)
  size?: number; // label font px (default 44 * layout.u)
  color?: string; // accent for the line and the bar (default theme accent)
  clamp?: boolean; // keep the box inside the safe area (default true); false = place it exactly
}> = ({at, label, sub, theme, layout, start = 0, exit, side = 'auto', distance, size, color, clamp = true}) => {
  const frame = useCurrentFrame();
  const u = layout.u;
  const accent = color ?? theme.palette.accent;
  const born = progress(frame, start, start + 14, ease.out);
  const gone = exit !== undefined ? 1 - progress(frame, exit, exit + 8, ease.in) : 1;
  const vis = born * gone;
  if (vis <= 0.001) return null;
  const dist = (distance ?? 150) * u;
  const fs = (size ?? 44) * u;
  const sd =
    side !== 'auto'
      ? side
      : layout.portrait
        ? at.y > layout.height * 0.5
          ? 'up'
          : 'down'
        : at.x > layout.width * 0.55
          ? 'left'
          : 'right';
  const vec = sd === 'left' ? {x: -1, y: -0.35} : sd === 'right' ? {x: 1, y: -0.35} : sd === 'up' ? {x: 0.2, y: -1} : {x: 0.2, y: 1};
  const anchor = {x: at.x + vec.x * dist, y: at.y + vec.y * dist};
  const boxW = Math.min(layout.width * 0.46, Math.max(label.length * fs * 0.6, (sub ? sub.length * fs * 0.42 : 0)) + fs);
  if (clamp) {
    // F9: the box used to run off the frame when the point sat near an edge. Keep it inside the safe area.
    const boxH = fs * (sub ? 2.9 : 1.9);
    const lo = (v: number, min: number, max: number) => Math.max(min, Math.min(max, v));
    const sx = layout.safeSide;
    const x0 = sd === 'left' ? sx + boxW : sd === 'right' ? sx : sx + boxW / 2;
    const x1 = sd === 'left' ? layout.width - sx : sd === 'right' ? layout.width - sx - boxW : layout.width - sx - boxW / 2;
    const yAdj = sd === 'up' ? boxH : sd === 'down' ? 0 : boxH * 0.5;
    anchor.x = x1 >= x0 ? lo(anchor.x, x0, x1) : anchor.x;
    const y0 = layout.safeTop + yAdj;
    const y1 = layout.height - layout.safeBottom - (sd === 'down' ? boxH : sd === 'up' ? 0 : boxH * 0.5);
    anchor.y = y1 >= y0 ? lo(anchor.y, y0, y1) : anchor.y;
  }
  const end = {x: lerp(at.x, anchor.x, born), y: lerp(at.y, anchor.y, born)};
  const left = sd === 'left' ? anchor.x - boxW : sd === 'right' ? anchor.x : anchor.x - boxW / 2;
  const top = sd === 'down' ? anchor.y : sd === 'up' ? anchor.y - fs * (sub ? 2.9 : 1.9) : anchor.y - fs * (sub ? 1.4 : 0.9);
  return (
    <>
      <Layer>
        <circle cx={at.x} cy={at.y} r={10 * u * vis} fill={accent} />
        <line x1={at.x} y1={at.y} x2={end.x} y2={end.y} stroke={accent} strokeWidth={4 * u} strokeLinecap="round" opacity={vis} />
      </Layer>
      <div
        style={{
          position: 'absolute',
          left,
          top,
          width: boxW,
          padding: `${0.28 * fs}px ${0.5 * fs}px`,
          background: withAlpha(theme.palette.bg, 0.86),
          borderLeft: `${6 * u}px solid ${accent}`,
          borderRadius: 6 * u,
          color: theme.palette.fg,
          fontFamily: theme.fonts.heading,
          fontWeight: 800,
          fontSize: fs,
          lineHeight: 1.1,
          opacity: vis,
          transform: `translateY(${(1 - born) * 14 * u}px)`,
          boxShadow: `0 ${10 * u}px ${30 * u}px rgba(0,0,0,0.4)`,
        }}
      >
        {label}
        {sub ? <div style={{fontFamily: theme.fonts.body, fontWeight: 500, fontSize: fs * 0.62, color: theme.palette.muted, marginTop: fs * 0.12}}>{sub}</div> : null}
      </div>
    </>
  );
};

// A marker drawn round (or under) a region: 'circle' | 'box' | 'underline'. Draws itself like a pen.
export const Marker: React.FC<{
  kind?: 'circle' | 'box' | 'underline';
  rect: XYWH;
  start?: number;
  duration?: number;
  color: string;
  strokeWidth?: number;
  pad?: number; // px the marker sits outside the rect
  exit?: number;
}> = ({kind = 'circle', rect, start = 0, duration = 16, color, strokeWidth = 7, pad = 14, exit}) => {
  const frame = useCurrentFrame();
  const p = progress(frame, start, start + duration, ease.inOut);
  const gone = exit !== undefined ? 1 - progress(frame, exit, exit + 8, ease.in) : 1;
  if (p <= 0 || gone <= 0.001) return null;
  const x0 = rect.x - pad;
  const y0 = rect.y - pad;
  const x1 = rect.x + rect.width + pad;
  const y1 = rect.y + rect.height + pad;
  const cx = (x0 + x1) / 2;
  const cy = (y0 + y1) / 2;
  const rx = (x1 - x0) / 2;
  const ry = (y1 - y0) / 2;
  let d: string;
  if (kind === 'underline') {
    d = `M ${x0} ${y1} Q ${cx} ${y1 + pad * 0.8} ${x1} ${y1 - pad * 0.2}`;
  } else if (kind === 'box') {
    d = `M ${x0} ${y0} L ${x1} ${y0 + 2} L ${x1 - 3} ${y1} L ${x0 + 2} ${y1 - 2} Z`;
  } else {
    // slightly more than one turn, starting top-left, like a hand: an ellipse then a short overshoot
    const a = (deg: number) => ({x: cx + rx * 1.04 * Math.cos((deg * Math.PI) / 180), y: cy + ry * 1.04 * Math.sin((deg * Math.PI) / 180)});
    const s = a(-120);
    const m = a(60);
    const e = a(-85);
    d = `M ${s.x} ${s.y} A ${rx * 1.04} ${ry * 1.04} 0 1 1 ${m.x} ${m.y} A ${rx * 1.04} ${ry * 1.04} 0 0 1 ${e.x} ${e.y}`;
  }
  return (
    <Layer>
      <path d={d} pathLength={1} fill="none" stroke={color} strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" strokeDasharray={1} strokeDashoffset={1 - p} opacity={gone} />
    </Layer>
  );
};

// A route over the picture (a path on a map, a journey): the line draws itself and a dot travels along it.
export const RouteLine: React.FC<{
  points: XY[];
  start?: number;
  duration?: number;
  color: string;
  width?: number;
  dot?: boolean; // travelling dot (default true)
  stops?: boolean; // a small marker at every point once the line has passed it (default true)
  exit?: number;
}> = ({points, start = 0, duration = 40, color, width = 8, dot = true, stops = true, exit}) => {
  const frame = useCurrentFrame();
  const p = progress(frame, start, start + duration, ease.inOut);
  const gone = exit !== undefined ? 1 - progress(frame, exit, exit + 8, ease.in) : 1;
  if (points.length < 2 || p <= 0 || gone <= 0.001) return null;
  const seg: number[] = [];
  let total = 0;
  for (let i = 1; i < points.length; i++) {
    const l = Math.hypot(points[i].x - points[i - 1].x, points[i].y - points[i - 1].y);
    seg.push(l);
    total += l;
  }
  const target = total * p;
  let run = 0;
  let pos = points[0];
  const visible: XY[] = [points[0]];
  for (let i = 0; i < seg.length; i++) {
    if (run + seg[i] <= target) {
      run += seg[i];
      visible.push(points[i + 1]);
      pos = points[i + 1];
    } else {
      const k = seg[i] > 0 ? (target - run) / seg[i] : 0;
      pos = {x: lerp(points[i].x, points[i + 1].x, k), y: lerp(points[i].y, points[i + 1].y, k)};
      visible.push(pos);
      break;
    }
  }
  const d = visible.map((q, i) => `${i === 0 ? 'M' : 'L'} ${q.x} ${q.y}`).join(' ');
  return (
    <Layer>
      <g opacity={gone}>
        <path d={d} fill="none" stroke={color} strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" />
        {stops
          ? points.map((q, i) => {
              let at = 0;
              for (let k = 0; k < i; k++) at += seg[k];
              return at <= target ? <circle key={i} cx={q.x} cy={q.y} r={width * 1.1} fill={color} /> : null;
            })
          : null}
        {dot ? <circle cx={pos.x} cy={pos.y} r={width * 1.7} fill="#ffffff" stroke={color} strokeWidth={width * 0.6} /> : null}
      </g>
    </Layer>
  );
};

