import React from 'react';
import {spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {Footage, SceneFrame, SceneProps, Still, contentBox, ease, progress, springs, withAlpha} from '@kit';

// REFERENCE SCENE 7: "title_segment"   composition: REPLACE (an intro, an outro or a part title)
// A title is an ordinary segment, written only when the user asks for one. This one is a full-frame title over a graded
// picture (a real frame of the film, or the segment's own clip), NOT over a flat colour: a small kicker line, the title
// in big type that rises in word by word, an accent rule that draws itself, and an optional subtitle.
// Shows: <Still> / <Footage> as a graded backdrop, staggered entrances, safe zones, 9:16 (everything stacks and left-aligns).
// Brief:  "composition": "replace", "assets": [{"id": "hero", "at": "00:12:31"}]   (or data.background "footage")
// Data:   {"kicker": "PART TWO", "title": "The Heist", "subtitle": "Three days earlier", "background": "still"}
// Keep it short: 2 to 4 seconds. Pair it with  "transition": "fade"  or  "cut"  on the segment. Outro: same scene, title "To be continued".

type Props = {kicker?: string; title?: string; subtitle?: string; background?: 'still' | 'footage'};

export const cost = 'medium'; // the grade on the picture is a filter

const TitleSegment: React.FC<SceneProps<Props>> = ({durationInFrames, props, theme, layout}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const p = theme.palette;
  const u = layout.u;
  const box = contentBox(layout);
  const title = (props.title ?? 'The Title').trim();
  const kicker = (props.kicker ?? '').trim();
  const subtitle = (props.subtitle ?? '').trim();
  const words = title.split(/\s+/).filter(Boolean);
  const grade = {brightness: 0.55, saturate: 0.6, contrast: 1.15};
  const size = Math.min(150 * u, (box.width / Math.max(4, Math.sqrt(title.length) * 1.1)) * 1.05) * (layout.portrait ? 1.1 : 1);
  const align = layout.portrait ? 'flex-start' : 'center';

  const kickerIn = progress(frame, 2, 16);
  const wordAt = (i: number) => 8 + i * 5;
  const lastWord = wordAt(Math.max(0, words.length - 1));
  const rule = progress(frame, lastWord + 4, lastWord + 22);
  const subIn = progress(frame, lastWord + 14, lastWord + 30);
  const out = 1 - progress(frame, durationInFrames - 8, durationInFrames - 1, ease.in); // fades the text just before the end

  return (
    <SceneFrame
      theme={theme}
      layout={layout}
      backdrop={
        <>
          {props.background === 'footage' ? (
            <Footage zoom={[1.02, 1.12]} grade={grade} tint={p.bg} tintAmount={0.3} />
          ) : (
            <Still id="hero" zoom={[1.02, 1.14]} grade={grade} tint={p.bg} tintAmount={0.3} />
          )}
          <div style={{position: 'absolute', left: 0, top: 0, right: 0, bottom: 0, background: `radial-gradient(ellipse at 50% 50%, ${withAlpha(p.bg, 0.1)} 20%, ${withAlpha(p.bg, 0.85)} 100%)`}} />
        </>
      }
      vignette={false}
    >
      <div style={{display: 'flex', flexDirection: 'column', alignItems: align, maxWidth: box.width, opacity: out}}>
        {kicker ? (
          <div
            style={{
              opacity: kickerIn,
              transform: `translateY(${(1 - ease.out(kickerIn)) * 16 * u}px)`,
              fontFamily: theme.fonts.body,
              fontSize: 34 * u,
              fontWeight: 700,
              letterSpacing: '0.28em',
              textTransform: 'uppercase',
              color: p.accent,
              marginBottom: 26 * u,
            }}
          >
            {kicker}
          </div>
        ) : null}
        <div style={{display: 'flex', flexWrap: 'wrap', justifyContent: align, columnGap: 0.28 * size, rowGap: 0.04 * size}}>
          {words.map((w, i) => {
            const t = frame - wordAt(i);
            const pop = spring({frame: t, fps, config: springs.snappy});
            return (
              <span
                key={i}
                style={{
                  display: 'inline-block',
                  fontFamily: theme.fonts.heading,
                  fontWeight: 900,
                  fontSize: size,
                  lineHeight: 1.0,
                  color: p.fg,
                  opacity: t < 0 ? 0 : Math.min(1, pop * 2.2),
                  transform: `translateY(${(1 - pop) * 60 * u}px)`,
                  textShadow: `0 ${8 * u}px ${34 * u}px ${withAlpha('#000000', 0.65)}`,
                }}
              >
                {w}
              </span>
            );
          })}
        </div>
        <div style={{marginTop: 34 * u, height: 6 * u, width: Math.min(box.width * 0.42, 420 * u) * rule, background: p.accent}} />
        {subtitle ? (
          <div
            style={{
              marginTop: 30 * u,
              opacity: subIn,
              transform: `translateY(${(1 - ease.out(subIn)) * 12 * u}px)`,
              fontFamily: theme.fonts.body,
              fontSize: 44 * u,
              fontWeight: 600,
              color: p.fg,
              textAlign: layout.portrait ? 'left' : 'center',
            }}
          >
            {subtitle}
          </div>
        ) : null}
      </div>
    </SceneFrame>
  );
};

export default TitleSegment;
