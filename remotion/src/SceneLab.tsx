import React from 'react';
import {CalculateMetadataFunction, Composition, useCurrentFrame} from 'remotion';
import {AssetInfo, Composition as CompositionName, mergeTheme, SceneFrame} from '../kit';
import {SceneCtx} from '../kit/context';
import {exampleScenes} from '../scenes_examples';
import {generated, projectTheme} from './generated/registry';
import {makeLayout} from './layout';
import {LabEntry} from './sceneTypes';
import {SceneStage} from './scenes/SceneStage';

// Remotion Studio preview of single scenes ("npm run studio", or project menu "Preview scenes").
// One composition per scene: "scene-<segment id>" for the project's scenes, "example-<name>" for the reference
// scenes. In the right-hand props panel, set  portrait: true  to see the 9:16 version.
// There is deliberately NO error boundary here: a broken scene shows its real error so you can fix it.
// Phase 3.5: there is no real media here. <Footage> and <Still> draw labelled stand-ins ("footage", "still: hero"), and
// the scene sits in its own composition (overlay: the stand-in footage is the base layer, moved by the scene's `camera`).

export type LabProps = {portrait: boolean};

const slug = (s: string) => s.replace(/[^A-Za-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'scene';

const standIns = (list: AssetInfo[] | undefined): SceneCtx['assets'] => {
  const out: SceneCtx['assets'] = {};
  (list ?? []).forEach((a) => {
    out[a.id] = {info: {...a, ok: false}, src: null}; // ok:false -> <Still> draws its labelled stand-in
  });
  return out;
};

const labComponent = (entry: LabEntry): React.FC<LabProps> => {
  const Scene = entry.component;
  const m = entry.meta;
  const composition: CompositionName = m.composition ?? 'replace';
  const Lab: React.FC<LabProps> = ({portrait}) => {
    const frame = useCurrentFrame();
    const w = portrait ? Math.min(m.width, m.height) : Math.max(m.width, m.height);
    const h = portrait ? Math.max(m.width, m.height) : Math.min(m.width, m.height);
    const assets = standIns(m.assets);
    const publicAssets: Record<string, AssetInfo> = {};
    Object.keys(assets).forEach((k) => {
      publicAssets[k] = assets[k].info;
    });
    const ctx: SceneCtx = {composition, clipSrc: null, placeholder: true, assets};
    const common = {
      durationInFrames: m.durationInFrames,
      fps: m.fps,
      width: w,
      height: h,
      theme: mergeTheme(projectTheme),
      words: m.words,
      layout: makeLayout(w, h),
      composition,
      assets: publicAssets,
    };
    return <SceneStage Scene={Scene} camera={entry.camera} ctx={ctx} common={common} props={m.props} frame={frame} />;
  };
  return Lab;
};

const metaFor = (entry: LabEntry): CalculateMetadataFunction<LabProps> => ({props}) => {
  const m = entry.meta;
  const portrait = !!props.portrait;
  return {
    durationInFrames: Math.max(1, m.durationInFrames),
    fps: m.fps,
    width: portrait ? Math.min(m.width, m.height) : Math.max(m.width, m.height),
    height: portrait ? Math.max(m.width, m.height) : Math.min(m.width, m.height),
  };
};

// The plain themed background with nothing on it. tools/test_scenes.mjs renders it once and compares: a scene whose
// middle frames look the same as this drew nothing.
const EmptyScene: React.FC<any> = ({theme, layout}) => <SceneFrame theme={theme} layout={layout} />;

const emptyRef = (composition: CompositionName): React.FC<LabProps> => {
  const Ref: React.FC<LabProps> = ({portrait}) => {
    const frame = useCurrentFrame();
    const w = portrait ? 1080 : 1920;
    const h = portrait ? 1920 : 1080;
    const ctx: SceneCtx = {composition, clipSrc: null, placeholder: true, assets: {}};
    const common = {
      durationInFrames: 24,
      fps: 24,
      width: w,
      height: h,
      theme: mergeTheme(projectTheme),
      words: [],
      layout: makeLayout(w, h),
      composition,
      assets: {},
    };
    return <SceneStage Scene={EmptyScene} ctx={ctx} common={common} props={{}} frame={frame} />;
  };
  return Ref;
};
const EmptyRef = emptyRef('replace');
const EmptyRefOverlay = emptyRef('overlay');

export const labCompositions = (): React.ReactElement[] => {
  const out: React.ReactElement[] = [];
  const add = (idPrefix: string, key: string, entry: LabEntry) =>
    out.push(
      <Composition
        key={`${idPrefix}-${key}`}
        id={`${idPrefix}-${slug(key)}`}
        component={labComponent(entry)}
        durationInFrames={Math.max(1, entry.meta.durationInFrames)}
        fps={entry.meta.fps}
        width={Math.max(entry.meta.width, entry.meta.height)}
        height={Math.min(entry.meta.width, entry.meta.height)}
        defaultProps={{portrait: false}}
        calculateMetadata={metaFor(entry)}
      />
    );
  Object.entries(generated).forEach(([id, entry]) => add('scene', id, entry));
  Object.entries(exampleScenes).forEach(([id, entry]) => add('example', id, entry));
  // overlay scenes are compared with the stand-in footage under an empty scrim, the others with the plain themed background
  const refs: [string, React.FC<LabProps>][] = [['scene-empty-ref', EmptyRef], ['scene-empty-ref-overlay', EmptyRefOverlay]];
  refs.forEach(([id, comp]) =>
    out.push(
      <Composition
        key={id}
        id={id}
        component={comp}
        durationInFrames={24}
        fps={24}
        width={1920}
        height={1080}
        defaultProps={{portrait: false}}
        calculateMetadata={({props}: {props: LabProps}) => ({width: props.portrait ? 1080 : 1920, height: props.portrait ? 1920 : 1080})}
      />
    )
  );
  return out;
};

export const sceneCompositionId = (segmentId: string) => `scene-${slug(segmentId)}`;
