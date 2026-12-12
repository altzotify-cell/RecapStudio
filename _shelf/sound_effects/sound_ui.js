// SHELVED Nov 30, 2026: the Sound tab code cut out of web/app.js (Phase 4 sound effects UI).
// Part 1 = the Sound tab (renderSfx, settings). Part 2 = auto-rebuild, pick / reset / demo, swap, Trim, search.
// To restore: see RESTORE.md in this folder. The untouched whole file is in original_files/web/app.js.

// ======== PART 1 ========
/* ------------------------------------------------------------------ */
/* sound effects (Phase 4)                                             */
/* ------------------------------------------------------------------ */
let sfxPlayer = null;
function playSfx(url, btn) {
  // the preview follows the row's vol box and the master volume, so lowering a volume is audible here too
  let v = 0.9;
  try {
    const inp = btn && btn.closest(".card") ? btn.closest(".card").querySelector("input[type=number]") : null;
    const x = inp ? parseFloat(inp.value) : NaN;
    const master = state.sfx && state.sfx.settings && state.sfx.settings.volume !== undefined ? parseFloat(state.sfx.settings.volume) : 1;
    if (!isNaN(x)) v = Math.max(0, Math.min(1, x * (isNaN(master) ? 1 : master)));
  } catch (e) { /* keep the default */ }
  try { if (sfxPlayer) sfxPlayer.pause(); sfxPlayer = new Audio(url); sfxPlayer.volume = v; sfxPlayer.play(); } catch (e) { toast("Your browser could not play that sound."); }
}
const SFX_LIC = { cc0: ["CC0", "good"], "cc-by": ["CC BY: credit", "amber"] };
const SFX_EVENT = { open: "cold open", "chapter:riser": "chapter riser", "chapter:hit": "chapter hit", rank_stamp: "rank stamp",
  lower_third: "lower third", caption_badge: "caption badge", cue: "your cue", hit: "scene hit" };
function sfxEventLabel(e) { return SFX_EVENT[e] || (e.indexOf("transition:") === 0 ? e.replace("transition:", "transition: ") : e); }

async function loadSfx() {
  const r = await apiGet("/api/projects/" + enc(state.current) + "/sfx");
  state.sfx = r && !r.error ? r : { plan: null, error: r && r.error, settings: {}, themes: [] };
}

