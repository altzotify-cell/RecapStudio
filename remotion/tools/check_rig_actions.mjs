#!/usr/bin/env node
// D3: static check for custom character actions (rig_characters/actions/<name>.tsx).
// Usage: node tools/check_rig_actions.mjs <manifest.json>
//   manifest: {"out": "report.json", "actions": [{"name": "stomp", "file": "<absolute path>"}]}
//   report:   {"actions": {"stomp": {"errors": [{"line": 3, "message": "..."}], "frames": 48}}}
//
// An action is ONE small pure function from a frame to pose props:
//     export const frames = 48;                       // optional: default length (0 or missing = until the next cue)
//     export default (c) => ({handR: 'point', armR: -80 + Math.sin(c.f / 6) * 10});
//   c = {f, fps, opts, flipSign}; f = 0 at the cue's start. Return only pose props (the kit's own names).
// Rules (same spirit as scenes): no imports except `import type`, no network, no eval / Function / dynamic import,
// no DOM or timers, no Math.random / Date / performance, no Img / staticFile / delayRender. Everything a pure function of c.f.
// Honest limit: this catches mistakes and obvious hazards in code an AI wrote. It is not a hardened sandbox.

import fs from 'node:fs';
import {createRequire} from 'node:module';

const require = createRequire(import.meta.url);
const ts = require('typescript');
const manifest = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));

const BANNED_GLOBALS = {
  fetch: 'network access', XMLHttpRequest: 'network access', WebSocket: 'network access', EventSource: 'network access',
  Worker: 'starting extra threads', importScripts: 'loading outside code', eval: 'running text as code', Function: 'running text as code',
  window: 'the browser window', document: 'the page', localStorage: 'browser storage', sessionStorage: 'browser storage',
  indexedDB: 'browser storage', navigator: 'the browser', location: 'the browser', globalThis: 'global state', self: 'global state',
  setTimeout: 'timers (an action is a pure function of the frame)', setInterval: 'timers', requestAnimationFrame: 'timers',
  cancelAnimationFrame: 'timers', queueMicrotask: 'timers', performance: 'the wall clock', Date: 'the wall clock (frames must not differ between renders)',
  Img: 'loading images (the character art comes from the kit)', Image: 'loading images', staticFile: 'reading project files',
  delayRender: 'can hang the render', continueRender: 'can hang the render', require: 'loading outside code', process: 'the machine', Buffer: 'the machine',
  Audio: 'sound', Video: 'video files', OffthreadVideo: 'video files', useCurrentFrame: 'hooks (the frame is given to you as c.f)',
};

const report = {actions: {}};
for (const a of manifest.actions) {
  const errors = [];
  const rec = {errors, frames: null, hasDefault: false};
  report.actions[a.name] = rec;
  let src;
  try { src = fs.readFileSync(a.file, 'utf8'); } catch (e) { errors.push({line: 0, message: 'cannot read the file'}); continue; }
  const sf = ts.createSourceFile(a.name + '.tsx', src, ts.ScriptTarget.ES2020, true, ts.ScriptKind.TSX);
  const at = (n) => sf.getLineAndCharacterOfPosition(n.getStart(sf)).line + 1;
  const err = (n, m) => errors.push({line: n ? at(n) : 0, message: m});
  // syntax errors
  const syn = ts.transpileModule(src, {reportDiagnostics: true, compilerOptions: {jsx: ts.JsxEmit.React, target: ts.ScriptTarget.ES2020}, fileName: a.name + '.tsx'});
  for (const d of syn.diagnostics || []) {
    const p = d.file && d.start != null ? d.file.getLineAndCharacterOfPosition(d.start).line + 1 : 0;
    errors.push({line: p, message: 'syntax error: ' + ts.flattenDiagnosticMessageText(d.messageText, ' ')});
  }
  const visit = (n) => {
    if (ts.isImportDeclaration(n)) {
      if (!n.importClause || !n.importClause.isTypeOnly) err(n, 'imports are not allowed (only `import type`); an action is one self-contained function');
    } else if (ts.isExportDeclaration(n) && n.moduleSpecifier) {
      err(n, 're-exports are not allowed');
    } else if (ts.isCallExpression(n) && n.expression.kind === ts.SyntaxKind.ImportKeyword) {
      err(n, 'dynamic import() is not allowed');
    } else if (ts.isIdentifier(n)) {
      const name = n.text;
      const parent = n.parent;
      const isProp = parent && ((ts.isPropertyAccessExpression(parent) && parent.name === n) || (ts.isPropertyAssignment(parent) && parent.name === n) ||
        (ts.isPropertySignature(parent) && parent.name === n) || (ts.isShorthandPropertyAssignment(parent) && false));
      if (!isProp && BANNED_GLOBALS[name]) err(n, `'${name}' is not allowed: ${BANNED_GLOBALS[name]}`);
      if (ts.isPropertyAccessExpression(parent) && parent.name === n && parent.expression.kind === ts.SyntaxKind.Identifier) {
        const obj = parent.expression.text;
        if (obj === 'Math' && name === 'random') err(n, 'Math.random() is not allowed: frames must be the same on every render');
        if (obj === 'Date') err(n, 'Date is not allowed: frames must be the same on every render');
      }
    } else if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) {
      if (/^(https?:)?\/\//i.test(n.text)) err(n, 'URLs are not allowed in an action');
    }
    ts.forEachChild(n, visit);
  };
  visit(sf);
  // exports: default function, optional numeric `frames`
  for (const st of sf.statements) {
    if (ts.isExportAssignment(st)) rec.hasDefault = true;
    if (ts.isFunctionDeclaration(st) && st.modifiers && st.modifiers.some((m) => m.kind === ts.SyntaxKind.DefaultKeyword)) rec.hasDefault = true;
    if (ts.isVariableStatement(st) && st.modifiers && st.modifiers.some((m) => m.kind === ts.SyntaxKind.ExportKeyword)) {
      for (const d of st.declarationList.declarations) {
        if (d.name.getText(sf) === 'frames') {
          if (d.initializer && ts.isNumericLiteral(d.initializer)) rec.frames = Number(d.initializer.text);
          else err(d, '`frames` must be a plain number like 48');
        }
      }
    }
  }
  if (!rec.hasDefault) errors.push({line: 0, message: 'the file must have `export default` (a function from c to pose props)'});
  if (src.length > 20000) errors.push({line: 0, message: 'the action is too long (over 20 000 characters); an action is one small function'});
}
fs.writeFileSync(manifest.out, JSON.stringify(report, null, 1));
