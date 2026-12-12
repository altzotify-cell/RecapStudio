import type React from 'react';
import type {Layout} from '../src/layout';

// The scene contract (see CONTRACT.md). Every generated scene is a default-exported component that
// receives SceneProps, and may export `cost` ('low' | 'medium' | 'high').

export type {Layout};
export type SceneCost = 'low' | 'medium' | 'high';

// How a scene sits on the segment's picture (Phase 3.5). Set in the script: motion.composition.
//   overlay  the segment's footage plays underneath and the scene draws ON it (default when the segment has footage).
//            SceneFrame is transparent here (a soft scrim only); the scene may export `camera` to move / grade the footage.
//   inset    the scene has its own background and places the footage itself with <Footage> (in a frame, a mask, a shape).
//   replace  the scene is the whole picture (pure data scenes, or a segment without footage). <Footage> draws nothing.
export type Composition = 'overlay' | 'inset' | 'replace';

// A named still the script asked for (motion.assets). Scenes draw it with <Still id="hero" />.
export type AssetInfo = {id: string; width: number; height: number; aspect: number; ok: boolean};

export type Grade = 'none' | 'noir' | 'warm' | 'cold' | 'faded' | 'vivid' | 'dream' | 'night';
export type GradeSpec = {brightness?: number; contrast?: number; saturate?: number; sepia?: number; hue?: number; gray?: number};

// What a scene's optional `export const camera = (props) => ({...})` returns, for composition 'overlay'.
// It is a PURE function of the scene's props and `frame` (frames from the scene start): no hooks inside it.
export type CameraState = {
  zoom?: number; // 1 = as filmed
  panX?: number; // fraction of the frame width (0.05 = 5 % to the right)
  panY?: number;
  focus?: [number, number]; // zoom origin as fractions (default centre)
  grade?: Grade | GradeSpec;
  blur?: number; // px (slow: counts towards cost)
  dim?: number; // 0..1 black wash
  tint?: string; // colour wash, with tintAmount 0..1
  tintAmount?: number;
};

export type Word = {
  word: string;
  startFrame: number; // frames from the START OF THE SCENE (the segment), not of the whole video
  endFrame: number;
  emphasis?: boolean;
};

export type Theme = {
  name: string;
  palette: {
    bg: string; // darkest background
    bg2: string; // lighter background (gradient end)
    fg: string; // main text
    muted: string; // secondary text, tracks, grid lines
    accent: string; // the one highlight colour
    accent2: string; // a second highlight colour
    good: string;
    bad: string;
  };
  fonts: {heading: string; body: string};
  energy: 'calm' | 'punchy' | 'chaotic';
  grain: number; // 0..1, used by the fixed layers (not by scenes)
};

export type SceneProps<P = Record<string, any>> = {
  durationInFrames: number;
  fps: number;
  width: number;
  height: number;
  props: P; // the segment's data (segments.json "motion.data" / "scene.props")
  theme: Theme;
  words: Word[]; // spoken words of this segment, frames counted from the scene start
  layout: Layout; // safe zones for 16:9 and 9:16: use it instead of pixel numbers
  composition: Composition; // how the scene sits on the footage (see Composition)
  assets: Record<string, AssetInfo>; // named stills asked for in motion.assets; draw them with <Still id=... />
};
export type CameraArgs = SceneProps<any> & {frame: number};
export type CameraFn = (p: CameraArgs) => CameraState;

export type SceneComponent = React.ComponentType<SceneProps<any>>;
