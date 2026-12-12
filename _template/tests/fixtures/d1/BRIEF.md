# Character: Skater  (id: skater)

A pre-built South Park style paper-cutout character that already exists in my project. Do NOT redraw it and do NOT write new artwork for it. Animate it by importing it and driving its props from useCurrentFrame().

## Look (for your reference only)
skin #6e3f24, head: beanie_locs, outfit: hoodie (#1d1e21 / #5fd34d), bottoms: pants #1a1b1e, shoes: sneakers #d92626, eyewear: none, bandana mask: yes.

## Import
```tsx
import {CharacterRig} from '../components/characters/CharacterRig';
import {skaterCharacter} from '../lib/characters/skater';

<CharacterRig character={skaterCharacter} size={900} x={510} y={40} pose={{head: 'front', mouth: 'ah_open'}} />
```
- Never edit src/components/characters/CharacterRig.tsx, src/lib/characters/*.ts, or the images in public/characters/. Only import them.
- The rig draws in a square box. size = box width and height in px. x, y = top-left of that box. The character is horizontally centered in the box, feet at about 95% of the box height, head top at about 4%. flip={true} mirrors it.
- Several characters in one scene: render several <CharacterRig> elements, each with its own character definition, x, size and pose. Later elements draw on top.
- All animation must come from useCurrentFrame(); pass a fresh pose object each frame. Only the props below exist.

## Pose props (all optional, defaults shown in CharacterRig.tsx)
- head: front, three_quarter_l, three_quarter_r, profile_l, profile_r, back_view
- eyes: neutral, blink, wide_shock, unimpressed, angry, squint, look_side, happy_arc
- mouth: closed, mbp_pressed, ah_open, ee_teeth, oh_round, woo_small, fv_bite, lth_tongue, smile, shock_scream  (mouths only show when bandana is 'down', and never on back_view)
- handL / handR: mitten, open_fingers, point, peace, thumbs_up, fist, grip_board, hip_rest, open_palm, pinch_explain, middle_finger
- legs: idle, step_left, step_right, kick_out, jump_tuck, sit_squat  (front and back views; in back_view the matching back_<pose> art is used automatically)
- bandana: 'up' | 'down'
- pupilX, pupilY (iris offset in rig units, about -30..30 and -36..36; use small values for subtle eye darts, they slide under nothing so avoid large values with angry/squint eyes). Use them to make the character look around or at another character.
- headTilt (deg, about -22..22), headBobY (negative = up, about -8..-14 for talking), torsoLean (deg, about -12..12)
- armL, armR (deg about the shoulder; 0 = hanging down; armL positive raises the left arm out, armR negative raises the right arm out)
- armLenL, armLenR (percent 40..100). Characters have NO elbows: shorten the sleeve to bring a hand toward the face, and swap the hand pose.
- board: 'hand' | 'ride' | 'hidden' (skateboard; default hidden)
- hopY (whole-body hop, negative = up, -20..-34), hopRot (whole-body rock, about +-5)
- profile heads (profile_l, profile_r) switch the body to a side view: arms and torso are replaced by a side body, and legs use sideLegFront / sideLegBack (degrees, swing about +-22).
- back_view switches the body to dedicated back art (torso_back, arm_*_back, hand 'back', legs back_*): no front details, heel-view shoes, and backpack / wings drawn over the back. Hand poses are ignored in back view.

## South Park animation style (follow it)
- Cut-out motion: swap mouth, eye and hand poses instantly. No easing or morphing between swaps.
- Lip sync: change mouth every 2 to 3 frames on speech, return to 'closed' in pauses. Blink with eyes 'blink' for 3 frames every 70 to 90 frames.
- Walk = waddle: hop with hopY and rock with hopRot, hop apex about every 6 frames, linear/stepped, not floaty.
- Turning: front, three_quarter_l, profile_l, back_view, profile_r, three_quarter_r.
- Hold for emphasis: use hopY -30 for shock, armL/armR for gestures.

## Minimal scene skeleton
```tsx
import React from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig} from 'remotion';
import {CharacterRig} from '../components/characters/CharacterRig';
import {skaterCharacter} from '../lib/characters/skater';

export const meta = {id: 'My-Scene', durationInFrames: 240, fps: 30, width: 1920, height: 1080, defaultProps: {}};

const MyScene: React.FC = () => {
  const frame = useCurrentFrame();
  const {height} = useVideoConfig();
  return (
    <AbsoluteFill style={{background: '#cfe6f7'}}>
      <CharacterRig character={skaterCharacter} size={height * 0.9} x={300} y={60} pose={{mouth: frame % 6 < 3 ? 'ah_open' : 'closed', bandana: 'down'}} />
    </AbsoluteFill>
  );
};
export default MyScene;
```
A working example is already in src/compositions/Skater-Demo.tsx.
