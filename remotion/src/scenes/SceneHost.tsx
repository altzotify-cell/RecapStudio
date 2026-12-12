import React from 'react';
import {OffthreadVideo, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {AssetInfo, Composition as CompositionName, Theme} from '../../kit';
import {SceneCtx, SceneSizeContext} from '../../kit/context';
import {generated} from '../generated/registry';
import {compositionOf, placeScene, PortraitFilm} from '../portraitLayout';
import {SegmentTimeline} from '../types';
import {Keywords} from './Keywords';
import {SceneStage} from './SceneStage';

// Draws the picture of a segment whose scene is NOT plain footage.
//   scene.type "generated"  a scene file that passed scenes.py (static check + test render)
//   scene.type "keywords"   the fixed fallback scene (no footage, or a scene that failed)
// Phase 3.5: scene.composition says how a generated scene sits on the segment's footage:
//   overlay  footage underneath (optionally moved / graded by the scene's `camera`), the scene on top
//   inset    the scene's own background; the scene places the footage with <Footage>
//   replace  the scene is the whole picture (the Phase 2 behaviour, and the default)
// A generated scene that still throws while rendering is caught here and replaced by the keywords scene (drawn over
// the footage in overlay composition), so one bad scene can never stop a long render.

class SceneBoundary extends React.Component<{fallback: React.ReactNode; label: string; children?: React.ReactNode}, {failed: boolean}> {
  state = {failed: false};
  static getDerivedStateFromError() {
    return {failed: true};
  }
  componentDidCatch(error: Error) {
    // eslint-disable-next-line no-console
    console.error(`[scene ${this.props.label}] crashed while rendering, showing the keywords scene instead: ${error.message}`);
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

export const SceneHost: React.FC<{seg: SegmentTimeline; theme: Theme; film?: PortraitFilm | null; plate?: boolean}> = ({seg, theme, film, plate}) => {
  const {width, height, fps} = useVideoConfig();
  const frame = useCurrentFrame();
  const composition: CompositionName = compositionOf(seg.scene);
  // 9:16 layouts: a scene may be drawn into a region (the stacked panel or picture window); with no layout data
  // `place` is the whole frame and the layout is makeLayout(width, height), exactly as before.
  const place = placeScene(film, seg.portrait, composition, width, height);
  const layout = place.layout;
  const size = place.rect ? {width: place.rect.width, height: place.rect.height} : {width, height};
  const assetList = seg.scene.assets ?? [];

  const ctx: SceneCtx = {
    composition,
    clipSrc: !(plate && composition === 'overlay') && composition !== 'replace' && seg.video ? staticFile(seg.portrait?.pic ?? seg.video) : null,
    placeholder: false,
    assets: {},
  };
  assetList.forEach((a) => {
    const info = {id: a.id, width: a.width, height: a.height, aspect: a.height ? a.width / a.height : 1.78, ok: !!a.ok && !!a.file};
    ctx.assets[a.id] = {info, src: info.ok && a.file ? staticFile(a.file) : null};
  });

  const publicAssets: Record<string, AssetInfo> = {};
  Object.keys(ctx.assets).forEach((k) => {
    publicAssets[k] = ctx.assets[k].info;
  });
  const common = {
    durationInFrames: seg.durationFrames,
    fps,
    width: size.width,
    height: size.height,
    theme,
    words: seg.words ?? [],
    layout,
    composition,
    assets: publicAssets,
  };
  const fallback = (
    <SceneStage Scene={Keywords as any} ctx={{...ctx, composition: composition === 'overlay' ? 'overlay' : 'replace'}} common={common} props={{text: seg.text}} frame={frame} plate={plate} />
  );

  let inner: React.ReactNode = fallback;
  if (seg.scene.type === 'generated') {
    const entry = generated[seg.scene.id ?? seg.id];
    if (entry) {
      inner = (
        <SceneBoundary label={seg.id} fallback={fallback}>
          <SceneStage Scene={entry.component} camera={entry.camera} ctx={ctx} common={common} props={seg.scene.props ?? {}} frame={frame} plate={plate} />
        </SceneBoundary>
      );
    } else {
      // eslint-disable-next-line no-console
      console.error(`[scene ${seg.id}] is not in the scene registry (run "Check scenes" again), showing the keywords scene.`);
    }
  }
  if (!place.rect) return <>{inner}</>;
  const r = place.rect;
  return (
    <>
      {place.base && !(plate && composition === 'overlay') ? <OffthreadVideo src={staticFile(seg.video)} style={{width: '100%', height: '100%', objectFit: 'cover'}} /> : null}
      <div style={{position: 'absolute', left: r.left, top: r.top, width: r.width, height: r.height, overflow: 'hidden'}}>
        <SceneSizeContext.Provider value={size}>{inner}</SceneSizeContext.Provider>
      </div>
    </>
  );
};
