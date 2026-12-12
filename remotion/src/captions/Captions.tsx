import React, {useMemo} from 'react';
import {interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {makeLayout} from '../layout';
import {Style, Word} from '../types';

// Word-by-word captions. Everything is derived from the word frames in timeline.json, so it
// stays in sync with the voice by construction. Five looks: clean | bold | karaoke | pill | oneword.
// pill = like karaoke, but the spoken word sits on a fully rounded pill (text colour: highlight_text).
// oneword = one big word at a time, the spoken word in the highlight colour. Both keep the highlight on a word
// until the next one starts (activeIndex is sticky), so it never flickers off in the gaps.

type Page = {words: Word[]; start: number; end: number};

const SENTENCE_END = /[.!?…]["')\]]*$/;
const SOFT_BREAK = /[,;:—–]["')\]]*$/;

const defaults = {
  clean: {maxWords: 7, maxChars: 44},
  bold: {maxWords: 3, maxChars: 22},
  karaoke: {maxWords: 5, maxChars: 34},
  pill: {maxWords: 4, maxChars: 28},
  oneword: {maxWords: 1, maxChars: 60},
};

export const buildPages = (
  words: Word[],
  fps: number,
  maxWords: number,
  maxChars: number,
  segmentFrames: number
): Page[] => {
  const pages: Word[][] = [];
  let cur: Word[] = [];
  let chars = 0;
  for (const w of words) {
    const prev = cur[cur.length - 1];
    const gap = prev ? w.startFrame - prev.endFrame : 0;
    const full = cur.length >= maxWords || chars + w.word.length + 1 > maxChars;
    const afterSentence = prev ? SENTENCE_END.test(prev.word) : false;
    const afterSoft = prev ? SOFT_BREAK.test(prev.word) && cur.length >= 3 : false;
    if (prev && (full || afterSentence || afterSoft || gap > fps * 0.5)) {
      pages.push(cur);
      cur = [];
      chars = 0;
    }
    cur.push(w);
    chars += w.word.length + 1;
  }
  if (cur.length) pages.push(cur);

  return pages.map((ws, i) => {
    const start = ws[0].startFrame;
    const lastEnd = ws[ws.length - 1].endFrame + Math.round(fps * 0.5);
    const nextStart = i + 1 < pages.length ? pages[i + 1][0].startFrame : segmentFrames;
    return {words: ws, start, end: Math.max(start + 2, Math.min(lastEnd, nextStart))};
  });
};

export const Captions: React.FC<{words: Word[]; style: Style; segmentFrames: number; box?: {bottom: number; side: number} | null}> = ({
  words,
  style,
  segmentFrames,
  box,
}) => {
  const frame = useCurrentFrame();
  const {fps, width, height} = useVideoConfig();
  const cc = style.captions;
  const L = makeLayout(width, height);
  const look = cc.style;
  const d = defaults[look] ?? defaults.karaoke;
  const oneWord = look === 'oneword';
  const maxWords = oneWord ? 1 : cc.max_words > 0 ? cc.max_words : L.portrait ? Math.min(d.maxWords, look === 'clean' ? 5 : 4) : d.maxWords;
  const maxChars = L.portrait ? Math.round(d.maxChars * 0.75) : d.maxChars;

  const pages = useMemo(
    () => buildPages(words, fps, maxWords, maxChars, segmentFrames),
    [words, fps, maxWords, maxChars, segmentFrames]
  );

  const page = pages.find((p) => frame >= p.start - 1 && frame < p.end);
  if (!page) return null;

  const upper = cc.uppercase === null || cc.uppercase === undefined ? look === 'bold' : cc.uppercase;
  const sizeBase = look === 'bold' ? 86 : look === 'oneword' ? 112 : look === 'karaoke' ? 62 : look === 'pill' ? 58 : 52;
  const fontSize = sizeBase * L.u * (cc.size || 1) * (L.portrait ? 1.05 : 1);
  const accent = style.accent;
  const local = frame - page.start;

  // the page pops in with a little spring (bold and karaoke) or fades in (clean)
  const pop = spring({frame: local + 1, fps, config: {damping: 14, stiffness: 220}, durationInFrames: 10});
  const fadeIn = interpolate(local, [-1, 2], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const fadeOutRaw = interpolate(frame, [page.end - 3, page.end], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  // oneword changes page on every word: no page fade / pop there (it would flicker); the word itself pops instead
  const fadeOut = oneWord ? 1 : fadeOutRaw;
  const pageScale = look === 'clean' || look === 'pill' || oneWord ? 1 : interpolate(pop, [0, 1], [0.88, 1]);

  const baseBottom = (box ? box.bottom : L.captionBottom) + (look === 'bold' ? Math.round(height * 0.04) : 0);
  const bottom =
    cc.position === 'middle' ? Math.round(height * 0.42) : cc.position === 'top' ? Math.round(height * 0.78) : baseBottom;
  const textColor = cc.color || '#ffffff';
  const hiColor = cc.highlight || accent;
  const hiMode = cc.highlight_mode || (look === 'karaoke' ? 'box' : 'text');
  const hiTextColor = cc.highlight_text || '#111111'; // text colour on the highlight box / pill
  const panel = cc.background || (look === 'clean' && style.overlays.boxes ? 'box' : 'none');

  const activeIndex = (() => {
    let a = -1;
    page.words.forEach((w, i) => {
      if (frame >= w.startFrame) a = i;
    });
    return a;
  })();

  return (
    <div
      style={{
        position: 'absolute',
        left: box ? box.side : L.safeSide,
        right: box ? box.side : L.safeSide,
        bottom,
        display: 'flex',
        justifyContent: 'center',
        pointerEvents: 'none',
        opacity: oneWord ? 1 : Math.min(fadeIn, fadeOut),
        transform: `scale(${pageScale})`,
        transformOrigin: '50% 100%',
        fontFamily: style.font,
      }}
    >
      <div
        style={{
          textAlign: 'center',
          lineHeight: 1.18,
          fontSize,
          fontWeight: cc.weight || 800,
          fontFamily: cc.font || undefined,
          textTransform: upper ? 'uppercase' : 'none',
          letterSpacing: look === 'bold' ? 1 * L.u : 0,
          padding: panel !== 'none' || look === 'clean' ? `${0.22 * fontSize}px ${0.5 * fontSize}px` : 0,
          background: panel !== 'none' ? 'rgba(0,0,0,0.55)' : 'transparent',
          borderRadius: panel === 'pill' ? 999 : panel === 'box' ? 0.2 * fontSize : look === 'clean' ? 0.35 * fontSize : 0,
          maxWidth: '100%',
        }}
      >
        {page.words.map((w, i) => {
          const spoken = i < activeIndex;
          const current = i === activeIndex;
          const wp = current
            ? spring({frame: frame - w.startFrame, fps, config: {damping: 12, stiffness: 260}, durationInFrames: 8})
            : 1;
          const emph = !!w.emphasis;
          let color = textColor;
          let scale = 1;
          let bg = 'transparent';
          let shadow = `0 ${2 * L.u}px ${10 * L.u}px rgba(0,0,0,0.85)`;
          let stroke = '0px transparent';

          if (look === 'clean') {
            color = current ? hiColor : textColor;
            scale = current ? 1 + 0.08 * (1 - wp) : 1;
            shadow = `0 ${2 * L.u}px ${4 * L.u}px rgba(0,0,0,0.95), 0 ${3 * L.u}px ${16 * L.u}px rgba(0,0,0,0.8)`;
          } else if (look === 'bold') {
            color = current || emph ? hiColor : textColor;
            scale = (current ? 1.08 + 0.12 * (1 - wp) : 1) * (emph ? 1.1 : 1);
            stroke = `${Math.max(3, 7 * L.u)}px #000000`;
            shadow = `0 ${5 * L.u}px 0 rgba(0,0,0,0.9)`;
          } else if (look === 'pill') {
            // pill: the spoken word sits on a fully rounded pill; its text colour is highlight_text
            color = current ? hiTextColor : textColor;
            bg = current ? hiColor : 'transparent';
            scale = current ? 0.94 + 0.12 * Math.min(1, wp) : 1;
            if (current) shadow = 'none';
          } else if (look === 'oneword') {
            color = current ? hiColor : textColor;
            scale = current ? 0.94 + 0.12 * Math.min(1, wp) : 1;
            stroke = cc.outline === false ? '0px transparent' : `${Math.max(3, 6 * L.u)}px #000000`;
            shadow = `0 ${4 * L.u}px ${14 * L.u}px rgba(0,0,0,0.85)`;
          } else {
            // karaoke: every word is solid white (no grey, no fade); only the current word sits on an accent box
            color = current ? hiTextColor : textColor;
            bg = current ? hiColor : emph && !current ? 'rgba(255,255,255,0.12)' : 'transparent';
            scale = current ? 1 + 0.1 * (1 - wp) : 1;
          }

          // Settings > Captions can change how the spoken word stands out, whatever the style
          if (look === 'pill' || look === 'oneword') {
            if (cc.highlight_mode === 'none') {
              color = textColor;
              bg = 'transparent';
              scale = 1;
            }
          } else if (cc.highlight_mode === 'text' && look === 'karaoke') {
            color = current ? hiColor : textColor;
            bg = 'transparent';
          } else if (cc.highlight_mode === 'box' && look !== 'karaoke') {
            color = current ? hiTextColor : textColor;
            bg = current ? hiColor : 'transparent';
          } else if (cc.highlight_mode === 'none') {
            color = textColor;
            bg = 'transparent';
            scale = 1;
          }
          if (cc.outline && look !== 'bold' && look !== 'oneword') stroke = `${Math.max(2, 5 * L.u)}px #000000`;
          if (cc.outline === false && look === 'bold') stroke = '0px transparent';

          return (
            <span
              key={i}
              style={{
                display: 'inline-block',
                margin: look === 'pill' ? `0 ${0.03 * fontSize}px` : `0 ${0.14 * fontSize}px`,
                padding:
                  look === 'pill'
                    ? `0 ${0.2 * fontSize}px`
                    : look === 'karaoke' || (hiMode === 'box' && look !== 'oneword')
                    ? `0 ${0.14 * fontSize}px`
                    : 0,
                borderRadius: look === 'pill' ? 9999 : 0.18 * fontSize,
                background: bg,
                color,
                transform: `scale(${scale})`,
                textShadow: shadow,
                WebkitTextStroke: stroke,
                paintOrder: 'stroke fill',
              }}
            >
              {w.word}
            </span>
          );
        })}
      </div>
    </div>
  );
};
