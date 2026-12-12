# Recap Studio scene style guide (part 3 of 3: advice, NOT enforced)

Nothing here is checked by the tool, which is exactly why it matters: a scene can pass every rule and still look like a
school PowerPoint. The goal is a film that looks EDITED: layered, moving, varied, and tied to the picture and the voice.

## What makes a scene look like a slideshow (avoid)

- a centred card or title on a flat background, with the footage gone;
- a full-screen graphic where a picture-in-picture window would do (give the footage a window, a shape or a corner, and let it play);
- a plain solid or generic gradient background: use a real frame of the film (`<Still>`), a graded clip, or a subtle texture instead;
- a loud gradient "AI look": if you need a gradient, keep it two close tones at low contrast;
- random flashes or glitches between scenes: the tool owns transitions, a scene only gets a flash when the brief asks for one;
- every element sliding in from the same side with the same easing, then sitting still;
- a bulleted look: items stacked at equal size, equal spacing, equal weight;
- one size of text for everything, centred, with the same margins as the other scenes;
- copying the layout of a reference scene or of the previous scene. The references teach the kit, not a layout.

## What to do instead

1. **Put graphics ON the picture.** If the segment has footage, the default is `overlay`: let it keep playing, and design the
   graphic as part of the shot. Use `camera` to push in, drift or drain the colour at the moment a number lands. Use `inset` when the
   footage should live in a frame, a window or a shape that the design controls. Use `replace` only for a pure data moment.
2. **Layer.** Aim for three layers: the picture, a graphic layer (shapes, lines, numbers), and a type layer. Offset them in depth
   with different speeds (a slow background push, a medium graphic, a fast piece of text).
3. **Scale contrast.** One element is much bigger than the rest (a number at 4x the label, one word at 2x the line). Let it bleed
   off-centre or off the edge, anchor things to the thirds or to a corner, leave empty space on purpose.
4. **Vary the motion.** Different elements enter differently (a word slams in, a line draws, a shape wipes, a block scales from its
   corner). Use overshoot for impact, soft eases for calm. Put a small continuous motion under everything (slow push, drift), so
   nothing is ever frozen. Match speed and amplitude to `theme.energy` (see `energyOf`).
5. **Tie it to the voice.** Land the main beat on the word that is spoken (`wordStart`, `findWords`). Typography can BE the motion:
   words appearing when they are said, key words larger, a number counting while the narrator says it.
6. **One idea per scene.** One fact, one comparison, one quote. A scene is 2 to 8 seconds: a clear start, one change every 2 to 4 s,
   a held end state in the last second.
7. **Use the picture.** If `assets` has a still, give it a role (a backdrop under a grade, a cut-out beside the text, a window with
   `shape`). Grade footage (`'noir'`, `'faded'`, `'night'`) so graphics sit on it cleanly; dim it a little behind text.
8. **Stay consistent with the film.** Same theme, similar type scale as the neighbouring scenes (listed in your brief), but a
   different arrangement from them.
9. **Respect the safe zones.** Text inside `contentBox`; the captions sit below it. In 9:16 stack vertically (picture or number on top,
   text below) instead of shrinking the 16:9 layout.
10. **Reach for the toolkit before a card.** A fact about the shot: `Ping` + `Callout` + `Marker` pinned to it. A comparison or a "before": a `PipFrame` window next to the playing film. A person or object: a `CutOut` on its own parallax depth over a graded still. A journey: `RouteLine`. The beat: `camMoves.punchIn` / `shake` on the word, `SlamWord` for the one big word. A designed exit (a flash on an impact): `TransitionOut`, with `"transition": "cut"` in the script.
11. **Be honest about cost.** Footage with a grade is `medium`. Keep `high` for the one moment per film that needs it.
