# Recap Studio helper kit: THE REFERENCE (kit version 3)

Part 2 of 3 (part 1 `CONTRACT.md` has the rules, part 3 `STYLE_GUIDE.md` the design advice).
Everything here is imported with `import {...} from '@kit'`. Names that are not in this list do not exist and make a scene fail.

**Layout:** `SceneFrame({theme, layout, children, backdrop?, vignette?, align?, scrim?})`, `contentBox(layout)` -> `{left, top, width, height, right, bottom}`.
`SceneFrame` draws a themed background in `inset` / `replace`. In `overlay` it draws NO background, only a scrim over the footage
(`scrim` 0..1, default 0.35, `scrim={0}` for none) and a vignette. `backdrop` is a full-bleed layer behind the content that ignores the safe zones.
`children` sit in the centred safe box; to place things freely, make a `position: 'absolute'` wrapper with the size of `contentBox(layout)`.

**Pictures (new in kit 2):**
- `Footage({zoom?, pan?, focus?, start?, end?, grade?, blur?, dim?, tint?, tintAmount?, fit?, shape?, radius?, frameColor?, frameWidth?, opacity?, style?})`
  the segment's own clip. It FILLS ITS PARENT: give the parent a size and position. Draws nothing in `replace`.
  In `overlay` the footage is already underneath, so a `<Footage>` inside the scene is a second copy (inset window, picture-in-picture).
- `Still({id, ...same props})` a named still from `assets` (a film frame or a project image the script asked for). Slow push-in by default
  (`zoom={1}` holds still). If the asset is missing it draws a plain dark gradient, so never depend on it being there: check `assets.hero?.ok`.
- Props: `zoom` a number (constant) or `[from, to]` (eased over `start..end` frames, default the whole scene);
  `pan` `[x, y]` or `[x0, y0, x1, y1]` in fractions of the frame (0.05 = 5 %), it never pans past the picture edge;
  `focus` `[0.5, 0.5]` zoom origin; `grade` one of `'none' 'noir' 'warm' 'cold' 'faded' 'vivid' 'dream' 'night'` or
  `{brightness, contrast, saturate, sepia, hue, gray}`; `blur` px (slow); `dim` 0..1 black wash; `tint` colour + `tintAmount`;
  `fit` `'cover' | 'contain'`; `shape` `'rect' | 'rounded' | 'circle' | 'slant'` (+ `radius` for rounded); `frameColor`, `frameWidth` outline;
  `style` size / position of the frame (default fills the parent).
- `useSceneInfo()` -> `{composition, hasFootage, assets}` (the same information as the props, for helper components).
- `export const camera: CameraFn = ({frame, durationInFrames, fps, words, props, theme, layout}) => ({zoom?, panX?, panY?, focus?, grade?, blur?, dim?, tint?, tintAmount?})`
  optional, only used in `overlay`: moves and grades the footage UNDER the scene as a pure function of `frame` (no hooks).
  Example: `({frame, durationInFrames}) => ({zoom: 1 + 0.1 * progress(frame, 0, durationInFrames), grade: 'noir', dim: 0.25})`.
  Use it for a push-in, a slow drift, a grade shift or a dim exactly when a graphic lands. `CameraFn` and `CameraState` are exported types.

**Motion:** `ease.{out,inOut,in,back,linear}`, `springs.{soft,smooth,snappy,bouncy}`, `progress(frame, from, to, easing?)` (0..1 clamped),
`fadeOut(frame, total, frames?)`, `stagger(i, step?)`, `useEntrance(delay?, springName?)` (hook, 0..1), `wobble(frame, period, amount, phase)`,
`lerp`, `clamp01`.

**Text:** `RevealText({text, start?, step?, startFrames?, mode: 'words'|'chars', size, color, font?, weight?, highlight?, highlightColor?, align?, lineHeight?, rise?, uppercase?, letterSpacing?})`,
`wordStart(words, phrase, fallback)`, `findWords(words, phrase, fromIndex?)` -> `{index, start, end} | null`, `spokenIndex(words, frame)`, `useSpokenIndex(words)`, `normWord(s)`.

**Numbers and charts:** `AnimatedCounter({to, from?, start?, duration?, decimals?, prefix?, suffix?, thousands?, style?})`,
`RingChart({value 0-100, size, stroke?, start?, duration?, color, trackColor, glow?, children})`,
`BarChart({items: [{label, value, color?}], width, rowHeight?, gap?, max?, start?, step?, duration?, color, trackColor, labelColor, valueColor?, font?, suffix?, decimals?})`,
`LineChart({points: number[] | {x,y}[], width, height, start?, duration?, color, strokeWidth?, smooth?, area?, gridColor?, dot?})`, `formatNumber(v, decimals?)`.

**Toolkit (new in kit 3: slide-free looks).** Everything draws ON the picture; pictures still come only from `<Footage>` / `<Still>`.
- **Picture-in-picture:** `pipRect(layout, {side?: 'left'|'right'|'top'|'bottom'|'center', size?, aspect?, margin?})` -> `{left, top, width, height}` (16:9: a window at that side of the safe box;
  9:16: the same call gives a window on top of the box, `side: 'bottom'` keeps it at the bottom). `PipFrame({rect, start?, end?, enter?: 'pop'|'slide'|'wipe'|'drop', from?, shape?: 'rect'|'rounded'|'circle'|'slant', radius?, borderColor?, borderWidth?, shadow?, tilt?, float?, label?, labelColor?, labelBg?, labelFont, children})`.
  No children = the segment's own clip. In `overlay` give it a `<Still>` or a differently zoomed / graded `<Footage>`, since the clip already plays underneath. `end` = frame it starts to leave (default 14 frames before the end).
