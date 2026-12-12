import React from 'react';
import {useVideoConfig} from 'remotion';
import type {AssetInfo, Composition} from './types';

// What a scene can know about the picture it sits on. Filled by src/scenes/SceneStage.tsx (the real render AND
// Studio / test renders). The media addresses (src) stay in here: scenes never see a file path, they only get the
// <Footage> and <Still> components, which read them. (Gameplan 3.5: footage and images reach a scene through approved
// handles, never through file access.)
export type SceneCtx = {
  composition: Composition;
  clipSrc: string | null; // the segment's own fitted clip, or null (replace mode / no footage)
  placeholder: boolean; // Studio and the test render have no real media: components draw stand-ins
  assets: Record<string, {info: AssetInfo; src: string | null}>;
};

export const SceneContext = React.createContext<SceneCtx>({composition: 'replace', clipSrc: null, placeholder: true, assets: {}});

// 9:16 layouts: a scene can be drawn into a REGION of the frame (the stacked layout's panel or picture window). SceneHost then
// wraps it in a box of that size and provides it here; kit pieces that need "the frame size" read it with useSceneSize() instead
// of useVideoConfig(). With no provider (16:9, the full 9:16 frame, Studio) it is the composition size, exactly as before.
export const SceneSizeContext = React.createContext<{width: number; height: number} | null>(null);
export const useSceneSize = (): {width: number; height: number} => {
  const v = useVideoConfig();
  const c = React.useContext(SceneSizeContext);
  return c ?? {width: v.width, height: v.height};
};

// Public view for scenes: no paths.
export const useSceneInfo = (): {composition: Composition; hasFootage: boolean; assets: Record<string, AssetInfo>} => {
  const c = React.useContext(SceneContext);
  const assets: Record<string, AssetInfo> = {};
  Object.keys(c.assets).forEach((k) => {
    assets[k] = c.assets[k].info;
  });
  return {composition: c.composition, hasFootage: c.clipSrc !== null || (c.placeholder && c.composition !== 'replace'), assets};
};
