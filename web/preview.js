/* R9.8 live preview pane (sub-chat C1b). Loaded after app.js; app.js only calls window.pvSync() when a project opens.
 *
 * The pane shows the REAL film composition in a small Player page served by this Studio (/preview-app/preview.html), reading
 * the project's timeline_preview.json. "Refresh preview" runs the engine step `preview_tl` (estimated timing for segments
 * without a voice-over yet), then reloads the page. "Draft video" is the fallback for a slow computer: the same preview
 * drawn once into a small mp4 and played in a plain <video>.
 *
 * Redesign (Dec 2026): the pane is an in-flow monitor column (dock left / right, drag the edge to resize). Its transport (play,
 * -5 s / +5 s, scrub bar, segment strip, time, volume) is REAL: it talks to the Player page with the messages listed in
 * remotion/src/previewApp.tsx (recap-play / recap-pause / recap-seek / recap-volume, and recap-frame / recap-state coming back),
 * or drives the <video> in Draft mode. The Player page is loaded with embed=1 so it hides its own bar and controls.
 */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const PV = { project: null, status: null, mode: "live", hidden: false, builtSeen: "", frameFor: "", ready: false, pending: null,
               busy: null, autoTried: {}, autoFailed: {}, lastAuto: 0, autoTimer: null, autoRetryTimer: null, caps: null,
               playing: false, frame: 0, fps: 30, total: 0, vol: 1, segId: "" };
  try { PV.hidden = localStorage.getItem("rs_preview_hidden") === "1"; } catch (e) { /* private mode */ }

  function api(path) { return fetch(path, { cache: "no-store" }).then((r) => r.json()).catch(() => null); }
  function say(msg) { if (typeof toast === "function") toast(msg); }

  function projectOpen() {
    const v = $("projectView");
    return !!(v && !v.classList.contains("hidden") && typeof state !== "undefined" && state.current);
  }

  function chip() {
    const el = $("pvChip"), s = PV.status;
    el.className = "badge";
    if (!s || !s.built) { el.textContent = "not built yet"; return; }
    if (s.stale) { el.textContent = "out of date"; el.classList.add("bad"); return; }
    const n = (s.info && s.info.estimatedCount) || 0;
    const tk = s.info && s.info.source === "tiktok" ? "TikTok 9:16 · " : "";
    if (n) { el.textContent = tk + "estimated timing: " + n + " of " + s.info.segments.length; el.classList.add("amber"); }
    else { el.textContent = tk + "real voice timing"; el.classList.add("good"); }
  }

  function cutoffList(s) {
    if (!s || s.stale_warnings === false || !Array.isArray(s.cutoff)) return [];
    return s.cutoff;
  }

  function staleOverlay() {
    const bar = $("pvStaleBar"), msg = $("pvStaleMsg"), s = PV.status;
    if (!bar) return;
    const show = !!(s && s.built && s.stale && !PV.busy && s.stale_warnings !== false);
    bar.classList.toggle("hidden", !show);
    if (!show) return;
    const cuts = cutoffList(s);
    bar.classList.toggle("has-cutoff", cuts.length > 0);
    if (cuts.length) {
      const ids = cuts.slice(0, 3).map((c) => c.id).join(", ") + (cuts.length > 3 ? " +" + (cuts.length - 3) : "");
      msg.textContent = "Out of date · cut off: " + ids;
    } else {
      msg.textContent = s.busy ? "Out of date (waiting for running job…)" : "Out of date";
    }
  }

  function note() {
    if (PV.busy) return;                                   // the progress strip owns the note while a build runs
    const el = $("pvNote"), s = PV.status;
    el.className = "pv-note";
    let t = "";
    const cuts = cutoffList(s);
    if (s && s.built && s.stale) {
      if (cuts.length) {
        el.classList.add("bad");
        t = "Narration cut off on " + cuts.map((c) => c.id + " (" + c.audio_sec + "s vs " + c.segment_sec + "s)").join(", ") + ". Press Update now.";
      } else {
        t = "The script, voice-over or scenes changed after this preview was built. Press Update now.";
      }
    }
    el.textContent = t;
    el.classList.toggle("hidden", !t);
    staleOverlay();
  }

  /* YouTube / TikTok switch: only when the script has both. "" = automatic (YouTube, or TikTok when there is no YouTube script). */
  function srcKey() { return "rs_pv_source_" + PV.project; }
  function srcPref() { try { return localStorage.getItem(srcKey()) || ""; } catch (e) { return ""; } }
  function srcFlags() { const v = srcPref(), f = {}; if (!v) return f; const i = v.indexOf(":"); f.source = i < 0 ? v : v.slice(0, i); if (i >= 0) f.part = v.slice(i + 1); return f; }
  function sources() {
    const c = (state.detail && state.detail.segment_counts) || {}, info = (PV.status && PV.status.info) || {};
    return { yt: (c.youtube || 0) > 0 || !!info.has_youtube, tt: (c.tiktok || 0) > 0 || !!info.has_tiktok, parts: info.parts || [] };
  }
  function paintSource() {
    const g = $("pvSourceGroup"), sel = $("pvSource"), so = sources();
    const both = so.yt && so.tt;
    g.classList.toggle("hidden", !both);
    if (!both) return;
    const opts = [["", "AUTO"], ["youtube", "YOUTUBE 16:9"], ["tiktok", "TIKTOK 9:16 (all parts)"]];
    if (so.parts.length > 1) so.parts.forEach((p) => opts.push(["tiktok:" + p, "TIKTOK · " + p]));
    sel.innerHTML = opts.map((o) => '<option value="' + esc(o[0]) + '">' + esc(o[1]) + "</option>").join("");
    sel.value = srcPref();
  }
  function paintAspect() {
    const info = PV.status && PV.status.info, f = $("pvStageFrame");
    const tall = !!(info && info.width && info.height && info.height > info.width);
    f.classList.toggle("aspect-9-16", tall); f.classList.toggle("aspect-16-9", !tall);
    $("pvAspectBtn").classList.toggle("hidden", tall);             // the 9:16 crop guide means nothing on a 9:16 picture
    if (tall) { $("pvGuide").classList.remove("on"); $("pvAspectBtn").classList.remove("active"); }
  }

  function showEmpty(html) { $("pvEmpty").innerHTML = html; $("pvEmpty").classList.remove("hidden"); }

  function layout() {
    const s = PV.status;
    const draft = PV.mode === "draft";
    $("pvModeLive").classList.toggle("active", !draft);
    $("pvModeDraft").classList.toggle("active", draft);
    $("pvModeDraft").disabled = !(s && s.draft);
    $("pvMakeDraft").disabled = !(s && s.built);
    const frame = $("pvFrame"), video = $("pvVideo");
    $("pvTimeline").classList.toggle("hidden", !(s && s.built));
    if (!s || !s.built) {
      frame.classList.add("hidden"); video.classList.add("hidden");
      frame.removeAttribute("src"); PV.frameFor = ""; PV.ready = false; setPlaying(false);
      showEmpty(!s ? "<b>Preview</b><span>Could not read the preview status.</span>"
        : !s.app ? "<b>One-time setup</b><span>The preview page is built the first time you press Refresh preview. It needs Node and Remotion (Setup).</span>"
        : "<b>Nothing to see yet</b><span>Press <b>Refresh preview</b>. It works right after you paste the script, before any voice-over exists: segments without a voice get an estimated length.</span>");
      return;
    }
    $("pvEmpty").classList.add("hidden");
    paintSource(); paintAspect();
    $("pvOpen").href = "/preview-app/preview.html?project=" + encodeURIComponent(PV.project);
    if (draft && s.draft) {
      frame.classList.add("hidden"); video.classList.remove("hidden");
      const src = "/api/projects/" + encodeURIComponent(PV.project) + "/file/preview/draft.mp4?t=" + encodeURIComponent(s.draft.made);
      if (video.getAttribute("data-src") !== src) { video.setAttribute("data-src", src); video.src = src; }
      setPlaying(false); video.volume = PV.vol; paintTransport(video.currentTime || 0);
    } else {
      video.classList.add("hidden"); try { video.pause(); } catch (e) { /* ignore */ }
      frame.classList.remove("hidden");
      const key = PV.project + "|" + (s.info ? s.info.built : "");
      if (PV.frameFor !== key) {
        PV.frameFor = key; PV.ready = false;
        frame.src = "/preview-app/preview.html?project=" + encodeURIComponent(PV.project) + "&v=" + encodeURIComponent(s.info ? s.info.built : "") + "&embed=1";
        setPlaying(false);
      }
    }
    if (s.info) { PV.fps = s.info.fps || PV.fps; PV.total = s.info.totalFrames || PV.total; }
    renderSegStrip();
    paintTransport();
  }

  async function refreshStatus() {
    if (!projectOpen()) return;
    const name = state.current;
    const s = await api("/api/projects/" + encodeURIComponent(name) + "/preview");
    if (name !== state.current) return;
    PV.project = name; PV.status = s && !s.error ? s : null;
    chip(); note(); layout();
    if (typeof window.segPaceAll === "function") window.segPaceAll();
    autoMaybe();
  }

  function pane() {
    const on = projectOpen() && !(PV.status && PV.status.enabled === false);
    const show = on && !PV.hidden;
    $("previewPane").classList.toggle("hidden", !show);
    $("app").classList.toggle("pv-on", show);
    const t = $("pvToggle");
    t.classList.toggle("hidden", !on);
    t.innerHTML = (PV.hidden ? "MONITOR" : "HIDE MONITOR") + " <kbd>M</kbd>";
  }

  window.pvSync = async function () {
    if (!projectOpen()) { pane(); return; }
    if (PV.project !== state.current) { PV.status = null; PV.frameFor = ""; PV.ready = false; PV.mode = "live"; PV.project = state.current; }
    await refreshStatus();
    pane();
  };

  /* ---- quiet builds: the progress shows in the pane; the log panel only opens if you ask for it or something failed ---- */
  function strip(html, kind) {
    const el = $("pvNote");
    el.className = "pv-note" + (kind ? " " + kind : "");
    el.innerHTML = html;
    el.classList.remove("hidden");
  }
  async function quiet(flags, label, silentIfBusy) {
    if (!projectOpen() || PV.busy) return "busy";
    const name = state.current;
    flags = Object.assign({}, srcFlags(), flags || {});
    const res = await apiPost("/api/projects/" + encodeURIComponent(name) + "/run", { step: "preview_tl", flags: flags });
    if (res.error) {
      if (!silentIfBusy) say(res.job ? "Another step is running on this project. The preview can refresh when it finishes." : res.error);
      return res.job ? "busy" : "error";
    }
    PV.busy = { job: res.job, label: label, project: name };
    clearTimeout(PV.autoTimer); clearTimeout(PV.autoRetryTimer);
    staleOverlay();
    $("pvRefresh").disabled = true; $("pvMakeDraft").disabled = true;
    strip("⏳ " + esc(label) + "…");
    let j = null, fails = 0;
    for (;;) {
      await new Promise((r) => setTimeout(r, 700));
      j = await api("/api/jobs/" + res.job + "?since=0");
      if (!j || j.error) { if (++fails > 8) break; continue; }
      fails = 0;
      const pr = j.progress;
      const last = (j.log || []).filter((l) => l.trim() && !/^\s*\[?PROGRESS/.test(l)).slice(-1)[0] || "";
      strip("⏳ " + esc(label) + (pr && pr.total > 0 ? " · " + Math.round(100 * pr.done / pr.total) + "%" : "…") +
        (last ? ' <span class="pv-last">' + esc(last.replace(/^\[[^\]]*\]\s*/, "").slice(0, 90)) + "</span>" : ""));
      if (j.status !== "running") break;
    }
    const job = PV.busy.job;
    PV.busy = null;
    $("pvRefresh").disabled = false;
    const ok = j && j.status === "done";
    if (!ok) {
      const lines = ((j && j.log) || []).filter((l) => l.trim());
      const why = (lines.filter((l) => /^\[!\]|error|Error|cannot|could not/.test(l)).slice(-1)[0] || lines.slice(-1)[0] || "unknown error").slice(0, 160);
      strip("The preview could not be built: " + esc(why) + ' <button class="btn small" id="pvShowLog">Show log</button>', "bad");
      $("pvShowLog").onclick = () => attachJob(job);
    }
    if (name === state.current) { await refreshStatus(); pane(); }
    if (ok) { PV.caps && window.pvCaptions(PV.caps, false); note(); }
    return ok ? "ok" : "failed";
  }

  /* auto: build once when a project with a script has no preview yet; rebuild whenever the Studio is idle and the pane is still
     out of date (Fix-1: retries when another job was running instead of giving up for that build stamp).
     config.json preview.auto = false turns auto-update off; preview.auto_retry = false restores once-per-stamp behavior. */
  function scheduleIdleRetry(key, delay) {
    clearTimeout(PV.autoRetryTimer);
    PV.autoRetryTimer = setTimeout(() => {
      if (!projectOpen() || state.current !== key || PV.busy) return;
      refreshStatus();
    }, delay);
  }
  function autoMaybe() {
    const s = PV.status;
    clearTimeout(PV.autoRetryTimer);
    if (!s || !s.auto || !s.engine || PV.busy || !projectOpen()) return;
    const sc = (state.detail && state.detail.segment_counts) || {};
    const n = (sc.youtube || 0) + (sc.tiktok || 0);              // a TikTok-only project builds its preview too
    if (!n) return;
    const key = PV.project;
    if (!s.built) {
      if (PV.autoTried[key]) return;
      if (s.busy) { if (s.auto_retry !== false) scheduleIdleRetry(key, 2500); return; }
      PV.autoTried[key] = "built";
      quiet({}, "Building the preview (first time)", true).then((r) => {
        if (r === "busy") { delete PV.autoTried[key]; if (s.auto_retry !== false) scheduleIdleRetry(key, 2500); }
      });
    } else if (s.stale) {
      const stamp = (s.info && s.info.built) || "";
      if (s.auto_retry === false) {
        if (PV.autoTried[key] === stamp || Date.now() - PV.lastAuto <= 15000) return;
        clearTimeout(PV.autoTimer);
        PV.autoTimer = setTimeout(() => {
          if (PV.busy || !projectOpen() || state.current !== key) return;
          PV.autoTried[key] = stamp; PV.lastAuto = Date.now();
          quiet({}, "Updating the preview", true);
        }, 3000);
        return;
      }
      if (PV.autoFailed[key] === stamp) return;                  // a real build error on this stamp: let the user press Update now
      if (s.busy) { scheduleIdleRetry(key, 2500); return; }      // another step is running: wait until idle and retry
      clearTimeout(PV.autoTimer);
      PV.autoTimer = setTimeout(() => {
        if (PV.busy || !projectOpen() || state.current !== key) return;
        PV.lastAuto = Date.now();
        quiet({}, "Updating the preview", true).then((r) => {
          if (r === "busy") scheduleIdleRetry(key, 2500);
          else if (r === "failed" || r === "error") PV.autoFailed[key] = stamp;
        });
      }, 1500);
    }
  }

  /* ---- caption looks: instant, inside the pane (no job, no log) ---- */
  window.pvCaptions = function (patch, seek) {
    PV.caps = patch || null;
    const s = PV.status;
    if (!s || !s.built) return false;
    /* the pane stays hidden if you hid it: the Captions screen has its own live preview */
    if ($("previewPane").classList.contains("hidden")) { PV.pending = null; return false; }
    if (PV.mode === "draft") { PV.mode = "live"; layout(); }
    const msg = { type: "recap-captions", patch: patch || {}, seek: !!seek };
    if (PV.ready) $("pvFrame").contentWindow.postMessage(msg, location.origin);
    else PV.pending = msg;
    return true;
  };
  /* Settings > Captions: every change shows in the pane at once (same mapping as "Save config", so what you see is what saves) */
  function capsFromSettings() {
    const g = (id) => document.getElementById(id);
    const v = (id) => g(id).value;
    const tri = (x) => (x === "" ? null : x === "true");
    return {
      enabled: g("capOn").checked, style: v("capStyle"), position: v("capPos"), size: parseFloat(v("capSize")) || 1,
      uppercase: tri(v("capUpper")),
      color: v("capColor"),
      highlight: (!g("capHi").dataset.set && v("capHi") === "#ffd23f") ? undefined : v("capHi"),
      highlight_text: v("capHiText"),
      highlight_mode: v("capHiMode") || undefined,
      background: v("capBg") || undefined,
      font: v("capFont").trim() || undefined,
      outline: tri(v("capOutline")),
    };
  }
  function onSettingsCaps(e) {
    const t = e.target;
    if (!t || !t.id || !/^cap(On|Style|Pos|Size|Upper|Color|Hi|HiText|HiMode|Bg|Font|Outline)$/.test(t.id) || !document.getElementById("capStyle")) return;
    if (t.id === "capHi") t.dataset.set = "1";
    window.pvCaptions(capsFromSettings(), true);
  }
  document.addEventListener("input", onSettingsCaps);
  document.addEventListener("change", onSettingsCaps);

  window.pvReady = function () { return !!(PV.status && PV.status.built); };
  /* the Script tab shows the real voice-over length and pace of a segment when the last preview build knew it */
  window.pvSegRow = function (id) { return ((PV.status && PV.status.info && PV.status.info.segments) || []).find((r) => r.id === id) || null; };

  /* ---- buttons ---- */
  $("pvToggle").addEventListener("click", () => {
    PV.hidden = !PV.hidden;
    try { localStorage.setItem("rs_preview_hidden", PV.hidden ? "1" : ""); } catch (e) { /* ignore */ }
    pane();
  });
  $("pvSource").addEventListener("change", () => {
    try { localStorage.setItem(srcKey(), $("pvSource").value); } catch (e) { /* ignore */ }
    PV.mode = "live";
    quiet({}, $("pvSource").value.indexOf("tiktok") === 0 ? "Switching the monitor to TikTok (9:16)" : "Switching the monitor to YouTube");
  });
  $("pvRefresh").addEventListener("click", () => { PV.mode = "live"; delete PV.autoFailed[PV.project]; quiet({}, "Building the preview"); });
  if ($("pvUpdateNow")) $("pvUpdateNow").addEventListener("click", () => { PV.mode = "live"; delete PV.autoFailed[PV.project]; quiet({}, "Updating the preview"); });
  $("pvMakeDraft").addEventListener("click", () => quiet({ draft: true }, "Drawing the draft video"));
  $("pvModeLive").addEventListener("click", () => { PV.mode = "live"; layout(); note(); });
  $("pvModeDraft").addEventListener("click", () => { if (PV.status && PV.status.draft) { PV.mode = "draft"; layout(); note(); } });

  /* ---- transport: play / pause, -5 s / +5 s, scrub bar, segment strip, time, volume ---- */
  const isDraft = () => PV.mode === "draft" && PV.status && PV.status.draft;
  function send(msg) { const w = $("pvFrame").contentWindow; if (w && PV.ready) w.postMessage(msg, location.origin); }
  function fmtT(sec) { sec = Math.max(0, Math.floor(sec || 0)); return String(Math.floor(sec / 60)).padStart(2, "0") + ":" + String(sec % 60).padStart(2, "0"); }
  function curSec() { return isDraft() ? ($("pvVideo").currentTime || 0) : PV.frame / (PV.fps || 30); }
  function totSec() { return isDraft() ? ($("pvVideo").duration || 0) : PV.total / (PV.fps || 30); }
  function setPlaying(on, fromPlayer) {
    PV.playing = !!on;
    $("pvPlayBtn").textContent = PV.playing ? "❚❚ PAUSE" : "▶ PLAY";
    if (!fromPlayer && !on) { if (isDraft()) { try { $("pvVideo").pause(); } catch (e) { /* ignore */ } } else send({ type: "recap-pause" }); }
  }
  function paintTransport(forceSec) {
    const cur = typeof forceSec === "number" ? forceSec : curSec(), tot = totSec();
    $("pvTime").textContent = fmtT(cur) + " / " + fmtT(tot);
    const pct = tot > 0 ? Math.max(0, Math.min(100, cur / tot * 100)) : 0;
    $("pvScrubFill").style.width = pct.toFixed(2) + "%";
    $("pvScrubHead").style.left = pct.toFixed(2) + "%";
    let id = PV.segId;
    if (isDraft()) { const row = ((PV.status.info && PV.status.info.segments) || []).filter((x) => x.start != null && x.start <= cur + 0.01).slice(-1)[0]; id = row ? row.id : ""; }
    $("pvSegStrip").querySelectorAll(".pv-seg-pill").forEach((b) => b.classList.toggle("now", b.dataset.id === id));
    document.dispatchEvent(new CustomEvent("pv-frame", { detail: { sec: cur, playing: PV.playing } }));   // F5a: the Edit tab's timeline playhead listens
  }
  function renderSegStrip() {
    const rows = ((PV.status && PV.status.info && PV.status.info.segments) || []).filter((r) => r.id);
    const cuts = {};
    cutoffList(PV.status).forEach((c) => { cuts[c.id] = c; });
    const strip = $("pvSegStrip");
    const key = rows.map((r) => r.id + ":" + (r.seconds || 1) + (r.estimated ? "e" : "") + (cuts[r.id] ? "!" : "")).join("|");
    if (strip.getAttribute("data-key") === key) return;
    strip.setAttribute("data-key", key);
    strip.innerHTML = rows.map((r) => {
      const c = cuts[r.id];
      const cls = "pv-seg-pill" + (r.estimated ? " est" : "") + (c ? " cutoff" : "");
      const tip = c ? (r.id + " — CUT OFF: audio is " + c.audio_sec + "s, segment is " + c.segment_sec + "s. Press Update now.")
                    : (r.id + (r.estimated ? " (estimated timing)" : ""));
      return '<button type="button" class="' + cls + '" data-id="' + esc(r.id) +
        '" title="' + esc(tip) + '" style="flex:' + Math.max(0.3, r.seconds || 1) + ' 1 0">' +
        esc(r.id) + (c ? " !" : "") + "</button>";
    }).join("");
    strip.querySelectorAll(".pv-seg-pill").forEach((b) => { b.onclick = () => seek(b.dataset.id, true); });
  }
  function jumpTo(sec, keepPlaying) {
    const tot = totSec(); if (!(tot > 0)) return;
    sec = Math.max(0, Math.min(tot - 0.05, sec));
    if (isDraft()) { const v = $("pvVideo"); v.currentTime = sec; if (!keepPlaying) v.pause(); paintTransport(sec); return; }
    PV.frame = Math.floor(sec * (PV.fps || 30));
    send({ type: "recap-seek", frame: PV.frame }); paintTransport();
    if (keepPlaying && PV.playing) setTimeout(() => send({ type: "recap-play" }), 40);   // the Player pauses on a seek: carry on
  }
  /* F5a: the Edit tab's timeline moves the pane to a film second (same path as the scrub bar) */
  window.pvJumpSec = function (sec) {
    if (!(PV.status && PV.status.built)) { say("Press Refresh in the preview pane first: nothing is built to look at yet."); return; }
    if ($("previewPane").classList.contains("hidden")) { say("The monitor is hidden. Press MONITOR (top right, or M) to see " + fmtT(sec) + "."); return; }
    jumpTo(sec, true);
  };
  function togglePlay() {
    if (!(PV.status && PV.status.built)) { say("Press Refresh first: nothing is built to play yet."); return; }
    if (isDraft()) { const v = $("pvVideo"); if (v.paused) v.play().catch(() => {}); else v.pause(); return; }
    if (!PV.ready) { say("The preview is still loading."); return; }
    PV.playing = !PV.playing;
    $("pvPlayBtn").textContent = PV.playing ? "❚❚ PAUSE" : "▶ PLAY";
    send({ type: PV.playing ? "recap-play" : "recap-pause" });
  }
  $("pvPlayBtn").addEventListener("click", togglePlay);
  $("pvBackBtn").addEventListener("click", () => jumpTo(curSec() - 5, true));
  $("pvFwdBtn").addEventListener("click", () => jumpTo(curSec() + 5, true));
  (function scrubInit() {
    const bar = $("pvScrub"); let drag = false;
    const at = (e) => { const r = bar.getBoundingClientRect(); if (r.width > 0) jumpTo(Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * totSec(), true); };
    bar.addEventListener("mousedown", (e) => { drag = true; at(e); e.preventDefault(); });
    window.addEventListener("mousemove", (e) => { if (drag) at(e); });
    window.addEventListener("mouseup", () => { drag = false; });
  })();
  const vid = $("pvVideo");
  vid.addEventListener("play", () => setPlaying(true, true));
  vid.addEventListener("pause", () => setPlaying(false, true));
  vid.addEventListener("ended", () => setPlaying(false, true));
  vid.addEventListener("timeupdate", () => { if (isDraft()) paintTransport(); });
  vid.addEventListener("loadedmetadata", () => paintTransport());
  $("pvVol").addEventListener("input", (e) => {
    PV.vol = parseFloat(e.target.value); try { localStorage.setItem("rs_pv_vol", String(PV.vol)); } catch (err) { /* ignore */ }
    vid.volume = PV.vol; send({ type: "recap-volume", value: PV.vol });
  });
  try { const v0 = parseFloat(localStorage.getItem("rs_pv_vol")); if (v0 >= 0 && v0 <= 1) { PV.vol = v0; $("pvVol").value = String(v0); } } catch (e) { /* ignore */ }

  /* 9:16 crop guide and safe area: drawn over the picture, nothing is rebuilt */
  $("pvAspectBtn").addEventListener("click", () => { const on = !$("pvGuide").classList.contains("on"); $("pvGuide").classList.toggle("on", on); $("pvAspectBtn").classList.toggle("active", on); });
  $("pvSafeBtn").addEventListener("click", () => { const on = $("pvSafeOverlay").classList.contains("hidden"); $("pvSafeOverlay").classList.toggle("hidden", !on); $("pvSafeBtn").classList.toggle("active", on); });

  /* dock side + drag-to-resize (both remembered) */
  function applyDock(side) {
    const left = side === "left";
    $("app").classList.toggle("pv-left", left);
    $("pvSideBtn").textContent = left ? "◨" : "◧";
    $("pvSideBtn").title = left ? "Dock the monitor on the right" : "Dock the monitor on the left";
  }
  try {
    const w = parseInt(localStorage.getItem("rs_pv_width") || "", 10);
    if (w >= 340) document.documentElement.style.setProperty("--pv-w", w + "px");
    applyDock(localStorage.getItem("rs_pv_side") === "left" ? "left" : "right");
  } catch (e) { /* ignore */ }
  $("pvSideBtn").addEventListener("click", () => {
    const next = $("app").classList.contains("pv-left") ? "right" : "left";
    applyDock(next); try { localStorage.setItem("rs_pv_side", next); } catch (e) { /* ignore */ }
  });
  (function splitter() {
    const sp = $("pvSplitter"); let dragging = false;
    sp.addEventListener("mousedown", (e) => { dragging = true; document.body.classList.add("pv-resizing"); $("pvFrame").style.pointerEvents = "none"; e.preventDefault(); });
    window.addEventListener("mousemove", (e) => {
      if (!dragging) return;
      const raw = $("app").classList.contains("pv-left") ? e.clientX : innerWidth - e.clientX;
      document.documentElement.style.setProperty("--pv-w", Math.round(Math.max(340, Math.min(innerWidth * 0.65, raw))) + "px");
    });
    window.addEventListener("mouseup", () => {
      if (!dragging) return;
      dragging = false; document.body.classList.remove("pv-resizing"); $("pvFrame").style.pointerEvents = "";
      const w = getComputedStyle(document.documentElement).getPropertyValue("--pv-w").trim();
      if (w.endsWith("px")) { try { localStorage.setItem("rs_pv_width", String(parseInt(w, 10))); } catch (e) { /* ignore */ } }
    });
  })();
  $("pvClose").addEventListener("click", () => $("pvToggle").click());

  /* keyboard: M shows / hides the monitor; with it open: Space play, J / L jump 5 s, K pause (never while typing, never over a dialog) */
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const tag = (e.target && e.target.tagName) || "";
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(tag) || (e.target && e.target.isContentEditable)) return;
    if (!projectOpen()) return;
    if (["modal", "palette", "lightbox"].some((id) => $(id) && !$(id).classList.contains("hidden"))) return;
    const k = e.key.toLowerCase();
    if (k === "m") { if (!$("pvToggle").classList.contains("hidden")) { e.preventDefault(); $("pvToggle").click(); } return; }
    if ($("previewPane").classList.contains("hidden")) return;
    if (e.code === "Space" && !/^(BUTTON|A|SUMMARY)$/.test(tag)) { e.preventDefault(); togglePlay(); }
    else if (k === "j") { e.preventDefault(); $("pvBackBtn").click(); }
    else if (k === "l") { e.preventDefault(); $("pvFwdBtn").click(); }
    else if (k === "k") { e.preventDefault(); setPlaying(false); }
  });

  /* after any job: re-read the status (a finished Refresh preview makes a new build time, which reloads the frame) */
  if (typeof refreshAfterJob === "function") {
    const orig = refreshAfterJob;
    window.refreshAfterJob = refreshAfterJob = async function () {
      await orig.apply(this, arguments);
      await refreshStatus();
      pane();
    };
  }
  new MutationObserver(pane).observe($("projectView"), { attributes: true, attributeFilter: ["class"] });

  /* ---- click a segment id (Script / Footage / Scenes) to see it ---- */
  function seek(id, fromStrip) {
    const s = PV.status;
    if (!s || !s.built) { say("Press Refresh first: nothing is built to look at yet."); return; }
    if ($("previewPane").classList.contains("hidden")) { say("The monitor is hidden. Press MONITOR (top right, or M) to jump to " + id + "."); return; }
    if (PV.mode === "draft" && s.draft) {
      const row = (s.info.segments || []).find((x) => x.id === id);
      if (!row) { say("This segment is not in the preview yet. Press Refresh preview."); return; }
      const v = $("pvVideo"); v.currentTime = row.start + 0.05; v.pause();
      return;
    }
    const row = ((s.info && s.info.segments) || []).find((x) => x.id === id);
    if (!row) { say("This segment is not in the preview yet. Press Refresh preview."); return; }
    const msg = { type: "recap-seek", id: id };
    if (PV.ready) {
      $("pvFrame").contentWindow.postMessage(msg, location.origin);
      if (fromStrip && PV.playing) setTimeout(() => send({ type: "recap-play" }), 40);   // the Player pauses on a seek: carry on
    }
    else PV.pending = msg;          // the page is still loading: send it when it says it is ready
  }
  document.addEventListener("click", (e) => {
    const t = e.target.closest && e.target.closest("[data-seek]");
    if (t && t.getAttribute("data-seek")) seek(t.getAttribute("data-seek"));
  });

  window.addEventListener("message", (ev) => {
    if (ev.origin !== location.origin || ev.source !== $("pvFrame").contentWindow) return;
    const d = ev.data;
    if (!d || typeof d.type !== "string") return;
    if (d.type === "recap-ready") {
      PV.ready = true;
      if (d.fps) PV.fps = d.fps;
      if (d.totalFrames) PV.total = d.totalFrames;
      send({ type: "recap-volume", value: PV.vol });
      paintTransport();
      if (!PV.pending && PV.caps) PV.pending = { type: "recap-captions", patch: PV.caps, seek: false };
      if (PV.pending) { $("pvFrame").contentWindow.postMessage(PV.pending, location.origin); PV.pending = null; }
    } else if (d.type === "recap-state") {
      setPlaying(!!d.playing, true);
    } else if (d.type === "recap-frame") {
      PV.frame = d.frame || 0; PV.segId = d.id || "";
      paintTransport();
      document.querySelectorAll("#tabContent .pv-now").forEach((n) => n.classList.remove("pv-now"));
      if (d.id) document.querySelectorAll('#tabContent [data-seek="' + String(d.id).replace(/"/g, "") + '"]').forEach((n) => {
        const card = n.closest(".seg, .card");
        if (card) card.classList.add("pv-now");
      });
    }
  });
})();
