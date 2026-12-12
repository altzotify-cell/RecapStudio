// R9.8 live preview page. NOT a Remotion root: it is bundled on its own by tools/build_preview.mjs (esbuild) and served by
// the Recap Studio next to the project's remotion_public_preview/ folder (same origin, so the Studio page can talk to it).
//
// It plays the REAL `MovieRecap` composition (footage, captions, scenes, transitions, finish, characters) with Remotion's
// <Player>, reading timeline_preview.json. Nothing here draws the final video: `recap.py remotion` is untouched.
//
// URL:      preview.html?project=<name>
// Messages from the Studio page (window.postMessage):
//   {type: 'recap-seek', id: 'd_04'} | {type: 'recap-seek', frame: 120}   jump (and pause)
//   {type: 'recap-play'} | {type: 'recap-pause'}
//   {type: 'recap-volume', value: 0..1}                                  the Studio's volume slider
//   {type: 'recap-reload'}                                               read timeline_preview.json again
//   {type: 'recap-captions', patch: {style:'pill', size:1.2, ...}, seek: true}   try a caption look INSTANTLY (nothing is saved or
//                                                                        rebuilt; seek jumps to a spoken moment). patch = the whole
//                                                                        set of caption settings to show, {} = as built.
// Messages to the Studio page:  {type: 'recap-ready', ...info} once, {type: 'recap-frame', frame, id} while the frame changes,
//                               {type: 'recap-state', playing} when play / pause happens (also from clicking the picture).
// URL flag embed=1 (the Studio's monitor): no own bar, no segment strip, no Player controls: the Studio draws the transport.
import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Player, PlayerRef} from '@remotion/player';
import {MovieRecap} from './MovieRecap';
import {Timeline} from './types';

declare global {
  interface Window {
    __recapPreview?: {frame: () => number; seek: (f: number) => void; play: () => void; pause: () => void; stats: () => unknown};
  }
}

const params = new URLSearchParams(window.location.search);
const project = params.get('project') || '';
const embed = params.get('embed') === '1';
const base = `/preview/${encodeURIComponent(project)}/public`;
(window as unknown as {remotion_staticBase: string}).remotion_staticBase = base;   // staticFile('clips/d_01.mp4') -> /preview/<project>/public/clips/d_01.mp4

type PreviewTimeline = Timeline & {preview?: {estimated?: string[]; built?: string}};

const css = `
  html,body{margin:0;background:#0b0b0b;color:#f5f5f5;font:12.5px/1.45 "Inter","Helvetica Neue","Segoe UI",system-ui,sans-serif;height:100%}
  #root{display:flex;flex-direction:column;height:100%}
  .bar{display:flex;gap:8px;align-items:center;padding:7px 12px;border-bottom:1px solid rgba(255,255,255,.16);flex-wrap:wrap;font-family:"JetBrains Mono","Cascadia Mono",ui-monospace,Menlo,Consolas,monospace;font-size:11px;letter-spacing:.04em;text-transform:uppercase}
  .badge{padding:2px 8px;border:1px solid rgba(255,255,255,.3);font-weight:600;font-size:10.5px}
  .badge.est{color:#f5b83d;border-color:#f5b83d}
  .badge.real{color:#4ade80;border-color:#4ade80}
  .muted{color:#7a7a7a}
  .stage{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;padding:${embed ? '0' : '8px'};box-sizing:border-box}
  .stage > div{max-width:100%;max-height:100%}
  .strip{display:flex;gap:2px;height:22px;margin:0 12px 10px;background:transparent}
  .seg{position:relative;border:1px solid rgba(255,255,255,.16);cursor:pointer;overflow:hidden;font:9.5px "JetBrains Mono","Cascadia Mono",ui-monospace,Menlo,Consolas,monospace;color:#a0a0a0;padding:3px 4px;box-sizing:border-box;white-space:nowrap;background:#0d0d0d}
  .seg:hover{border-color:#f5f5f5;color:#f5f5f5}
  .seg.est{border-style:dashed}
  .seg.now{background:#f5f5f5;color:#070707;border-color:#f5f5f5;font-weight:700}
  .err{margin:auto;padding:20px;max-width:520px;text-align:center}
  .err b{display:block;margin-bottom:6px;font-size:15px;letter-spacing:-.02em}
`;

