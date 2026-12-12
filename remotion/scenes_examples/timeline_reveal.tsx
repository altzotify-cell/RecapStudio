import React from 'react';
import {useCurrentFrame} from 'remotion';
import {DrawPath, Footage, SceneFrame, SceneProps, contentBox, ease, progress, wordStart, withAlpha} from '@kit';

// REFERENCE SCENE 2: "timeline_reveal"   composition: INSET
// The footage lives INSIDE the scene, in a slanted frame that slowly pushes in, while a rail of events locks in beside it.
// The scene owns the background (composition 'inset'), the footage is placed with <Footage shape="slant" ...>.
// Shows: composition 'inset' + <Footage> with a shape and a camera move, DrawPath, per-event narration sync,
// and a different arrangement for 16:9 (rail left, picture right) and 9:16 (picture on top, rail below).
// Brief:  "composition": "inset"
// Data:   {"events": [{"when": "1999", "label": "The film is released", "word": "released"}, ...]}
// "word" is optional: when the narrator says it, that event locks in. Without it events are spread evenly.

type Event = {when?: string; label: string; word?: string};
type Props = {events?: Event[]};

export const cost = 'medium'; // footage with a grade

const SAMPLE: Event[] = [
  {when: '1999', label: 'The film premieres'},
  {when: '2003', label: 'The sequel flops'},
  {when: '2010', label: 'A cult following grows'},
  {when: '2021', label: 'The remake is announced'},
];

const TimelineReveal: React.FC<SceneProps<Props>> = ({durationInFrames, props, theme, words, layout}) => {
  const frame = useCurrentFrame();
  const p = theme.palette;
  const u = layout.u;
  const events = (props.events && props.events.length ? props.events : SAMPLE).slice(0, 6);
  const n = events.length;
  const box = contentBox(layout);
  const portrait = layout.portrait;

  // when each event locks in: the narrator's word, else an even spread over 10 %..80 % of the scene
  const at = events.map((e, i) => {
    const fallback = Math.round(durationInFrames * (0.1 + (0.7 * i) / Math.max(1, n - 1 || 1)));
    return e.word ? wordStart(words, e.word, fallback) : fallback;
  });
  let active = -1;
  at.forEach((t, i) => {
    if (frame >= t) active = i;
  });

  // geometry
  const picW = portrait ? box.width : box.width * 0.52;
  const picH = portrait ? box.height * 0.4 : box.height;
  const railW = portrait ? box.width : box.width * 0.42;
  const railH = portrait ? box.height - picH - 40 * u : box.height;
  const rowH = Math.min(150 * u, railH / n);
  const frameIn = progress(frame, 0, 20);

  return (
    <SceneFrame theme={theme} layout={layout} align="top">
      <div style={{position: 'absolute', left: 0, top: 0, width: box.width, height: box.height}}>
        {/* the picture, in a slanted frame */}
        <div
          style={{
            position: 'absolute',
            left: portrait ? 0 : box.width - picW,
            top: 0,
            width: picW,
            height: picH,
            opacity: frameIn,
            transform: `translateX(${(1 - ease.out(frameIn)) * (portrait ? 0 : 80 * u)}px) translateY(${(1 - ease.out(frameIn)) * (portrait ? -60 * u : 0)}px)`,
          }}
        >
          <Footage shape={portrait ? 'rounded' : 'slant'} radius={26 * u} zoom={[1.04, 1.22]} pan={[0.02, 0, -0.02, 0]} grade="faded" dim={0.12} frameColor={p.accent} frameWidth={portrait ? 4 * u : 0} />
        </div>

        {/* the rail */}
        <div style={{position: 'absolute', left: 0, top: portrait ? picH + 40 * u : 0, width: railW, height: railH}}>
          <svg width={railW} height={railH} style={{position: 'absolute', left: 0, top: 0}}>
            <DrawPath d={`M ${14 * u} ${rowH * 0.5} L ${14 * u} ${rowH * (n - 0.5)}`} frame={frame} start={6} duration={Math.max(20, Math.round(durationInFrames * 0.7))} stroke={withAlpha(p.fg, 0.3)} strokeWidth={4 * u} />
          </svg>
          {events.map((e, i) => {
            const t = frame - at[i];
            const inP = progress(frame, at[i], at[i] + 14);
            const isActive = i === active;
            return (
              <div
                key={i}
                style={{
                  position: 'absolute',
                  left: 0,
                  top: i * rowH,
                  height: rowH,
                  width: railW,
                  display: 'flex',
                  alignItems: 'center',
                  opacity: t < 0 ? 0.18 : isActive ? 1 : 0.5,
                  transform: `translateX(${(1 - ease.out(inP)) * -50 * u}px)`,
                }}
              >
                <div
                  style={{
                    width: (isActive ? 30 : 22) * u,
                    height: (isActive ? 30 : 22) * u,
                    marginLeft: (14 - (isActive ? 15 : 11)) * u,
                    borderRadius: '50%',
                    background: isActive ? p.accent : p.muted,
                    boxShadow: isActive ? `0 0 ${24 * u}px ${withAlpha(p.accent, 0.7)}` : 'none',
                    flexShrink: 0,
                  }}
                />
                <div style={{marginLeft: 28 * u}}>
                  <div style={{fontFamily: theme.fonts.heading, fontSize: (portrait ? 54 : 64) * u, lineHeight: 1, color: isActive ? p.accent : p.fg, fontWeight: 900}}>{e.when ?? ''}</div>
                  <div style={{fontFamily: theme.fonts.body, fontSize: (portrait ? 30 : 34) * u, marginTop: 4 * u, color: p.fg, fontWeight: 600}}>{e.label}</div>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </SceneFrame>
  );
};

export default TimelineReveal;
