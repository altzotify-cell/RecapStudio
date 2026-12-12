import React from 'react';
import {spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {SceneFrame, SceneProps, Still, contentBox, ease, findWords, normWord, progress, springs, wobble, withAlpha} from '@kit';

// REFERENCE SCENE 3: "quote_moment"   composition: REPLACE, with a named still
// Kinetic typography: every word of the quote slams in at the moment the narrator says it (words that are not found in
// the narration fall back to an even rhythm). Key words are bigger and in the accent colour and shake as they land.
// Behind it, a still from the film (<Still id="hero" />) pushes in slowly under a dark grade. Without that asset the
// scene still works: <Still> draws a plain dark gradient.
// Shows: <Still> + assets, per-word timing with findWords, size contrast, a deterministic shake (wobble), composition 'replace'.
// Brief:  "composition": "replace", "assets": [{"id": "hero", "at": "00:12:31"}]
// Data:   {"quote": "Every man dies. Not every man really lives.", "author": "Braveheart", "highlight": ["lives"]}

type Props = {quote?: string; author?: string; highlight?: string[]};

export const cost = 'medium'; // the grade on the still is a filter

const QuoteMoment: React.FC<SceneProps<Props>> = ({durationInFrames, props, theme, words, layout}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const p = theme.palette;
  const u = layout.u;
  const box = contentBox(layout);
  const quote = props.quote ?? 'The best stories are the ones that refuse to stay quiet.';
  const author = props.author ?? '';
  const key = new Set((props.highlight ?? []).map(normWord));
  const tokens = quote.split(/\s+/).filter(Boolean);

  // start frame of every word: when it is spoken, else an even rhythm
  const step = Math.max(3, Math.min(9, Math.floor((durationInFrames * 0.6) / Math.max(1, tokens.length))));
  const starts: number[] = [];
  let cursor = 0;
  tokens.forEach((tok, i) => {
    const hit = findWords(words, tok, cursor);
    const t = hit ? hit.start : 10 + i * step;
    if (hit) cursor = hit.index + 1;
    starts.push(Math.max(i ? starts[i - 1] + 1 : 0, t));
  });
  const lastStart = starts[starts.length - 1] ?? 0;
  const authorIn = progress(frame, lastStart + 10, lastStart + 28);

  const base = Math.min(104 * u, (box.width / Math.max(6, Math.sqrt(quote.length) * 1.25)) * 1.05) * (layout.portrait ? 1.12 : 1);

  return (
    <SceneFrame
      theme={theme}
      layout={layout}
      backdrop={
        <>
          <Still id="hero" zoom={[1.02, 1.16]} grade={{brightness: 0.5, saturate: 0.55, contrast: 1.15}} tint={p.bg} tintAmount={0.35} />
          <div style={{position: 'absolute', left: 0, top: 0, right: 0, bottom: 0, background: `radial-gradient(ellipse at 50% 50%, ${withAlpha(p.bg, 0)} 30%, ${withAlpha(p.bg, 0.8)} 100%)`}} />
        </>
      }
      vignette={false}
    >
      <div style={{maxWidth: box.width, display: 'flex', flexWrap: 'wrap', justifyContent: layout.portrait ? 'flex-start' : 'center', alignItems: 'baseline', columnGap: 0.3 * base, rowGap: 0.1 * base}}>
        {tokens.map((tok, i) => {
          const strong = key.has(normWord(tok));
          const t = frame - starts[i];
          const pop = spring({frame: t, fps, config: strong ? springs.bouncy : springs.snappy});
          const shake = strong && t >= 0 && t < 14 ? wobble(t, 3, (1 - t / 14) * 7 * u, i * 5) : 0;
          return (
            <span
              key={i}
              style={{
                display: 'inline-block',
                fontFamily: theme.fonts.heading,
                fontWeight: 900,
                fontSize: base * (strong ? 1.55 : 1),
                lineHeight: 1.02,
                color: strong ? p.accent : p.fg,
                opacity: t < 0 ? 0 : Math.min(1, pop * 2.2),
                transform: `translate(${shake}px, ${(1 - pop) * 36 * u}px) scale(${0.7 + 0.3 * pop})`,
                textShadow: `0 ${6 * u}px ${28 * u}px ${withAlpha('#000000', 0.6)}`,
              }}
            >
              {tok}
            </span>
          );
        })}
      </div>
      {author ? (
        <div
          style={{
            marginTop: 44 * u,
            alignSelf: layout.portrait ? 'flex-start' : 'center',
            opacity: authorIn,
            transform: `translateY(${(1 - ease.out(authorIn)) * 14 * u}px)`,
            fontFamily: theme.fonts.body,
            fontSize: 34 * u,
            fontWeight: 700,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color: p.fg,
          }}
        >
          <span style={{display: 'inline-block', width: 64 * u * authorIn, height: 4 * u, background: p.accent, verticalAlign: 'middle', marginRight: 18 * u}} />
          {author}
        </div>
      ) : null}
    </SceneFrame>
  );
};

export default QuoteMoment;
