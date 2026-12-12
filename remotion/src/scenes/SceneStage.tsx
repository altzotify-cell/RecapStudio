import React from 'react';
import {AbsoluteFill} from 'remotion';
import {CameraFn, CameraState, Footage, SceneProps, SceneComponent} from '../../kit';
import {SceneContext, SceneCtx} from '../../kit/context';

// Draws one scene the way the final video does, for the real render (SceneHost) and for Studio / test renders (SceneLab):
//   1. the picture context (composition, the clip, the named stills) for <Footage>, <Still> and <SceneFrame>
//   2. in 'overlay' composition the segment's footage as the base layer, moved / graded by the scene's optional `camera`
//   3. the scene on top
// `camera` is a pure function of the frame; if it throws, the footage simply plays untouched.

export type StageProps = {
  Scene: SceneComponent;
  camera?: CameraFn;
  ctx: SceneCtx;
  common: Omit<SceneProps, 'props'>;
  props: Record<string, unknown>;
  frame: number;
  plate?: boolean; // C2: a motion plate has no footage layer (the editor already has the footage)
};

const safeCamera = (camera: CameraFn | undefined, args: SceneProps & {frame: number}): CameraState => {
  if (!camera) return {};
  try {
    const c = camera(args);
    return c && typeof c === 'object' ? c : {};
  } catch (e) {
    return {};
  }
};

export const SceneStage: React.FC<StageProps> = ({Scene, camera, ctx, common, props, frame, plate}) => {
  const cam = ctx.composition === 'overlay' ? safeCamera(camera, {...common, props, frame}) : {};
  return (
    <SceneContext.Provider value={ctx}>
      {ctx.composition === 'overlay' && !plate ? (
        <AbsoluteFill>
          <Footage
            zoom={cam.zoom}
            pan={cam.panX || cam.panY ? [cam.panX ?? 0, cam.panY ?? 0] : undefined}
            focus={cam.focus}
            grade={cam.grade}
            blur={cam.blur}
            dim={cam.dim}
            tint={cam.tint}
            tintAmount={cam.tintAmount}
          />
        </AbsoluteFill>
      ) : null}
      <Scene {...common} props={props} />
    </SceneContext.Provider>
  );
};