- **Layers and cut-outs:** `ParallaxLayer({depth 0..1, travel?, dir?, start?, end?, style?, children})` drifts with the scene (far = small depth, near = big depth), fills its parent, never shows its edges.
  `MaskReveal({kind?: 'wipe-left'|'wipe-right'|'wipe-up'|'wipe-down'|'circle'|'diagonal'|'split', start?, duration?, exit?, origin?, children})` reveals through a moving mask; `maskPath(kind, p)` gives the clip-path.
  `CutOut({id, outline?, outlineWidth?, shadow?, float?, start?, style, ...Still props})` a transparent PNG asset drawn as a sticker (outline + shadow + gentle float). `style` must give it a position and size (`right`, `bottom`, `width`, `height`). It counts as `medium` (drop-shadow filters).
- **Kinetic type:** `SlamWord({text, at, size, color, font?, from?, shake?, uppercase?, shadow?})` one big word that slams in; `SpokenText({words, size, color, activeColor, dimColor?, window?, grow?})` the narration as live text with the spoken word big (a design element, not a second caption bar);
  `TypeOn({text, start?, framesPerChar?, size, color, caret?})` typewriter; `StackedWords({lines: [{text, size?, color?, at?}], size, color, start?, step?, align?, seed?})` lines of falling size, each entering from a different side.
- **Annotations on the picture** (positions are pixels of the whole frame: `pt(layout, fx, fy)` converts fractions, so 16:9 and 9:16 both work; put them in a wrapper that covers the frame):
  `Ping({at, start?, color, size?, rings?, exit?})`, `Arrow({from, to, start?, duration?, color, width?, curve?, head?, exit?})`,
  `Callout({at, label, sub?, theme, layout, start?, exit?, side?: 'auto'|'left'|'right'|'up'|'down', distance?, size?, color?, clamp?: false to place exactly})`,
  `Marker({kind?: 'circle'|'box'|'underline', rect: {x, y, width, height}, start?, duration?, color, strokeWidth?, pad?, exit?})`,
  `RouteLine({points: [{x, y}], start?, duration?, color, width?, dot?, stops?, exit?})` a route that draws itself with a travelling dot.
- **Camera presets** for `export const camera` (pure functions, mix them with `combineCamera(a, b, ...)`): `camMoves.pushIn / pullBack(frame, total, {amount?, from?, to?, focus?, easing?})`,
  `camMoves.driftLeft / driftRight / driftUp / driftDown(frame, total, {amount?})`, `camMoves.dolly(frame, total, {amount?, dir?})`, `camMoves.punchIn(frame, at, {amount?, frames?, hold?, focus?})` (lands on a beat: use `wordStart`),
  `camMoves.shake(frame, at, {amount?, frames?})`, `camMoves.mood(frame, at, {grade, dim?, frames?})`. Example: `combineCamera(camMoves.pushIn(frame, durationInFrames), camMoves.punchIn(frame, beat), {grade: 'noir'})`.
- **Transitions inside a scene:** `TransitionIn({kind?, frames?, start?, color?})` and `TransitionOut({kind?, frames?, start?, color?})` with kind `'wipe-left'|'wipe-right'|'wipe-up'|'wipe-down'|'iris'|'flash'|'dip'|'bars'`; put them LAST in the scene (they draw on top).
  The tool also draws a transition between segments, so use these only when the brief asks for a designed entrance or exit (and the script gives that segment `"transition": "cut"`), and keep them 6 to 12 frames.

**Shapes:** `DrawPath({d, frame, start?, duration?, stroke, strokeWidth?, fill?, opacity?})` (inside an `<svg>`), `polylinePath(points)`, `smoothPath(points)`,
`arcPath(cx, cy, r, startDeg, endDeg)`.

**Particles:** `Particles({count?, seed?, color, mode: 'ambient'|'burst'|'rise', start?, duration?, size?, spread?, originX?, originY?, opacity?, period?})` (max 80).

**Theme helpers:** `withAlpha('#ffd23f', 0.4)`, `energyOf(theme)` -> `{speed, amp}` (scale your animation speed / distance by them so calm / punchy / chaotic themes feel different).

Everything else (React, `interpolate`, `spring`, `Easing`, `random`, `useCurrentFrame`, `useVideoConfig`, `AbsoluteFill`, `Sequence`, `Series`) comes from `'remotion'` / `'react'`.

## Reference scenes

`remotion/scenes_examples/` has seven complete working scenes: `stat_ring` (overlay + `camera`),
`timeline_reveal` (inset, footage in a slanted frame), `quote_moment` (replace, kinetic type over a `<Still>`),
`pip_commentary` (overlay, picture-in-picture window + callout + camera presets), `layered_reveal` (replace, parallax layers + cut-out + stacked words + in-scene wipe),
`pin_diagram` (overlay, ping / marker / arrow / callout / route), `title_segment` (replace, a title / intro / outro over a graded still or the segment's own clip).
They show the kit and the structure. They are NOT layouts to copy: see `STYLE_GUIDE.md`.

**9:16 stacked layout (no new names, kit version still 3).** In a vertical film the tool may draw a `replace` scene only in the *panel* under the picture window, and an `overlay` scene only on the picture window; `inset` scenes keep the whole frame. The scene does not need to know: `width`, `height` and `layout` describe the box it is drawn in (a wide box, so `layout.portrait` is false there), `contentBox(layout)`, `pipRect(layout)` and `pt(layout, fx, fy)` stay inside it, and anything outside the box is clipped. Keep using those helpers instead of pixel numbers and the scene works in 16:9, full-frame 9:16 and stacked 9:16.