function renderSfx(c) {
  if (!state.sfx) {
    c.innerHTML = '<p class="muted">Loading sound effects…</p>';
    if (!state.sfxLoading) {
      state.sfxLoading = true;
      loadSfx().then(() => { state.sfxLoading = false; if (state.tab === "sfx") { renderTab(); if (state.sfxScroll) { restoreScroll(state.sfxScroll); state.sfxScroll = null; } } });
    }
    return;
  }
  const S = state.sfx, st = S.settings || {}, plan = S.plan;
  const rows = plan ? plan.rows || [] : [];
  const used = rows.filter((r) => r.sound && !r.problem && !r.muted).length;
  const themeOpts = '<option value="auto"' + (st.theme === "auto" ? " selected" : "") + '>Automatic (from the film\'s theme.json)</option>' +
    (S.themes || []).map((t) => '<option value="' + esc(t.id) + '"' + (st.theme === t.id ? " selected" : "") + '>' + esc(t.label) + ' - ' + esc(t.about) + '</option>').join("");
  const onlineOpts = [["off", "Off: built-in library only"], ["auto", "Automatic: Freesound for scripted cues the library cannot match"], ["prefer", "Prefer Freesound for scripted cues"]]
    .map((o) => '<option value="' + o[0] + '"' + (st.online === o[0] ? " selected" : "") + '>' + o[1] + '</option>').join("");
  const table = rows.length ? rows.map((r) => {
    const snd = r.sound;
    const lic = snd ? (SFX_LIC[snd.license] || [snd.license, ""]) : null;
    const dead = r.problem || r.muted;
    const k = esc(r.key).replace(/'/g, "&#39;");
    return '<div class="card" style="margin-bottom:6px;padding:8px 10px;' + (dead ? "opacity:.65" : "") + '">' +
      '<div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">' +
        '<div style="min-width:64px" class="muted">' + r.seconds + ' s</div>' +
        '<div style="min-width:150px"><b>' + esc(sfxEventLabel(r.event)) + '</b><div class="muted" style="font-size:12px">' + esc(r.segment) + (r.kind === "cue" || r.kind === "hit" ? ' · "' + esc(r.cue) + '"' : "") + '</div></div>' +
        '<div style="flex:1;min-width:180px">' + (snd
          ? '<button class="btn small ghost" title="Play" onclick="playSfx(\'/api/sfx/audio/' + esc(snd.id) + '\', this)">▶</button> ' + esc(snd.name) +
            ' <span class="badge ' + lic[1] + '">' + esc(lic[0]) + '</span>' + (snd.source === "freesound" ? ' <span class="badge">Freesound · ' + esc(snd.author) + '</span>' : "") +
            (r.pinned ? ' <span class="badge good">your pick</span>' : "")
          : '<span class="muted">no sound</span>') + '</div>' +
        '<div class="badges">' +
          (snd ? '<label class="muted" style="font-size:12px">vol <input type="number" step="0.1" min="0" max="1.5" value="' + (S.picks.volume[r.key] !== undefined ? S.picks.volume[r.key] : (r.volume === null ? "" : r.volume)) + '" style="width:58px" onchange="sfxPick(\'' + k + '\',\'volume\',{volume:this.value})"></label> ' : "") +
          (snd ? '<button class="btn small ghost" title="Listen to the whole sound and choose which part is used" onclick="sfxTrim(\'' + k + '\')">Trim…' + (snd.range ? ' ✂' : '') + '</button> ' : '') +
          '<button class="btn small ghost" onclick="sfxSwap(\'' + k + '\',\'' + esc(r.cue).replace(/'/g, "&#39;") + '\')">Swap…</button> ' +
          (r.muted ? '<button class="btn small" onclick="sfxPick(\'' + k + '\',\'unmute\')">Unmute</button>' : '<button class="btn small ghost" onclick="sfxPick(\'' + k + '\',\'mute\')">Mute</button>') +
        '</div>' +
      '</div>' +
      (r.problem ? '<div class="muted" style="font-size:12px;margin-top:4px">' + esc(r.problem) + '</div>' : (r.note ? '<div class="muted" style="font-size:12px;margin-top:4px">' + esc(r.note) + '</div>' : "")) +
    '</div>';
  }).join("") : '<div class="card"><p class="muted" style="margin:0">' + (S.has_timeline
      ? "No sound effects are planned yet. Click <b>Rebuild sound plan</b>."
      : "Run <b>Build timeline.json</b> first (Run steps tab): the sound plan is made together with it.") + '</p></div>';
  const credits = plan && plan.credits && plan.credits.length ? '<div class="card"><b>Credits needed</b> (also written to credits.txt):<ul style="margin:6px 0 0;padding-left:18px">' +
      plan.credits.map((x) => '<li>' + esc(x.name) + ' by ' + esc(x.author) + ' · ' + esc(x.license === "cc-by" ? "CC BY: put this in the video description" : "CC0") + '</li>').join("") + '</ul></div>' : "";
  const notes = plan && plan.notes && plan.notes.length ? '<div class="card"><b>Notes</b><ul style="margin:6px 0 0;padding-left:18px">' + plan.notes.map((n) => '<li class="muted">' + esc(n) + '</li>').join("") + '</ul></div>' : "";

  c.innerHTML =
    '<div class="section"><h3>How sound effects work</h3><div class="card">' +
      '<ol style="margin:0;padding-left:18px;line-height:1.7">' +
        '<li>Transitions, the cold open, chapter cards, lower thirds, rank stamps and caption badges get a sound automatically (the <b>sound theme</b>). Each sound is placed so its loudest moment lands exactly on the beat.</li>' +
        '<li>Claude can add its own cues in the script (<code>"sfx": [{"cue": "door slam", "at": "start"}]</code>) and scenes can declare <code>hits</code>. Cues are matched against the built-in library (' + (S.library_size || 0) + ' sounds, works offline) and, if you add a Freesound key, against Freesound (CC0 and CC-BY only).</li>' +
        '<li>Listen here, <b>Swap</b> or <b>Mute</b> anything, then <b>Rebuild sound plan</b> and render. The music ducks under the voice by itself and the final loudness is levelled.</li>' +
      '</ol>' +
      '<p class="muted" style="margin:10px 0 0">Freesound: ' + (S.has_key ? '<b>key found</b>' : 'no key (optional: Settings, API keys)') +
        ' · Premiere / VideoPad exports get the sound effects on track A4.</p>' +
    '</div></div>' +

    '<div class="section"><h3>Settings</h3><div class="card">' +
      '<div class="grid2" style="display:grid;grid-template-columns:1fr 1fr;gap:10px">' +
        '<div><label>Sound theme</label><select id="sfxTheme">' + themeOpts + '</select>' +
          '<div class="muted" style="font-size:12px;margin-top:4px">In use now: <b>' + esc(S.theme_effective || "") + '</b></div></div>' +
        '<div><label>Freesound</label><select id="sfxOnline">' + onlineOpts + '</select></div>' +
        '<div><label>Effects level under the voice (0.4 = quiet, 1 = as loud as the narration)</label><input id="sfxBus" type="number" step="0.05" min="0" max="1.5" value="' + esc(st.bus) + '"></div>' +
        '<div><label>Master volume of all effects (1 = normal)</label><input id="sfxVol" type="number" step="0.1" min="0" max="2" value="' + esc(st.volume) + '"></div>' +
        '<div><label>Final loudness (LUFS; 0 = leave as rendered)</label><input id="sfxLufs" type="number" step="1" min="-30" max="0" value="' + esc(st.master_lufs === null || st.master_lufs === undefined ? 0 : st.master_lufs) + '"></div>' +
      '</div>' +
      '<label style="display:flex;gap:6px;align-items:center;margin-top:8px"><input type="checkbox" id="sfxEnabled" style="width:auto"' + (st.enabled ? " checked" : "") + '> Sound effects on</label>' +
      '<label style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="sfxDuck" style="width:auto"' + (st.music_duck ? " checked" : "") + '> Music ducks under the voice</label>' +
      '<label style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="sfxExports" style="width:auto"' + (st.in_exports ? " checked" : "") + '> Add the sound effects track to Premiere / VideoPad exports</label>' +
      '<div style="margin-top:10px"><button class="btn primary" onclick="sfxSaveSettings()">Save settings and rebuild plan</button></div>' +
    '</div></div>' +

    '<div class="section"><div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;gap:8px;flex-wrap:wrap"><h3 style="margin:0">Sound plan (' + used + ' playing' + (rows.length - used > 0 ? ', ' + (rows.length - used) + ' skipped or muted' : '') + ')</h3>' +
      '<div class="badges"><button class="btn small primary" onclick="startJob(\'sfx\', {}, \'Sound effects plan\')">Rebuild sound plan</button> ' +
      '<button class="btn small ghost" onclick="sfxReset()">Forget my picks</button> ' +
      '<button class="btn small ghost" onclick="sfxDemo()">Add demo cues (test)</button></div></div>' +
      '<p id="sfxDirtyNote" class="badge amber" style="display:' + (state.sfxDirty ? "inline-block" : "none") + '">Your changes are saved and the sound plan is being updated by itself. Until it says updated, the ▶ buttons and the next render still use the old plan.</p>' +
      table + credits + notes + '</div>';
}

async function sfxSaveSettings() {
  const lufs = parseFloat($("sfxLufs").value);
  const sfx = {
    theme: $("sfxTheme").value, online: $("sfxOnline").value, volume: parseFloat($("sfxVol").value) || 1, bus: isNaN(parseFloat($("sfxBus").value)) ? 0.4 : parseFloat($("sfxBus").value),
    enabled: $("sfxEnabled").checked, music_duck: $("sfxDuck").checked, in_exports: $("sfxExports").checked,
    master_lufs: (isNaN(lufs) || lufs === 0) ? false : lufs,
  };
  const r = await apiPost("/api/projects/" + enc(state.current) + "/config", { config: { sfx } });
  if (r.error) { toast(r.error); return; }
  await loadDetail();
  state.sfx = null; state.sfxDirty = false;
  startJob("sfx", {}, "Sound effects plan");
}


// ======== PART 2 ========
/* ---- R7: quiet automatic rebuild of the sound plan after a swap / mute / volume change ---- */
let sfxAutoTimer = null;
function sfxAutoRebuild() {
  if (state.sfx && state.sfx.auto_rebuild === false) return;           // config.json r7.auto_sound_rebuild=false
  clearTimeout(sfxAutoTimer);
  sfxAutoTimer = setTimeout(sfxAutoRun, 1500);                           // several quick changes make one rebuild
}
async function sfxAutoRun() {
  const proj = state.current;
  if (!proj) return;
  const res = await apiPost("/api/projects/" + enc(proj) + "/run", { step: "sfx", flags: {} });
  if (res.error) { if (res.job) sfxAutoTimer = setTimeout(sfxAutoRun, 4000); return; }   // something else is running: try again shortly
  toast("Updating the sound plan…");
  const jid = res.job;
  for (let i = 0; i < 400; i++) {                                         // quiet: no console, the page stays where it is
    await new Promise((ok) => setTimeout(ok, 800));
    const j = await apiGet("/api/jobs/" + jid);
    if (!j || j.error) return;
    if (j.status !== "running") {
      if (state.current !== proj) return;
      if (j.status === "done" || j.exit_code === 0) {
        state.sfxDirty = false;
        const keep = saveScroll(); state.sfx = null; state.sfxScroll = keep; if (state.tab === "sfx") renderTab();
        toast("Sound plan updated ✓");
      } else toast("The sound plan could not be rebuilt: open Sound effects plan in Run steps to see why.");
      return;
    }
  }
}

async function sfxPick(key, what, extra) {
  const r = await apiPost("/api/projects/" + enc(state.current) + "/sfx/pick", Object.assign({ key, what }, extra || {}));
  if (r.error) { toast(r.error); return; }
  state.sfxDirty = true;
  const note = $("sfxDirtyNote");
  if (note) note.style.display = "inline-block";
  sfxAutoRebuild();
  if (what === "volume") {
    // nothing to redraw: the box already shows the new number; keep the page exactly as it is
    if (state.sfx && state.sfx.picks && state.sfx.picks.volume) state.sfx.picks.volume[key] = parseFloat(extra && extra.volume);
    return;
  }
  const keep = saveScroll();
  const rows = state.sfx && state.sfx.plan && state.sfx.plan.rows;
  if ((what === "mute" || what === "unmute") && rows) {
    rows.forEach((x) => { if (x.key === key) x.muted = (what === "mute"); });
    renderTab(); restoreScroll(keep); return;
  }
  state.sfxScroll = keep; state.sfx = null; renderTab();
}

async function sfxReset() {
  if (!confirm("Forget every swap, mute and volume change for this project?")) return;
  await apiPost("/api/projects/" + enc(state.current) + "/sfx/pick", { key: "-", what: "reset" });
  state.sfxScroll = saveScroll(); state.sfxDirty = true; state.sfx = null; renderTab();
  sfxAutoRebuild();
}

async function sfxDemo() {
  const r = await apiPost("/api/projects/" + enc(state.current) + "/sfx/demo", {});
  if (r.error) { toast(r.error); return; }
  toast(r.message);
  await loadDetail(); state.sfx = null; renderTab();
}

function sfxSwap(key, cue) {
  state.sfxSwapKey = key;
  openModal('<h2>Swap the sound</h2>' +
    '<p class="muted" style="margin-top:0">For <b>' + esc(key) + '</b>. Type what it should sound like (for example: door slam, heartbeat, whoosh, glitch).</p>' +
    '<div style="display:flex;gap:8px"><input id="swapQ" value="' + esc(cue.indexOf("id:") === 0 ? "" : cue) + '" style="flex:1" onkeydown="if(event.key===\'Enter\')sfxSearch()">' +
      '<button class="btn primary" onclick="sfxSearch()">Search</button></div>' +
    '<label style="display:flex;gap:6px;align-items:center;margin:8px 0"><input type="checkbox" id="swapOnline" style="width:auto"> Also search Freesound (needs a key)</label>' +
    '<div id="swapResults" style="max-height:340px;overflow:auto"></div>' +
    '<div style="margin-top:10px"><button class="btn small" onclick="closeModal()">Close</button></div>');
  if (cue && cue.indexOf("id:") !== 0) sfxSearch();
}

// ---- Trim: listen to the whole source sound, drag across the waveform to choose the part that is used ----
let _trim = null;
async function sfxTrim(key) {
  const row = ((state.sfx && state.sfx.plan && state.sfx.plan.rows) || []).find((x) => x.key === key);
  if (!row || !row.sound) { toast("No sound to trim here."); return; }
  const snd = row.sound, base = snd.base || snd.id, full = Number(snd.full_duration || snd.duration) || 1;
  const cur = snd.range || { start: 0, end: Math.min(full, snd.duration) };
  openModal('<h2>Trim the sound</h2><p class="muted" style="margin-top:0"><b>' + esc(snd.name) + '</b> · ' + esc(key) + ' · ' + full.toFixed(2) + ' s in total. Drag across the picture to choose the part that is used.</p>' +
    '<canvas id="trimCv" width="640" height="120" style="width:100%;height:120px;background:#1b1e24;border-radius:6px;cursor:crosshair"></canvas>' +
    '<div class="badges" style="margin-top:8px">' +
      '<label class="muted">start <input id="trimA" type="number" step="0.01" min="0" style="width:80px"> s</label> ' +
      '<label class="muted">end <input id="trimB" type="number" step="0.01" min="0" style="width:80px"> s</label> ' +
      '<button class="btn small" onclick="trimPlay(false)">▶ Whole sound</button> <button class="btn small primary" onclick="trimPlay(true)">▶ Selected part</button> <button class="btn small ghost" onclick="trimStop()">■</button></div>' +
    '<div id="trimMsg" class="muted" style="font-size:12px;margin-top:6px">Loading the sound…</div>' +
    '<div class="badges" style="margin-top:10px"><button class="btn primary" onclick="trimSave()">Use this part</button> ' +
      '<button class="btn ghost" onclick="trimWhole()">Use the whole sound</button> <button class="btn ghost" onclick="trimStop();closeModal()">Cancel</button></div>');
  _trim = { key, base, full, a: cur.start, b: cur.end, buf: null, ctx: null, src: null };
  trimFields();
  const cv = $("trimCv");
  const pos = (ev) => { const r = cv.getBoundingClientRect(); return Math.max(0, Math.min(_trim.full, (ev.clientX - r.left) / r.width * _trim.full)); };
  let from = null;
  cv.style.touchAction = "none";
  cv.onpointerdown = (ev) => {
    if (ev.button !== undefined && ev.button !== 0) return;
    try { cv.setPointerCapture(ev.pointerId); } catch (e) { /* older browser: window handlers below still work */ }
    if (!_trim.buf) { toast("The sound is still loading, or could not be drawn: type start and end instead."); return; }
    from = pos(ev); _trim.a = from; _trim.b = from; trimFields(); trimDraw(); ev.preventDefault();
  };
  cv.onpointermove = (ev) => { if (from === null || !_trim) return; const t = pos(ev); _trim.a = Math.min(from, t); _trim.b = Math.max(from, t); trimFields(); trimDraw(); };
  const up = (ev) => { if (from === null) return; from = null; try { cv.releasePointerCapture(ev.pointerId); } catch (e) { /* not captured */ } };
  cv.onpointerup = up; cv.onpointercancel = up;
  $("trimA").onchange = () => { _trim.a = Math.max(0, parseFloat($("trimA").value) || 0); trimDraw(); };
  $("trimB").onchange = () => { _trim.b = Math.min(_trim.full, parseFloat($("trimB").value) || _trim.full); trimDraw(); };
  try {
    const resp = await fetch("/api/sfx/audio/" + encodeURIComponent(base));
    const ab = await resp.arrayBuffer();
    _trim.ctx = new (window.AudioContext || window.webkitAudioContext)();
    _trim.buf = await _trim.ctx.decodeAudioData(ab);
    _trim.full = _trim.buf.duration;
    if (_trim.b > _trim.full) _trim.b = _trim.full;
    $("trimMsg").textContent = "Drag on the picture, or type start and end. The shaded part is what the video uses.";
    trimWave(); trimDraw(); trimFields();
  } catch (e) {
    $("trimMsg").textContent = "This sound could not be drawn (" + e + "). Dragging will not work for it; type start and end in seconds instead.";
    $("trimMsg").style.color = "#e0a050";
  }
}
function trimFields() { if (!_trim || !$("trimA")) return; $("trimA").value = _trim.a.toFixed(2); $("trimB").value = _trim.b.toFixed(2); }
function trimWave() {   // F1: scan the samples once into an offscreen canvas (peak per pixel column)
  const cv = $("trimCv"); if (!cv || !_trim || !_trim.buf) return;
  const W = cv.width, H = cv.height, d = _trim.buf.getChannelData(0), step = Math.max(1, Math.floor(d.length / W));
  const off = document.createElement("canvas"); off.width = W; off.height = H;
  const g = off.getContext("2d"); g.fillStyle = "#9db4d0";
  for (let x = 0; x < W; x++) {
    let mx = 0; for (let i = x * step, e = Math.min(d.length, (x + 1) * step); i < e; i++) { const v = d[i] < 0 ? -d[i] : d[i]; if (v > mx) mx = v; }
    const h = Math.max(1, mx * (H - 6)); g.fillRect(x, (H - h) / 2, 1, h);
  }
  _trim.wave = off;
}
function trimDraw() {
  const cv = $("trimCv"); if (!cv || !_trim) return;
  const g = cv.getContext("2d"), W = cv.width, H = cv.height;
  g.clearRect(0, 0, W, H);
  const x0 = _trim.a / _trim.full * W, x1 = _trim.b / _trim.full * W;
  g.fillStyle = "rgba(90,160,255,.30)"; g.fillRect(x0, 0, Math.max(1, x1 - x0), H);
  if (_trim.wave) g.drawImage(_trim.wave, 0, 0);
}
function trimStop() { try { if (_trim && _trim.src) _trim.src.stop(); } catch (e) { /* already stopped */ } if (_trim) _trim.src = null; }
function trimPlay(part) {
  if (!_trim || !_trim.buf) { toast("The sound is not loaded yet."); return; }
  trimStop();
  const s = _trim.ctx.createBufferSource(); s.buffer = _trim.buf; s.connect(_trim.ctx.destination);
  if (part) s.start(0, _trim.a, Math.max(0.05, _trim.b - _trim.a)); else s.start(0);
  _trim.src = s;
}
async function trimSave() {
  if (!_trim) return;
  if (_trim.b - _trim.a < 0.05) { toast("Choose a part at least 0.05 s long."); return; }
  trimStop(); const k = _trim.key, a = _trim.a, b = _trim.b; closeModal();
  await sfxPick(k, "range", { start: a, end: b });
  toast("Saved. Click Rebuild sound plan to hear it in the video.");
}
async function trimWhole() { if (!_trim) return; trimStop(); const k = _trim.key; closeModal(); await sfxPick(k, "unrange"); toast("The whole sound is used after Rebuild sound plan."); }

async function sfxSearch() {
  const q = $("swapQ").value.trim();
  const online = $("swapOnline").checked ? 1 : 0;
  $("swapResults").innerHTML = '<p class="muted">Searching…</p>';
  const r = await apiGet("/api/sfx/search?q=" + encodeURIComponent(q) + "&online=" + online);
  state.swapResults = r.results || [];
  const items = state.swapResults.map((x, i) => {
    const lic = SFX_LIC[x.license] || [x.license, ""];
    const url = x.where === "freesound" ? x.preview : "/api/sfx/audio/" + x.id;
    return '<div class="card" style="margin-bottom:6px;padding:6px 10px"><div style="display:flex;gap:8px;align-items:center">' +
      '<button class="btn small ghost" onclick="playSfx(\'' + esc(url).replace(/'/g, "&#39;") + '\')">▶</button>' +
      '<div style="flex:1">' + esc(x.name) + ' <span class="muted">' + x.duration + ' s</span> <span class="badge ' + lic[1] + '">' + esc(lic[0]) + '</span>' +
        ' <span class="badge">' + (x.where === "freesound" ? "Freesound · " + esc(x.author) : "library") + '</span></div>' +
      '<button class="btn small primary" onclick="sfxUse(' + i + ')">Use this</button></div></div>';
  }).join("");
  $("swapResults").innerHTML = (r.notes || []).map((n) => '<p class="muted">' + esc(n) + '</p>').join("") +
    (items || '<p class="muted">Nothing found. Try another word, or tick the Freesound box.</p>');
}

async function sfxUse(i) {
  const x = state.swapResults[i];
  const body = { key: state.sfxSwapKey, what: "pin", sound: x.id };
  if (x.where === "freesound") { body.fetch = true; body.candidate = x; }
  toast(x.where === "freesound" ? "Fetching the sound from Freesound…" : "Saved.");
  const r = await apiPost("/api/projects/" + enc(state.current) + "/sfx/pick", body);
  if (r.error) { toast(r.error); return; }
  closeModal();
  state.sfxScroll = saveScroll(); state.sfxDirty = true; state.sfx = null; renderTab();
  sfxAutoRebuild();
}

