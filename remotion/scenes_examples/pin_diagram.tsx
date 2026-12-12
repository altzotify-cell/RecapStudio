import React from 'react';
import {
  Arrow,
  Callout,
  CameraFn,
  Marker,
  Ping,
  RouteLine,
  SceneFrame,
  SceneProps,
  TransitionOut,
  camMoves,
  combineCamera,
  pt,
  wordStart,
} from '@kit';

// REFERENCE SCENE 6: "pin_diagram"   composition: OVERLAY with annotations
// Graphics that explain the shot instead of covering it: a ping on the spot, a marker drawn round a detail, an arrow to a callout,
// and a route with a travelling dot between two places. Each annotation appears when its word is spoken (fallback: an even rhythm).
// Shows: pt (fractions of the frame, so 16:9 and 9:16 both work), Ping, Marker, Arrow, Callout, RouteLine, camMoves, TransitionOut.
// Brief:  "composition": "overlay"
// Data:   {"spots": [{"x": 0.3, "y": 0.55, "label": "The vault", "word": "vault"}, {"x": 0.7, "y": 0.35, "label": "The roof", "word": "roof"}]}

type Spot = {x?: number; y?: number; label?: string; sub?: string; word?: string};
type Props = {spots?: Spot[]};

export const cost = 'low';

export const camera: CameraFn = ({frame, durationInFrames}) =>
  combineCamera(camMoves.pushIn(frame, durationInFrames, {amount: 0.06}), {grade: 'cold', dim: 0.12});

const PinDiagram: React.FC<SceneProps<Props>> = ({durationInFrames, props, theme, words, layout}) => {
  const p = theme.palette;
  const u = layout.u;
  const spots = (props.spots ?? [{x: 0.3, y: 0.55, label: 'The vault', word: 'vault'}, {x: 0.7, y: 0.35, label: 'The roof', word: 'roof'}]).slice(0, 3);
  const starts = spots.map((s, i) => wordStart(words, s.word ?? '', 12 + i * Math.round(durationInFrames * 0.28)));
  const pts = spots.map((s) => pt(layout, s.x ?? 0.5, s.y ?? 0.5));
  const last = starts[starts.length - 1] ?? 12;

  return (
    <SceneFrame theme={theme} layout={layout} scrim={0.1}>
      <div style={{position: 'absolute', left: 0, top: 0, right: 0, bottom: 0}}>
        {spots.map((s, i) => (
          <React.Fragment key={i}>
            <Ping at={pts[i]} start={starts[i]} color={p.accent} size={54 * u} />
            {i === 0 ? <Marker kind="circle" rect={{x: pts[i].x - 90 * u, y: pts[i].y - 60 * u, width: 180 * u, height: 120 * u}} start={starts[i] + 4} color={p.accent2} strokeWidth={7 * u} /> : null}
            <Callout at={pts[i]} label={s.label ?? 'Here'} sub={s.sub} theme={theme} layout={layout} start={starts[i] + 8} color={i % 2 ? p.accent2 : p.accent} />
          </React.Fragment>
        ))}
        {pts.length > 1 ? <Arrow from={{x: pts[0].x, y: pts[0].y + 70 * u}} to={{x: pts[1].x, y: pts[1].y + 70 * u}} start={last + 10} color={p.fg} width={7 * u} curve={0.25} /> : null}
        {pts.length > 2 ? <RouteLine points={pts} start={last + 14} duration={Math.max(20, durationInFrames - last - 40)} color={p.accent} width={7 * u} /> : null}
      </div>
      <TransitionOut kind="flash" frames={6} />
    </SceneFrame>
  );
};

export default PinDiagram;
