// The contract between recap.py (timeline.py) and Remotion. Keep in sync with timeline.py.
// All file paths are relative to the project's remotion_public/ folder (use staticFile()).
// Every field added after schema 1 is optional here, so an old timeline.json still renders.

import type {PortraitFilm, PortraitSeg} from './portraitLayout';
import type {CharDef, Entry} from './characters/actions';

export type CaptionStyleName = 'clean' | 'bold' | 'karaoke' | 'pill' | 'oneword';
export type TransitionName = 'cut' | 'fade' | 'whip' | 'zoom' | 'flash' | 'glitch' | 'wipe' | 'shapereveal' | 'colorflood';

export type Word = {
  word: string;
  startFrame: number; // inside the segment
  endFrame: number;
  emphasis?: boolean;
};

// How the picture of a segment is made. Absent or "footage" = the fitted clip (Phases 0-1).
//   keywords   the fixed fallback scene (reason says why)
//   generated  a validated scene file: id is the registry key, props the data, cost low | medium | high
//   composition (Phase 3.5): overlay | inset | replace (see kit/types.ts). Absent = replace (the Phase 2 behaviour).
//   assets (Phase 3.5): named stills the scene may draw with <Still id=...>; file is relative to remotion_public/.
export type SceneAsset = {id: string; file: string | null; width: number; height: number; ok: boolean};
export type SceneRef = {
  type: string;
  id?: string;
  cost?: 'low' | 'medium' | 'high';
  props?: Record<string, unknown>;
  reason?: string;
  composition?: 'overlay' | 'inset' | 'replace';
  assets?: SceneAsset[];
};

export type SegmentTimeline = {
  id: string;
  kind: string; // video | image | comic | slate
  startFrame: number;
  durationFrames: number;
  video: string; // pre-fitted picture clip, exactly durationFrames long, no audio
  audio: string; // narration, exactly durationFrames long
  origAudio: string | null; // ducked original sound of the footage, or null
  text: string;
  caption: string; // on-screen label (date, stat line) from segments.json "caption"
  rank: number | string | null;
  chapter: string;
  words?: Word[];
  wordMethod?: string | null; // edge | whisper | even
  chapterStart?: boolean;
  chapterIndex?: number;
  lowerThird?: {name: string; role: string} | null;
  captions?: 'karaoke' | 'bold' | 'clean' | 'pill' | 'oneword' | 'off' | null; // R1: per-segment caption override (null = the film's style)
  theme?: {palette?: Record<string, string>; fonts?: Record<string, string>; energy?: 'calm' | 'punchy' | 'chaotic'} | null; // R1: patch over the film theme
  transition?: TransitionName; // how this segment is entered
  transitionFrames?: number;
  scene: SceneRef;
  portrait?: PortraitSeg | null; // 9:16 layouts: this segment's layout, picture window, panel and picture-only clip
  sfx?: string[]; // ids of the cues placed inside this segment (information only; Timeline.sfx plays them)
  freestyle?: import('./freestyle/Freestyle').FreestyleSpec | null; // G1: screen recording layout around the facecam (edit_compile writes it)
  rig?: Entry[]; // D1: rig characters on screen in this segment (character_perf.py writes them; absent = none)
};

// Phase 4: one sound effect placed on the whole timeline (absolute frames). Python pre-trims sounds that start before
// the video does, so `file` can always be played from its first sample at `startFrame`. `volume` already contains the
// theme level, the SFX bus (sfx.bus) and your master volume.
export type SfxCue = {
  id: string; // segment:event, e.g. d_03:transition:whip
  event: string;
  segment: string;
  sound: string; // library id
  file: string; // relative to remotion_public/, e.g. sfx/st_whoosh_medium.wav
  startFrame: number;
  trimFrames: number; // informational (already applied to `file`)
  durationFrames: number;
  volume: number; // 0..1
  fadeOutFrames: number; // short fade when the sound is cut off by the end of the video
  label: string;
};

export type MusicRef = {
  file: string; // already baked at the "open" level when envelope is set
  source?: string;
  envelope?: [number, number][] | null; // ducking keyframes [frame, gain 0..1]; null = constant
};

export type Style = {
  font: string;
  accent: string;
  captions: {
    enabled: boolean;
    style: CaptionStyleName;
    size: number; // 1 = default
    position: 'bottom' | 'middle' | 'top';
    max_words: number; // 0 = automatic per style
    uppercase: boolean | null; // null = style default
    // Settings > Captions (all optional; absent = the look of the chosen style)
    color?: string; // normal word colour (default #ffffff)
    highlight?: string; // colour of the word being spoken (default: the film accent)
    highlight_text?: string; // text colour on the highlight box / pill (default #111111)
    highlight_mode?: 'box' | 'text' | 'none'; // how the spoken word stands out (default: box for karaoke, text otherwise)
    background?: 'none' | 'box' | 'pill'; // a panel behind the whole caption (default none)
    font?: string; // caption font stack (default: the film font)
    weight?: number; // 400..900
    outline?: boolean; // black outline on the letters (default: bold style only)
  };
  transitions: {enabled: boolean; frames: number; color?: string}; // color: wipe / shapereveal / colorflood (default: the film accent)
  overlays: {
    chapter_cards: boolean;
    lower_thirds: boolean;
    rank_stamp: boolean;
    caption_badge: boolean;
    chapter_seconds: number;
    boxes: boolean; // translucent boxes behind overlay text (default false: boxless, text with a shadow)
  };
};

export const defaultStyle: Style = {
  font: '"Arial Black", Impact, "Segoe UI", Arial, sans-serif',
  accent: '#FFD23F',
  captions: {enabled: true, style: 'karaoke', size: 1, position: 'bottom', max_words: 0, uppercase: null},
  transitions: {enabled: true, frames: 8},
  overlays: {chapter_cards: false, lower_thirds: false, rank_stamp: false, caption_badge: false, chapter_seconds: 2.4, boxes: false},
};

// R6: the film finish from theme.json (grade, vignette, grain). Absent / null = nothing is drawn.
export type Finish = {
  grade?: {saturate?: number; contrast?: number; brightness?: number; warmth?: number};
  vignette?: number; // 0..1
  grain?: number; // 0..1
  grainFile?: string; // relative to remotion_public/ (a noise tile written by finish.py)
  grainSize?: number; // px of one tile
};

export type Timeline = {
  schema: number;
  module: string;
  fps: number;
  width: number;
  height: number;
  totalFrames: number;
  theme: Record<string, unknown>;
  style?: Style;
  finish?: Finish | null; // R6
  portrait?: PortraitFilm | null; // 9:16 layouts: safe zones and the caption box (absent = the old 9:16 look)
  music: MusicRef | null; // volume is already baked into the file
  sfx?: SfxCue[]; // Phase 4
  rigCharacters?: {defs: Record<string, CharDef>} | null; // D1: the imported rig characters used by the segments' `rig` entries
  plates?: {ids: string[]} | null; // C2 motion plates: draw ONLY the scene of these segments on a transparent frame (absent = the normal film)
  segments: SegmentTimeline[];
  generated: string;
};

export const emptyTimeline: Timeline = {
  schema: 2,
  module: 'movie_recap',
  fps: 24,
  width: 1920,
  height: 1080,
  totalFrames: 24,
  theme: {},
  music: null,
  segments: [],
  generated: '',
};
