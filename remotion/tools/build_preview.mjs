#!/usr/bin/env node
// R9.8: bundles the live-preview page (src/previewApp.tsx) with esbuild into remotion/preview_app/.
// Usage:  node tools/build_preview.mjs [--force]
// Prints one JSON line at the end:  {"ok":true,"cached":true|false,"seconds":1.2,"dir":"..."}  (or {"ok":false,"error":"..."}).
//
// The page contains the real MovieRecap composition and the scene registry (src/generated/registry.ts), so it is rebuilt
// when anything under src/, kit/ or scenes changed (content hash, so touching a file without changing it costs nothing).
// The bundle is shared by every project; each project's own files are served by the Studio from remotion_public_preview/.

import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';

const require = createRequire(import.meta.url);
const rdir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const out = path.join(rdir, 'preview_app');
const force = process.argv.includes('--force');
const done = (o) => { console.log(JSON.stringify(o)); process.exit(o.ok ? 0 : 1); };

function walk(dir, acc) {
  for (const n of fs.readdirSync(dir, {withFileTypes: true})) {
    if (n.name === 'node_modules' || n.name.startsWith('.')) continue;
    const p = path.join(dir, n.name);
    if (n.isDirectory()) walk(p, acc);
    else if (/\.(tsx?|css|json)$/.test(n.name)) acc.push(p);
  }
  return acc;
}

try {
  const t0 = Date.now();
  let esbuild;
  try { esbuild = require('esbuild'); } catch { done({ok: false, error: 'esbuild is not installed. Run "Install / repair Remotion" once (npm install in remotion/).'}); }
  try { require.resolve('@remotion/player'); } catch { done({ok: false, error: '@remotion/player is not installed. Run "Install / repair Remotion" once (npm install in remotion/).'}); }
  const h = crypto.createHash('sha256');
  for (const d of ['src', 'kit']) for (const f of walk(path.join(rdir, d), []).sort()) { h.update(path.relative(rdir, f)); h.update(fs.readFileSync(f)); }
  for (const pkg of ['remotion', '@remotion/player', 'react', 'esbuild']) {
    try { h.update(pkg + require(pkg + '/package.json').version); } catch { /* optional */ }
  }
  const key = h.digest('hex').slice(0, 24);
  const keyFile = path.join(out, '.key');
  if (!force && fs.existsSync(path.join(out, 'app.js')) && fs.existsSync(keyFile) && fs.readFileSync(keyFile, 'utf8') === key) {
    done({ok: true, cached: true, seconds: (Date.now() - t0) / 1000, dir: out});
  }
  fs.rmSync(out, {recursive: true, force: true});
  fs.mkdirSync(out, {recursive: true});
  await esbuild.build({
    entryPoints: [path.join(rdir, 'src', 'previewApp.tsx')],
    outfile: path.join(out, 'app.js'),
    bundle: true,
    minify: true,
    format: 'iife',
    target: ['es2019'],
    jsx: 'automatic',
    alias: {'@kit': path.join(rdir, 'kit', 'index.ts')},
    define: {'process.env.NODE_ENV': '"production"'},
    loader: {'.png': 'dataurl', '.svg': 'dataurl', '.woff2': 'dataurl', '.woff': 'dataurl'},
    logLevel: 'silent',
  });
  fs.writeFileSync(path.join(out, 'preview.html'),
    '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>Recap preview</title></head><body><div id="root"></div><script src="app.js"></script></body></html>');
  fs.writeFileSync(keyFile, key);
  done({ok: true, cached: false, seconds: (Date.now() - t0) / 1000, dir: out});
} catch (e) {
  const msg = e && e.errors ? e.errors.map((x) => `${x.location ? x.location.file + ':' + x.location.line + ' ' : ''}${x.text}`).slice(0, 4).join(' | ') : String((e && e.message) || e);
  done({ok: false, error: msg});
}
