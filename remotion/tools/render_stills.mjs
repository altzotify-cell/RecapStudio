#!/usr/bin/env node
// Review-loop stills (gameplan R3). Usage:  node tools/render_stills.mjs <manifest.json>
//
//   manifest: {"out": "report.json", "outDir": "<where the PNGs go>", "timeline": "<timeline.json>", "publicDir": "<remotion_public>",
//              "browserExecutable": null, "scale": 0.22, "timeoutMs": 60000,
//              "jobs": [{"key": "d_04_l", "portrait": false, "frames": [12, 60, 130]}]}      (frames are ABSOLUTE film frames)
//   report:   {"ok": true, "bundleSeconds": 12.3,
//              "jobs": {"d_04_l": [{"frame": 12, "file": "<png>", "error": null}, ...]}}
//
// Unlike test_scenes.mjs (one scene alone, stand-in footage), this renders stills of the REAL "MovieRecap" composition:
// the real footage, captions, transitions and sound-free picture exactly as the final video draws it. Stills only, no video
// encode, at a low scale, so a whole 45 s range takes about a minute. Bundles once, opens one browser, never stops at one bad frame.
// Prints "still <n>/<total>" lines so the Python side can show progress.

import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';

const require = createRequire(import.meta.url);
const {bundle} = require('@remotion/bundler');
const {openBrowser, renderStill, selectComposition, ensureBrowser} = require('@remotion/renderer');
const rdir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

const manifest = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const timeout = manifest.timeoutMs ?? 60000;
const scale = manifest.scale ?? 0.25;
fs.mkdirSync(manifest.outDir, {recursive: true});

const firstLine = (e) => String((e && e.message) || e || 'unknown error').split('\n').map((l) => l.trim()).filter(Boolean)[0] ?? 'unknown error';
const cleanMsg = (m) => m.replace(/^Error:\s*/, '').replace(/^Uncaught\s+/, '');

const report = {ok: false, bundleSeconds: 0, jobs: {}};
const finish = () => fs.writeFileSync(manifest.out, JSON.stringify(report, null, 2));

try {
  const tl = JSON.parse(fs.readFileSync(manifest.timeline, 'utf8'));
  const t0 = Date.now();
  const serveUrl = await bundle({
    entryPoint: path.join(rdir, 'src', 'index.ts'),
    publicDir: manifest.publicDir,
    webpackOverride: (config) => ({
      ...config,
      resolve: {...config.resolve, alias: {...(config.resolve?.alias ?? {}), '@kit': path.join(rdir, 'kit')}},
    }),
  });
  report.bundleSeconds = Math.round((Date.now() - t0) / 100) / 10;

  if (!manifest.browserExecutable) await ensureBrowser();
  const browser = await openBrowser('chrome', {browserExecutable: manifest.browserExecutable || null, logLevel: 'error', chromiumOptions: {}});

  // 16:9 is the timeline as built; 9:16 swaps width and height (the scenes lay themselves out from the size they are given).
  const shapes = {
    false: {props: tl},
    true: {props: {...tl, width: Math.min(tl.width, tl.height), height: Math.max(tl.width, tl.height)}},
  };
  for (const key of Object.keys(shapes)) {
    shapes[key].composition = await selectComposition({serveUrl, id: 'MovieRecap', inputProps: shapes[key].props, puppeteerInstance: browser, logLevel: 'error'});
  }

  const total = manifest.jobs.reduce((n, j) => n + j.frames.length, 0);
  let done = 0;
  for (const job of manifest.jobs) {
    const shape = shapes[job.portrait ? 'true' : 'false'];
    const rec = [];
    report.jobs[job.key] = rec;
    for (const frame of job.frames) {
      const f = Math.max(0, Math.min(frame, shape.composition.durationInFrames - 1));
      const file = path.join(manifest.outDir, `${job.key}_${String(f).padStart(5, '0')}.png`);
      try {
        await renderStill({
          composition: shape.composition,
          serveUrl,
          frame: f,
          output: file,
          imageFormat: 'png',
          scale,
          inputProps: shape.props,
          puppeteerInstance: browser,
          timeoutInMilliseconds: timeout,
          logLevel: 'error',
        });
        rec.push({frame, file, error: null});
      } catch (e) {
        rec.push({frame, file: null, error: cleanMsg(firstLine(e))});
      }
      done += 1;
      console.log(`still ${done}/${total}`);
    }
  }

  await browser.close({silent: true});
  report.ok = true;
} catch (e) {
  report.error = cleanMsg(firstLine(e));
  console.error('the stills could not be rendered: ' + report.error);
}
finish();
process.exit(report.ok ? 0 : 1);
