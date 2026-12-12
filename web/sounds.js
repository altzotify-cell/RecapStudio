/* E1: the Sound tab, library half (Pastecut's design). Import (Find Kenney packs, folder / zip path, file picker, folder picker, drag and drop of
   files AND folders), the library list (search, categories, packs, favourites, select, delete, rename), the trimmer, Copy list for LLM, and a
   "check a pasted reply" box that flags ids that are not in the library.
   The cue editor ("Cues in this project") is sound_cues.js (E2); this file exports window.soundsApi for it. Nothing here changes a render or an export.
   Hook called by app.js: soundsMount(container) from renderTab. Uses esc / toast / openModal / closeModal from app.js.
   The page is built once per visit and only its parts are redrawn, so the scroll position never jumps. */
(function () {
  const $q = (s, r) => (r || document).querySelector(s);
  const API = "/api/soundlib/";
  async function get(p) { const r = await fetch(API + p); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.statusText); return j; }
  async function post(p, body) {
    const r = await fetch(API + p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || j.error) throw new Error(j.error || r.statusText);
    return j;
  }
  const guard = async (fn) => { try { return await fn(); } catch (e) { toast(e.message || String(e)); } };
  const AUDIO_RX = /\.(wav|mp3|m4a|ogg|flac|aac|mp4|mov|mkv|webm|m4v)$/i, ZIP_RX = /\.zip$/i;

  let S = { sounds: [], categories: [], packs: {}, job: {}, llm: {} };
  const f = { q: "", cat: "", pack: "", fav: false, limit: 150 };
  const sel = new Set();
  let poll = null, audio = null, playingId = null, mounted = false;

  /* ------------------------------ shell ------------------------------ */
  function build(c) {
    const box = document.createElement("div");
    box.id = "slRoot"; box.className = "section sl";
    box.innerHTML =
      '<h3>Sounds <span class="hint" id="slCount"></span></h3>' +
      '<div class="btn-row" style="margin:0 0 12px">' +
        '<button class="btn primary" id="slImportBtn">Import sounds</button>' +
        '<button class="btn" id="slCopy" title="Copies every sound id so you can paste it to any LLM">Copy list for LLM</button>' +
        '<button class="btn ghost" id="slMd" title="Writes SOUNDS.md next to the library and opens that folder">Save SOUNDS.md</button>' +
        '<details class="sl-menu" id="slMenu"><summary class="btn ghost">More</summary><div class="sl-pop">' +
          '<button data-m="folder">Open sounds folder</button><button data-m="rescan">Rescan the folder</button><button data-m="starter">Add the starter sounds</button>' +
        '</div></details>' +
      '</div>' +
      '<div class="card" id="slImport" hidden>' +
        '<b>Import sounds</b>' +
        '<div class="sl-line"><button class="btn" id="slFind">Find Kenney packs on this PC</button><span class="muted" id="slFindMsg">Looks in Downloads, Desktop and Documents (and their OneDrive copies).</span></div>' +
        '<div id="slFound"></div>' +
        '<div class="sl-line"><input type="text" id="slPath" placeholder="Or paste a folder or zip path, e.g. C:\\Users\\you\\Downloads\\audio"><button class="btn" id="slPathGo">Import</button></div>' +
        '<div class="dropzone sl-drop" id="slDrop">Drop zips, sound files or whole folders here' +
          '<div class="sl-line" style="justify-content:center;margin-top:8px"><label class="btn small">Choose files<input type="file" id="slFiles" multiple accept=".zip,audio/*,video/*" hidden></label>' +
          '<label class="btn small">Choose a folder<input type="file" id="slDir" webkitdirectory hidden></label></div></div>' +
        '<div id="slProg" hidden><div class="pbar"><div class="pbar-fill" id="slBar"></div></div><div class="muted" id="slProgTxt"></div></div>' +
        '<p class="muted" style="margin:8px 0 0">Packs are kept as they came: no re-encoding and nothing to audition. Sounds already in the library are skipped, so importing twice is safe. ' +
        'A dropped folder becomes one pack named after it; zips inside it are opened. Kenney packs are CC0, no credit needed.</p>' +
      '</div>' +
      '<details class="fold" id="slCheck"><summary>Check a pasted reply <span class="hint">flags ids that are not in the library</span></summary><div class="fold-body">' +
        '<textarea id="slCheckText" rows="4" placeholder="Paste the LLM reply here"></textarea><div class="btn-row"><button class="btn small" id="slCheckGo">Check ids</button><span class="muted" id="slCheckMsg"></span></div></div></details>' +
      '<div class="card" style="margin-top:12px">' +
        '<div class="sl-filters"><input type="search" id="slQ" placeholder="Search ids, names, tags…"><select id="slPack"></select><button class="chip-btn" id="slFav">★ Favorites</button></div>' +
        '<div class="chips-row" id="slChips"></div><div class="sl-bulk" id="slBulk"></div>' +
        '<div class="sl-list" id="slList" tabindex="0"></div>' +
      '</div>';
    c.insertBefore(box, c.firstChild);
    bind(box);
  }

  /* ------------------------------ playback ------------------------------ */
  function stop() { if (audio) { audio.onended = null; audio.pause(); audio = null; } playingId = null; mark(); }
  function mark() {
    document.querySelectorAll(".sl-row .sl-play").forEach((b) => { const on = b.closest(".sl-row").dataset.id === playingId; b.textContent = on ? "■" : "▶"; b.classList.toggle("on", on); });
  }
  function play(id) {
    const s = S.sounds.find((x) => x.id === id); if (!s) return;
    const again = playingId === id; stop(); if (again) return;
    audio = new Audio(API + "file/" + s.file.split("/").map(encodeURIComponent).join("/"));
    playingId = id; audio.onended = stop; audio.onerror = () => { toast("Could not play " + id); stop(); };
    audio.play().catch(() => stop()); mark();
  }

  /* ------------------------------ render ------------------------------ */
  const shown = () => {
    const q = f.q.toLowerCase().trim().split(/\s+/).filter(Boolean);
    return S.sounds.filter((s) => (!f.cat || s.category === f.cat) && (!f.pack || s.pack === f.pack) && (!f.fav || s.favorite) &&
      (!q.length || q.every((w) => (s.id + " " + s.name + " " + (s.tags || []).join(" ")).toLowerCase().includes(w))));
  };
  function renderTop() {
    $q("#slCount").textContent = S.sounds.length + " sounds" + (S.llm.tokens ? " · list ≈ " + S.llm.tokens + " tokens" : "");
    $q("#slPack").innerHTML = '<option value="">All packs</option>' + Object.entries(S.packs).sort().map(([p, n]) => '<option value="' + esc(p) + '"' + (f.pack === p ? " selected" : "") + ">" + esc(p) + " (" + n + ")</option>").join("");
    const counts = {}; S.sounds.forEach((s) => { counts[s.category] = (counts[s.category] || 0) + 1; });
    $q("#slChips").innerHTML = '<button class="chip-btn' + (f.cat ? "" : " on") + '" data-cat="">All ' + S.sounds.length + "</button>" +
      (S.categories || []).filter((c) => counts[c]).map((c) => '<button class="chip-btn' + (f.cat === c ? " on" : "") + '" data-cat="' + c + '">' + c + " " + counts[c] + "</button>").join("");
    $q("#slFav").classList.toggle("on", f.fav);
    if (!S.sounds.length && $q("#slImport").hidden && !(S.job && S.job.running)) $q("#slImport").hidden = false;
  }
  function renderList() {
    const all = shown(), rows = all.slice(0, f.limit), list = $q("#slList");
    list.innerHTML = rows.map((s) =>
      '<div class="sl-row" data-id="' + esc(s.id) + '" tabindex="0">' +
        '<input type="checkbox" class="sl-chk"' + (sel.has(s.id) ? " checked" : "") + ' aria-label="select">' +
        '<button class="sl-ico sl-play" data-a="play" title="Play (Space)">▶</button>' +
        '<div class="sl-main"><span class="sl-id">' + esc(s.id) + '</span><span class="sl-sub">' + esc(s.name) + " · " + esc(s.pack) + " · " + s.duration.toFixed(2) + "s</span></div>" +
        '<button class="sl-ico' + (s.favorite ? " on" : "") + '" data-a="fav" title="Favorite">' + (s.favorite ? "★" : "☆") + "</button>" +
        '<button class="sl-ico" data-a="edit" title="Rename or change category">✎</button>' +
        '<button class="sl-ico" data-a="trim" title="Trim into a new sound">✂</button>' +
        '<button class="sl-ico" data-a="del" title="Delete">🗑</button></div>').join("") ||
      '<p class="muted" style="padding:14px;margin:0">' + (S.sounds.length ? "Nothing matches." : "No sounds yet. Use Import sounds.") + "</p>";
    if (all.length > rows.length) list.insertAdjacentHTML("beforeend", '<div style="padding:10px;text-align:center"><button class="btn small" id="slMore">Show ' + Math.min(300, all.length - rows.length) + " more (" + (all.length - rows.length) + " hidden)</button></div>");
    renderBulk(all); mark();
  }
  function renderBulk(all) {
    all = all || shown();
    const b = $q("#slBulk");
    b.innerHTML = (sel.size ? "<b>" + sel.size + ' selected</b> <button class="btn small danger" id="slDelSel">Delete selected</button> <button class="btn small ghost" id="slClear">Clear</button>'
      : (all.length ? '<button class="btn small ghost" id="slSelAll">Select all ' + all.length + " shown</button>" : "")) +
      (f.pack ? ' <button class="btn small danger" id="slDelPack">Delete the whole pack “' + esc(f.pack) + "”</button>" : "");
    b.hidden = !b.innerHTML;
  }
  const renderAll = () => { renderTop(); renderList(); };

  async function load() {
    if (!$q("#slRoot")) return;
    try { S = await get("state"); } catch (e) { console.warn(e); return; }
    for (const id of Array.from(sel)) if (!S.sounds.some((s) => s.id === id)) sel.delete(id);
    renderAll();
    if (S.job && S.job.running) startPoll();
  }

  /* ------------------------------ jobs / import ------------------------------ */
  function showProg(j, text) {
    const p = $q("#slProg"); if (!p) return;
    p.hidden = !(j.running || j.message || j.error || text);
    $q("#slBar").style.width = (j.total ? Math.round(100 * j.done / j.total) : j.running ? 5 : 100) + "%";
    $q("#slProgTxt").textContent = text || (j.error ? "Failed: " + j.error : j.running ? j.done + " / " + (j.total || "…") + (j.label ? " · " + j.label : "") : j.message);
  }
  function startPoll() {
    if (poll) return;
    poll = setInterval(async () => {
      if (!$q("#slRoot")) { clearInterval(poll); poll = null; return; }
      try {
        const { job } = await get("status"); showProg(job);
        if (!job.running) { clearInterval(poll); poll = null; await load(); showProg(job); if (job.message && !job.error) toast(job.message); if (job.error) toast(job.error); }
      } catch (e) { clearInterval(poll); poll = null; }
    }, 500);
  }
  async function startImport(route, body) { const r = await post(route, body); showProg({ running: true, done: 0, total: 0, label: "starting…" }); startPoll(); return r; }
  const waitJob = async () => { while (poll) await new Promise((r) => setTimeout(r, 300)); };
  /* one import runs at a time: wait for the running one instead of failing (a second drop while a zip is still being read) */
  async function idle() {
    for (let i = 0; i < 400; i++) { const { job } = await get("status"); if (!job.running) return; showProg(job); await new Promise((r) => setTimeout(r, 300)); }
  }

  async function sendFile(file, qs) {
    const r = await fetch(API + "upload?" + qs, { method: "POST", body: file });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || j.error) throw new Error(file.name + ": " + (j.error || r.statusText));
    return j;
  }
  /* items: [{file, rel}] where rel is the path inside a dropped / chosen folder ("" for a loose file) */
  async function uploadItems(items) {
    const loose = items.filter((i) => !i.rel), folder = items.filter((i) => i.rel);
    for (const it of loose) {
      if (!(AUDIO_RX.test(it.file.name) || ZIP_RX.test(it.file.name))) { toast("Skipped " + it.file.name + " (not a sound or zip)"); continue; }
      if (it.file.size > 120 * 1024 * 1024) { toast(it.file.name + " is over 120 MB"); continue; }
      try {
        showProg({ running: true, done: 0, total: 0 }, "Waiting for the running import…"); await idle();
        showProg({ running: true, done: 0, total: 0 }, "Uploading " + it.file.name + "…");
        const r = await sendFile(it.file, "name=" + encodeURIComponent(it.file.name));
        if (r.kind === "pack") { startPoll(); await waitJob(); } else { await load(); toast("Added " + r.id + (r.long ? " (long: trim it?)" : "")); }
      } catch (e) { toast(e.message); }
    }
    if (folder.length) {
      const ok = folder.filter((i) => (AUDIO_RX.test(i.file.name) || ZIP_RX.test(i.file.name)) && i.file.size <= 120 * 1024 * 1024);
      if (!ok.length) { toast("No sounds or zips found in that folder."); return; }
      const batch = "b" + Date.now().toString(36);
      let done = 0, failed = 0, next = 0;
      const worker = async () => {
        while (next < ok.length) {
          const it = ok[next++];
          try { await sendFile(it.file, "batch=" + batch + "&name=" + encodeURIComponent(it.file.name) + "&rel=" + encodeURIComponent(it.rel)); } catch (e) { failed++; }
          done++; showProg({ running: true, done: 0, total: 0 }, "Uploading " + done + " / " + ok.length + " from the folder…");
        }
      };
      await Promise.all([worker(), worker(), worker(), worker()]);
      if (failed) toast(failed + " file(s) could not be uploaded");
      await idle();
      await startImport("import-batch", { batch });
      await waitJob();
    }
  }
  /* a drop can hold files and folders; folders are walked with webkitGetAsEntry. Read synchronously: the browser empties the list after the first await. */
  async function itemsFromDrop(dt) {
    const entries = [], plain = [];
    const its = dt.items ? Array.from(dt.items) : [];
    for (const it of its) {
      if (it.kind !== "file") continue;
      const en = it.webkitGetAsEntry && it.webkitGetAsEntry();
      if (en) entries.push(en); else if (it.getAsFile) plain.push(it.getAsFile());
    }
    if (!its.length) Array.from(dt.files || []).forEach((x) => plain.push(x));
    const out = plain.filter(Boolean).map((file) => ({ file, rel: "" }));
    for (const en of entries) {
      if (en.isDirectory) {
        const walkIn = async (d, prefix) => {
          const r = d.createReader(); let b;
          do { b = await new Promise((res, rej) => r.readEntries(res, rej)); for (const c of b) { if (c.isDirectory) await walkIn(c, prefix + "/" + c.name); else { const file = await new Promise((res, rej) => c.file(res, rej)); out.push({ file, rel: prefix + "/" + c.name }); } } } while (b.length);
        };
        await walkIn(en, en.name);
      } else { const file = await new Promise((res, rej) => en.file(res, rej)); out.push({ file, rel: "" }); }
    }
    return out;
  }

  /* ------------------------------ dialogs ------------------------------ */
  function editDialog(s) {
    openModal('<h3 style="margin:0 0 8px">Rename or recategorise</h3><p class="muted" style="margin:0 0 10px"><code>' + esc(s.id) + '</code> keeps this id: ids never change, so cues that use it stay valid.</p>' +
      '<label>Name<input type="text" id="slEName" value="' + esc(s.name) + '"></label>' +
      '<label>Category<select id="slECat">' + S.categories.map((c) => '<option' + (c === s.category ? " selected" : "") + ">" + c + "</option>").join("") + "</select></label>" +
      '<div class="btn-row"><button class="btn primary" id="slESave">Save</button><button class="btn ghost" id="slECancel">Cancel</button></div>');
    $q("#slECancel").onclick = closeModal;
    $q("#slESave").onclick = () => guard(async () => { await post("update", { id: s.id, name: $q("#slEName").value, category: $q("#slECat").value }); closeModal(); await load(); toast("Saved"); });
  }

  const T = { id: null, dur: 0, peaks: [], start: 0, end: 0, drag: null, a: null, timer: null, onSaved: null };
  async function openTrim(id, onSaved) {
    const s = S.sounds.find((x) => x.id === id); if (!s) return;
    Object.assign(T, { id, dur: s.duration, start: 0, end: s.duration, peaks: [], drag: null, onSaved: typeof onSaved === "function" ? onSaved : null });
    openModal('<h3 style="margin:0 0 4px">Trim <code>' + esc(id) + '</code></h3><p class="muted" style="margin:0 0 8px">Drag the handles (or click the wave). Saves a NEW sound; the original stays.</p>' +
      '<canvas id="slWave" width="1280" height="220" style="width:100%;height:110px;background:var(--bg2);border:1px solid var(--line);touch-action:none"></canvas>' +
      '<div class="sl-tgrid"><label>Start (s)<input type="number" id="tS" step="0.01" min="0"></label><label>End (s)<input type="number" id="tE" step="0.01" min="0"></label>' +
      '<label>Fade in (ms)<input type="number" id="tFi" value="3" min="0" max="2000"></label><label>Fade out (ms)<input type="number" id="tFo" value="10" min="0" max="5000"></label>' +
      '<label>Volume (%)<input type="number" id="tG" value="100" min="10" max="400"></label><label>New name<input type="text" id="tN" value="' + esc(s.name) + ' trim"></label></div>' +
      '<div class="btn-row"><button class="btn" id="tPlay">▶ Play selection</button><span style="flex:1"></span><button class="btn ghost" id="tCancel">Cancel</button><button class="btn primary" id="tSave">' + (T.onSaved ? "Save and use in this cue" : "Save as new sound") + '</button></div>');
    const w = $q("#slWave");
    $q("#tCancel").onclick = closeTrim; $q("#tPlay").onclick = playSel; $q("#tSave").onclick = saveTrim;
    $q("#tS").onchange = (e) => { T.start = Math.max(0, Math.min(+e.target.value || 0, T.end - 0.02)); syncTrim(); };
    $q("#tE").onchange = (e) => { T.end = Math.min(T.dur, Math.max(+e.target.value || T.dur, T.start + 0.02)); syncTrim(); };
    const timeAt = (e) => { const r = w.getBoundingClientRect(); return Math.max(0, Math.min(T.dur, (e.clientX - r.left) / r.width * T.dur)); };
    const move = (e) => { if (!T.drag) return; const t = timeAt(e); if (T.drag === "start") T.start = Math.min(t, T.end - 0.02); else T.end = Math.max(t, T.start + 0.02); syncTrim(); };
    w.addEventListener("pointerdown", (e) => { const t = timeAt(e); T.drag = Math.abs(t - T.start) <= Math.abs(t - T.end) ? "start" : "end"; try { w.setPointerCapture(e.pointerId); } catch (x) { /* ok */ } move(e); });
    w.addEventListener("pointermove", move); w.addEventListener("pointerup", () => { T.drag = null; });
    syncTrim();
    try { const wf = await post("waveform", { id, points: 640 }); T.peaks = wf.peaks; T.dur = wf.duration || s.duration; T.end = T.dur; syncTrim(); } catch (e) { toast(e.message); }
  }
  function syncTrim() {
    const c = $q("#slWave"); if (!c) return;
    $q("#tS").value = T.start.toFixed(2); $q("#tE").value = T.end.toFixed(2);
    const g = c.getContext("2d"), W = c.width, H = c.height, x = (t) => t / T.dur * W;
    g.clearRect(0, 0, W, H);
    g.fillStyle = "rgba(240,203,69,.16)"; g.fillRect(x(T.start), 0, x(T.end) - x(T.start), H);
    g.strokeStyle = "#78a9ff"; g.beginPath();
    T.peaks.forEach((p, i) => { const xx = i / T.peaks.length * W; g.moveTo(xx, H / 2 - p * H / 2); g.lineTo(xx, H / 2 + p * H / 2); });
    g.stroke(); g.fillStyle = "#f0cb45";
    [T.start, T.end].forEach((t) => g.fillRect(x(t) - 2, 0, 4, H));
  }
  function stopSel() { if (T.a) T.a.pause(); clearInterval(T.timer); T.a = null; const b = $q("#tPlay"); if (b) b.textContent = "▶ Play selection"; }
  function playSel() {
    if (T.a) return stopSel();
    const s = S.sounds.find((x) => x.id === T.id); if (!s) return;
    T.a = new Audio(API + "file/" + s.file.split("/").map(encodeURIComponent).join("/"));
    T.a.currentTime = T.start; T.a.play().catch(() => stopSel());
    $q("#tPlay").textContent = "■ Stop";
    T.timer = setInterval(() => { if (!T.a || T.a.currentTime >= T.end || T.a.ended) stopSel(); }, 15);
  }
  async function saveTrim() {
    const btn = $q("#tSave"); btn.disabled = true;
    try {
      const r = await post("trim", { id: T.id, start: T.start, end: T.end, fadeIn: +$q("#tFi").value, fadeOut: +$q("#tFo").value, gain: (+$q("#tG").value || 100) / 100, name: $q("#tN").value });
      const cb = T.onSaved; closeTrim(); await load(); if (cb) await cb(r.id); else toast("Saved " + r.id);
    } catch (e) { toast(e.message); btn.disabled = false; }
  }
  function closeTrim() { stopSel(); T.onSaved = null; closeModal(); }

  function deleteIds(ids) {
    if (!confirm("Delete " + ids.length + " sound" + (ids.length === 1 ? "" : "s") + "?\n\nThe files are removed from the library (the original downloads are not touched).")) return;
    guard(async () => { if (ids.includes(playingId)) stop(); const r = await post("delete", { ids }); ids.forEach((i) => sel.delete(i)); await load(); toast("Deleted " + r.removed); });
  }

  /* ------------------------------ events ------------------------------ */
  function bind(root) {
    $q("#slImportBtn").onclick = () => { const s = $q("#slImport"); s.hidden = !s.hidden; };
    $q("#slCopy").onclick = () => guard(async () => {
      const { text } = await post("llm-text", {});
      try { await navigator.clipboard.writeText(text); toast("Copied " + S.sounds.length + " sounds (about " + Math.round(text.length / 4) + " tokens). Paste it into your LLM chat."); }
      catch (e) { openModal('<h3 style="margin:0 0 8px">Copy this list</h3><textarea readonly style="width:100%;height:50vh">' + esc(text) + '</textarea><div class="btn-row"><button class="btn" onclick="closeModal()">Close</button></div>'); const t = $q("#modalBox textarea"); if (t) t.select(); }
    });
    $q("#slMd").onclick = () => guard(async () => { await post("llm-file", {}); toast("Saved SOUNDS.md in the sounds folder"); });
    $q("#slMenu").addEventListener("click", (e) => {
      const m = e.target.closest("[data-m]"); if (!m) return;
      $q("#slMenu").open = false;
      guard(async () => {
        if (m.dataset.m === "folder") await post("open-folder", { folder: "packs" });
        if (m.dataset.m === "rescan") { $q("#slImport").hidden = false; await startImport("rescan", {}); }
        if (m.dataset.m === "starter") { $q("#slImport").hidden = false; await startImport("starter", {}); }
      });
    });
    document.addEventListener("click", (e) => { const m = $q("#slMenu"); if (m && m.open && !m.contains(e.target)) m.open = false; });

    $q("#slFind").onclick = () => guard(async () => {
      $q("#slFindMsg").textContent = "Looking…";
      const { candidates, searched } = await post("find-packs", {});
      $q("#slFindMsg").textContent = candidates.length ? "" : "Nothing named “kenney” or like a sounds folder found in " + (searched || []).join(", ") + ". Paste a folder path below, or drop the files.";
      $q("#slFound").innerHTML = candidates.map((c, i) => '<div class="sl-found"><span>' + (c.kind === "kenney" ? "<b>" + c.packs + "</b> Kenney pack" + (c.packs === 1 ? "" : "s") + " in" : "Sounds folder:") + " <code>" + esc(c.path) + '</code></span><button class="btn small primary" data-found="' + i + '">Import</button></div>').join("");
      $q("#slFound")._c = candidates;
    });
    $q("#slFound").addEventListener("click", (e) => { const b = e.target.closest("[data-found]"); if (b) guard(() => startImport("import-path", { paths: $q("#slFound")._c[+b.dataset.found].items })); });
    $q("#slPathGo").onclick = () => { const p = $q("#slPath").value.trim(); if (!p) return toast("Paste a folder or zip path first"); guard(() => startImport("import-path", { path: p })); };
    $q("#slPath").addEventListener("keydown", (e) => { if (e.key === "Enter") $q("#slPathGo").click(); });
    $q("#slFiles").onchange = (e) => { const fl = Array.from(e.target.files); e.target.value = ""; guard(() => uploadItems(fl.map((file) => ({ file, rel: "" })))); };
    $q("#slDir").onchange = (e) => {
      const fl = Array.from(e.target.files); e.target.value = "";
      guard(() => uploadItems(fl.map((file) => ({ file, rel: file.webkitRelativePath || file.name }))));
    };
    const drop = $q("#slDrop");
    ["dragenter", "dragover"].forEach((n) => drop.addEventListener(n, (e) => { e.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach((n) => drop.addEventListener(n, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
    drop.addEventListener("drop", (e) => { const p = itemsFromDrop(e.dataTransfer); guard(async () => uploadItems(await p)); });
    // a file dropped anywhere else on the tab must not make the browser navigate away from the Studio
    ["dragover", "drop"].forEach((n) => root.addEventListener(n, (e) => { if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files") && !e.target.closest("#slDrop")) e.preventDefault(); }));

    $q("#slCheckGo").onclick = () => guard(async () => {
      const r = await post("check-ids", { text: $q("#slCheckText").value });
      $q("#slCheckMsg").textContent = !r.found.length ? "No sound ids found in that text." : r.unknown.length ? "Not in the library: " + r.unknown.join(", ") : "All " + r.found.length + " ids exist.";
      $q("#slCheckMsg").style.color = r.unknown.length ? "var(--red)" : "";
    });

    let t; $q("#slQ").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { f.q = e.target.value; f.limit = 150; renderList(); }, 120); });
    $q("#slPack").onchange = (e) => { f.pack = e.target.value; f.limit = 150; renderList(); };
    $q("#slFav").onclick = () => { f.fav = !f.fav; f.limit = 150; renderTop(); renderList(); };
    $q("#slChips").addEventListener("click", (e) => { const c = e.target.closest("[data-cat]"); if (!c) return; f.cat = c.dataset.cat; f.limit = 150; renderTop(); renderList(); });

    const list = $q("#slList");
    list.addEventListener("click", (e) => {
      if (e.target.id === "slMore") { f.limit += 300; return renderList(); }
      const row = e.target.closest(".sl-row"); if (!row) return;
      const id = row.dataset.id, a = e.target.closest("[data-a]") && e.target.closest("[data-a]").dataset.a;
      if (e.target.classList.contains("sl-chk")) { e.target.checked ? sel.add(id) : sel.delete(id); return renderBulk(); }
      const s = S.sounds.find((x) => x.id === id);
      if (a === "fav") return guard(async () => { await post("update", { id, favorite: !s.favorite }); await load(); });
      if (a === "edit") return editDialog(s);
      if (a === "trim") return openTrim(id);
      if (a === "del") return deleteIds([id]);
      play(id);
    });
    list.addEventListener("keydown", (e) => {
      const row = e.target.closest(".sl-row"); if (!row || e.target.tagName === "INPUT") return;
      if (e.key === " ") { e.preventDefault(); play(row.dataset.id); }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); const n = e.key === "ArrowDown" ? row.nextElementSibling : row.previousElementSibling; if (n && n.classList.contains("sl-row")) { n.focus(); play(n.dataset.id); } }
    });
    $q("#slBulk").addEventListener("click", (e) => {
      const id = e.target.id;
      if (id === "slSelAll") { shown().forEach((s) => sel.add(s.id)); renderList(); }
      if (id === "slClear") { sel.clear(); renderList(); }
      if (id === "slDelSel") deleteIds(Array.from(sel));
      if (id === "slDelPack" && confirm("Delete the whole pack “" + f.pack + "” (" + (S.packs[f.pack] || 0) + " sounds)? The original download is not touched; you can import it again."))
        guard(async () => { await post("delete", { pack: f.pack }); f.pack = ""; await load(); toast("Pack deleted"); });
    });
  }

  /* E2: what the cue editor (sound_cues.js) needs from the library */
  window.soundsApi = {
    sounds: () => S.sounds, play, reload: load, openTrim,
    importFile: async (file) => { await idle(); const r = await sendFile(file, "name=" + encodeURIComponent(file.name)); if (r.kind === "pack") { startPoll(); await waitJob(); return null; } await load(); return r.id; },
  };

  window.soundsMount = async function (c) {
    if (!c) return;
    stop(); clearInterval(poll); poll = null;
    sel.clear(); f.q = ""; f.cat = ""; f.pack = ""; f.fav = false; f.limit = 150;
    build(c); mounted = true;
    await load();
  };
})();