const App: React.FC = () => {
  const ref = useRef<PlayerRef>(null);
  const [tl, setTl] = useState<PreviewTimeline | null>(null);
  const [error, setError] = useState('');
  const [frame, setFrame] = useState(0);
  const [version, setVersion] = useState(0);
  const [capPatch, setCapPatch] = useState<Record<string, unknown>>({});
  const seekMoment = useRef<() => void>(() => undefined);
  const lastPost = useRef(0);

  const load = useCallback(async () => {
    try {
      const res = await fetch(`${base}/preview_timeline.json?t=${Date.now()}`, {cache: 'no-store'});
      if (!res.ok) throw new Error(res.status === 404 ? 'The preview has not been built yet. Press Refresh preview.' : `HTTP ${res.status}`);
      const next = (await res.json()) as PreviewTimeline;
      if (!next.segments || !next.segments.length) throw new Error('The preview timeline has no segments.');
      setError('');
      setTl(next);
      setVersion((v) => v + 1);
    } catch (e) {
      setError(String((e as Error).message || e));
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const seekFrame = useCallback((f: number, pause = true) => {
    const p = ref.current;
    if (!p) return;
    if (pause) p.pause();
    p.seekTo(Math.max(0, Math.floor(f)));
  }, []);

  const seekId = useCallback((id: string) => {
    const s = tl?.segments.find((x) => x.id === id);
    if (s) seekFrame(s.startFrame + 1);
  }, [tl, seekFrame]);

  useEffect(() => {
    const onMsg = (ev: MessageEvent) => {
      if (ev.origin !== window.location.origin) return;
      const d = ev.data;
      if (!d || typeof d !== 'object' || typeof d.type !== 'string' || !d.type.startsWith('recap-')) return;
      if (d.type === 'recap-reload') { setCapPatch({}); void load(); }
      else if (d.type === 'recap-captions') {
        setCapPatch(d.patch && typeof d.patch === 'object' ? d.patch : {});
        if (d.seek && !ref.current?.isPlaying()) setTimeout(() => seekMoment.current(), 30);   // never yank a film that is playing
      }
      else if (d.type === 'recap-volume') { const v = Number(d.value); if (v >= 0 && v <= 1) ref.current?.setVolume(v); }
      else if (d.type === 'recap-play') ref.current?.play();
      else if (d.type === 'recap-pause') ref.current?.pause();
      else if (d.type === 'recap-seek') {
        if (typeof d.frame === 'number') seekFrame(d.frame);
        else if (typeof d.id === 'string') seekId(d.id);
      }
    };
    window.addEventListener('message', onMsg);
    return () => window.removeEventListener('message', onMsg);
  }, [load, seekFrame, seekId]);

  useEffect(() => {
    if (!tl) return;
    window.parent?.postMessage({type: 'recap-ready', totalFrames: tl.totalFrames, fps: tl.fps, estimated: tl.preview?.estimated ?? [], built: tl.preview?.built ?? ''}, window.location.origin);
  }, [tl, version]);

  useEffect(() => {
    const p = ref.current;
    if (!p) return;
    const on = (e: {detail: {frame: number}}) => {
      const f = e.detail.frame;
      setFrame(f);
      const now = Date.now();
      if (now - lastPost.current > 150) {
        lastPost.current = now;
        const s = tl?.segments.find((x) => f >= x.startFrame && f < x.startFrame + x.durationFrames);
        window.parent?.postMessage({type: 'recap-frame', frame: f, id: s?.id ?? ''}, window.location.origin);
      }
    };
    p.addEventListener('frameupdate', on as never);
    const state = (playing: boolean) => () => window.parent?.postMessage({type: 'recap-state', playing}, window.location.origin);
    const onPlay = state(true), onPause = state(false);
    p.addEventListener('play', onPlay as never);
    p.addEventListener('pause', onPause as never);
    p.addEventListener('ended', onPause as never);
    return () => {
      p.removeEventListener('frameupdate', on as never);
      p.removeEventListener('play', onPlay as never);
      p.removeEventListener('pause', onPause as never);
      p.removeEventListener('ended', onPause as never);
    };
  }, [tl, version]);

  // handy for tests / measuring: window.__recapPreview
  useEffect(() => {
    let ticks: number[] = [];
    window.__recapPreview = {
      frame: () => ref.current?.getCurrentFrame() ?? 0,
      seek: (f) => seekFrame(f),
      play: () => { ticks = []; ref.current?.play(); },
      pause: () => ref.current?.pause(),
      stats: () => ({frame: ref.current?.getCurrentFrame() ?? 0, ticks}),
    };
  }, [seekFrame]);

  // the timeline as shown: the built one plus the caption look being tried
  const shown = useMemo(() => (tl ? ({...tl, style: {...tl.style, captions: {...(tl.style?.captions ?? {}), ...capPatch}}} as PreviewTimeline) : null), [tl, capPatch]);
  seekMoment.current = () => {
    if (!tl) return;
    const pick = tl.segments.find((x) => (x.words?.length ?? 0) >= 3 && !x.captions) || tl.segments.find((x) => (x.words?.length ?? 0) >= 1);
    if (!pick || !pick.words) return;
    const w = pick.words[Math.min(2, pick.words.length - 1)];
    seekFrame(pick.startFrame + w.startFrame + 2);
  };

  const estimated = useMemo(() => new Set(tl?.preview?.estimated ?? []), [tl]);
  const nowId = tl?.segments.find((x) => frame >= x.startFrame && frame < x.startFrame + x.durationFrames)?.id;

  if (!tl) {
    return (<><style>{css}</style><div className="err"><b>{error ? 'No preview yet' : 'Loading the preview...'}</b>{error ? <span className="muted">{error}</span> : null}</div></>);
  }
  const nEst = estimated.size;
  return (
    <>
      <style>{css}</style>
      <div className="bar" style={window.self !== window.top ? {display: 'none'} : undefined}>
        {nEst
          ? <span className="badge est" title="These segments have no voice-over yet, or the script changed after it. Their length is a guess (about 2.5 words per second).">ESTIMATED TIMING: {nEst} of {tl.segments.length} segments</span>
          : <span className="badge real">Real voice-over timing</span>}
        <span className="muted">{(tl.totalFrames / tl.fps).toFixed(1)} s · {tl.segments.length} segments · draft picture quality</span>
        <span className="muted" style={{marginLeft: 'auto'}}>{tl.preview?.built ? 'built ' + tl.preview.built : ''}</span>
      </div>
      <div className="stage">
        <Player
          ref={ref}
          key={version}
          component={MovieRecap as unknown as React.ComponentType<Record<string, unknown>>}
          inputProps={(shown ?? tl) as unknown as Record<string, unknown>}
          durationInFrames={Math.max(1, tl.totalFrames)}
          compositionWidth={tl.width}
          compositionHeight={tl.height}
          fps={tl.fps}
          controls={!embed}
          clickToPlay
          loop
          acknowledgeRemotionLicense
          style={{width: '100%', maxHeight: '100%', aspectRatio: `${tl.width} / ${tl.height}`}}
        />
      </div>
      <div className="strip" style={embed ? {display: 'none'} : undefined} title="Click a segment to jump to it">
        {tl.segments.map((s) => (
          <div key={s.id} className={'seg ' + (estimated.has(s.id) ? 'est' : 'real') + (s.id === nowId ? ' now' : '')}
               style={{flex: `${s.durationFrames} 1 0`}} onClick={() => seekFrame(s.startFrame + 1)}
               title={`${s.id}${estimated.has(s.id) ? ' (estimated length)' : ''}`}>{s.id}</div>
        ))}
      </div>
    </>
  );
};

createRoot(document.getElementById('root') as HTMLElement).render(<App />);
