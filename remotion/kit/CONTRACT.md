# Recap Studio scene contract: THE RULES (kit version 3)

This file is part 1 of 3. The tool ENFORCES it: a scene that breaks a rule is replaced by a plain fallback.
Part 2 (`KIT.md`) lists the helper kit names and props. Part 3 (`STYLE_GUIDE.md`) is design advice that is not enforced.

A scene is ONE .tsx file that draws the picture of one segment of the video (a stat, a timeline, a quote, a comparison,
a visual metaphor, a graphic on the footage). The spoken captions and the transitions are drawn
on top by the tool; do not draw those yourself (and do not draw chapter cards, lower thirds, rank stamps or badges: movie recaps have none).

## The file

```tsx
import React from 'react';
import {useCurrentFrame, interpolate, spring, random} from 'remotion';
import {SceneFrame, SceneProps, contentBox, Footage, ease, progress} from '@kit';

export const cost = 'low';            // 'low' | 'medium' | 'high'  (be honest, see "Cost")

const MyScene: React.FC<SceneProps<{value?: number}>> = ({durationInFrames, fps, props, theme, words, layout, composition, assets}) => {
  const frame = useCurrentFrame();    // 0 = first frame of THIS scene
  const box = contentBox(layout);     // where content may go
  return <SceneFrame theme={theme} layout={layout}>{/* ... */}</SceneFrame>;
};

export default MyScene;               // required
```

Optional exports: `export const camera` (moves and grades the footage under an overlay scene, see `KIT.md`) and
`export const hits` was for sound effects; sound effects are shelved, so do not write it (it is ignored).

## What you receive (SceneProps)

| prop | meaning |
| --- | --- |
| `durationInFrames`, `fps` | length of the scene. It can be anything from 1 s to 60 s: never assume a length. |
| `width`, `height` | 1920x1080 (16:9) or 1080x1920 (9:16). The scene must work in BOTH. |
| `props` | the data for this scene (from the script's `motion.data`). Every field may be missing: use defaults. |
| `theme` | `theme.palette.{bg,bg2,fg,muted,accent,accent2,good,bad}`, `theme.fonts.{heading,body}`, `theme.energy` |
| `words` | the narration: `{word, startFrame, endFrame}` counted from the scene start. May be an estimate. May be empty. |
| `layout` | `{portrait, u, safeSide, safeTop, safeBottom, captionBottom}`. `u` = 1 at 1080 px: multiply sizes by it. |
| `composition` | `'overlay' \| 'inset' \| 'replace'`: how the scene sits on the footage (below). Set by the script, not by you. |
| `assets` | the named stills the script asked for: `{hero: {id, width, height, aspect, ok}}`. Draw them with `<Still id="hero" />`. |

## Compositions (the script chooses one per scene)

- `overlay`: the segment's footage plays underneath and your scene draws ON it. `SceneFrame` has no background here
  (only a soft scrim). Do not paint a full-frame opaque background: it would hide the footage. Default for segments with footage.
- `inset`: your scene has its own background and places the footage itself with `<Footage>` (inside a frame, a shape, a window).
- `replace`: your scene is the whole picture (pure data scenes, or a segment with no footage). `<Footage>` draws nothing here.

## Rules (the tool checks these)

1. Imports ONLY from `'remotion'`, `'react'` and `'@kit'`. No other packages, no relative imports.
2. From `'remotion'` you may NOT use: `Audio`, `Video`, `OffthreadVideo`, `Img`, `IFrame`, `staticFile`, `delayRender`,
   `continueRender`, `getInputProps`. Pictures come ONLY through `<Footage>` (the segment's own clip) and
   `<Still id="...">` (a still the script asked for) from `'@kit'`; they take no file path. No fonts or images from files or the internet.
3. No network (`fetch`, `XMLHttpRequest`, URLs in strings), no `eval`, `Function`, dynamic `import()`, `window`,
   `document`, `localStorage`, `setTimeout`, `setInterval`, `requestAnimationFrame`.
4. Everything must be a pure function of the frame number. No `Math.random()` (use `random('seed')` from remotion),
   no `Date`, no `performance.now()`, no state that changes over time. Animate with `useCurrentFrame()`,
   `interpolate`, `spring`, or the kit's `progress`, `useEntrance`, `RevealText` ... The `camera` export is a plain function (no hooks).
5. Use `layout` and `contentBox(layout)` for positions and `layout.u` for sizes. Never hard-code 1920 or 1080.
   Keep important text inside `contentBox`: the spoken captions sit below it. Backgrounds and footage may bleed to the edges.
6. Export a default component and `export const cost = 'low' | 'medium' | 'high'`.
7. Handle missing data: `props.items ?? []`, `props.value ?? 50`, `assets.hero?.ok`. A crash replaces the whole scene.
8. In `inset` and `replace` start with `<SceneFrame theme={theme} layout={layout}>` (themed background + safe content area) or
   draw your own full-frame background from `theme.palette`. In `overlay` use `<SceneFrame>` too (it becomes a scrim) or nothing.
9. Use theme colours and fonts, never fixed hex colours for the main look: the same scene must suit different movies.

## Cost (this video is rendered on a laptop without a graphics card)

- `low`: a handful of shapes and text, no filters. Default choice when the scene is only shapes and text.
- `medium`: footage with a `grade`, up to about 60 particles, a few `drop-shadow` or gradients, SVG with up to a few hundred elements.
  Using `<Footage>` or `<Still>` with a grade or a dim is `medium`; so are `CutOut` (drop-shadows) and a `PipFrame` that holds a picture. Annotations (`Ping`, `Arrow`, `Callout`, `Marker`, `RouteLine`), kinetic type, camera presets and in-scene transitions are `low`.
- `high`: heavy filters (`blur()` on large areas, `feTurbulence`), more than 60 particles, thousands of SVG nodes, several
  `<Footage>` copies at once. The whole film has a small budget for `high` (about one scene in eight, never more than two):
  use it only for the one moment that earns it, and keep it short. Large `blur()`, `mix-blend-mode` and `backdrop-filter` are slow: prefer gradients.

## Timing against the narration

```tsx
const t = wordStart(words, 'betrayed', 30);   // frame where "betrayed" is spoken, or 30 if it is not found
const k = spring({frame: frame - t, fps, config: springs.snappy});
```
Do not rely on it: `words` can be an estimate, so animations must also look fine at their fallback time.
Keep beats at least ~0.4 s apart and let the main idea be readable for at least 1.5 s before the end.
