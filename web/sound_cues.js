/* E2: the Sound tab, cue half ("Cues in this project"). The cue track lives in <project>/sound/sfx_cues.json (never in scenes or segments.json).
   Per segment: sound (swap, trim into a new sound, drop a file on the row), time in seconds or on a word (+ offset), volume 0-2, mute, lock, remove;
   undo; "Update film sound" (the `sfx` step re-places every cue in timeline.json); the sound pass (prompt for the LLM + paste-back, locked and
   muted cues survive); the warning "cues exist but do not play" with its fix.
   Hook called by app.js: soundCuesMount(container) from renderSound. Uses apiGet / apiPost / startJob / toast / esc / enc / openModal / closeModal
   and window.soundsApi (sounds.js). Only the part that changed is redrawn, so the scroll position never jumps. */
(function () {
  let D = null, open = new Set(), watchT = null, wasRunning = false, mounted = false;
  const $q = (s, r) => (r || document).querySelector(s);
  const url = () => "/api/projects/" + enc(state.current) + "/soundcues";
  const AUDIO_RX = /\.(wav|mp3|m4a|ogg|flac|aac|mp4|mov|mkv|webm|m4v)$/i;
  const api = () => window.soundsApi || { sounds: () => [], play() {}, openTrim() {}, importFile: async () => null, reload: async () => {} };
  const fmt = (n) => (Math.round(n * 100) / 100).toFixed(2);

  async function call(body, quiet) {
    const r = await apiPost(url(), body);
    if (r.error) { toast(r.error); return null; }
    if (r.segments) D = r;
    if (!quiet) paintTop();
    return r;
  }
  async function load() {
    try { const r = await apiGet(url()); if (!r.error) D = r; } catch (e) { D = null; }
    return D;
  }

  /* -------------------------------- time helpers -------------------------------- */
  const seg = (i) => D.segments[i];
  function whenOf(sg, c) {                       // seconds inside the segment where the loudest moment lands (as the engine reads it)
    if (c.at && typeof c.at === "object") {
      const w = sg.words[c.at.word];
      return w ? w.s + (c.at.offset || 0) : null;
    }
    return +c.at || 0;
  }
  function timeCell(sg, c, i, k) {
    const isWord = c.at && typeof c.at === "object";
    let h = '<select class="sc-mode" data-f="mode" aria-label="time mode"><option value="s"' + (isWord ? "" : " selected") + '>at seconds</option><option value="w"' + (isWord ? " selected" : "") + ">on a word</option></select>";
    if (!isWord) h += '<input type="number" class="sc-num" data-f="sec" step="0.05" min="0" max="' + sg.seconds + '" value="' + fmt(+c.at || 0) + '" title="seconds from the start of the segment; the sound\'s loudest moment lands here">';
    else {
      h += sg.words.length
        ? '<select class="sc-word" data-f="word" title="the word the sound lands on">' + sg.words.map((w, n) => '<option value="' + n + '"' + (n === c.at.word ? " selected" : "") + ">" + n + " · " + esc(w.w) + " · " + fmt(w.s) + "s</option>").join("") + "</select>"
        : '<input type="number" class="sc-num" data-f="word" min="0" step="1" value="' + c.at.word + '" title="word number (no word timing yet: placed by position)">';
      h += '<input type="number" class="sc-num" data-f="off" step="0.05" min="-5" max="5" value="' + fmt(c.at.offset || 0) + '" title="offset in seconds (negative = a little earlier)"> s';
    }
    return h;
  }
  function rowHtml(sg, c, i, k) {
    const bad = !c.known || c.problem;
    const t = whenOf(sg, c);
    const where = t == null ? "placed by position" : "segment " + fmt(t) + " s · film " + fmt(sg.start + t) + " s";
    return '<div class="sc-row' + (c.muted ? " muted-row" : "") + (bad ? " bad" : "") + '" data-i="' + i + '" data-k="' + k + '">' +
      '<button class="sl-ico" data-a="play" title="Play this sound">▶</button>' +
      '<button class="sc-snd" data-a="swap" title="Swap for another sound">' + esc(c.name || c.id) + '<span class="sl-sub">' + esc(c.id) + (c.duration ? " · " + c.duration.toFixed(2) + "s" : "") + "</span></button>" +
      '<div class="sc-time">' + timeCell(sg, c, i, k) + "</div>" +
      '<label class="sc-vol" title="volume 0 to 2 (the tool keeps effects well under the voice)"><input type="range" data-f="vol" min="0" max="2" step="0.05" value="' + c.vol + '"><span class="sc-vv">' + fmt(c.vol) + "</span></label>" +
      '<label class="sc-chk" title="Mute: the cue stays but makes no sound"><input type="checkbox" data-f="muted"' + (c.muted ? " checked" : "") + "> mute</label>" +
      '<label class="sc-chk" title="Lock: the sound pass (LLM) never changes or removes this cue"><input type="checkbox" data-f="lock"' + (c.lock ? " checked" : "") + "> lock</label>" +
      '<button class="sl-ico" data-a="trim" title="Trim this sound into a new one and use it here">✂</button>' +
      '<button class="sl-ico" data-a="del" title="Remove this cue">🗑</button>' +
      '<div class="sc-where muted">' + (bad ? '<b style="color:var(--red)">' + esc(c.problem || "unknown sound") + "</b> · " : "") + esc(where) + (c.note ? " · " + esc(c.note) : "") + "</div></div>";
  }
  function segHtml(sg, i) {
    const n = sg.cues.length;
    return '<summary><span class="sc-id">' + esc(sg.id) + '</span> <span class="hint">' + fmt(sg.seconds) + 's · ' + esc((sg.text || "").slice(0, 90)) + '</span>' +
      (n ? ' <span class="badge sc-n">' + n + " cue" + (n === 1 ? "" : "s") + "</span>" : "") + '</summary><div class="fold-body sc-body" data-seg="' + i + '">' +
      (sg.estimated ? '<p class="muted" style="margin:0 0 6px">Word timing is estimated here (no voice-over yet or an even spread).</p>' : "") +
      sg.cues.map((c, k) => rowHtml(sg, c, i, k)).join("") +
      '<div class="btn-row" style="margin-top:6px"><button class="btn small" data-a="add">+ Add a cue</button>' +
      '<button class="btn small ghost" data-a="regen" title="Copies the sound-pass prompt for this segment only">Sound pass for this segment</button></div></div>';
  }
  function paintSeg(i) {
    const el = document.querySelector('#scSegs details[data-i="' + i + '"]'); if (!el) return;
    const was = el.open; el.innerHTML = segHtml(seg(i), i); el.open = was;
  }

  /* -------------------------------- top part -------------------------------- */
  function paintTop() {
    const r = $q("#scRoot"); if (!r || !D) return;
    $q("#scCount").textContent = D.total + " cue" + (D.total === 1 ? "" : "s") + (D.playing ? " · " + D.playing + " in the film build" : "");
    $q("#scOn").checked = !!D.enabled;
    if (D.volume !== undefined) { $q("#scVol").value = D.volume; $q("#scVolV").textContent = (+D.volume).toFixed(2); $q("#scBus").value = D.bus; $q("#scBusV").textContent = (+D.bus).toFixed(2); }
    $q("#scUndo").disabled = !D.undo; $q("#scUndo").title = D.undo ? "Undo: " + D.undo : "Nothing to undo";
    $q("#scWarn").innerHTML = (D.warnings || []).map((w) => '<div class="sc-warn"><span>' + esc(w.text) + "</span>" + (w.fix ? '<button class="btn small primary" data-fix="' + w.fix + '">' + esc(w.fixLabel) + "</button>" : "") + "</div>").join("");
    const nt = $q("#scNotes"); nt.innerHTML = (D.notes || []).length ? "<b>Notes from the last build</b><br>" + D.notes.map(esc).join("<br>") : ""; nt.hidden = !(D.notes || []).length;
    const sel = $q("#scScope"); const keep = sel.value;
    sel.innerHTML = '<option value="">whole film</option>' + D.segments.map((s) => '<option value="' + esc(s.id) + '"' + (keep === s.id ? " selected" : "") + ">" + esc(s.id) + "</option>").join("");
  }
  function paintAll() {
    paintTop();
    const box = $q("#scSegs");
    if (!D.hasTimeline) { box.innerHTML = '<p class="muted" style="margin:6px 0 0">No timeline yet. Run <b>Build timeline.json</b> (Run steps) so the segments and word timings show up here. Cues you write now are kept.</p>'; return; }
    box.innerHTML = D.segments.map((s, i) => '<details class="fold sc-seg" data-i="' + i + '"' + (open.has(s.id) ? " open" : "") + ">" + segHtml(s, i) + "</details>").join("");
  }

  /* -------------------------------- edits -------------------------------- */
  const cleanCue = (c) => { const o = { id: c.id, at: c.at, vol: c.vol }; if (c.muted) o.muted = true; if (c.lock) o.lock = true; return o; };
  async function commit(i, label, list) {
    const r = await call({ action: "set", segment: seg(i).id, cues: list.map(cleanCue), label }, true);
    if (!r) { await load(); paintAll(); return; }
    paintSeg(i); paintTop();
  }
  async function pickSound(title, current) {          // resolves a library id (or null)
    return new Promise((res) => {
      const all = api().sounds();
      const draw = (q) => {
        const w = q.toLowerCase().trim().split(/\s+/).filter(Boolean);
        const rows = all.filter((s) => !w.length || w.every((x) => (s.id + " " + s.name + " " + (s.tags || []).join(" ")).toLowerCase().includes(x)))
          .sort((a, b) => (b.favorite ? 1 : 0) - (a.favorite ? 1 : 0)).slice(0, 80);
        $q("#scPickList").innerHTML = rows.map((s) => '<div class="sc-pick' + (s.id === current ? " cur" : "") + '" data-id="' + esc(s.id) + '"><button class="sl-ico" data-p="play" title="Play">▶</button>' +
          '<span class="sl-main"><span class="sl-id">' + (s.favorite ? "★ " : "") + esc(s.id) + '</span><span class="sl-sub">' + esc(s.name) + " · " + s.duration.toFixed(2) + 's</span></span><button class="btn small primary" data-p="use">Use</button></div>').join("") ||
          '<p class="muted" style="padding:10px">' + (all.length ? "Nothing matches." : "The library is empty. Import sounds below first.") + "</p>";
      };
      openModal('<h3 style="margin:0 0 8px">' + esc(title) + '</h3><input type="search" id="scPickQ" placeholder="Search sounds…" style="width:100%;margin-bottom:8px"><div id="scPickList" class="sl-list" style="max-height:50vh;overflow:auto"></div>' +
        '<div class="btn-row"><button class="btn ghost" id="scPickCancel">Cancel</button></div>');
      draw(""); $q("#scPickQ").focus();
      $q("#scPickQ").addEventListener("input", (e) => draw(e.target.value));
      $q("#scPickCancel").onclick = () => { closeModal(); res(null); };
      $q("#scPickList").addEventListener("click", (e) => {
        const row = e.target.closest(".sc-pick"); if (!row) return;
        if (e.target.dataset.p === "play") return api().play(row.dataset.id);
        if (e.target.dataset.p === "use") { closeModal(); res(row.dataset.id); }
      });
    });
  }
  async function rowAction(i, k, a) {
    const sg = seg(i), list = sg.cues.map((c) => Object.assign({}, c));
    if (a === "play") return api().play(list[k].id);
    if (a === "swap") { const id = await pickSound("Swap the sound", list[k].id); if (id) { list[k].id = id; await commit(i, "swap sound", list); } return; }
    if (a === "del") { list.splice(k, 1); return commit(i, "remove cue", list); }
    if (a === "trim") {
      if (!list[k].known) return toast("That sound is not in the library: swap it first.");
      return api().openTrim(list[k].id, async (newId) => { list[k].id = newId; await api().reload(); await commit(i, "trim into a new sound", list); toast("Cue now uses " + newId); });
    }
  }
  async function field(i, k, el) {
    const sg = seg(i), list = sg.cues.map((c) => Object.assign({}, c)), c = list[k], f = el.dataset.f;
    if (f === "vol") c.vol = Math.max(0, Math.min(2, +el.value));
    else if (f === "muted") c.muted = el.checked;
    else if (f === "lock") c.lock = el.checked;
    else if (f === "sec") c.at = Math.max(0, +el.value || 0);
    else if (f === "word") c.at = { word: Math.max(0, parseInt(el.value, 10) || 0), offset: (c.at && c.at.offset) || 0 };
    else if (f === "off") c.at = { word: (c.at && c.at.word) || 0, offset: Math.max(-5, Math.min(5, +el.value || 0)) };
    else if (f === "mode") {
      const t = whenOf(sg, c) || 0;
      if (el.value === "w") {
        let n = 0; sg.words.forEach((w, x) => { if (w.s <= t + 0.001) n = x; });
        c.at = { word: n, offset: sg.words[n] ? Math.round((t - sg.words[n].s) * 100) / 100 : 0 };
      } else c.at = Math.max(0, Math.round(t * 100) / 100);
    }
    await commit(i, f === "vol" ? "volume" : f === "muted" ? (c.muted ? "mute" : "unmute") : f === "lock" ? "lock" : "move cue", list);
  }
  async function addCue(i) {
    const id = await pickSound("Add a cue: choose a sound", null); if (!id) return;
    const sg = seg(i); const list = sg.cues.map((c) => Object.assign({}, c));
    const s = api().sounds().find((x) => x.id === id);
    const w0 = sg.words.length ? { word: 0, offset: 0 } : 0;
    list.push({ id, at: w0, vol: 1, known: true, name: s && s.name }); open.add(sg.id);
    await commit(i, "add cue", list);
  }

  /* -------------------------------- jobs, sound pass -------------------------------- */
  async function updateFilm() {
    await startJob("sfx", {}, "Update film sound");
    clearInterval(watchT); wasRunning = true;
    watchT = setInterval(async () => {
      if (!$q("#scRoot")) { clearInterval(watchT); return; }
      const running = typeof activeJob !== "undefined" && !!activeJob;
      if (wasRunning && !running) { wasRunning = false; clearInterval(watchT); await load(); paintAll(); toast("Film sound updated. Render to hear it."); }
    }, 1200);
  }
  async function copyPrompt(scope) {
    const r = await call({ action: "prompt", scope: scope || "", instruction: $q("#scInstr").value }, true); if (!r) return;
    try { await navigator.clipboard.writeText(r.prompt); toast("Prompt copied (" + Math.round(r.prompt.length / 4) + " tokens). Paste it into your LLM, then paste the answer below."); }
    catch (e) { openModal('<h3 style="margin:0 0 8px">Copy this prompt</h3><textarea readonly style="width:100%;height:50vh">' + esc(r.prompt) + '</textarea><div class="btn-row"><button class="btn" onclick="closeModal()">Close</button></div>'); const t = $q("#modalBox textarea"); if (t) t.select(); }
  }

  /* -------------------------------- drop a sound file on a cue row -------------------------------- */
  function bindDrop(box) {
    box.addEventListener("dragover", (e) => { const r = e.target.closest(".sc-row"); if (r && e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files")) { e.preventDefault(); r.classList.add("over"); } });
    box.addEventListener("dragleave", (e) => { const r = e.target.closest(".sc-row"); if (r) r.classList.remove("over"); });
    box.addEventListener("drop", async (e) => {
      const r = e.target.closest(".sc-row"); if (!r) return;
      e.preventDefault(); r.classList.remove("over");
      const file = e.dataTransfer.files && e.dataTransfer.files[0];
      if (!file) return;
      if (!AUDIO_RX.test(file.name)) return toast("That is not a sound file.");
      const i = +r.dataset.i, k = +r.dataset.k;
      try {
        toast("Adding " + file.name + "…");
        const id = await api().importFile(file);
        if (!id) return toast("Imported, but it is a pack: pick the sound from the list below.");
        const list = seg(i).cues.map((c) => Object.assign({}, c)); list[k].id = id; await commit(i, "drop a sound on a cue", list); toast("Cue now uses " + id);
      } catch (x) { toast(x.message || String(x)); }
    });
    box.addEventListener("dragover", (e) => { if (!e.target.closest(".sc-row")) return; });
  }

  /* -------------------------------- shell -------------------------------- */
  function build(c) {
    const box = document.createElement("div");
    box.id = "scRoot"; box.className = "section sc";
    box.innerHTML =
      '<h3>Cues in this project <span class="hint" id="scCount"></span></h3>' +
      '<p class="muted" style="margin:0 0 10px">A cue is one sound from the library at one moment of a segment. Cues live in <code>sound/sfx_cues.json</code>, not in the script or the scenes. ' +
      'Change them here or let your LLM write them (<b>Sound pass</b>), then press <b>Update film sound</b> and render.</p>' +
      '<div class="btn-row" style="margin:0 0 8px">' +
        '<label class="sc-chk"><input type="checkbox" id="scOn"> Play the cues in the film</label>' +
        '<button class="btn primary" id="scUpdate" title="Re-places every cue in timeline.json (quick: nothing else is rebuilt)">Update film sound</button>' +
        '<button class="btn" id="scUndo">Undo</button>' +
        '<button class="btn ghost" id="scClear">Clear all cues</button>' +
      '</div>' +
      '<div class="sl-line" style="margin:0 0 8px" title="Overall level of every cue. Applies at the next Update film sound.">' +
        '<label>Effects level <b id="scVolV"></b> <input type="range" id="scVol" min="0" max="2" step="0.05"></label> ' +
        '<label>Effects bus <b id="scBusV"></b> <input type="range" id="scBus" min="0" max="1.5" step="0.05"></label> ' +
        '<span class="muted">then press Update film sound</span></div>' +
      '<div id="scWarn"></div><div id="scNotes" class="card muted" hidden style="font-size:12px"></div>' +
      '<details class="fold" id="scPass"><summary>Sound pass <span class="hint">let your LLM write the cues, using your own sound list</span></summary><div class="fold-body">' +
        '<div class="sl-line" style="margin-top:0"><label>For <select id="scScope"></select></label><input type="text" id="scInstr" placeholder="Optional, one line: e.g. a hit on every number, keep it subtle"><button class="btn" id="scCopyPrompt">Copy prompt</button></div>' +
        '<textarea id="scReply" rows="5" placeholder="Paste the LLM\'s answer here (JSON)" style="margin-top:8px"></textarea>' +
        '<div class="btn-row"><button class="btn primary" id="scApply">Apply the answer</button><span class="muted" id="scApplyMsg"></span></div>' +
        '<p class="muted" style="margin:6px 0 0">Locked and muted cues always stay. Ids that are not in your library are dropped and named. Applying can be undone.</p>' +
      '</div></details>' +
      '<div id="scSegs" style="margin-top:10px"></div>';
    const lib = $q("#slRoot", c);
    if (lib) c.insertBefore(box, lib); else c.insertBefore(box, c.firstChild);

    $q("#scOn").onchange = async (e) => { await call({ action: "switch", value: e.target.checked }); };
    const lvlSave = async () => { await call({ action: "level", volume: parseFloat($q("#scVol").value), bus: parseFloat($q("#scBus").value) }); };
    $q("#scVol").oninput = () => { $q("#scVolV").textContent = (+$q("#scVol").value).toFixed(2); };
    $q("#scBus").oninput = () => { $q("#scBusV").textContent = (+$q("#scBus").value).toFixed(2); };
    $q("#scVol").onchange = lvlSave; $q("#scBus").onchange = lvlSave;
    $q("#scUpdate").onclick = updateFilm;
    $q("#scUndo").onclick = async () => { const r = await call({ action: "undo" }, true); if (r) { paintAll(); toast("Undone"); } };
    $q("#scClear").onclick = async () => { if (!D || !D.total) return toast("There are no cues."); if (!confirm("Remove all " + D.total + " cues? You can undo this.")) return; if (await call({ action: "clear" }, true)) { paintAll(); toast("Cleared. Undo brings them back."); } };
    $q("#scWarn").addEventListener("click", async (e) => { const b = e.target.closest("[data-fix]"); if (!b) return; if (b.dataset.fix === "switch_on") { await call({ action: "switch", value: true }); paintAll(); } if (b.dataset.fix === "update") updateFilm(); });
    $q("#scCopyPrompt").onclick = () => copyPrompt($q("#scScope").value);
    $q("#scApply").onclick = async () => {
      const text = $q("#scReply").value.trim(); if (!text) return toast("Paste the LLM's answer first.");
      const r = await call({ action: "apply", text, scope: $q("#scScope").value }, true); if (!r) return;
      paintAll(); $q("#scReply").value = "";
      $q("#scApplyMsg").textContent = (r.applied.changed ? r.applied.changed + " segment(s) changed. " : "No change. ") + (r.applied.messages || []).join(" ");
      toast("Cues applied. Press Update film sound.");
    };
    const segs = $q("#scSegs");
    segs.addEventListener("toggle", (e) => { const d = e.target; if (d.classList && d.classList.contains("sc-seg")) { const id = seg(+d.dataset.i).id; d.open ? open.add(id) : open.delete(id); } }, true);
    segs.addEventListener("click", (e) => {
      const b = e.target.closest("[data-a]"); if (!b || b.tagName === "INPUT") return;
      const body = b.closest(".sc-body"); if (!body) return;
      const i = +body.dataset.seg;
      if (b.dataset.a === "add") return addCue(i);
      if (b.dataset.a === "regen") return copyPrompt(seg(i).id);
      const row = b.closest(".sc-row"); if (row) rowAction(i, +row.dataset.k, b.dataset.a);
    });
    segs.addEventListener("input", (e) => { if (e.target.dataset.f === "vol") { const v = e.target.parentElement.querySelector(".sc-vv"); if (v) v.textContent = fmt(+e.target.value); } });
    segs.addEventListener("change", (e) => { const el = e.target, row = el.closest(".sc-row"); if (!row || !el.dataset.f) return; field(+row.closest(".sc-body").dataset.seg, +row.dataset.k, el); });
    bindDrop(segs);
  }

  window.soundCuesMount = async function (c) {
    if (!c || !state.current) return;
    clearInterval(watchT); open = new Set(); mounted = true;
    build(c);
    await load();
    if (D) paintAll(); else $q("#scSegs").innerHTML = '<p class="muted">Could not load the cues.</p>';
  };
})();
