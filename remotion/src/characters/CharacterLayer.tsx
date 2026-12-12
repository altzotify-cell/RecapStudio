import React from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig} from 'remotion';
import type {PortraitFilm, PortraitSeg} from '../portraitLayout';
import type {Word} from '../types';
import {CharacterRig} from './vendor/CharacterRig';
import {CharDef, Entry, evaluate} from './actions';
import {autoFlip, defaultPositions, placeCharacter, placeFree, Pos} from './placement';

// D1: the engine-owned character layer. Like Captions it is placed by the tool, not by scene code, so scenes never import
// images. It reads ONLY the segment's `rig` entries and the film's `rigCharacters` definitions from timeline.json; a timeline
// without them never gets here (MovieRecap checks), which keeps a project with no characters byte-identical.
// Drawn before the captions so a caption is never covered.
export const CharacterLayer: React.FC<{
  segId: string;
  entries: Entry[];
  defs: Record<string, CharDef>;
  words: Word[];
  film?: PortraitFilm | null;
  portrait?: PortraitSeg | null;
  captionsOn: boolean;
  segFrames: number;
  wordMethod?: string | null;
}> = ({segId, entries, defs, words, film, portrait, captionsOn, segFrames, wordMethod}) => {
  const frame = useCurrentFrame();
  const {width, height, fps} = useVideoConfig();
  const shown = entries.filter((e) => e.visible !== false && defs[e.id]);
  const auto = defaultPositions(shown.length);
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      {shown.map((e, i) => {
        const def = defs[e.id];
        const pos: Pos = e.pos ?? auto[Math.min(i, auto.length - 1)];
        const box = e.place === 'free' ? placeFree(width, height, e.zoom) : placeCharacter(film, portrait, width, height, pos, e.size ?? 'm', shown.length, captionsOn);
        const fx = evaluate(e, def, segId, frame, fps, segFrames, words, wordMethod, box.size, pos);
        if (fx.hidden) return null;
        const flip = e.flip ?? autoFlip(pos);
        return (
          <div
            key={e.id + ':' + i}
            style={{position: 'absolute', left: 0, top: 0, width: '100%', height: '100%', transform: `translate(${fx.dx}px, ${fx.dy}px)`}}
          >
            <div
              style={{
                position: 'absolute',
                left: 0,
                top: 0,
                width: '100%',
                height: '100%',
                transformOrigin: e.zoom ? `${box.x + box.size / 2}px ${box.y + box.size * 0.22}px` : `${box.x + box.size / 2}px ${box.y + box.size * 0.95}px`,
                transform: e.zoom ? `scale(${e.zoom})` : fx.scale !== 1 ? `scale(${fx.scale})` : undefined,
              }}
            >
              <CharacterRig character={def as any} size={box.size} x={box.x} y={box.y} flip={flip} pose={fx.pose} opacity={fx.opacity} />
            </div>
          </div>
        );
      })}
    </AbsoluteFill>
  );
};
