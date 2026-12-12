import React from 'react';
import {interpolate, useCurrentFrame} from 'remotion';
import {
  AnimatedCounter,
  CameraFn,
  RevealText,
  RingChart,
  SceneFrame,
  SceneProps,
  contentBox,
  ease,
  progress,
  useEntrance,
  wordStart,
  withAlpha,
} from '@kit';

// REFERENCE SCENE 1: "stat_ring"   composition: OVERLAY
// A number lands ON the picture: no card, no background. The footage keeps playing underneath, pushes in slowly and
// drains of colour at the moment the number lands (that is the `camera` export). The number is huge and sits off-centre;
// a thin ring gauge fills beside it.
// Shows: composition 'overlay' + `camera`, SceneFrame as a scrim only, scale contrast, useEntrance, wordStart (narration sync).
// Brief:  "composition": "overlay"   Data:  {"value": 70, "label": "of players disagreed", "unit": "%", "syncWord": "seventy"}

type Props = {value?: number; label?: string; unit?: string; syncWord?: string};

export const cost = 'medium'; // the grade on the footage is a filter

// when the number starts counting and how long it takes: shared by the scene and the camera
const timing = (durationInFrames: number, words: SceneProps['words'], syncWord?: string) => {
  const t0 = syncWord ? wordStart(words, syncWord, 8) : 8;
  const dur = Math.max(18, Math.min(40, durationInFrames - t0 - 30));
  return {t0, dur, landAt: t0 + dur};
};

// The footage under the scene: a slow push-in, and when the number lands the picture darkens and loses colour.
export const camera: CameraFn = ({frame, durationInFrames, words, props}) => {
  const {landAt} = timing(durationInFrames, words, props.syncWord);
  const push = progress(frame, 0, durationInFrames, ease.inOut);
  const land = progress(frame, landAt - 6, landAt + 8, ease.out);
  return {
    zoom: 1 + 0.1 * push,
    panX: -0.012 * push,
    grade: {saturate: 1 - 0.55 * land, contrast: 1 + 0.12 * land},
    dim: 0.12 + 0.28 * land,
  };
};

const StatRing: React.FC<SceneProps<Props>> = ({durationInFrames, props, theme, words, layout}) => {
  const frame = useCurrentFrame();
  const p = theme.palette;
  const u = layout.u;
  const box = contentBox(layout);
  const value = typeof props.value === 'number' ? props.value : 70;
  const unit = props.unit ?? '%';
  const label = props.label ?? 'of the audience';
  const {t0, dur, landAt} = timing(durationInFrames, words, props.syncWord);

  const enter = useEntrance(Math.max(0, t0 - 6), 'snappy'); // the number slams in
  const land = progress(frame, landAt - 2, landAt + 12, ease.out);
  const pulse = 1 + 0.05 * Math.sin(land * Math.PI);
  const big = (layout.portrait ? 300 : 380) * u;
  const ring = (layout.portrait ? 300 : 360) * u;
  const barIn = progress(frame, landAt - 4, landAt + 18);
  const fade = interpolate(frame, [durationInFrames - 8, durationInFrames], [1, 0.0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});

  return (
    <SceneFrame theme={theme} layout={layout} scrim={0.15} align="top">
      <div
        style={{
          position: 'absolute',
          left: 0,
          top: 0,
          width: box.width,
          height: box.height,
          display: 'flex',
          flexDirection: layout.portrait ? 'column' : 'row',
          alignItems: layout.portrait ? 'flex-start' : 'center',
          justifyContent: layout.portrait ? 'flex-end' : 'flex-start',
          gap: (layout.portrait ? 36 : 90) * u,
          opacity: 0.35 + 0.65 * fade,
        }}
      >
        <div style={{transform: `scale(${(1.35 - 0.35 * enter) * pulse})`, transformOrigin: 'left bottom', opacity: Math.min(1, enter * 1.6)}}>
          <div style={{display: 'flex', alignItems: 'flex-start', fontFamily: theme.fonts.heading, lineHeight: 0.9, color: p.fg}}>
            <AnimatedCounter
              to={value}
              start={t0}
              duration={dur}
              style={{fontSize: big, fontWeight: 900, textShadow: `0 ${8 * u}px ${40 * u}px ${withAlpha('#000000', 0.55)}`}}
            />
            <span style={{fontSize: big * 0.42, fontWeight: 900, color: p.accent, marginLeft: 8 * u, marginTop: big * 0.06}}>{unit}</span>
          </div>
          <div style={{height: 8 * u, width: 360 * u * barIn, background: p.accent, margin: `${22 * u}px 0 ${18 * u}px`, borderRadius: 4 * u}} />
          <RevealText
            text={label}
            start={landAt - 4}
            step={3}
            size={48 * u}
            color={p.fg}
            font={theme.fonts.body}
            weight={700}
            uppercase
            letterSpacing={0.08 * 48 * u}
            align="left"
          />
        </div>
        <RingChart value={value} size={ring} stroke={9 * u} start={t0} duration={dur} color={p.accent} trackColor={withAlpha(p.fg, 0.22)} glow={false} />
      </div>
    </SceneFrame>
  );
};

export default StatRing;
