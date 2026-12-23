/* F5a + F5b: the Edit tab's timeline view (gameplan section 36.3). Loaded after edit.js and preview.js.
   edit.js calls window.edTimelineMount(box, D) after every redraw and exposes window.edAct(body) (post one change, redraw the whole tab).
   READ: GET /api/projects/<p>/edit?timeline=1 (edit_timeline.model).
   WRITE (F5b): every gesture is ONE call {action:"tl", op: move | trim | split | delete | pin | unpin, ...} (edit_timeline_ops.apply), plus
   {action:"undo"|"redo"} and set_item for speed / volume / lock. The server refuses what cannot work and says why; a refused drop snaps back here.
   Nothing here writes edit.json itself. The only other writes are the two switches in config.json (edit.timeline, edit.timeline_edit).
   Uses esc / enc / apiGet / apiPost / toast / state from app.js. */
(function () {
  "use strict";
  const V = { pps: 40, sel: "", selLane: "", follow: true, M: null, box: null, project: "", sec: 0, playing: false, snap: true, drag: null, scroll: 0, fitted: false, wired: false, busy: false };
  const PPS_MIN = 4, PPS_MAX = 400, LABEL_W = 132, MIN_SEC = 0.1, DRAG_PX = 4, SNAP_PX = 8, SNAP_MAX = 0.25;
  const VOICE_LANES = ["A1", "A1o"];
  const fmt = (n) => { n = Math.max(0, +n || 0); const m = Math.floor(n / 60); return m + ":" + (n - m * 60).toFixed(2).padStart(5, "0"); };
  const $ = (s) => (V.box ? V.box.querySelector(s) : null);
  const url = () => "/api/projects/" + enc(state.current) + "/edit";
  const r3 = (x) => Math.round(x * 1000) / 1000;
  const allBlocks = () => (V.M ? [].concat.apply([], V.M.lanes.map((l) => l.blocks)) : []);
  const selBlock = () => (V.sel ? allBlocks().find((x) => x.id === V.sel && (!V.selLane || x.lane === V.selLane)) || null : null);
  const canEdit = () => !!(V.M && V.M.edit_on);
  const isVoiceLane = (l) => VOICE_LANES.indexOf(l) >= 0;

  async function loadModel() {
    try { const r = await apiGet(url() + "?timeline=1"); V.M = r && !r.error ? r : null; if (r && r.error) toast(r.error); } catch (e) { V.M = null; }
  }

  function tickStep() {                                // a ruler tick about every 70 px, on a round number of seconds
    const want = 70 / V.pps, steps = [0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600];
    return steps.find((s) => s >= want) || 600;
  }
  const xOf = (sec) => Math.round(sec * V.pps);

  // ---- snapping: the model lists the film times of every word edge; the server checks the drop again
  function snapTime(t) {
    const S = V.M && V.M.snaps;
    if (!V.snap || !S || !S.length) return { t: t, hit: false };
    let lo = 0, hi = S.length - 1;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (S[mid][0] < t) lo = mid + 1; else hi = mid; }
    let best = null;
    for (const i of [lo - 1, lo, lo + 1]) { if (i >= 0 && i < S.length) { const d = Math.abs(S[i][0] - t); if (best === null || d < best.d) best = { d: d, t: S[i][0] }; } }
    const tol = Math.min(SNAP_MAX, SNAP_PX / V.pps);
    return best && best.d <= tol ? { t: best.t, hit: true } : { t: t, hit: false };
  }

  function blockHtml(b) {
    const ed = canEdit() && !isVoiceLane(b.lane);
    const cls = ["tlb", "k-" + b.kind, b.lock ? "locked" : "", b.id === V.sel && (!V.selLane || V.selLane === b.lane) ? "sel" : "", b.muted ? "muted" : "", ed ? "dragok" : "",
      b.voice_state === "stale" || b.voice_state === "missing" ? "warn" : ""].filter(Boolean).join(" ");
    const tip = b.id + " · " + b.label + " · " + fmt(b.start) + (b.point ? "" : " to " + fmt(b.end)) + (b.lock ? " · locked" : "") + " · by " + (b.by === "you" ? "you" : "LLM") + (b.anchor ? " · pinned to " + b.anchor.word : "");
    if (b.point) return '<div class="' + cls + ' pt" data-id="' + esc(b.id) + '" data-lane="' + esc(b.lane) + '" style="left:' + xOf(b.start) + 'px" title="' + esc(tip) + '"><i></i></div>';
    const w = Math.max(3, xOf(b.end) - xOf(b.start));
    const handles = ed && w >= 18 ? '<i class="tlh l" data-edge="start" title="Drag to trim the start"></i><i class="tlh r" data-edge="end" title="Drag to trim the end"></i>' : "";
    return '<div class="' + cls + '" data-id="' + esc(b.id) + '" data-lane="' + esc(b.lane) + '" style="left:' + xOf(b.start) + "px;width:" + w + 'px" title="' + esc(tip) + '">' +
      handles + '<span class="tlt">' + (b.lock ? "🔒 " : "") + (b.anchor ? "📌 " : "") + esc(b.id) + " " + esc(b.label) + "</span></div>";
  }

  function paintBody() {
    const M = V.M, body = $("#tlBody");
    if (!body) return;
    if (!M) { body.innerHTML = '<p class="muted">The timeline could not be read.</p>'; return; }
    if (M.empty && !M.lanes.some((l) => l.blocks.length)) { body.innerHTML = '<p class="muted">Nothing to show yet: add a clip to the edit list first.</p>'; return; }
    const span = Math.max(M.span, 1), width = xOf(span) + 40, step = tickStep();
    let ruler = "";
    for (let t = 0; t <= span + step; t += step) ruler += '<span class="tlk" style="left:' + xOf(t) + 'px">' + fmt(t).replace(/\.00$/, "") + "</span>";
    let lanes = "";
    M.lanes.forEach((l) => {
      if (!l.blocks.length && l.id !== "V1") return;           // an empty lane is hidden, except the picture track
      lanes += '<div class="tll' + (l.muted ? " muted" : "") + '" data-lane="' + esc(l.id) + '"><div class="tln" title="' + esc(l.label) + '">' + esc(l.label) + "</div>" +
        '<div class="tlr" style="width:' + width + 'px">' + l.blocks.map(blockHtml).join("") + "</div></div>";
    });
    body.innerHTML = '<div class="tlin" style="width:' + (width + LABEL_W) + 'px"><div class="tlruler"><div class="tln"></div><div class="tlrk" style="width:' + width + 'px">' + ruler + "</div></div>" +
      lanes + '<div class="tlhead" id="tlHead" style="left:' + (LABEL_W + xOf(V.sec)) + 'px"></div><div class="tlsnapline" id="tlSnapLine" hidden></div><div class="tldrop" id="tlDrop" hidden></div></div>';
    body.querySelectorAll(".tlb").forEach((el) => {
      el.onclick = (e) => { e.stopPropagation(); if (V.suppress) return; select(el.dataset.id, el.dataset.lane, true); };
      el.addEventListener("mousedown", (e) => startDrag(e, el));
    });
    body.querySelectorAll(".tlr, .tlrk").forEach((el) => {
      el.onclick = (e) => { if (V.suppress) return; const r = el.getBoundingClientRect(); jump((e.clientX - r.left) / V.pps); };
    });
  }

  function paintHead(scrollIt) {
    const h = $("#tlHead"), body = $("#tlBody"), t = $("#tlTime");
    if (t) t.textContent = fmt(V.sec) + " / " + fmt(V.M ? V.M.total : 0);
    if (!h || !body) return;
    const x = LABEL_W + xOf(V.sec);
    h.style.left = x + "px";
    if (scrollIt && V.follow && V.playing && (x < body.scrollLeft + LABEL_W || x > body.scrollLeft + body.clientWidth - 40)) body.scrollLeft = Math.max(0, x - body.clientWidth / 3);
  }

  // ---- sending one change: edit.js posts it, redraws the whole tab (which re-reads this timeline) and shows the server's message
  async function send(body) {
    if (V.busy) return null;
    V.busy = true;
    let r = null;
    try { r = typeof window.edAct === "function" ? await window.edAct(body) : null; } catch (e) { r = null; }
    V.busy = false;
    if (!r) { await loadModel(); paintBody(); paintHead(false); paintInspector(); paintBar(); }       // refused: the block snaps back to where the edit says it is
    return r;
  }
  const gesture = (op, extra) => send(Object.assign({ action: "tl", op: op }, extra));

  // ---- dragging: a block (move) or one of its two handles (trim); Escape cancels; the drop is sent as numbers
  function tipEl() { let t = document.getElementById("tlTip"); if (!t) { t = document.createElement("div"); t.id = "tlTip"; t.className = "tltip"; document.body.appendChild(t); } return t; }
  function endDrag() {
    const t = document.getElementById("tlTip"); if (t) t.remove();
    document.removeEventListener("mousemove", onMove); document.removeEventListener("mouseup", onUp);
    const sl = $("#tlSnapLine"), dr = $("#tlDrop"); if (sl) sl.hidden = true; if (dr) dr.hidden = true;
    V.drag = null;
  }
  function cancelDrag() { if (!V.drag) return; const was = V.drag.moved; endDrag(); if (was) { V.suppress = true; setTimeout(() => { V.suppress = false; }, 0); paintBody(); paintHead(false); } }

  function startDrag(e, el) {
    if (e.button !== 0 || !V.M || V.drag) return;
    const b = allBlocks().find((x) => x.id === el.dataset.id && x.lane === el.dataset.lane);
    if (!b) return;
    const handle = e.target && e.target.dataset && e.target.dataset.edge ? e.target.dataset.edge : "";
    try { if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur(); } catch (x) { /* focus may sit in the preview frame: bring it back so Escape reaches us */ }
    V.drag = { b: b, el: el, edge: handle, x0: e.clientX, moved: false, to: null, start: b.start, end: b.end };
    document.addEventListener("mousemove", onMove); document.addEventListener("mouseup", onUp);
  }

  function dropIndex(b, start) {                          // where a V1 block would land: the same midpoint rule as the server
    const v1 = V.M.lanes.find((l) => l.id === "V1").blocks.filter((x) => x.id !== b.id);
    let idx = 0; v1.forEach((x) => { if ((x.start + x.end) / 2 <= start) idx++; });
    const t = idx >= v1.length ? (v1.length ? v1[v1.length - 1].end : 0) : v1[idx].start;
    return { idx: idx, t: t };
  }

  function onMove(e) {
    const d = V.drag; if (!d) return;
    const dx = e.clientX - d.x0;
    if (!d.moved && Math.abs(dx) < DRAG_PX) return;
    if (isVoiceLane(d.b.lane)) { toast("The voice is part of its picture block: drag the picture block (V1), or use the Voice box above."); cancelDrag(); return; }
    if (!canEdit()) { toast("Editing on the timeline is switched off (tick \"Allow editing here\")."); cancelDrag(); return; }
    d.moved = true;
    const dt = dx / V.pps, b = d.b, len = b.end - b.start, sl = $("#tlSnapLine"), dr = $("#tlDrop");
    let txt = "";
    if (sl) sl.hidden = true; if (dr) dr.hidden = true;
    if (!d.edge) {                                          // move
      let s = Math.max(0, b.start + dt), hit = null;
      if (b.track !== "V1") {
        const a = snapTime(s), c = b.point ? { hit: false } : snapTime(s + len);
        if (a.hit && (!c.hit || Math.abs(a.t - s) <= Math.abs(c.t - len - s))) { s = a.t; hit = a.t; } else if (c.hit) { s = c.t - len; hit = c.t; }
        s = Math.max(0, s);
      }
      d.to = r3(s); d.el.style.left = xOf(s) + "px";
      if (b.track === "V1" && dr) { const di = dropIndex(b, s); dr.hidden = false; dr.style.left = (LABEL_W + xOf(di.t)) + "px"; txt = "drop at position " + (di.idx + 1); }
      else txt = fmt(s) + (b.point ? "" : " to " + fmt(s + len));
      if (hit !== null && sl) { sl.hidden = false; sl.style.left = (LABEL_W + xOf(hit)) + "px"; txt += " · on a word edge"; }
    } else {                                                // trim
      let to = d.edge === "start" ? Math.min(b.end - MIN_SEC, Math.max(0, b.start + dt)) : Math.max(b.start + MIN_SEC, b.end + dt);
      const a = snapTime(to);
      if (a.hit) { to = d.edge === "start" ? Math.min(b.end - MIN_SEC, Math.max(0, a.t)) : Math.max(b.start + MIN_SEC, a.t); if (sl) { sl.hidden = false; sl.style.left = (LABEL_W + xOf(to)) + "px"; } }
      d.to = r3(to);
      const s0 = d.edge === "start" ? to : b.start, e0 = d.edge === "end" ? to : b.end;
      d.el.style.left = xOf(s0) + "px"; d.el.style.width = Math.max(3, xOf(e0) - xOf(s0)) + "px";
      txt = "trim " + d.edge + " to " + fmt(to) + " · length " + (e0 - s0).toFixed(2) + " s" + (a.hit ? " · on a word edge" : "");
    }
    d.el.classList.add("dragging");
    const tip = tipEl(); tip.textContent = txt; tip.style.left = (e.clientX + 14) + "px"; tip.style.top = (e.clientY + 16) + "px";
  }

  async function onUp() {
    const d = V.drag; if (!d) return;
    const moved = d.moved, b = d.b, edge = d.edge, to = d.to;
    endDrag();
    if (!moved) return;                                     // a plain click: the click handler selects
    V.suppress = true; setTimeout(() => { V.suppress = false; }, 0);
    V.sel = b.id; V.selLane = b.lane;
    if (!edge) await gesture("move", { id: b.id, lane: b.lane, start: to });
    else await gesture("trim", { id: b.id, lane: b.lane, edge: edge, to: to });
  }

  // ---- buttons that act on the selected block / the playhead
  function splitTarget() {
    const t = V.sec, sb = selBlock();
    if (sb && !isVoiceLane(sb.lane) && !sb.point && t > sb.start && t < sb.end) return sb;
    const v1 = V.M ? V.M.lanes.find((l) => l.id === "V1").blocks.find((x) => t > x.start && t < x.end) : null;
    return sb && !isVoiceLane(sb.lane) ? sb : v1;
  }
  async function doSplit() {
    if (!canEdit()) return toast("Editing on the timeline is switched off.");
    const b = splitTarget();
    if (!b) return toast("Move the playhead onto a block (click the ruler or press Play), then press Split.");
    if (!(V.sec > b.start && V.sec < b.end)) return toast("The playhead is not inside " + b.id + " (" + fmt(b.start) + " to " + fmt(b.end) + "). Click the ruler inside the block first.");
    V.sel = b.id; V.selLane = b.lane;
    await gesture("split", { id: b.id, lane: b.lane, at: r3(V.sec), snap: V.snap });
  }
  async function doDelete() {
    if (!canEdit()) return toast("Editing on the timeline is switched off.");
    const b = selBlock();
    if (!b) return toast("Click a block first.");
    if (isVoiceLane(b.lane)) return toast("The voice is part of its picture block: select the picture block (V1) to delete it, or use the Voice box to put the original voice back.");
    V.sel = ""; V.selLane = "";
    await gesture("delete", { id: b.id, lane: b.lane });
  }
  const doUndo = () => send({ action: "undo" });
  const doRedo = () => send({ action: "redo" });

  function field(k, v) { return v === undefined || v === null || v === "" ? "" : "<tr><td class=\"muted\">" + esc(k) + "</td><td>" + esc(typeof v === "object" ? JSON.stringify(v) : String(v)) + "</td></tr>"; }
  function paintInspector() {
    const el = $("#tlInsp");
    if (!el) return;
    const b = selBlock();
    if (!b) { el.innerHTML = '<p class="muted" style="margin:0">Click a block to see its details and change it here. Drag a block to move it, drag its left or right edge to trim it, click the ruler to move the preview.</p>'; return; }
    const rows = [field("what", b.label), field("track", b.track + (b.lane !== b.track ? " (" + b.lane + ")" : "")), field("kind", b.kind),
      field("film start", fmt(b.start)), field("film end", b.point ? "(a point in time)" : fmt(b.end)), field("length", b.point ? "" : (b.end - b.start).toFixed(2) + " s"),
      field("source", b.src_name ? b.src + " " + b.src_name : b.src), field("source range", b.src_in !== undefined && b.src_out !== undefined && b.media !== "image" ? b.src_in + " to " + b.src_out + " s" : ""),
      field("still length", b.media === "image" ? b.dur : ""), field("speed", b.speed !== undefined && +b.speed !== 1 ? b.speed + "x" : ""), field("volume", b.vol !== undefined && +b.vol !== 1 ? b.vol : ""),
      field("fit", b.fit), field("words", b.words), field("voice", b.voice && b.voice !== "original" ? b.voice : ""), field("voice state", b.voice_state && b.voice_state !== "original" ? b.voice_state : ""),
      field("voice text", b.say), field("voice fit", b.voice && b.voice !== "original" && b.kind === "voice" ? b.voice_fit : ""),
      field("voice length", b.voice_dur ? (+b.voice_dur).toFixed(2) + " s" : ""), field("tempo", b.tempo && +b.tempo !== 1 ? b.tempo + "x" : ""),
      field("picture follows voice", b.grow ? "yes (the voice is longer or shorter than the picture)" : ""), field("voice cut off", b.cut > 0 ? b.cut + " s" : ""),
      field("pinned to word", b.anchor ? b.anchor.word + (b.anchor.offset ? " (" + (b.anchor.offset > 0 ? "+" : "") + b.anchor.offset + " s)" : "") : ""), field("placed at (seconds)", b.at), field("until", b.until), field("brief", b.brief), field("composition", b.composition), field("caption look", b.look),
      field("character", b.character), field("position", b.pos), field("size", b.size), field("speaks", b.speaker ? "yes" : ""), field("cues", b.cues), field("sound", b.sound),
      field("muted", b.mute ? "yes" : ""), field("fade in / out", b.fade_in || b.fade_out ? (b.fade_in || 0) + " / " + (b.fade_out || 0) : ""), field("loop", b.loop ? "yes" : "")].join("");
    const ed = canEdit(), vl = isVoiceLane(b.lane);
    const hasSpeed = !vl && b.kind === "clip" && b.media !== "image", hasVol = !vl && ["clip", "music", "sfx"].indexOf(b.kind) >= 0;
    const pinnable = ed && !vl && b.track !== "V1" && !b.muted;
    let ctl = "";
    if (ed) {
      ctl = '<div class="tlctl" style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:8px">' +
        '<label title="A locked block cannot be changed by the LLM. Anything you change by hand locks itself."><input type="checkbox" id="tlLock"' + (b.lock ? " checked" : "") + "> locked</label>" +
        (hasSpeed ? '<label>speed <input type="number" id="tlSpeed" min="0.25" max="4" step="0.05" style="width:70px" value="' + esc(b.speed !== undefined ? b.speed : 1) + '"></label>' : "") +
        (hasVol ? '<label>volume <input type="number" id="tlVol" min="0" max="2" step="0.05" style="width:70px" value="' + esc(b.vol !== undefined && b.vol !== null ? b.vol : 1) + '"></label>' : "") +
        (pinnable ? '<button class="btn small" id="tlPin" title="Tie this block to the word nearest to its start: it then follows that word when you re-cut the picture">📌 Pin to nearest word</button>' : "") +
        (pinnable && b.anchor ? '<button class="btn ghost small" id="tlUnpin" title="Keep the block at this time and forget the word">Unpin</button>' : "") + "</div>";
    }
    el.innerHTML = '<div style="display:flex;justify-content:space-between;gap:8px;align-items:center;margin-bottom:6px"><b>' + esc(b.id) + "</b>" +
      '<span>' + (b.lock ? "🔒 locked" : "not locked") + " · by " + (b.by === "you" ? "you" : "LLM") + "</span></div>" +
      '<table class="tbl" style="width:100%">' + rows + "</table>" + ctl + '<div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap">' +
      '<button class="btn small" id="tlGo">Jump preview to start</button><button class="btn ghost small" id="tlOff">Deselect</button></div>' +
      (vl ? '<p class="muted" style="margin:8px 0 0">The voice belongs to its picture block: edit the picture block, or use the Voice box above.</p>' : "");
    $("#tlGo").onclick = () => jump(b.start);
    $("#tlOff").onclick = () => { V.sel = ""; V.selLane = ""; paintBody(); paintInspector(); };
    if (!ed) return;
    $("#tlLock").onchange = (e) => send({ action: "set_item", id: b.id, fields: { lock: e.target.checked } });
    const num = (id, key, lo, hi) => { const i = $(id); if (!i) return; i.onchange = () => { const v = parseFloat(i.value); if (!(v >= lo && v <= hi)) { toast(key + " must be between " + lo + " and " + hi + "."); i.value = b[key === "speed" ? "speed" : "vol"] || 1; return; } const f = {}; f[key] = v; send({ action: "set_item", id: b.id, fields: f }); }; };
    num("#tlSpeed", "speed", 0.25, 4); num("#tlVol", "vol", 0, 2);
    if ($("#tlPin")) $("#tlPin").onclick = () => gesture("pin", { id: b.id, lane: b.lane, at: b.start });
    if ($("#tlUnpin")) $("#tlUnpin").onclick = () => gesture("unpin", { id: b.id, lane: b.lane });
  }

  function select(id, lane, goto_) {
    V.sel = id; V.selLane = lane || "";
    paintBody(); paintInspector();
    if (goto_ && V.M) {
      const b = allBlocks().find((x) => x.id === id && x.lane === lane);
      if (b) jump(b.start);
    }
  }

  function jump(sec) {                                  // moves the preview pane (the pane plays it); the playhead follows what the pane reports
    sec = Math.max(0, Math.min(V.M ? V.M.total : 0, sec));
    V.sec = sec; paintHead(false);
    if (typeof window.pvJumpSec === "function") window.pvJumpSec(sec);
  }

  function zoom(f) {
    const body = $("#tlBody"), center = body ? (body.scrollLeft + body.clientWidth / 2 - LABEL_W) / V.pps : 0;
    V.pps = Math.max(PPS_MIN, Math.min(PPS_MAX, V.pps * f));
    paintBody(); paintHead(false);
    if (body) body.scrollLeft = Math.max(0, center * V.pps - body.clientWidth / 2 + LABEL_W);
  }
  function fit() {
    const body = $("#tlBody"); if (!body || !V.M) return;
    V.pps = Math.max(PPS_MIN, Math.min(PPS_MAX, (body.clientWidth - LABEL_W - 50) / Math.max(V.M.span, 1)));
    paintBody(); paintHead(false); body.scrollLeft = 0;
  }

  function paintShell(D) {
    const on = !!(D && D.settings && D.settings.timeline);
    const ed = !(D && D.settings && D.settings.timeline_edit === false);
    let h = '<div class="section"><h3>Timeline <span class="muted">drag, trim, split, pin</span></h3>' +
      '<label><input type="checkbox" id="tlOn"' + (on ? " checked" : "") + '> Show the timeline <span class="muted">(config.json edit.timeline)</span></label>';
    if (on) {
      h += ' <label style="margin-left:12px" title="Off: the timeline only shows the edit and never changes it"><input type="checkbox" id="tlEditOn"' + (ed ? " checked" : "") + '> Allow editing here <span class="muted">(edit.timeline_edit)</span></label>' +
        '<div class="tlbar" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin:8px 0">' +
        '<button class="btn small" id="tlOut" title="Zoom out">−</button><button class="btn small" id="tlIn" title="Zoom in">+</button><button class="btn small" id="tlFit">Fit</button>' +
        '<button class="btn small" id="tlPlay" title="Play or pause the preview pane">▶ / ❚❚</button><button class="btn small" id="tlRef" title="Read the edit again">Reload</button>' +
        '<label class="muted"><input type="checkbox" id="tlFol"' + (V.follow ? " checked" : "") + '> follow the playhead</label>' +
        '<span class="tlsep"></span>' +
        '<button class="btn small" id="tlUndo" title="Undo (Ctrl+Z)">↶ Undo</button><button class="btn small" id="tlRedo" title="Redo (Ctrl+Y)">↷ Redo</button>' +
        '<button class="btn small" id="tlSplit" title="Cut the selected block (or the picture block under the playhead) at the playhead (S)">✂ Split at playhead</button>' +
        '<button class="btn small" id="tlDel" title="Delete the selected block (Delete key). Undo brings it back.">🗑 Delete</button>' +
        '<label title="While dragging, edges jump to the start / end of a spoken word"><input type="checkbox" id="tlSnap"' + (V.snap ? " checked" : "") + '> snap to words</label>' +
        '<span class="muted" id="tlTime" style="margin-left:auto"></span></div>' +
        '<div id="tlBody" class="tlbody"></div><div id="tlNotes"></div><div id="tlInsp" class="tlinsp"></div>';
    }
    return h + "</div>";
  }

  function paintBar() {
    const u = (V.M && V.M.undo) || {}, ed = canEdit();
    const set = (id, off, title) => { const b = $(id); if (b) { b.disabled = off; if (title) b.title = title; } };
    set("#tlUndo", !ed || !u.can_undo, u.can_undo ? "Undo: " + u.undo_desc + " (Ctrl+Z)" : "Nothing to undo");
    set("#tlRedo", !ed || !u.can_redo, u.can_redo ? "Redo: " + u.redo_desc + " (Ctrl+Y)" : "Nothing to redo");
    set("#tlSplit", !ed); set("#tlDel", !ed); set("#tlSnap", !ed);
  }

  function wireShell(D) {
    $("#tlOn").onchange = async (e) => {
      const r = await apiPost(url(), { action: "timeline_switch", value: e.target.checked });
      if (r && r.error) { toast(r.error); return; }
      if (D && D.settings) D.settings.timeline = e.target.checked;
      mount(V.box, D, true);
    };
    if ($("#tlEditOn")) $("#tlEditOn").onchange = async (e) => {
      const r = await apiPost(url(), { action: "timeline_edit_switch", value: e.target.checked });
      if (r && r.error) { toast(r.error); return; }
      if (D && D.settings) D.settings.timeline_edit = e.target.checked;
      mount(V.box, D, true);
    };
    if (!$("#tlBody")) return;
    $("#tlIn").onclick = () => zoom(1.5); $("#tlOut").onclick = () => zoom(1 / 1.5); $("#tlFit").onclick = fit;
    $("#tlFol").onchange = (e) => { V.follow = e.target.checked; };
    $("#tlSnap").onchange = (e) => { V.snap = e.target.checked; };
    $("#tlPlay").onclick = () => { const b = document.getElementById("pvPlayBtn"); if (b) b.click(); else toast("The preview pane is not open."); };
    $("#tlRef").onclick = async () => { await loadModel(); paintBody(); paintHead(false); paintNotes(); paintInspector(); paintBar(); };
    $("#tlUndo").onclick = doUndo; $("#tlRedo").onclick = doRedo; $("#tlSplit").onclick = doSplit; $("#tlDel").onclick = doDelete;
    $("#tlBody").addEventListener("wheel", (e) => { if (e.ctrlKey) { e.preventDefault(); zoom(e.deltaY < 0 ? 1.25 : 0.8); } }, { passive: false });
    $("#tlBody").addEventListener("scroll", () => { V.scroll = $("#tlBody").scrollLeft; });
  }

  function paintNotes() {
    const el = $("#tlNotes"); if (!el) return;
    const n = (V.M && V.M.notes) || [];
    el.innerHTML = n.length ? '<details style="margin-top:6px"><summary>' + n.length + " note" + (n.length > 1 ? "s" : "") + " about placement</summary><ul style=\"margin:4px 0\">" +
      n.map((x) => "<li>" + esc(x) + "</li>").join("") + "</ul></details>" : "";
  }

  async function mount(box, D, keepFit) {
    V.box = box; if (!box) return;
    if (V.project !== state.current) { V.project = state.current; V.sel = ""; V.selLane = ""; V.sec = 0; V.fitted = false; V.scroll = 0; }
    box.innerHTML = paintShell(D);
    wireShell(D);
    if (!$("#tlBody")) return;
    await loadModel();
    if (!$("#tlBody")) return;                         // the tab was redrawn while we were reading
    if (V.sel && !selBlock()) { V.sel = ""; V.selLane = ""; }       // the selected block is gone (deleted, undone)
    if (!keepFit && V.M && !V.fitted) { V.fitted = true; fit(); } else paintBody();
    const body = $("#tlBody"); if (body && V.fitted) body.scrollLeft = V.scroll;
    paintHead(false); paintNotes(); paintInspector(); paintBar();
  }

  window.edTimelineMount = function (box, D) { return mount(box, D, false); };

  // keyboard: only while the timeline is on screen and you are not typing in a field
  function onKey(e) {
    if (e.key === "Escape" && V.drag) { cancelDrag(); e.preventDefault(); return; }
    if (!V.box || !V.box.isConnected || !$("#tlBody") || V.box.offsetParent === null) return;
    const t = e.target, tag = t && t.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (t && t.isContentEditable)) return;
    const k = (e.key || "").toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k === "z" && !e.shiftKey) { e.preventDefault(); doUndo(); }
    else if ((e.ctrlKey || e.metaKey) && (k === "y" || (k === "z" && e.shiftKey))) { e.preventDefault(); doRedo(); }
    else if (!e.ctrlKey && !e.metaKey && !e.altKey && k === "s") { e.preventDefault(); doSplit(); }
    else if (!e.ctrlKey && !e.metaKey && (k === "delete" || k === "backspace") && selBlock()) { e.preventDefault(); doDelete(); }
  }
  if (!V.wired) { V.wired = true; window.addEventListener("keydown", onKey, true); }

  // the preview pane tells us where it is (preview.js dispatches pv-frame); the playhead is drawn from that, never the other way round
  document.addEventListener("pv-frame", (e) => {
    const d = e.detail || {};
    V.sec = +d.sec || 0; V.playing = !!d.playing;
    paintHead(true);
  });
})();
