import type {LabEntry, SceneMeta} from '../src/sceneTypes';
import type {AssetInfo, CameraFn, Composition, Word} from '../kit';
import StatRing, {camera as statCamera, cost as statCost} from './stat_ring';
import TimelineReveal, {cost as timelineCost} from './timeline_reveal';
import QuoteMoment, {cost as quoteCost} from './quote_moment';
import PipCommentary, {camera as pipCamera, cost as pipCost} from './pip_commentary';
import LayeredReveal, {cost as layeredCost} from './layered_reveal';
import PinDiagram, {camera as pinCamera, cost as pinCost} from './pin_diagram';
import TitleSegment, {cost as titleCost} from './title_segment';

// The hand-written reference scenes. They are (1) previews in Remotion Studio ("example-..." compositions),
// (2) the patterns the scene-authoring prompt shows Claude (Phase 3), and (3) test material:
// "scenes --demo" copies them into a demo project so they go through the real check pipeline.

const FPS = 24;

// Narration stand-in for the preview: the words spread evenly over 85 % of the scene.
export const sampleWords = (text: string, durationInFrames: number): Word[] => {
  const toks = text.split(/\s+/).filter(Boolean);
  const span = durationInFrames * 0.85;
  return toks.map((w, i) => ({
    word: w,
    startFrame: Math.round((i / toks.length) * span),
    endFrame: Math.round(((i + 0.85) / toks.length) * span),
  }));
};

const make = (
  id: string,
  title: string,
  seconds: number,
  text: string,
  props: Record<string, unknown>,
  component: any,
  cost: any,
  composition: Composition,
  assets: AssetInfo[] = [],
  camera?: CameraFn
): LabEntry => {
  const durationInFrames = Math.round(seconds * FPS);
  const meta: SceneMeta = {
    id,
    title,
    cost,
    durationInFrames,
    fps: FPS,
    width: 1920,
    height: 1080,
    props,
    composition,
    assets,
    words: sampleWords(text, durationInFrames),
    text,
    status: 'example',
  };
  return {component, meta, camera};
};

export const exampleScenes: Record<string, LabEntry> = {
  stat_ring: make(
    'stat_ring',
    'Stat ring',
    6,
    'Seventy percent of the players said the ending ruined the whole game for them.',
    {value: 70, label: 'of players disagreed', unit: '%', syncWord: 'seventy'},
    StatRing,
    statCost,
    'overlay',
    [],
    statCamera
  ),
  timeline_reveal: make(
    'timeline_reveal',
    'Timeline reveal',
    9,
    'It premiered in 1999, the sequel flopped in 2003, a cult following grew by 2010 and a remake was announced in 2021.',
    {
      events: [
        {when: '1999', label: 'The film premieres', word: 'premiered'},
        {when: '2003', label: 'The sequel flops', word: 'flopped'},
        {when: '2010', label: 'A cult following grows', word: 'cult'},
        {when: '2021', label: 'A remake is announced', word: 'remake'},
      ],
    },
    TimelineReveal,
    timelineCost,
    'inset'
  ),
  quote_moment: make(
    'quote_moment',
    'Quote moment',
    7,
    'And then he said the line that everybody still remembers.',
    {quote: 'Every man dies. Not every man really lives.', author: 'Braveheart', highlight: ['lives']},
    QuoteMoment,
    quoteCost,
    'replace',
    [{id: 'hero', width: 1920, height: 1080, aspect: 1.78, ok: false}]
  ),
  pip_commentary: make(
    'pip_commentary',
    'PiP commentary',
    7,
    'At first it looked like a fair trade, but the deal had already been betrayed before anyone signed.',
    {label: 'BEFORE', word: 'Betrayed', note: 'The deal is already broken', syncWord: 'betrayed'},
    PipCommentary,
    pipCost,
    'overlay',
    [{id: 'ref', width: 1920, height: 1080, aspect: 1.78, ok: false}],
    pipCamera
  ),
  layered_reveal: make(
    'layered_reveal',
    'Layered reveal',
    6,
    'He walked out of the vault and he never came back.',
    {lines: ['He', 'never', 'came back'], syncWord: 'never'},
    LayeredReveal,
    layeredCost,
    'replace',
    [
      {id: 'hero', width: 1920, height: 1080, aspect: 1.78, ok: false},
      {id: 'subject', width: 800, height: 1000, aspect: 0.8, ok: false},
    ]
  ),
  pin_diagram: make(
    'pin_diagram',
    'Pin diagram',
    8,
    'They met at the vault, crossed the courtyard and waited on the roof for the signal.',
    {spots: [{x: 0.28, y: 0.58, label: 'The vault', word: 'vault'}, {x: 0.5, y: 0.7, label: 'The courtyard', word: 'courtyard'}, {x: 0.72, y: 0.34, label: 'The roof', word: 'roof'}]},
    PinDiagram,
    pinCost,
    'overlay',
    [],
    pinCamera
  ),
  title_segment: make(
    'title_segment',
    'Title segment',
    3,
    'Part two. The heist.',
    {kicker: 'PART TWO', title: 'The Heist', subtitle: 'Three days earlier', background: 'still'},
    TitleSegment,
    titleCost,
    'replace',
    [{id: 'hero', width: 1920, height: 1080, aspect: 1.78, ok: false}]
  ),
};
