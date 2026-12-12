import React from 'react';
import {
  CameraFn,
  PipFrame,
  SceneFrame,
  SceneProps,
  SlamWord,
  Still,
  Callout,
  camMoves,
  combineCamera,
  pipRect,
  pt,
  wordStart,
  withAlpha,
} from '@kit';

// REFERENCE SCENE 4: "pip_commentary"   composition: OVERLAY + picture-in-picture
// The film keeps playing and drifts; a second picture (a still the script asked for, here "ref") slides in as a window with a label
// ("BEFORE"), and a callout pins a remark to the main picture. A word slams in on the key beat while the camera punches in.
// Shows: PipFrame + pipRect (16:9 window at the side, 9:16 window on top), camMoves + combineCamera, Callout + pt, SlamWord.
// Brief:  "composition": "overlay", "assets": [{"id": "ref", "at": "00:04:10"}]
// Data:   {"label": "BEFORE", "word": "BETRAYED", "note": "The deal is already broken", "syncWord": "betrayed", "target": [0.34, 0.45]}

type Props = {label?: string; word?: string; note?: string; syncWord?: string; target?: [number, number]};

export const cost = 'medium'; // a second picture with a grade, a shadow and a grade on the camera

export const camera: CameraFn = ({frame, durationInFrames, words, props}) => {
  const beat = wordStart(words, props.syncWord ?? '', Math.round(durationInFrames * 0.45));
  return combineCamera(
    camMoves.dolly(frame, durationInFrames, {amount: 0.07, dir: 'left'}),
    camMoves.punchIn(frame, beat, {amount: 0.05, hold: 0.6}),
    camMoves.mood(frame, beat, {grade: 'night', dim: 0.18})
  );
};

const PipCommentary: React.FC<SceneProps<Props>> = ({durationInFrames, props, theme, words, layout}) => {
  const p = theme.palette;
  const u = layout.u;
  const beat = wordStart(words, props.syncWord ?? '', Math.round(durationInFrames * 0.45));
  const target = pt(layout, props.target?.[0] ?? 0.34, props.target?.[1] ?? (layout.portrait ? 0.62 : 0.45));
  const rect = pipRect(layout, {side: 'right', size: 0.36});

  return (
    <SceneFrame theme={theme} layout={layout} scrim={0.2}>
      <PipFrame rect={rect} start={Math.max(4, beat - 30)} shape="rounded" radius={26 * u} borderColor={p.accent} borderWidth={5 * u} tilt={layout.portrait ? 0 : -2} float={6 * u} label={props.label ?? 'BEFORE'} labelBg={p.accent} labelColor={p.bg} labelFont={theme.fonts.heading}>
          <Still id="ref" zoom={[1.02, 1.1]} grade="faded" />
        </PipFrame>
      <Callout at={target} label={props.note ?? 'The deal is already broken'} theme={theme} layout={layout} start={beat + 6} side={layout.portrait ? 'down' : 'left'} />
      <div style={{position: 'absolute', left: layout.safeSide, bottom: layout.captionBottom + 190 * u}}>
        <SlamWord
          text={props.word ?? 'Betrayed'}
          at={beat}
          size={(layout.portrait ? 150 : 200) * u}
          color={p.fg}
          font={theme.fonts.heading}
          shadow={`0 ${8 * u}px ${36 * u}px ${withAlpha('#000000', 0.6)}`}
        />
      </div>
    </SceneFrame>
  );
};

export default PipCommentary;
