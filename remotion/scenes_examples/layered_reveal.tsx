import React from 'react';
import {
  CutOut,
  MaskReveal,
  ParallaxLayer,
  SceneFrame,
  SceneProps,
  StackedWords,
  Still,
  TransitionIn,
  contentBox,
  wordStart,
  withAlpha,
} from '@kit';

// REFERENCE SCENE 5: "layered_reveal"   composition: REPLACE, three depth layers
// A real frame of the film (the still "hero") sits far back under a grade; a cut-out of the subject (a transparent PNG, asset "subject")
// floats in the middle layer and drifts faster; stacked words of different size slam in on the front layer. The still is revealed with a
// diagonal mask and the scene opens with a short wipe it draws itself.
// Shows: ParallaxLayer (depth), MaskReveal, CutOut (sticker outline), StackedWords, TransitionIn.
// Brief:  "composition": "replace", "assets": [{"id": "hero", "at": "00:12:31"}, {"id": "subject", "image": "villain.png"}]
// Data:   {"lines": ["He", "never", "came back"], "syncWord": "never"}

type Props = {lines?: string[]; syncWord?: string};

export const cost = 'medium'; // grades, a drop-shadow on the cut-out

const LayeredReveal: React.FC<SceneProps<Props>> = ({durationInFrames, props, theme, words, layout, assets}) => {
  const p = theme.palette;
  const u = layout.u;
  const box = contentBox(layout);
  const lines = (props.lines ?? ['He', 'never', 'came back']).slice(0, 4);
  const t0 = wordStart(words, props.syncWord ?? '', 14);
  const hasSubject = assets.subject?.ok === true;
  const subjectW = (layout.portrait ? 0.78 : 0.34) * layout.width;

  return (
    <SceneFrame
      theme={theme}
      layout={layout}
      vignette={false}
      backdrop={
        <>
          <MaskReveal kind="diagonal" start={2} duration={20}>
            <ParallaxLayer depth={0.2} dir={[-1, 0]}>
              <Still id="hero" zoom={[1.04, 1.14]} grade={{brightness: 0.55, saturate: 0.6, contrast: 1.15}} tint={p.bg} tintAmount={0.3} />
            </ParallaxLayer>
          </MaskReveal>
          <div style={{position: 'absolute', inset: 0, background: `linear-gradient(90deg, ${withAlpha(p.bg, 0.85)} 0%, ${withAlpha(p.bg, 0)} 65%)`}} />
          {hasSubject ? (
            <ParallaxLayer depth={0.75} dir={[-1, 0.2]}>
              <CutOut
                id="subject"
                outline={p.accent}
                outlineWidth={5 * u}
                float={8 * u}
                start={10}
                style={{right: layout.safeSide, bottom: layout.captionBottom, width: subjectW, height: layout.height * (layout.portrait ? 0.5 : 0.82)}}
              />
            </ParallaxLayer>
          ) : null}
        </>
      }
    >
      <div style={{position: 'absolute', left: 0, top: 0, width: box.width, height: box.height, display: 'flex', alignItems: layout.portrait ? 'flex-start' : 'center'}}>
        <StackedWords lines={lines.map((text, i) => ({text, at: t0 + i * 9, color: i === lines.length - 1 ? p.accent : p.fg}))} size={(layout.portrait ? 170 : 210) * u} color={p.fg} font={theme.fonts.heading} />
      </div>
      <TransitionIn kind="wipe-right" frames={9} color={p.bg} />
    </SceneFrame>
  );
};

export default LayeredReveal;
