import React from 'react';
import {AbsoluteFill, Audio, interpolate, OffthreadVideo, Sequence, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {mergeTheme, Theme} from '../kit';
import {Captions} from './captions/Captions';
import {CaptionBadge, ChapterCard, LowerThird, RankStamp} from './overlays/Overlays';
import {FinishOverlay, gradeFilter} from './finish/Finish';
import {CharacterLayer} from './characters/CharacterLayer';
import {captionBox, PortraitFilm} from './portraitLayout';
import {SceneHost} from './scenes/SceneHost';
import {FreestyleStage} from './freestyle/Freestyle';
import {enterFx, exitFx, NO_FX} from './transitions/transitions';
import {defaultStyle, Finish, MusicRef, SegmentTimeline, SfxCue, Style, Timeline} from './types';

// Phase 4: sound effects (Timeline.sfx, absolute frames, one <Audio> each) and a music bed that ducks under the voice.
// Phase 1: picture + voice + music (as in Phase 0) plus the structural layer.
// Phase 2: a segment's picture can also be a scene (generated, or the fixed keywords fallback) instead of the clip.
// Structural layer:
//   word-by-word captions, chapter cards, lower thirds, rank stamp, caption badge and transitions.
// Every layer reads timeline.json only; nothing here depends on the ffmpeg pipeline.

const mergeStyle = (s?: Partial<Style>): Style => ({
  ...defaultStyle,
  ...(s ?? {}),
  captions: {...defaultStyle.captions, ...(s?.captions ?? {})},
  transitions: {...defaultStyle.transitions, ...(s?.transitions ?? {})},
  overlays: {...defaultStyle.overlays, ...(s?.overlays ?? {})},
});

// theme.json (if the project has one) over the defaults; the config.json accent and font fill in what it leaves out.
const resolveTheme = (tl: Timeline, style: Style): Theme => {
  const t = (tl.theme ?? {}) as any;
  return mergeTheme({
    ...t,
    palette: {accent: style.accent, ...(t.palette ?? {})},
    fonts: {heading: style.font, ...(t.fonts ?? {})},
  });
};

const SegmentLayers: React.FC<{seg: SegmentTimeline; next?: SegmentTimeline; style: Style; theme: Theme; finish?: Finish | null; film?: PortraitFilm | null; rigDefs?: Timeline['rigCharacters']}> = ({seg, next, style: filmStyle, theme: filmTheme, finish, film, rigDefs}) => {
  const frame = useCurrentFrame();
  // R1: a segment may override the caption look and patch the theme; the film's values stay the default.
  const capOv = seg.captions ?? null;
  const style: Style = React.useMemo(
    () => ({
      ...filmStyle,
      accent: seg.theme?.palette?.accent ?? filmStyle.accent,
      captions: {
        ...filmStyle.captions,
        ...(capOv === 'off' ? {enabled: false} : capOv ? {style: capOv} : {}),
      },
    }),
    [filmStyle, seg.theme, capOv]
  );
  const theme: Theme = React.useMemo(
    () => (seg.theme ? mergeTheme(seg.theme as any, filmTheme) : filmTheme),
    [filmTheme, seg.theme]
  );
  const {width, height} = useVideoConfig();
  const capBox = captionBox(film, width, height); // 9:16 layouts: captions inside the safe area (null = as before)
  const dur = seg.durationFrames;
  const n = seg.transitionFrames ?? style.transitions.frames;
  const tOn = style.transitions.enabled;
  const tColor = style.transitions.color || style.accent || '#f0cb45'; // colour of wipe / shapereveal / colorflood

  const enter = tOn ? enterFx(seg.transition, frame, n, width, seg.id, height, tColor) : NO_FX;
  const exit = tOn && next ? exitFx(next.transition, dur - frame, next.transitionFrames ?? n, width, height, tColor) : NO_FX;
  const fx = enter !== NO_FX ? enter : exit;
  // R6: the film grade filters the picture only (footage + scene), never the captions; a transition's own filter stays.
  const grade = gradeFilter(finish);
  const pictureFilter = [fx.style.filter, grade].filter(Boolean).join(' ');

  const words = seg.words ?? [];
  const ov = style.overlays;

  return (
    <>
      <AbsoluteFill style={{...fx.style, ...(pictureFilter ? {filter: pictureFilter} : {}), willChange: 'transform, filter, opacity'}}>
        {seg.scene && seg.scene.type !== 'footage' ? (
          <SceneHost seg={seg} theme={theme} film={film} />
        ) : seg.freestyle ? (
          <FreestyleStage video={seg.video} spec={seg.freestyle} words={words} accent={style.accent} />
        ) : (
          <OffthreadVideo src={staticFile(seg.video)} style={{width: '100%', height: '100%', objectFit: 'cover'}} />
        )}
      </AbsoluteFill>
      {fx.overlay}
      <FinishOverlay finish={finish} />

      {ov.caption_badge && seg.caption ? <CaptionBadge text={seg.caption} style={style} segmentFrames={dur} /> : null}
      {ov.rank_stamp && seg.rank !== null && seg.rank !== undefined && seg.rank !== '' ? (
        <RankStamp rank={seg.rank} style={style} segmentFrames={dur} />
      ) : null}
      {ov.chapter_cards && seg.chapterStart && seg.chapter ? (
        <ChapterCard index={seg.chapterIndex ?? 1} title={seg.chapter} style={style} segmentFrames={dur} />
      ) : null}
      {ov.lower_thirds && seg.lowerThird ? (
        <LowerThird name={seg.lowerThird.name} role={seg.lowerThird.role} style={style} segmentFrames={dur} />
      ) : null}
      {seg.rig && seg.rig.length && rigDefs ? (
        <CharacterLayer segId={seg.id} entries={seg.rig} defs={rigDefs.defs} words={words} film={film} portrait={seg.portrait} captionsOn={style.captions.enabled && words.length > 0} segFrames={dur} wordMethod={seg.wordMethod} />
      ) : null}
      {style.captions.enabled && words.length ? <Captions words={words} style={style} segmentFrames={dur} box={capBox} /> : null}

      <Audio src={staticFile(seg.audio)} />
      {seg.origAudio ? <Audio src={staticFile(seg.origAudio)} /> : null}
    </>
  );
};

// One sound effect. The gain already includes theme level x bus x master; the volume callback only adds the fade-out
// used when a sound is cut off by the end of the video.
const SfxTrack: React.FC<{cues: SfxCue[]}> = ({cues}) => (
  <>
    {cues.map((c) => (
      <Sequence key={c.id} from={c.startFrame} durationInFrames={Math.max(1, c.durationFrames)} layout="none">
        <Audio
          src={staticFile(c.file)}
          volume={(f: number) => {
            const out = c.fadeOutFrames > 0 ? Math.max(0, Math.min(1, (c.durationFrames - f) / c.fadeOutFrames)) : 1;
            return Math.max(0, Math.min(1, c.volume)) * out;
          }}
        />
      </Sequence>
    ))}
  </>
);

// The bed is baked at its loudest ("open") level; the envelope only ever lowers it where somebody is speaking.
const MusicBed: React.FC<{music: MusicRef}> = ({music}) => {
  const env = music.envelope;
  if (!env || env.length < 2) {
    return <Audio src={staticFile(music.file)} />;
  }
  const frames = env.map((e) => e[0]);
  const gains = env.map((e) => Math.max(0, Math.min(1, e[1])));
  return (
    <Audio
      src={staticFile(music.file)}
      volume={(f: number) => interpolate(f, frames, gains, {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}
    />
  );
};

// C2 motion plate: only the scene of the chosen segments, no footage / captions / finish / transition / audio, no background,
// so a PNG sequence of it keeps its alpha. Used by motion_plates.py only; a timeline without `plates` never gets here.
const PlateLayers: React.FC<{seg: SegmentTimeline; theme: Theme; film?: PortraitFilm | null}> = ({seg, theme, film}) => {
  const t = React.useMemo(() => (seg.theme ? mergeTheme(seg.theme as any, theme) : theme), [theme, seg.theme]);
  return (
    <AbsoluteFill>
      <SceneHost seg={seg} theme={t} film={film} plate />
    </AbsoluteFill>
  );
};

export const MovieRecap: React.FC<Timeline> = (tl) => {
  const style = mergeStyle(tl.style);
  const theme = resolveTheme(tl, style);
  if (tl.plates && Array.isArray(tl.plates.ids)) {
    const ids = new Set(tl.plates.ids);
    return (
      <AbsoluteFill>
        {tl.segments.filter((s) => ids.has(s.id)).map((seg) => (
          <Sequence key={seg.id} from={seg.startFrame} durationInFrames={seg.durationFrames}>
            <PlateLayers seg={seg} theme={theme} film={tl.portrait} />
          </Sequence>
        ))}
      </AbsoluteFill>
    );
  }
  return (
    <AbsoluteFill style={{backgroundColor: 'black'}}>
      {tl.segments.map((seg, i) => (
        <Sequence key={seg.id} from={seg.startFrame} durationInFrames={seg.durationFrames}>
          <SegmentLayers seg={seg} next={tl.segments[i + 1]} style={style} theme={theme} finish={tl.finish} film={tl.portrait} rigDefs={tl.rigCharacters} />
        </Sequence>
      ))}
      {tl.music ? <MusicBed music={tl.music} /> : null}
      {tl.sfx && tl.sfx.length ? <SfxTrack cues={tl.sfx} /> : null}
    </AbsoluteFill>
  );
};
