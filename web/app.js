/* Recap Studio — frontend */
"use strict";

const state = {
  bootstrap: null,
  projects: [],
  current: null,     // project name
  detail: null,
  segments: { youtube: [], tiktok: {} },
  missing: [],
  tab: "dashboard",
};

let activeJob = null;
let logCommitted = 0;      // absolute index of the first log line that may still change (the newest one)
let logTailNode = null;    // the text node showing that newest line

const $ = (id) => document.getElementById(id);

function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function fmtBytes(n) {
  if (n == null) return "";
  if (n < 1024) return n + " B";
  if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
  if (n < 1073741824) return (n / 1048576).toFixed(1) + " MB";
  return (n / 1073741824).toFixed(2) + " GB";
}

function wordsToSec(text) {
  const words = (text || "").split(/\s+/).filter(Boolean).length;
  return Math.round((words / 2.5) * 10) / 10;
}

async function apiGet(path) {
  const r = await fetch(path);
  return r.json();
}

async function apiPost(path, body) {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return r.json();
}

function enc(p) { return encodeURIComponent(p); }

function fileUrl(rel) {
  const segs = String(rel).split("/").map(enc).join("/");
  return "/api/projects/" + enc(state.current) + "/file/" + segs;
}

let toastTimer = null;
function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add("hidden"), 3500);
}

function openModal(html) {
  $("modalBox").innerHTML = html;
  $("modal").classList.remove("hidden");
}
function closeModal() {
  $("modal").classList.add("hidden");
  $("modalBox").innerHTML = "";
}

function previewModal(url, kind) {
  let inner;
  if (kind === "image") inner = '<img src="' + url + '">';
  else if (kind === "video") inner = '<video src="' + url + '" controls autoplay></video>';
  else if (kind === "audio") inner = '<audio src="' + url + '" controls autoplay></audio>';
  else inner = '<p class="muted">No inline preview.</p>';
  openModal(inner + '<div style="margin-top:12px"><a class="btn" href="' + url + '" download>Download / open</a> <button class="btn ghost" onclick="closeModal()">Close</button></div>');
}

/* ------------------------------------------------------------------ */
/* bootstrap + projects                                                */
/* ------------------------------------------------------------------ */
async function init() {
  state.bootstrap = await apiGet("/api/bootstrap");
  renderTools();
  bindStatic();
  pollRunning();
  await refreshProjects();
  showHome();                                 // the Studio opens on the home screen; a project opens when you pick one
  // R9.3: after a page reload, reopen the console on a step that is still running (the Studio keeps running it)
  try {
    const jobs = await apiGet("/api/jobs");
    const run = ((jobs && jobs.jobs) || []).filter((j) => j.status === "running");
    const mine = run.find((j) => j.project === state.current) || run[0];
    if (mine && !activeJob) await attachJob(mine.id, mine.project);
  } catch (e) { /* the Running-now box still shows it */ }
}

function bindStatic() {
  $("newProjectBtn").addEventListener("click", () => { closeDrawers(); newProjectModal(); });
  $("homeNewBtn").addEventListener("click", newProjectModal);
  $("openFolderBtn").addEventListener("click", () => apiPost("/api/projects/" + enc(state.current) + "/open"));
  $("keysBtn").addEventListener("click", keysModal);
  $("labBtn").addEventListener("click", () => { closeDrawers(); openLab(); });
  $("homeLabBtn").addEventListener("click", openLab);
  $("brandHomeBtn").addEventListener("click", goHome);
  $("consoleClose").addEventListener("click", closeConsole);
  $("consoleStop").addEventListener("click", () => stopJob());
  $("projSwitchBtn").addEventListener("click", (e) => { e.stopPropagation(); const d = $("projectDrawer"); const open = d.classList.contains("hidden"); closeDrawers(); d.classList.toggle("hidden", !open); });
  $("runBtn").addEventListener("click", (e) => { e.stopPropagation(); const d = $("runningBox"); const open = d.classList.contains("hidden"); closeDrawers(); d.classList.toggle("hidden", !open); });
  document.addEventListener("click", (e) => {                 // a click anywhere else closes the dropdowns
    if (!e.target.closest("#projSwitcher")) $("projectDrawer").classList.add("hidden");
    if (!e.target.closest("#runWrap")) $("runningBox").classList.add("hidden");
    if (!e.target.closest("#toolsBox")) $("toolsBox").removeAttribute("open");
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeDrawers(); $("toolsBox").removeAttribute("open"); } });
  $("themeToggle").addEventListener("click", () => setTheme(document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light"));
  paintTheme();
  let modalDown = false;   // F1: a drag that starts inside the box and ends on the backdrop must not close it
  $("modal").addEventListener("mousedown", (e) => { modalDown = e.target === $("modal"); });
  $("modal").addEventListener("click", (e) => { if (e.target === $("modal") && modalDown) closeModal(); modalDown = false; });
  document.querySelectorAll("#tabs .tab").forEach((b) => {
    b.addEventListener("click", () => switchTab(b.dataset.tab));
  });
}

/* ---- shell: home, drawers, theme, accent ---- */
function closeDrawers() { $("projectDrawer").classList.add("hidden"); $("runningBox").classList.add("hidden"); }

function paintTheme() {
  const light = document.documentElement.getAttribute("data-theme") === "light";
  $("themeToggleLabel").textContent = light ? "[LIGHT / DARK]" : "[DARK / LIGHT]";
}
function setTheme(t) {
  document.documentElement.setAttribute("data-theme", t);
  try { localStorage.setItem("rs_theme", t); } catch (e) { /* private mode */ }
  paintTheme();
  const sel = document.getElementById("lookTheme"); if (sel) sel.value = t;
  const pk = document.getElementById("studioAccentPicker"); if (pk && !localStorageGet("rs_accent")) pk.value = t === "light" ? "#166534" : "#4ADE80";
}
function localStorageGet(k) { try { return localStorage.getItem(k) || ""; } catch (e) { return ""; } }
function setStudioAccent(hex) {
  if (!/^#[0-9a-fA-F]{6}$/.test(hex)) return;
  const r = parseInt(hex.slice(1, 3), 16), g = parseInt(hex.slice(3, 5), 16), b = parseInt(hex.slice(5, 7), 16);
  const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  const root = document.documentElement;
  root.style.setProperty("--accent-live", hex);
  root.style.setProperty("--accent-live-ink", lum > 0.58 ? "#070707" : "#FCFBF8");
  try { localStorage.setItem("rs_accent", hex); } catch (e) { /* private mode */ }
}
function resetStudioAccent() {
  const root = document.documentElement;
  root.style.removeProperty("--accent-live");
  root.style.removeProperty("--accent-live-ink");
  try { localStorage.setItem("rs_accent", ""); } catch (e) { /* private mode */ }
}

function showHome() {
  state.current = null; state.detail = null;
  $("projectView").classList.add("hidden");
  $("labView").classList.add("hidden");
  $("emptyState").classList.remove("hidden");
  $("app").classList.add("is-home");
  $("projSwitchLabel").textContent = "SELECT";
  closeDrawers();
  renderProjectList();
  if (window.homeFxStart) window.homeFxStart();
}
function goHome() { showHome(); }

function renderTools() {
  const t = state.bootstrap.tools;
  const rows = [
    ["FFmpeg", t.ffmpeg], ["ffprobe", t.ffprobe], ["yt-dlp", t.ytdlp],
    ["edge-tts", t.edge_tts], ["requests", t.requests],
    ["Chatterbox", t.chatterbox], ["Pocket TTS", t.pocket],
    ["ElevenLabs keys", t.keys.ELEVENLABS_API_KEY], ["MiniMax keys", t.keys.MINIMAX_API_KEY], ["Hugging Face token", t.keys.HF_TOKEN],
  ];
  const core = !!(t.ffmpeg && t.ffprobe);   // the rest are optional engines and keys
  const have = rows.filter(([n, v]) => !!v).length;
  $("toolsSummary").innerHTML = "TOOLS · " + have + "/" + rows.length + " " + (core ? '<span class="dot-ok">●</span>' : '<span class="dot-bad" title="FFmpeg is missing: run SETUP.bat">●</span>');
  $("toolsSummary").title = have + " of " + rows.length + " tools and keys available" + (core ? "" : " - FFmpeg is missing: run SETUP.bat");
  $("toolsStatus").innerHTML = rows.map(([n, v]) =>
      '<div class="row"><span class="' + (v ? "ok" : "bad") + '">●</span> ' + n +
      (typeof v === "number" ? " (" + v + ")" : "") + "</div>").join("");
}

async function refreshProjects() {
  state.projects = await apiGet("/api/projects");
  renderProjectList();
}

function projModLabel(p) { return (state.bootstrap.modules.find(m => m[0] === p.module) || [p.module, p.module])[1]; }

function renderProjectList() {
  const list = $("projectList"), home = $("homeProjectList");
  if (!state.projects.length) {
    list.innerHTML = '<div class="muted" style="padding:12px 14px">No projects yet.</div>';
    home.innerHTML = '<div class="home-proj-empty muted">NO PROJECTS YET. PRESS “＋ NEW PROJECT” TO START ONE.</div>';
    return;
  }
  list.innerHTML = state.projects.map((p) =>
    '<div class="project-item ' + (p.name === state.current ? "active" : "") + '" data-name="' + esc(p.name) + '">' +
      '<div class="pname">' + esc(p.name) + '</div>' +
      '<div class="pmeta">' + esc(projModLabel(p)) + ' · ' + p.segments + ' seg</div>' +
    '</div>').join("");
  list.querySelectorAll(".project-item").forEach((el) => {
    el.addEventListener("click", () => { closeDrawers(); selectProject(el.dataset.name); });
  });
  home.innerHTML = state.projects.map((p, i) =>
    '<button type="button" class="home-proj-row" data-name="' + esc(p.name) + '">' +
      '<span class="home-proj-idx">[' + String(i + 1).padStart(2, "0") + ']</span>' +
      '<span class="home-proj-name">' + esc(p.name) + '</span>' +
      '<span class="home-proj-meta">' + esc(projModLabel(p)) + ' · ' + p.segments + ' seg</span>' +
      '<span class="sq-arrow" aria-hidden="true">↗</span></button>').join("");
  home.querySelectorAll(".home-proj-row").forEach((el) => {
    el.addEventListener("click", () => selectProject(el.dataset.name));
  });
}

async function selectProject(name) {
  state.current = name;
  state.tab = "dashboard";
  await loadDetail();
  renderProjectList();
  switchTab("dashboard");
}

async function loadDetail() {
  if (!state.current) return;
  const d = await apiGet("/api/projects/" + enc(state.current));
  if (d.error) { toast(d.error); return; }
  state.detail = d;
  if (d.engine_note) toast(d.engine_note);                       // R9.5: the project updated its engine when it was opened
  const seg = await apiGet("/api/projects/" + enc(state.current) + "/segments");
  state.segments = (seg && !seg.error) ? seg : { youtube: [], tiktok: {} };
  if (Array.isArray(state.segments.tiktok)) state.segments.tiktok = { tiktok: state.segments.tiktok };   // "tiktok": [ ... ] is one part
  $("emptyState").classList.add("hidden");
  $("labView").classList.add("hidden");
  $("projectView").classList.remove("hidden");
  $("app").classList.remove("is-home");
  renderHeader();
}

function renderHeader() {
  const d = state.detail;
  $("projTitle").textContent = d.name;
  $("projSwitchLabel").textContent = d.name;
  if ($("tabFootage")) $("tabFootage").querySelector(".tlabel").textContent = isComic() ? "Comic" : "Footage";
  if ($("tabScenes")) {
    const show = remotionOffered();
    $("tabScenes").style.display = show ? "" : "none";
    if (!show && state.tab === "scenes") state.tab = "dashboard";
  }
  let n = 0;                                    // [01]..[09] follow the tabs that are actually shown
  document.querySelectorAll("#tabs .tab").forEach((b) => {
    if (b.style.display === "none") return;
    const ix = b.querySelector(".tidx"); if (ix) ix.textContent = "[" + String(++n).padStart(2, "0") + "]";
  });
  const p = d.project;
  const modLabel = (state.bootstrap.modules.find(m => m[0] === p.module) || [p.module, p.module])[1];
  $("projMeta").innerHTML =
    '<span class="badge">' + esc(modLabel) + '</span>' +
    (p.topic ? '<span class="badge">' + esc(p.topic) + '</span>' : "") +
    (p.target_length ? '<span class="badge">' + esc(p.target_length) + '</span>' : "") +
    '<span class="badge">' + d.segment_counts.youtube + ' segments</span>' +
    (d.segment_counts.tiktok ? '<span class="badge">' + d.segment_counts.tiktok + ' tiktok</span>' : "") +
    (d.engine_current ? "" : '<span class="badge amber">engine outdated</span>');
  if (window.pvSync) window.pvSync();            // R9.8: the preview pane follows the open project
}

function switchTab(tab) {
  state.tab = tab;
  if (tab === "scenes") state.scenes = null;
  document.querySelectorAll("#tabs .tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  renderTab();
}

function renderTab() {
  const c = $("tabContent");
  if (!state.detail) return;
  if (state.tab === "dashboard") renderDashboard(c);
  else if (state.tab === "pipeline") renderPipeline(c);
  else if (state.tab === "script") renderScript(c);
  else if (state.tab === "scenes") renderScenes(c);
  else if (state.tab === "footage") (isComic() ? renderComic(c) : renderFootage(c));
  else if (state.tab === "characters") renderCharacters(c);
  else if (state.tab === "sound") renderSound(c);
  else if (state.tab === "edit") renderEdit(c);
  else if (state.tab === "freestyle") (window.freestyleMount ? window.freestyleMount(c) : (c.innerHTML = '<p class="muted">Freestyle module not loaded.</p>'));
  else if (state.tab === "voice") renderVoice(c);
  else if (state.tab === "outputs") renderOutputs(c);
  else if (state.tab === "settings") renderSettings(c);
}

/* ------------------------------------------------------------------ */
/* console + jobs                                                      */
/* ------------------------------------------------------------------ */
function fmtDur(sec) {
  sec = Math.max(0, Math.round(sec || 0));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), r = sec % 60;
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(r).padStart(2, "0");
}

// progress bar + "12/40 · label · 1:20 elapsed · ~2:30 left"
function renderProgress(j) {
  const wrap = $("consoleProgress"), fill = $("pbarFill"), info = $("pinfo");
  const running = j.status === "running";
  wrap.classList.remove("hidden");
  const pr = j.progress;
  const elapsed = j.elapsed != null ? j.elapsed : (Date.now() / 1000 - j.started);
  let text = fmtDur(elapsed) + " elapsed";
  if (pr && pr.total > 0) {
    const frac = Math.min(1, pr.done / pr.total);
    fill.classList.remove("indeterminate");
    fill.style.width = (running ? frac * 100 : (j.status === "done" ? 100 : frac * 100)) + "%";
    text = pr.done + " / " + pr.total + " (" + Math.round(frac * 100) + "%)" +
      (pr.label ? " · " + pr.label : "") + " · " + text;
    if (running && pr.done > 0 && frac < 1) text += " · ~" + fmtDur(elapsed / pr.done * (pr.total - pr.done)) + " left";
  } else if (running) {
    fill.classList.add("indeterminate");
    text = "working… (this step has no exact progress) · " + text;
  } else {
    fill.classList.remove("indeterminate");
    fill.style.width = j.status === "done" ? "100%" : "0";
  }
  info.textContent = text;
}

function resetLog() {
  $("consoleLog").textContent = "";
  logCommitted = 0; logTailNode = null;
}

// The newest log line can be REPLACED by the server ("Rendered 12/240" -> "Rendered 13/240"), so it is
// kept in its own text node and rewritten on every poll; older lines are final and appended once.
function appendLog(j) {
  const logEl = $("consoleLog");
  let lines = j.log || [];
  const from = j.log_from != null ? j.log_from : 0;
  if (from > logCommitted) logCommitted = from;                 // the server dropped very old lines
  else if (from < logCommitted) lines = lines.slice(logCommitted - from);   // server sent more than asked
  if (!lines.length) return;
  const stick = logEl.scrollHeight - logEl.scrollTop - logEl.clientHeight < 60;   // follow only if at the bottom
  if (logTailNode && logTailNode.parentNode) logTailNode.parentNode.removeChild(logTailNode);
  if (lines.length > 1) {
    const frag = document.createDocumentFragment();
    for (let i = 0; i < lines.length - 1; i++) frag.appendChild(document.createTextNode(lines[i] + "\n"));
    logEl.appendChild(frag);
    logCommitted += lines.length - 1;
  }
  logTailNode = document.createTextNode(lines[lines.length - 1] + "\n");
  logEl.appendChild(logTailNode);
  if (stick) logEl.scrollTop = logEl.scrollHeight;
}

function jobUrl(jid) { return "/api/jobs/" + jid + "?since=" + logCommitted; }

function openConsole(title) {
  $("consoleTitle").textContent = title;
  $("consoleStatus").textContent = "running…";
  $("consoleStatus").className = "console-status";
  resetLog();
  $("consoleProgress").classList.add("hidden");
  $("consoleStop").classList.remove("hidden");
  $("consoleStop").disabled = false;
  $("consoleStop").textContent = "■ Stop";
  $("consoleWrap").classList.remove("hidden");
  document.body.classList.add("console-open");
}
function closeConsole() {
  $("consoleWrap").classList.add("hidden");
  document.body.classList.remove("console-open");
}
function setConsoleStatus(status, note) {
  const el = $("consoleStatus");
  el.className = "console-status " + status;
  el.textContent = note ? note : status === "done" ? "done ✓" : status === "error" ? "failed ✗"
    : status === "stopped" ? "stopped ■" : "running…";
  if (status !== "running") $("consoleStop").classList.add("hidden");
}

async function stopJob(jid) {
  jid = jid || activeJobId();
  if (!jid) return;
  if (!confirm("Stop this step now?\n\nWork already finished is kept; run the step again to continue (voice-over only redoes what's missing).")) return;
  const btn = $("consoleStop");
  btn.disabled = true; btn.textContent = "Stopping…";
  const r = await apiPost("/api/jobs/" + jid + "/stop");
  if (r.error) toast(r.error);
  pollRunning();
}

function activeJobId() { return activeJob || currentJobId; }

// reopen the console on a job that is already running (e.g. from the "Running now" box)
async function attachJob(jid, project) {
  if (project && project !== state.current) await selectProject(project);
  const j = await apiGet("/api/jobs/" + jid);
  if (!j || j.error) return;
  activeJob = jid;
  openConsole(j.label || j.step);
  pollJob();
}

async function startJob(step, flags, label) {
  if (!state.current) return;
  const res = await apiPost("/api/projects/" + enc(state.current) + "/run", { step, flags });
  if (res.error) {
    if (res.job) { toast("Something is already running on this project - showing it."); attachJob(res.job); }
    else toast(res.error);
    return;
  }
  activeJob = res.job;
  openConsole(label || step);
  pollJob();
}

let currentJobId = null;

let jobTimer = null, jobBusy = false, jobFails = 0;
async function pollJob() {
  clearTimeout(jobTimer);
  if (!activeJob || jobBusy) return;
  jobBusy = true;
  const jid = activeJob;
  currentJobId = jid;
  let j = null;
  try { j = await apiGet(jobUrl(jid)); jobFails = 0; } catch (e) { jobFails++; }
  jobBusy = false;
  if (activeJob !== jid) {                          // another job was attached while we waited
    if (activeJob) jobTimer = setTimeout(pollJob, 0);
    return;
  }
  if (j === null) {                                 // a failed request must not freeze the console for good
    setConsoleStatus("running", "connection lost - retrying…");
    jobTimer = setTimeout(pollJob, Math.min(5000, 450 * (1 + jobFails)));
    return;
  }
  if (j.error) {                                    // the Studio was restarted and forgot the job
    setConsoleStatus("error", "job not found (Studio restarted?) ✗");
    activeJob = null;
    pollRunning();
    return;
  }
  appendLog(j);
  renderProgress(j);
  if (j.status === "running") {
    setConsoleStatus("running");
    jobTimer = setTimeout(pollJob, 450);
  } else {
    setConsoleStatus(j.status);
    activeJob = null;
    pollRunning();
    await refreshAfterJob(j);
  }
}

// browsers slow timers right down in a background tab: catch up the moment the tab is visible again
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") { if (activeJob) pollJob(); pollRunning(); }
});

/* ---- "Running now" dropdown in the top bar: what is running, on which project, with Stop ---- */
let runningTimer = null;
async function pollRunning() {
  clearTimeout(runningTimer);
  let data;
  try { data = await apiGet("/api/jobs"); } catch (e) { data = null; }
  const box = $("runningBox");
  const run = data && data.jobs ? data.jobs.filter((j) => j.status === "running") : [];
  if (!run.length) {
    $("runWrap").classList.add("hidden");
    box.classList.add("hidden");
  } else {
    $("runWrap").classList.remove("hidden");
    $("runBtnLabel").textContent = "RUNNING · " + run.length;
    box.innerHTML = '<div class="rtitle"><span class="dot-run"></span>Running now</div>' + run.map((j) => {
      const pr = j.progress;
      const pct = pr && pr.total ? Math.round(pr.done / pr.total * 100) : null;
      return '<div class="rjob" onclick="closeDrawers();attachJob(\'' + j.id + '\',\'' + esc(j.project).replace(/\\/g, "\\\\").replace(/'/g, "\\'") + '\')">' +
        '<div class="rname"><b>' + esc(j.label || j.step) + '</b>' +
        '<button class="btn danger small" onclick="event.stopPropagation();stopJob(\'' + j.id + '\')">■ Stop</button></div>' +
        '<div class="rsub">' + esc(j.project) + ' · ' + fmtDur(j.elapsed) +
          (pr && pr.label ? ' · ' + esc(pr.label) : "") + '</div>' +
        '<div class="pbar"><div class="pbar-fill' + (pct == null ? " indeterminate" : "") + '" style="width:' + (pct == null ? 35 : pct) + '%"></div></div>' +
        '</div>';
    }).join("");
  }
  runningTimer = setTimeout(pollRunning, run.length ? 1500 : 4000);
}

async function refreshAfterJob(j) {
  state.scenes = null;
  if (state.pendingResynth && j && j.status && j.status !== "running") {     // a single-clip re-synth just ended
    const r = state.pendingResynth; state.pendingResynth = null;
    if (j.status === "done" && r.project === state.current) {
      state.aud[r.id] = { kind: "saved", url: fileUrl("audio/" + r.id + ".mp3") + "?t=" + Date.now(), label: "Re-synthesized clip · audio/" + r.id + ".mp3", autoplay: true };
    } else {
      state.aud[r.id] = { kind: "error", text: j.status === "stopped" ? "Re-synth was stopped. The old clip is still in place." : "Re-synth failed: open the console log (the old clip is still in place)." };
    }
  }
  await refreshProjects();
  await loadDetail();
  if (state.tab === "footage" && !isComic()) await loadMissing();
  renderTab();
}

/* ------------------------------------------------------------------ */
/* dashboard                                                           */
/* ------------------------------------------------------------------ */
function renderDashboard(c) {
  const d = state.detail, p = d.project;
  const modLabel = (state.bootstrap.modules.find(m => m[0] === p.module) || [p.module, p.module])[1];
  const out = d.outputs;
  const outBadges = [
    ["Final video", out.video], ["Premiere XML", out.premiere], ["VideoPad project", out.videopad], ["Subtitles", out.srt],
    ["Chapters", out.chapters], ["Shot list", out.shot_manifest], ["Credits", out.credits],
  ].map(([n, ok]) => '<span class="badge ' + (ok ? "good" : "") + '">' + n + (ok ? " ✓" : "") + "</span>").join("");

  c.innerHTML =
    '<div class="grid cols2">' +
      '<div class="card">' +
        '<h3 style="margin-top:0">Project</h3>' +
        '<div class="badges" style="margin-bottom:10px">' +
          '<span class="badge">' + esc(modLabel) + '</span>' +
          (p.topic ? '<span class="badge">' + esc(p.topic) + '</span>' : "") +
          '<span class="badge">' + esc(p.platform) + '</span>' +
          '<span class="badge">tts: ' + esc(p.tts_mode) + '</span>' +
        '</div>' +
        '<div class="muted" style="font-size:13px;line-height:1.6">' +
          '<div>Target length: <b>' + esc(p.target_length || "module default") + '</b></div>' +
          '<div>Segments: <b>' + d.segment_counts.youtube + '</b> youtube' +
            (d.segment_counts.tiktok ? ' · <b>' + d.segment_counts.tiktok + '</b> tiktok' : "") + '</div>' +
          '<div>Style: <b>' + esc(p.style || "—") + '</b> · Music bed: <b>' + (p.music ? "on" : "off") + '</b> · Captions: <b>' + (p.captions ? "on" : "off") + '</b></div>' +
        '</div>' +
        '<div style="margin-top:12px"><button class="btn" onclick="switchTab(\'settings\')">Edit settings</button> ' +
        '<button class="btn ghost" onclick="switchTab(\'script\')">Open script</button></div>' +
      '</div>' +
      '<div class="card">' +
        '<h3 style="margin-top:0">Outputs</h3>' +
        '<div class="badges">' + outBadges + '</div>' +
        '<div style="margin-top:12px"><button class="btn" onclick="switchTab(\'outputs\')">View outputs</button></div>' +
      '</div>' +
    '</div>' +
    (d.state ? '<div class="section" style="margin-top:20px"><h3>Status / next steps</h3><pre class="state">' + esc(d.state) + '</pre></div>' : "");
}

/* ------------------------------------------------------------------ */
/* pipeline (run steps)                                                */
/* ------------------------------------------------------------------ */
function isRecap() {
  const m = state.detail.project.module;
  return m === "movie_recap" || m === "show_recap" || m === "comic_recap";
}
/* R8: the Remotion steps and the Scenes tab are offered for every module. Switch: config.json module_presets.enabled=false
   brings back the old rule (movie and show recaps only). */
function remotionOffered() {
  const m = state.detail && state.detail.project.module;
  if (m === "movie_recap" || m === "show_recap") return true;
  const mp = state.detail && state.detail.config && state.detail.config.module_presets;
  return !(mp && mp.enabled === false);
}
function isComic() {
  return state.detail && state.detail.project.module === "comic_recap";
}

function pipelineSteps() {
  const engine = (state.detail.config.tts && state.detail.config.tts.engine) || "edge";
  const steps = [];
  if (isComic()) steps.push({ step: "comic", name: "Import comic / manga", desc: "Unpack the .cbz / .cbr / .pdf into pages, find the panels, and write the numbered PDF(s) for Claude into comic_review/. Tick Force to re-detect every panel." });
  else if (isRecap()) steps.push({ step: "subs", name: "Extract subtitles", desc: state.detail.project.module === "show_recap"
    ? "Pull the subtitles out of EVERY episode in footage/ in one run. Also makes subs/ALL_EPISODES_for_claude.txt - the one file to give Claude."
    : "Pull embedded subtitle tracks from the film into subs/." });
  else steps.push({ step: "index", name: "Index footage", desc: "Contact sheets for every clip in footage/." });
  if (isRecap()) steps.push({ step: "subs_whisper", name: "Transcribe with Whisper", desc: "No subtitle track and no .srt? Listens to the film's speech with faster-whisper and writes subs/<video>.srt. Extract subtitles does this by itself when it finds nothing. First run downloads the speech model (about 140 MB for the base model); slow on a laptop without a graphics card (roughly half the film's length)." });
  if (!isComic()) steps.push({ step: "sheets", name: "Contact sheets", desc: "Sheets for segments marked need_visual." });
  steps.push({ step: "review", name: "Export review sheet", desc: "Write review_sheet.csv (optional Excel workflow)." });
  steps.push({ step: "tts", name: "Voice-over", desc: "Generate narration audio (only new / edited segments).", engine });
  steps.push({ step: "premiere", name: "Build Premiere XML", desc: "Cut clips + multi-track XML (+ srt, chapters, shot list). Characters get their own video track." });
  steps.push({ step: "videopad", name: "Build VideoPad project", desc: "Same timeline as a VideoPad .vpj (V1 footage, character + graphics tracks, A1-A3). Click Try Load when VideoPad warns." });
  steps.push({ step: "videopad_simple", name: "Build VideoPad project (simple)", desc: "Fallback: picture + voice only, one file per segment (characters are baked into the picture). Use if the full project will not open." });
  steps.push({ step: "srt", name: "Build subtitles", desc: "Write recap_subtitles.srt for Premiere." });
  if (isRecap()) {
    steps.push({ step: "video", name: "Build full video", desc: isComic() ? "Camera moves (zoom / pan / swipe) rendered over the panels into one recap_final.mp4." : "One finished recap_final.mp4." });
    steps.push({ step: "tiktok", name: "Build TikTok", desc: "Vertical 9:16 parts into tiktok_out/, with the word-by-word captions burned in by FFmpeg (switch with Burn captions above)." });
  }
  if (remotionOffered()) {
    {
      steps.push({ step: "timeline", name: "Build timeline.json", desc: "Write the timeline the Remotion renderer reads (needs voice-over first). Also works out the caption word timings." });
      steps.push({ step: "remotion", name: "Render with Remotion", desc: "Render recap_remotion.mp4 with Remotion (needs Node.js from SETUP.bat): word-by-word captions, chapter cards, lower thirds and transitions burned in. Change the look in config.json (captions / transitions / overlays)." });
      steps.push({ step: "remotion_portrait", name: "Render 9:16 with Remotion", desc: "The same film as a vertical 1080x1920 video (recap_remotion_9x16.mp4) for Shorts / TikTok / Reels: scenes and captions re-lay themselves out, the footage goes in a picture window at the top of the Shorts / TikTok safe area with the graphic and captions in a panel below (or full-frame, cropped to the subject). Uses its own clips folder (clips_9x16). It writes its own timeline_9x16.json and remotion_public_9x16/, so your 16:9 timeline.json is left alone. Size: config.json \"portrait\"; layout, framing and safe zones: \"portrait_layouts\" (set enabled to false for the old blurred-fill look)." });
      steps.push({ step: "r7_cache", name: "Cached render (only what changed)", desc: "R7: renders only the segments that changed since the last cached render (and the audio only if it changed), then joins everything into recap_remotion_cached.mp4. The first run renders everything and is a little slower than a normal render; the gain is on re-renders. Needs Build timeline.json first. Uses the Export preset (size, quality, film finish) and the Part choice (TikTok = the 9:16 timeline). Switch off in config.json: r7.plate_cache=false." });
      steps.push({ step: "r7_cache_draft", name: "Cached draft render (finish off)", desc: "The same, with the film finish (grade / vignette / grain) off: about 40% faster, for review renders. Writes recap_remotion_cached_draft.mp4." });
      steps.push({ step: "scenes", name: "Check scenes", desc: "Custom Remotion scenes (scenes/<segment id>.tsx): safety check + test render of every changed scene. A scene that fails is replaced by the keywords scene and a SCENE_FIX_PROMPT.txt for Claude is written. Needs the timeline first." });
      steps.push({ step: "preview", name: "Preview scenes", desc: "Open Remotion Studio to look at one scene at a time (16:9 and 9:16). Needs the timeline first." });
      steps.push({ step: "r7_bench_short", name: "Render-time test (first 10 s)", desc: "T3: where does the Remotion render time go? Renders the first 10 s of the film three times (no finish / as built / no scenes) into bench/ and prints a table. Changes nothing in the project. Needs Build timeline.json first. About 3 short renders." });
      steps.push({ step: "r7_bench", name: "Render-time test (whole film)", desc: "Same test on the whole film: three full renders, so expect three times a normal render. Add --all in the terminal (4q_t3_benchmark.bat --all) for two more variants." });
      steps.push({ step: "scenes_demo", name: "Demo scenes", desc: "Test only, in a demo project: installs 3 good and 3 deliberately broken scenes so you can see the checks work. Then run Build timeline.json." });
    }
  }
  steps.push({ step: "check", name: "Status check", desc: "Report + rewrite STATE.md." });
  steps.push({ step: "demo", name: "Demo / test media", desc: "Fill with synthetic media (use a fresh project)." });
  return steps;
}

async function runStep(step) {
  const s = pipelineSteps().find(x => x.step === step);
  let flags = {};
  const renderStep = (step === "remotion" || step === "remotion_portrait" || step === "r7_cache" || step === "r7_cache_draft");
  if ($("forceChk") && $("forceChk").checked) flags.force = true;
  if (step === "tts") flags.engine = s.engine;
  if (step === "videopad_simple") { flags.simple = true; step = "videopad"; }
  if (step === "scenes_demo") { flags.demo = true; step = "scenes"; }
  if (renderStep && window.currentPreset && window.currentPreset()) flags.preset = window.currentPreset();   // R9.3 (Render with Remotion and Cached render)
  if ((step === "remotion" || step === "timeline") && window.pickFlags) Object.assign(flags, window.pickFlags());   // the Part dropdown
  if (step === "remotion_portrait") { flags.portrait = true; step = "remotion"; }
  if (step === "r7_cache_draft") { flags.draft = true; step = "r7_cache"; }
  if (step === "r7_cache" && window.currentPick && String(window.currentPick()).indexOf("tiktok") === 0) flags.portrait = true;   // the 9:16 timeline
  if (step === "r7_bench_short") { flags.seconds = 10; step = "r7_bench"; }
  if (step === "subs_whisper") { flags.whisper = true; step = "subs"; }
  if (renderStep && window.renderGuardCheck) {
    flags = await window.renderGuardCheck(flags, { portrait: !!flags.portrait, cached: step === "r7_cache" });
    if (!flags) return;
  }
  startJob(step, flags, s.name);
}

function runPreview() {
  const s = pipelineSteps().find(x => x.step === "tts");
  startJob("tts", { engine: s.engine, preview: true }, "Preview voice (3 segments)");
}

/* R9.5 "Do all steps": the Remotion chain in order, stopping at the first step that fails. It never generates the voice-over
   (that can spend ElevenLabs credits): do that first. Contact sheets are the review loop's step (sheets/review/). */
async function doAllSteps() {
  let flags = {};
  if (window.currentPreset && window.currentPreset()) flags.preset = window.currentPreset();
  const pk = window.pickFlags ? window.pickFlags() : {};
  if (window.renderGuardCheck) {
    flags = await window.renderGuardCheck(flags, {});
    if (!flags) return;
  }
  runSequence([
    { step: "timeline", name: "Build timeline.json", flags: pk },
    { step: "scenes", name: "Check scenes" },
    { step: "scenesheet", name: "Contact sheets" },
    { step: "remotion", name: "Render with Remotion", flags: Object.assign({}, flags, pk) },
  ], "Do all steps");
}

function runAll() {
  const seq = isComic() ? ["comic", "tts", "premiere", "srt"]
            : isRecap() ? ["subs", "sheets", "tts", "premiere", "srt"]
                        : ["index", "sheets", "tts", "premiere", "srt"];
  runSequence(seq);
}

async function runSequence(steps, label) {
  openConsole(label || "Run all");
  for (const item of steps) {
    const step = typeof item === "string" ? item : item.step;
    const s = pipelineSteps().find(x => x.step === step) || { name: (item && item.name) || step };
    const flags = Object.assign({ engine: (state.detail.config.tts && state.detail.config.tts.engine) || "edge" }, (item && item.flags) || {});
    const res = await apiPost("/api/projects/" + enc(state.current) + "/run", { step, flags });
    if (res.error) { toast(res.error); closeConsole(); return; }
    activeJob = res.job;
    currentJobId = res.job;
    $("consoleTitle").textContent = (label || "Run all") + " → " + s.name;
    $("consoleStop").classList.remove("hidden");
    $("consoleStop").disabled = false;
    $("consoleStop").textContent = "■ Stop";
    resetLog();
    let j = { status: "running" };
    while (j && j.status === "running") {
      await new Promise(r => setTimeout(r, 450));
      try { j = await apiGet(jobUrl(res.job)); } catch (e) { j = { status: "running" }; continue; }   // keep going after a hiccup
      if (!j || j.error) { j = { status: "error" }; break; }
      appendLog(j);
      renderProgress(j);
    }
    setConsoleStatus(j.status);
    if (j.status !== "done") { toast(j.status === "stopped" ? "Stopped at: " + s.name : "Stopped at step: " + s.name); break; }
  }
  activeJob = null;
  pollRunning();
  await refreshAfterJob();
}

const STEP_GROUPS = [
  { id: "prepare", title: "Prepare", hint: "get the material ready", steps: ["comic", "subs", "subs_whisper", "index", "sheets", "review"] },
  { id: "voice", title: "Voice", hint: "narration audio", steps: ["tts"] },
  { id: "scenes", title: "Scenes", hint: "Remotion looks and effects", steps: ["timeline", "scenes"] },
  { id: "build", title: "Build the video", hint: "pick one output or several", steps: ["video", "remotion", "premiere", "videopad", "srt"] },
  { id: "more", title: "More outputs and previews", hint: "", steps: ["preview", "remotion_portrait", "videopad_simple", "tiktok"], fold: true },
  { id: "tools", title: "Checks and tests", hint: "", steps: ["check", "demo", "scenes_demo", "r7_bench_short", "r7_bench"], fold: true },
];

function stepCard(s) {
  let actions;
  if (s.step === "tts") {
    actions = '<button class="btn primary small" onclick="runStep(\'tts\')">Generate</button>' +
              '<button class="btn small" onclick="runPreview()">Preview 3</button>';
  } else if (s.step === "video" || s.step === "premiere" || s.step === "videopad") {
    actions = '<button class="btn primary small" onclick="runStep(\'' + s.step + '\')">Build</button>';
  } else {
    actions = '<button class="btn small" onclick="runStep(\'' + s.step + '\')">Run</button>';
  }
  return '<div class="step" title="' + esc(s.desc) + '">' +
    '<div class="sname">' + esc(s.name) + '</div>' +
    '<div class="sdesc">' + esc(s.desc) + '</div>' +
    '<div class="row">' + actions + '</div>' +
  '</div>';
}

function renderPipeline(c) {
  const steps = pipelineSteps();
  const byId = {};
  steps.forEach((s) => { byId[s.step] = s; });
  const used = new Set();
  const groups = STEP_GROUPS.map((g) => {
    const list = g.steps.map((id) => byId[id]).filter(Boolean);
    list.forEach((s) => used.add(s.step));
    return { g, list };
  });
  // a project with TikTok clips keeps "Build TikTok" in the open: move it from the fold into "Build the video"
  const tk = ((state.detail && state.detail.segment_counts) || {}).tiktok > 0;
  if (tk) {
    const more = groups.find((x) => x.g.id === "more"), build = groups.find((x) => x.g.id === "build");
    const i = more.list.findIndex((s) => s.step === "tiktok");
    if (i >= 0) build.list.push(...more.list.splice(i, 1));
  }
  const rest = steps.filter((s) => !used.has(s.step));
  if (rest.length) groups[groups.length - 1].list.push(...rest);

  const body = groups.filter((x) => x.list.length).map(({ g, list }) => {
    const grid = '<div class="step-grid">' + list.map(stepCard).join("") + '</div>';
    if (g.fold) return '<details class="fold"><summary>' + esc(g.title) + ' <span class="hint">' + list.length + ' steps</span></summary><div class="fold-body">' + grid + '</div></details>';
    return '<div class="step-group"><h3>' + esc(g.title) + (g.hint ? ' <span class="hint">' + esc(g.hint) + '</span>' : "") + '</h3>' + grid + '</div>';
  }).join("");

  c.innerHTML =
    '<div class="run-bar">' +
      '<button class="btn primary" onclick="runAll()" title="Runs the prepare steps and the voice-over, then builds the Premiere XML and subtitles">▶ Run all</button>' +
      (remotionOffered() ? '<button class="btn primary" onclick="doAllSteps()" title="Build timeline.json, Check scenes, Contact sheets, then Render with Remotion. Stops at the first step that fails. Does not generate the voice-over.">▶ Do all steps</button>' : "") +
      '<label class="check" style="margin:0"><input type="checkbox" id="forceChk"> Force redo (overwrite outputs)</label>' +
      '<span class="grow">Run all also generates the voice-over, which can spend ElevenLabs credits: do a Preview first.</span>' +
    '</div>' +
    body +
    '<p class="muted">For guided footage collection and drag-and-drop uploads, use the <b>Footage</b> tab.</p>';
  if (window.presetBarMount) window.presetBarMount(c);
  if (window.platesMount) window.platesMount(c);   // C2 motion plates card
}

/* ------------------------------------------------------------------ */
/* script (segments editor)                                            */
/* ------------------------------------------------------------------ */
function segField(label, f, value, textarea) {
  value = value == null ? "" : value;
  return '<div><label>' + esc(label) + '</label>' +
    (textarea
      ? '<textarea data-f="' + f + '">' + esc(value) + '</textarea>'
      : '<input data-f="' + f + '" value="' + esc(value) + '">') +
    '</div>';
}

function segSelect(label, f, value, options) {
  value = value == null ? "" : String(value);
  const opts = options.slice();
  if (value && !opts.some((o) => (Array.isArray(o) ? o[0] : o) === value)) opts.push(value);
  return '<div><label>' + esc(label) + '</label><select data-f="' + f + '">' +
    opts.map((o) => {
      const v = Array.isArray(o) ? o[0] : o, t = Array.isArray(o) ? o[1] : o;
      return '<option value="' + esc(v) + '"' + (v === value ? " selected" : "") + '>' + esc(t) + '</option>';
    }).join("") + '</select></div>';
}

const SEG_TRANSITIONS = [["", "auto"], "cut", "fade", "whip", "zoom", "flash", "glitch", "wipe", "shapereveal", "colorflood"];

/* The segment as it is stored (youtube or any TikTok part): Save script starts from it, so fields that have no input in the card
   (motion briefs, scene, captions, sound cues, anything Claude wrote) are kept instead of being dropped. */
function storedSegment(id) {
  const sg = state.segments || {};
  const pools = [sg.youtube || []].concat(Object.values(sg.tiktok || {}));
  for (const pool of pools) for (const s of (pool || [])) if (s && s.id === id) return s;
  return null;
}
const SEG_CARD_KEYS = ["narration", "src_start", "src_end", "src", "image", "subtitle", "caption", "rank", "chapter", "transition", "keep_audio",
  "need_visual", "shot"];

function renderSegmentCard(seg, part) {
  const shot = seg.shot || {};
  const est = wordsToSec(seg.narration);
  return '<div class="seg" data-part="' + part + '" data-id="' + esc(seg.id || "") + '">' +
    '<div class="seg-head">' +
      '<span class="seg-id" data-seek="' + esc(seg.id || "") + '" title="Show this segment in the preview">' + esc(seg.id || "(new)") + '</span>' +
      '<span class="seg-est">~' + est + 's voice</span>' +
      '<button class="btn danger small" onclick="removeSeg(this)">Remove</button>' +
    '</div>' +
    '<label>Narration</label>' +
    '<textarea class="narration" data-f="narration">' + esc(seg.narration) + '</textarea>' +
    (seg.id ? segVoiceBar(seg.id, "script") : "") +
    '<div class="mini-grid">' +
      segField("src_start", "src_start", seg.src_start) +
      segField("src_end", "src_end", seg.src_end) +
      segField("src (file)", "src", seg.src) +
      segField("image (file)", "image", seg.image) +
      segField("subtitle", "subtitle", seg.subtitle) +
      segField("caption", "caption", seg.caption) +
      segField("rank", "rank", seg.rank) +
      segField("chapter", "chapter", seg.chapter) +
      segSelect("transition into this segment", "transition", seg.transition || "", SEG_TRANSITIONS) +
    '</div>' +
    '<div class="mini-grid">' +
      segField("Shot description", "shot.description", shot.description) +
      segField("Shot queries (one per line)", "shot.queries", (shot.queries || []).join("\n"), true) +
      segField("Shot fallback", "shot.fallback", shot.fallback) +
    '</div>' +
    '<label class="check"><input type="checkbox" data-f="keep_audio"' + (seg.keep_audio ? " checked" : "") + '> keep original audio</label>' +
    '<label class="check"><input type="checkbox" data-f="need_visual"' + (seg.need_visual ? " checked" : "") + '> need contact sheet</label>' +
  '</div>';
}

function removeSeg(btn) {
  btn.closest(".seg").remove();
}

function readSegCard(card) {
  const get = (f) => { const el = card.querySelector('[data-f="' + f + '"]'); return el ? el.value : ""; };
  const checked = (f) => { const el = card.querySelector('[data-f="' + f + '"]'); return el ? el.checked : false; };
  const seg = { id: card.dataset.id || "" };
  const stored = storedSegment(seg.id);
  if (stored) {                                               // keep what the card has no field for
    Object.keys(stored).forEach((k) => { if (SEG_CARD_KEYS.indexOf(k) < 0 && k !== "id") seg[k] = JSON.parse(JSON.stringify(stored[k])); });
  }
  const set = (k, v) => { if (v !== "" && v !== false) seg[k] = v; };
  set("narration", get("narration"));
  set("src_start", get("src_start"));
  set("src_end", get("src_end"));
  set("src", get("src"));
  set("image", get("image"));
  set("subtitle", get("subtitle"));
  set("caption", get("caption"));
  set("rank", get("rank"));
  set("chapter", get("chapter"));
  set("transition", get("transition"));
  if (checked("keep_audio")) seg.keep_audio = true;
  if (checked("need_visual")) seg.need_visual = true;
  const sd = get("shot.description"), sq = get("shot.queries"), sf = get("shot.fallback");
  if (sd || sq || sf) {
    seg.shot = {};
    if (sd) seg.shot.description = sd;
    if (sf) seg.shot.fallback = sf;
    if (sq) seg.shot.queries = sq.split("\n").map(s => s.trim()).filter(Boolean);
  }
  return seg;
}

function collectSegmentsFromDOM() {
  const youtube = [], tiktok = {};
  document.querySelectorAll(".seg").forEach((card) => {
    const part = card.dataset.part;
    const seg = readSegCard(card);
    if (!seg.id) return;
    if (part === "youtube") youtube.push(seg);
    else {
      const p = part.replace("tiktok:", "");
      (tiktok[p] = tiktok[p] || []).push(seg);
    }
  });
  return { youtube, tiktok };
}

async function saveScript() {
  const seg = collectSegmentsFromDOM();
  const res = await apiPost("/api/projects/" + enc(state.current) + "/segments", { segments: seg });
  if (res.error) { toast(res.error); return; }
  toast("Script saved ✓");
  await loadDetail();
}

function addSegment() {
  const n = document.querySelectorAll('.seg[data-part="youtube"]').length + 1;
  const id = "yt_" + String(n).padStart(3, "0");
  const div = document.createElement("div");
  div.innerHTML = renderSegmentCard({ id, narration: "" }, "youtube");
  const card = div.firstElementChild;
  document.getElementById("segmentsWrap").appendChild(card);
  card.scrollIntoView({ behavior: "smooth" });
}

async function importPaste() {
  const text = document.getElementById("pasteText").value;
  if (!text.trim()) { toast("Paste Claude's reply first."); return; }
  const res = await apiPost("/api/projects/" + enc(state.current) + "/paste", { text });
  if (res.error) { toast(res.error); return; }
  toast("Imported: " + res.youtube + " segments" + (res.tiktok ? ", " + res.tiktok + " tiktok" : "") +
    (res.motion ? " · " + res.motion + " motion brief(s)" : ""));
  await loadDetail();
  renderTab();
  scriptCheckModal(res);
}

// plain-language problems found in the pasted script (motion briefs, transitions, theme): shown once, copyable for Claude
function scriptCheckModal(res) {
  const errs = res.errors || [], warns = res.warnings || [], tm = res.theme_messages || [];
  if (!errs.length && !warns.length && !tm.length) return;
  const asText = errs.concat(warns).map((m) => "- " + m).join("\n");
  window._scriptIssues = "Please fix these problems in the JSON you sent and send the whole corrected JSON again:\n" + asText;
  openModal(
    '<h2>Script check</h2>' +
    (errs.length ? '<p><b>Needs fixing</b> (the pipeline ignores or mishandles these):</p><ul>' + errs.map((m) => '<li>' + esc(m) + '</li>').join("") + '</ul>' : "") +
    (warns.length ? '<p><b>Advice</b>:</p><ul>' + warns.map((m) => '<li>' + esc(m) + '</li>').join("") + '</ul>' : "") +
    (tm.length ? '<p><b>Theme</b>:</p><ul>' + tm.map((m) => '<li>' + esc(m) + '</li>').join("") + '</ul>' : "") +
    '<div style="display:flex;gap:8px;margin-top:14px">' +
      ((errs.length || warns.length) ? '<button class="btn small" onclick="navigator.clipboard.writeText(window._scriptIssues).then(()=>toast(\'Copied: paste it to Claude\'))">Copy as a message to Claude</button>' : "") +
      '<button class="btn small primary" onclick="closeModal()">OK</button></div>');
}

function copyPrompt() {
  navigator.clipboard.writeText(document.getElementById("promptText").textContent)
    .then(() => toast("Prompt copied ✓"), () => toast("Copy failed"));
}

function toggleRaw() {
  document.getElementById("rawWrap").classList.toggle("hidden");
}

async function saveRaw() {
  try {
    const obj = JSON.parse(document.getElementById("rawJson").value);
    const res = await apiPost("/api/projects/" + enc(state.current) + "/segments", { segments: obj });
    if (res.error) { toast(res.error); return; }
    toast("Raw JSON saved ✓");
    await loadDetail();
    renderTab();
  } catch (e) { toast("Invalid JSON: " + e.message); }
}

function renderScript(c) {
  const d = state.detail;
  const yt = state.segments.youtube || [];
  const tt = state.segments.tiktok || {};
  const parts = Object.keys(tt).map((p) =>
    '<div class="section"><h3>TikTok · ' + esc(p) + '</h3>' +
    (tt[p] || []).map((s) => renderSegmentCard(s, "tiktok:" + p)).join("") + '</div>').join("");

  c.innerHTML =
    '<div class="section">' +
      '<h3>Claude prompt</h3>' +
      '<div class="card">' +
        (d.prompt
          ? '<div style="max-height:160px;overflow:auto" class="mono" id="promptText">' + esc(d.prompt) + '</div>' +
            '<button class="btn small" style="margin-top:8px" onclick="copyPrompt()">Copy prompt</button>'
          : '<p class="muted">No PASTE_THIS_TO_CLAUDE.txt in this project yet.</p>') +
      '</div>' +
    '</div>' +
    '<div class="section">' +
      '<h3>Paste Claude\'s reply</h3>' +
      '<div class="card">' +
        '<textarea id="pasteText" style="min-height:90px" placeholder="Paste Claude\'s whole answer here (the JSON is extracted automatically)…"></textarea>' +
        '<button class="btn primary" style="margin-top:8px" onclick="importPaste()">Import JSON</button>' +
      '</div>' +
    '</div>' +
    '<div class="section">' +
      '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">' +
        '<h3 style="margin:0">Segments (' + yt.length + ')</h3>' +
        '<div><button class="btn small" onclick="addSegment()">＋ Add segment</button> ' +
        '<button class="btn small ghost" onclick="toggleRaw()">Raw JSON</button></div>' +
      '</div>' +
      '<div id="segmentsWrap">' + yt.map((s) => renderSegmentCard(s, "youtube")).join("") + '</div>' +
      parts +
      '<div class="card hidden" id="rawWrap" style="margin-top:12px">' +
        '<label>Raw segments.json</label>' +
        '<textarea id="rawJson" style="min-height:200px;font-family:monospace">' + esc(JSON.stringify(state.segments, null, 2)) + '</textarea>' +
        '<button class="btn small" style="margin-top:8px" onclick="saveRaw()">Save raw JSON</button>' +
      '</div>' +
      '<div style="margin-top:12px"><button class="btn primary" onclick="saveScript()">💾 Save script</button></div>' +
    '</div>';
  window.segPaceAll();
}

/* ------------------------------------------------------------------ */
/* scenes (Phase 3): Claude-written motion scenes                      */
/* ------------------------------------------------------------------ */
const SCENE_STATE = {
  ok: ["passed", "good"], ready: ["written, not checked", "amber"], missing: ["not written yet", "amber"],
  stale: ["brief changed", "amber"], failed: ["failed: fallback used", "bad"], blocked: ["blocked: fallback used", "bad"],
  unchecked: ["not checked", "amber"], pending: ["not written yet", "amber"], budget: ["over the cost budget: fallback used", "amber"], fallback: ["keywords scene (your choice)", ""],
};

async function loadScenes() {
  const r = await apiGet("/api/projects/" + enc(state.current) + "/scenes");
  state.scenes = r && !r.error ? r : { rows: [], error: r && r.error };
}

async function setScenesSource(src) {
  const r = await apiPost("/api/projects/" + enc(state.current) + "/config", { config: { scenes_source: src } });
  if (r.error) { toast(r.error); return; }
  state.scenes = null;
  if (state.detail && state.detail.config) state.detail.config.scenes_source = src;
  renderTab();
}

function sceneUrl(rel) { return "/api/projects/" + enc(state.current) + "/file/" + rel.split("/").map(enc).join("/"); }

function renderScenes(c) {
  if (!state.scenes) {
    c.innerHTML = '<p class="muted">Loading scenes…</p>';
    if (!state.scenesLoading) {
      state.scenesLoading = true;
      loadScenes().then(() => { state.scenesLoading = false; if (state.tab === "scenes") renderTab(); });
    }
    return;
  }
  const sc = state.scenes, rows = sc.rows || [];
  const todo = rows.filter((r) => r.state === "missing" || r.state === "stale" || r.state === "failed" || r.state === "blocked").length;
  const okN = rows.filter((r) => r.state === "ok").length;
  const openNotes = rows.reduce((n, r) => n + (r.notes || []).filter((x) => x.state === "open").length, 0);
  const table = rows.length ? rows.map((r) => {
    const st = SCENE_STATE[r.state] || [r.state, ""];
    const thumbs = (r.frames || []).slice(0, 3).map((f) => '<a href="' + sceneUrl(f) + '" data-zoom="1"><img src="' + sceneUrl(f) + '" style="height:54px;border-radius:4px;margin-right:4px"></a>').join("");
    const btns = [];
    if (r.state === "failed" || r.state === "blocked" || r.state === "unchecked" || r.state === "ready" || r.state === "stale") btns.push('<button class="btn small" onclick="sceneAction(\'' + esc(r.id) + '\',\'retry\')">Check again</button>');
    if (!r.exists) btns.push('<button class="btn small primary" title="Film pack for just this scene: paste it into the chat you set up (say design) to get this scene written" onclick="copyFilmPack(\'' + esc(r.id) + '\', \'auto\', true)">Copy prompt for this scene</button>');
    if (r.state === "fallback") btns.push('<button class="btn small" onclick="sceneAction(\'' + esc(r.id) + '\',\'unfallback\')">Use the scene</button>');
    else btns.push('<button class="btn small ghost" onclick="sceneAction(\'' + esc(r.id) + '\',\'fallback\')">Use keywords instead</button>');
    if (sc.has_timeline && r.exists) btns.push('<button class="btn small ghost" title="Render a few stills of this scene on the real footage and assemble one contact sheet for the chat" onclick="makeSheets(\'' + esc(r.id) + '\')">Contact sheet</button>');
    if (r.exists) btns.push('<button class="btn small ghost" title="Film pack with this scene\'s current code, for a tweak" onclick="copyFilmPack(\'' + esc(r.id) + '\')">Copy current state</button>');
    if (r.exists && r.versions) btns.push('<button class="btn small ghost" title="Earlier versions of this scene: compare and go back" onclick="showVersions(\'' + esc(r.id) + '\')">Versions (' + r.versions + ')</button>');
    if (r.exists) btns.push('<button class="btn small ghost" title="Move the scene file away so the next prompt writes it again" onclick="sceneAction(\'' + esc(r.id) + '\',\'discard\')">Write again</button>');
    return '<div class="card" style="margin-bottom:8px">' +
      '<div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap"><div><b class="pv-seek" data-seek="' + esc(r.id) + '" title="Show this scene in the preview">' + esc(r.id) + '</b> ' +
        '<span class="badge ' + st[1] + '">' + esc(st[0]) + '</span> ' +
        (r.composition ? '<span class="badge">' + esc(r.composition) + '</span> ' : "") +
        (r.cost ? '<span class="badge">cost ' + esc(r.cost) + '</span> ' : "") +
        (r.seconds ? '<span class="badge">' + r.seconds + ' s</span>' : "") + '</div>' +
        '<div class="badges">' + btns.join(" ") + '</div></div>' +
      '<div style="margin:6px 0">' + esc(r.brief) + '</div>' +
      (r.message ? '<div class="muted" style="font-size:12px">' + esc(r.message) + '</div>' : "") +
      (r.warnings && r.warnings.length ? '<div class="muted" style="font-size:12px">note: ' + esc(r.warnings.join(" · ")) + '</div>' : "") +
      (thumbs ? '<div style="margin-top:6px">' + thumbs + '</div>' : "") +
      notesBlock(r) +
      (r.sheet ? '<div style="margin-top:6px"><a href="' + sceneUrl(r.sheet.file) + '" data-zoom="1" title="Look at the contact sheet (click to enlarge)"><img src="' + sceneUrl(r.sheet.file) + '?t=' + encodeURIComponent(r.sheet.made) + '" style="max-width:100%;max-height:150px;border-radius:4px;border:1px solid var(--line, #333)"></a>' +
        '<div class="muted" style="font-size:12px">Contact sheet made ' + esc(r.sheet.made) + (r.sheet.stale ? ' · <b>may be out of date</b> (the timeline or the scene changed since)' : '') + '</div></div>' : "") + '</div>';
  }).join("") : '<div class="card"><p class="muted" style="margin:0">No segment has a <code>motion</code> brief yet. Ask Claude for the script with the movie prompt (it now includes a graphics section) and paste it on the Script tab, or add three test briefs with the button below.</p></div>';


  const rangeSheets = (sc.sheet_range || []).map((f) => '<a href="' + sceneUrl(f) + '" data-zoom="1"><img src="' + sceneUrl(f) + '" style="max-width:100%;max-height:170px;border-radius:4px;margin:4px 6px 0 0"></a>').join("");
  const madeN = rows.filter((r) => r.sheet).length;
  const reviewCard =
    '<div class="section"><h3>Contact sheets: let the chat look at the result</h3><div class="card">' +
      '<p style="margin-top:0">Renders 4 to 6 small stills of every scene on the <b>real footage</b> (start, the stressed words, the end, plus one 9:16 frame) and puts them on <b>one contact sheet per scene</b>, ' +
        'plus one overview sheet of the range. The next <b>Film pack</b> carries them; say <i>review</i> in the chat and it fixes only the scenes that fail the checklist, then you import the reply as usual. ' +
        'Unchanged scenes are not rendered again.</p>' +
      '<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">' +
        '<label>Range <input id="shRange" placeholder="whole film, or d_03-d_08, or 0-45 (seconds)" style="width:300px" value="' + esc(state.sheetRange || "") + '" oninput="state.sheetRange=this.value"></label>' +
        '<button class="btn primary" ' + (sc.has_timeline && rows.length ? "" : "disabled ") + 'onclick="makeSheets()">Contact sheets</button> ' +
        '<button class="btn ghost" ' + (sc.has_timeline && rows.length ? "" : "disabled ") + 'title="Ignore the cache and render everything in the range again" onclick="makeSheets(null, true)">Make again</button> ' +
        '<button class="btn small ghost" onclick="apiPost(\'/api/projects/' + enc(state.current) + '/open\', {sub: \'sheets/review\'})">📂 Open sheets folder</button>' +
      '</div>' +
      (sc.has_timeline ? "" : '<p class="muted" style="margin:8px 0 0">Run <b>Build timeline.json</b> first: the sheets are made from the timeline.</p>') +
      '<p class="muted" style="margin:8px 0 0;font-size:12px">' + madeN + ' scene sheet(s) made. The first run bundles Remotion and downloads a headless browser; later runs only render what changed. The 9:16 tile here is still a plain crop of the 16:9 picture; the stacked layout only shows in the real 9:16 render.</p>' +
      (rangeSheets ? '<div style="margin-top:6px">' + rangeSheets + '</div>' : '') +
    '</div></div>';

  const pl = sc.plan;
  const planCard = (pl && pl.rows && pl.rows.length) ?
    '<div class="section"><h3>Storyboard from the chat ' + (pl.approved ? '<span class="badge good">approved</span>' : '<span class="badge amber">waiting for you</span>') + '</h3><div class="card">' +
      '<p style="margin-top:0">One line per scene: composition, what appears, what moves. Edit any line, then <b>Approve</b>. The next Film pack includes the approved plan and the chat writes the scenes to follow it.</p>' +
      pl.rows.map((x, i) => '<div style="display:flex;gap:8px;align-items:flex-start;margin-bottom:6px"><b style="min-width:70px;padding-top:6px">' + esc(x.id) + '</b>' +
        '<textarea class="planline" data-id="' + esc(x.id) + '" style="min-height:48px;flex:1">' + esc(x.text) + '</textarea></div>').join("") +
      '<button class="btn primary" onclick="savePlan(true)">Approve plan</button> <button class="btn" onclick="savePlan(false)">Save edits (not approved)</button> ' +
      '<button class="btn ghost" onclick="clearPlan()">Discard plan</button>' +
    '</div></div>' : '';

  const view = state.scenesView || "list";
  const sub =
    '<div class="subnav">' +
      '<button class="' + (view === "list" ? "active" : "") + '" onclick="setScenesView(\'list\')">Scenes <span class="count' + (openNotes ? " amber" : "") + '">' + rows.length + '</span></button>' +
      '<button class="' + (view === "chat" ? "active" : "") + '" onclick="setScenesView(\'chat\')">Chat session' + (todo ? ' <span class="count amber">' + todo + ' to do</span>' : "") + '</button>' +
      '<button class="' + (view === "review" ? "active" : "") + '" onclick="setScenesView(\'review\')">Contact sheets' + (madeN ? ' <span class="count">' + madeN + '</span>' : "") + '</button>' +
    '</div>';

  const strip =
    '<div class="stat-strip">' +
      '<div class="stat"><b>' + rows.length + '</b><span>scenes with a brief</span></div>' +
      '<div class="stat good"><b>' + okN + '</b><span>passed the check</span></div>' +
      '<div class="stat ' + (todo ? "warn" : "") + '"><b>' + todo + '</b><span>to write or fix</span></div>' +
      '<div class="stat ' + (openNotes ? "warn" : "") + '"><b>' + openNotes + '</b><span>open feedback</span></div>' +
    '</div>';

  const si = sc.source_info || {};
  const srcSwitch = si.both ?
    '<div class="run-bar" title="This project has a YouTube film and TikTok parts. The list, the checks and the prompts below work on the one you pick (the same switch as the live preview).">' +
      '<b>Scenes of</b> ' +
      '<button class="btn small ' + (si.source === "youtube" ? "primary" : "ghost") + '" onclick="setScenesSource(\'youtube\')">YouTube</button>' +
      '<button class="btn small ' + (si.source === "tiktok" ? "primary" : "ghost") + '" onclick="setScenesSource(\'tiktok\')">TikTok</button>' +
      '<span class="grow muted">Showing the ' + (si.source === "tiktok" ? "TikTok clips" : "YouTube segments") + '.</span></div>' : "";
  const listView =
    srcSwitch + strip +
    '<div class="run-bar">' +
      '<button class="btn primary" onclick="startJob(\'scenes\', {}, \'Check scenes\')" title="Safety check and test render of every changed scene">Check scenes</button>' +
      '<button class="btn" onclick="startJob(\'preview\', {}, \'Preview scenes\')" title="Open Remotion Studio to look at one scene at a time">Open in Remotion Studio</button>' +
      (openNotes ? '<button class="btn" title="A film pack with your open feedback, the code and sheets of those scenes. Say revise in the chat." onclick="copyFilmPack()">Send feedback to the chat (' + openNotes + ')</button>' : '') +
      '<span class="grow">Theme: ' + (sc.has_theme ? '<b>' + esc(sc.theme || "unnamed") + '</b>' : 'none yet (default look)') + '</span>' +
      '<button class="btn small" onclick="openThemeEditor()">Edit theme' + ((sc.theme_history || []).length ? ' / restore' : '') + '</button>' +
    '</div>' +
    table +
    '<details class="fold" style="margin-top:16px"><summary>More <span class="hint">test tools</span></summary><div class="fold-body">' +
      '<button class="btn small ghost" onclick="demoBriefs()">Add demo briefs (test project)</button>' +
    '</div></details>';

  const chatView =
    '<div class="flow">' +
      '<div class="flow-step"><div><h4>Teach the chat <span class="muted" style="font-weight:400">· once per chat or Claude Project</span></h4>' +
        '<p>The <b>manual</b> holds the rules, the kit, the style guide and how to answer. Load it first; a new chat needs it again.</p>' +
        '<button class="btn" onclick="showManualPack()">Manual pack</button></div></div>' +
      '<div class="flow-step"><div><h4>Send the film pack <span class="muted" style="font-weight:400">· each film or round</span></h4>' +
        '<p>Upload it and say what you want: <b>design</b>, <b>tweak scene d_04: …</b>, <b>revise</b> (acts on your feedback) or <b>review</b> (with the contact sheets).</p>' +
        '<div class="badges" style="align-items:center">' +
          '<button class="btn primary" onclick="copyFilmPack()">Film pack</button>' +
          '<button class="btn ghost" onclick="copyFilmPack(null, \'all\')" title="Also include the code of every scene that exists">With all scene code</button>' +
          '<label class="chk" style="margin:0 0 0 6px" title="Design mode first returns a storyboard (one line per scene) that you edit and approve before any scene code is written"><input type="checkbox" id="scPlanGate"' + (state.planGate ? " checked" : "") + ' onchange="state.planGate=this.checked"> Plan first (storyboard)</label>' +
        '</div><div id="scPackShow"></div>' +
        (planCard ? '<div style="margin-top:12px">' + planCard + '</div>' : '') +
      '</div></div>' +
      '<div class="flow-step"><div><h4>Bring the reply back</h4>' +
        '<p>Paste the whole reply (it starts with <b>=== RECAP-REPLY ===</b>) or drop the saved file. Only new or changed scenes are applied, so you can paste a second reply later.</p>' +
        '<textarea id="scReply" style="min-height:90px" oninput="state.replyDraft=this.value" placeholder="Paste the chat\'s reply here. The old format (one ```tsx block per scene) still works.">' + esc(state.replyDraft || "") + '</textarea>' +
        '<div class="dropzone" id="scDrop" ondragover="event.preventDefault();this.classList.add(\'over\')" ondragleave="this.classList.remove(\'over\')" ondrop="dropScenes(event)" onclick="$(\'scFiles\').click()">' +
          'Or drop files here (or click): a saved reply .txt, scene .tsx files, or a .zip' +
          '<input type="file" id="scFiles" multiple accept=".txt,.md,.tsx,.zip" style="display:none" onclick="event.stopPropagation()" onchange="addScenePicks(this.files)">' +
        '</div>' +
        '<div id="scPending" class="muted" style="font-size:12px;margin-top:4px"></div>' +
        '<button class="btn primary" style="margin-top:8px" onclick="importScenes()">Import scenes and check them</button>' +
        (sc.has_timeline ? "" : '<p class="muted" style="margin:8px 0 0">There is no timeline.json yet, so scenes can only be saved now; run <b>Build timeline.json</b> (Run steps) to check them.</p>') +
      '</div></div>' +
    '</div>' +
    '<details class="fold" style="margin-top:16px"><summary>Alternative: one-off scene prompt <span class="hint">' + rows.length + ' brief(s) · ' + okN + ' passed · ' + todo + ' to write or fix</span></summary><div class="fold-body">' +
      '<label class="chk" style="margin-top:0"><input type="checkbox" id="scForce"> Also rewrite scenes that are already done</label>' +
      '<div class="badges" style="margin-top:10px"><button class="btn primary" onclick="copyScenePrompt()">Copy scene prompt for Claude</button>' +
      (sc.has_fix_prompt ? '<button class="btn" onclick="copyFixPrompt()">Copy fix prompt (failed scenes)</button>' : "") + '</div>' +
      '<div id="scPromptShow"></div>' +
    '</div></details>' +
    '<details class="fold"><summary>How custom scenes work</summary><div class="fold-body">' +
      '<ol style="margin:0;padding-left:18px;line-height:1.7">' +
        '<li><b>Script</b> (Script tab): Claude adds a short <code>motion</code> brief to the segments that deserve a designed graphic, and a <code>theme</code> for the film.</li>' +
        '<li><b>Chat session</b> (here): teach the chat once, send a film pack, paste the one-block reply back. The scenes are saved, safety-checked and test-rendered.</li>' +
        '<li>A scene that fails is replaced by the keywords scene, so the video never stops. Copy the fix prompt for Claude, paste the answer back, check again.</li>' +
      '</ol>' +
      '<p class="muted" style="margin:10px 0 0">' + (sc.has_proposed_theme ? 'Claude proposed another theme: see theme.proposed.json (your theme.json was kept). ' : '') +
        'Custom scenes appear in the Remotion render only (Premiere / VideoPad / ffmpeg exports show their normal placeholder).</p>' +
    '</div></details>';

  c.innerHTML = sub + (view === "chat" ? chatView : view === "review" ? reviewCard : listView);
  renderPending();
}

function setScenesView(v) {
  state.scenesView = v;
  renderTab();
}

/* revision loop (extra): feedback notes on a scene, version history, diff, restore */
function notesBlock(r) {
  const notes = r.notes || [];
  const list = notes.map((n) => {
    const addressed = n.state === "addressed";
    const btns = addressed
      ? '<button class="btn small" onclick="setNote(' + n.n + ',\'done\')">Done</button> <button class="btn small ghost" onclick="setNote(' + n.n + ',\'open\')">Reopen</button>'
      : '<button class="btn small ghost" title="Not needed any more" onclick="setNote(' + n.n + ',\'dismissed\')">Drop</button>';
    return '<div style="display:flex;gap:8px;align-items:center;justify-content:space-between;margin:3px 0">' +
      '<div style="font-size:13px">' + (addressed ? '<span class="badge amber">applied: look at it</span> ' : '<span class="badge">open</span> ') + esc(n.text) + '</div>' +
      '<div class="badges" style="white-space:nowrap">' + btns + '</div></div>';
  }).join("");
  return '<div style="margin-top:8px;border-top:1px solid var(--line, #333);padding-top:6px">' + list +
    '<div style="display:flex;gap:6px;margin-top:4px"><input id="note_' + esc(r.id) + '" style="flex:1" placeholder="What should change in ' + esc(r.id) + '? (e.g. slower, number to the left, less text)" ' +
    'onkeydown="if(event.key===\'Enter\')addNote(\'' + esc(r.id) + '\')">' +
    '<button class="btn small" onclick="addNote(\'' + esc(r.id) + '\')">Add feedback</button></div></div>';
}

async function addNote(id) {
  const box = $("note_" + id);
  const text = box ? box.value.trim() : "";
  if (!text) { toast("Write what should change first."); return; }
  const r = await apiPost("/api/projects/" + enc(state.current) + "/scenes/notes", { add: { id, text } });
  if (r.error) { toast(r.error); return; }
  toast("Feedback saved. Add more, then use Send feedback to the chat.");
  state.scenes = null; renderTab();
}

async function setNote(n, st) {
  const r = await apiPost("/api/projects/" + enc(state.current) + "/scenes/notes", { set: { n, state: st } });
  if (r.error) { toast(r.error); return; }
  state.scenes = null; renderTab();
}

async function showVersions(id) {
  const r = await apiPost("/api/projects/" + enc(state.current) + "/scenes/versions", { id, what: "list" });
  if (r.error) { toast(r.error); return; }
  const rows = (r.versions || []).map((v) => '<tr><td>' + (v.current ? '<b>current</b>' : esc(v.when)) + '</td><td>' + v.lines + ' lines</td><td>' +
    (v.current ? '' : '<button class="btn small" onclick="showDiff(\'' + esc(id) + '\',\'' + esc(v.id) + '\')">Compare</button> ' +
      '<button class="btn small ghost" onclick="restoreVersion(\'' + esc(id) + '\',\'' + esc(v.id) + '\')">Go back to this</button>') + '</td></tr>').join("");
  openModal('<h3 style="margin-top:0">Versions of ' + esc(id) + '</h3>' +
    '<p class="muted" style="font-size:12px">Every time the chat changes a scene, the old file is kept. Going back keeps the version you leave, so you can undo it.</p>' +
    '<table style="width:100%">' + rows + '</table><div id="verDiff"></div>' +
    '<div class="badges" style="margin-top:10px"><button class="btn small ghost" onclick="closeModal()">Close</button></div>');
}

async function showDiff(id, version) {
  const r = await apiPost("/api/projects/" + enc(state.current) + "/scenes/versions", { id, what: "diff", version });
  const box = $("verDiff");
  if (!box) return;
  if (r.error) { box.innerHTML = '<p class="muted">' + esc(r.error) + '</p>'; return; }
  box.innerHTML = r.same ? '<p class="muted">This version is identical to the current one.</p>' :
    '<p class="muted" style="font-size:12px">From that version to the current file: <b>+' + r.added + '</b> / <b>-' + r.removed + '</b> lines' + (r.truncated ? ' (first part only)' : '') + '</p>' +
    '<pre style="max-height:300px;overflow:auto;font-size:12px;background:rgba(0,0,0,.25);padding:8px;border-radius:4px">' +
    esc(r.diff).split("\n").map((l) => l.startsWith("+") && !l.startsWith("+++") ? '<span style="color:#6fcf97">' + l + '</span>' : l.startsWith("-") && !l.startsWith("---") ? '<span style="color:#eb5757">' + l + '</span>' : l).join("\n") + '</pre>';
}

async function restoreVersion(id, version) {
  if (!confirm("Go back to this version of " + id + "? The current file is kept in the history.")) return;
  const r = await apiPost("/api/projects/" + enc(state.current) + "/scenes/versions", { id, what: "restore", version });
  if (r.error) { toast(r.error); return; }
  toast(r.message || "restored");
  closeModal();
  state.scenes = null;
  startJob("scenes", {}, "Check scenes");
}

async function copyToClipboardOrShow(text, label) {
  try { await navigator.clipboard.writeText(text); toast(label + " copied ✓ (" + Math.round(text.length / 1000) + " KB)"); return; } catch (e) { /* fall through */ }
  const box = $("scPromptShow");
  if (box) box.innerHTML = '<p class="muted">The browser blocked copying. Select all and copy:</p><textarea readonly style="min-height:140px;font-family:monospace" onclick="this.select()">' + esc(text) + '</textarea>';
}

async function copyScenePrompt() {
  const force = !!($("scForce") && $("scForce").checked);
  const r = await apiPost("/api/projects/" + enc(state.current) + "/scenes/prompt", { force });
  if (r.error) { toast(r.error); return; }
  if (!r.count) {
    toast(r.skipped && r.skipped.length ? "Nothing to write: all " + r.skipped.length + " scene(s) are done. Tick 'Also rewrite' to redo them." : "No segment has a motion brief yet.");
    return;
  }
  await copyToClipboardOrShow(r.text, "Scene prompt for " + r.count + " scene(s)");
}

async function copyFixPrompt() {
  const r = await apiGet("/api/projects/" + enc(state.current) + "/scenes/fixprompt");
  if (!r || !r.text) { toast("There is no fix prompt: no scene failed."); return; }
  await copyToClipboardOrShow(r.text, "Fix prompt");
}

state.pendingFiles = state.pendingFiles || [];

function renderPending() {
  const el = $("scPending");
  if (el) el.textContent = state.pendingFiles.length ? "Ready to import: " + state.pendingFiles.map((f) => f.name).join(", ") : "";
}

function readFileEntry(f) {
  return new Promise((resolve) => {
    const rd = new FileReader();
    const isZip = /\.zip$/i.test(f.name);
    rd.onload = () => {
      if (isZip) resolve({ name: f.name, b64: String(rd.result).split(",")[1] || "" });
      else resolve({ name: f.name, text: String(rd.result) });
    };
    rd.onerror = () => resolve(null);
    if (isZip) rd.readAsDataURL(f); else rd.readAsText(f);
  });
}

async function addScenePicks(fileList) {
  const list = Array.from(fileList || []);
  for (const f of list) {
    if (!/\.(txt|md|tsx|zip)$/i.test(f.name)) { toast(f.name + ": only .txt, .md, .tsx and .zip files are used"); continue; }
    if (f.size > 8 * 1024 * 1024) { toast(f.name + " is too large"); continue; }
    const e = await readFileEntry(f);
    if (e) state.pendingFiles.push(e);
  }
  renderPending();
}

function dropScenes(ev) {
  ev.preventDefault();
  const dz = $("scDrop");
  if (dz) dz.classList.remove("over");
  addScenePicks(ev.dataTransfer ? ev.dataTransfer.files : []);
}

function showImportResult(r) {
  const li = (arr) => arr.map((m) => "<li>" + esc(m) + "</li>").join("");
  const notes = (r.skipped || []).map((x) => x[0] + ": " + x[1]).concat(r.warnings || []);
  let html = "<h2>" + (r.refused ? "Not imported" : (r.imported || []).length ? "Imported " + r.imported.length + " scene(s)" : (r.plan || []).length ? "Storyboard received" : "Nothing changed") + "</h2>";
  if (r.refused) html += '<p><b>' + esc(r.refused) + '</b></p><button class="btn small primary" onclick="showManualPack()">Open the manual pack</button> ';
  else html += "<ul>" + li(r.summary || []) + "</ul>";
  if (r.mode) html += '<p class="muted" style="font-size:12px">Mode: ' + esc(r.mode) + (r.kit ? " · kit " + r.kit : "") + "</p>";
  if (r.notes) html += '<p class="muted" style="font-size:12px;white-space:pre-wrap">Chat notes:\n' + esc(r.notes) + "</p>";
  if (r.continue_message) {
    html += '<p>The reply was cut off. Send this to the chat:</p><textarea readonly style="min-height:90px" onclick="this.select()">' + esc(r.continue_message) + '</textarea>' +
      '<button class="btn small" style="margin-top:6px" onclick="copyContinue()">Copy</button> ';
    state.continueMsg = r.continue_message;
  }
  if (notes.length) html += '<p class="muted" style="margin-bottom:2px">Notes</p><ul style="font-size:12px">' + li(notes) + "</ul>";
  html += '<p><button class="btn small primary" onclick="closeModal()">OK</button></p>';
  openModal(html);
}

async function copyContinue() {
  try { await navigator.clipboard.writeText(state.continueMsg || ""); toast("Message copied ✓"); } catch (e) { toast("Select the text and copy it."); }
}

async function importScenes() {
  const text = $("scReply").value;
  const files = state.pendingFiles || [];
  if (!text.trim() && !files.length) { toast("Paste the reply first, or drop the saved file."); return; }
  const r = await apiPost("/api/projects/" + enc(state.current) + "/scenes/import", { text, files });
  if (r.error) { toast(r.error); return; }
  state.pendingFiles = [];
  state.scenes = null;
  if (!r.refused) { const ta = $("scReply"); if (ta && (r.imported || []).length + (r.unchanged || []).length + (r.plan || []).length) ta.value = ""; }
  const n = (r.imported || []).length;
  showImportResult(r);
  if (n && r.has_timeline && !r.truncated) startJob("scenes", {}, "Check scenes"); else renderTab();
}

async function showManualPack() {
  const r = await apiPost("/api/projects/" + enc(state.current) + "/scenes/manual", {});
  if (r.error) { toast(r.error); return; }
  state.manualPack = r;
  openModal('<h2>Manual pack (kit version ' + r.version + ')</h2>' +
    '<p>Load this <b>once</b> into the chat. Then it knows the tool and you only send film packs.</p>' +
    '<ul style="line-height:1.6">' +
      '<li><b>Claude web:</b> create a <b>Project</b>. Paste <code>00_MANUAL.md</code> into the Project instructions and add <code>01</code> to <code>04</code> to the Project knowledge.</li>' +
      '<li><b>Google AI Studio:</b> paste <code>00_MANUAL.md</code> into System instructions; upload <code>01</code> to <code>04</code> in the first message.</li>' +
      '<li><b>Any other chat:</b> send <code>MANUAL_ALL.md</code> as the first message, once.</li></ul>' +
    '<p class="muted" style="font-size:12px">Files in <code>' + esc(r.rel) + '/</code>: ' + esc(r.files.join(", ")) + ' · ' + Math.round(r.bytes / 1000) + ' KB in total</p>' +
    '<div class="badges"><button class="btn small primary" onclick="copyManual(\'instructions\')">Copy instructions (00)</button> ' +
    '<button class="btn small" onclick="copyManual(\'all_text\')">Copy everything (MANUAL_ALL)</button> ' +
    '<button class="btn small ghost" onclick="apiPost(\'/api/projects/' + enc(state.current) + '/open\', {sub: \'manual_pack\'})">📂 Open folder</button> ' +
    '<button class="btn small ghost" onclick="closeModal()">Close</button></div>');
}

async function copyManual(which) {
  const r = state.manualPack;
  if (!r) return;
  try { await navigator.clipboard.writeText(r[which]); toast("Copied ✓ (" + Math.round(r[which].length / 1000) + " KB)"); }
  catch (e) { toast("The browser blocked copying: open the folder and use the file instead."); }
}

async function copyFilmPack(id, include, fresh) {
  const body = { include: include || "auto", ids: id ? [id] : [], plan_gate: !!state.planGate };
  const r = await apiPost("/api/projects/" + enc(state.current) + "/scenes/pack", body);
  if (r.error) { toast(r.error); return; }
  state.filmPack = r;
  const imgs = (r.images || []).length;
  const box = $("scPackShow");
  const html = '<div style="margin-top:10px" class="muted"><b>Film pack ready</b>: <code>' + esc(r.rel) + '/' + esc(r.file) + '</code> (' + Math.round(r.bytes / 1000) + ' KB, ' +
    r.count + ' scene(s), code of ' + (r.code_files || []).length + ')' + (imgs ? ' + ' + imgs + ' image(s)' : '') + '. ' +
    (id ? (fresh ? 'It holds only <b>' + esc(id) + '</b>: say <i>design</i> and the chat writes this scene. ' : 'It starts with <b>' + esc(id) + '</b>: say what to change. ') : 'Say <i>design</i>, <i>tweak …</i> or <i>review</i>. ') +
    '<button class="btn small" onclick="copyPackText()">Copy pack text</button> ' +
    '<button class="btn small ghost" onclick="apiPost(\'/api/projects/' + enc(state.current) + '/open\', {sub: \'film_pack\'})">📂 Open folder (upload the files)</button></div>';
  if (box) box.innerHTML = html; else toast("Film pack written to " + r.rel + "/");
  if (r.text) { try { await navigator.clipboard.writeText(r.text); toast("Film pack copied ✓ (" + Math.round(r.bytes / 1000) + " KB)"); } catch (e) { /* the button stays */ } }
  else toast("The pack is large: upload the file from the folder.");
}

async function makeSheets(only, force) {
  const flags = {};
  if (only) flags.only = only; else if (state.sheetRange && state.sheetRange.trim()) flags.range = state.sheetRange.trim();
  if (force) flags.force = true;
  await startJob("scenesheet", flags, "Contact sheets");
}

async function savePlan(approved) {
  const rows = Array.from(document.querySelectorAll(".planline")).map((t) => ({ id: t.dataset.id, text: t.value }));
  const r = await apiPost("/api/projects/" + enc(state.current) + "/scenes/plan", { rows, approved });
  if (r.error) { toast(r.error); return; }
  toast(approved ? "Plan approved ✓ The next film pack carries it." : "Plan saved (not approved yet).");
  state.scenes = null; renderTab();
}

async function clearPlan() {
  const r = await apiPost("/api/projects/" + enc(state.current) + "/scenes/plan", { clear: true });
  if (r.error) { toast(r.error); return; }
  toast("Plan discarded.");
  state.scenes = null; renderTab();
}

async function copyPackText() {
  const r = state.filmPack;
  if (!r || !r.text) { toast("Open the folder and upload FILM_PACK.md instead."); return; }
  try { await navigator.clipboard.writeText(r.text); toast("Film pack copied ✓"); } catch (e) { toast("The browser blocked copying: use the file in the folder."); }
}

async function sceneAction(id, what) {
  const r = await apiPost("/api/projects/" + enc(state.current) + "/scenes/action", { id, what });
  if (r.error) { toast(r.error); return; }
  toast(r.message || "done");
  state.scenes = null;
  if (what === "retry") { startJob("scenes", {}, "Check scenes"); return; }
  renderTab();
}

async function demoBriefs() {
  const r = await apiPost("/api/projects/" + enc(state.current) + "/scenes/demo", {});
  if (r.error) { toast(r.error); return; }
  toast(r.message);
  await loadDetail();
  state.scenes = null;
  renderTab();
}

// Remember and restore where the page was scrolled, so changing one row never throws you back to the top.
function saveScroll() {
  const c = $("tabContent");
  return { y: window.scrollY, top: c ? c.scrollTop : 0, parent: c && c.parentElement ? c.parentElement.scrollTop : 0 };
}
function restoreScroll(s) {
  if (!s) return;
  const go = () => {
    const c = $("tabContent");
    window.scrollTo(0, s.y);
    if (c) { c.scrollTop = s.top; if (c.parentElement) c.parentElement.scrollTop = s.parent; }
  };
  go(); setTimeout(go, 0); setTimeout(go, 150);
}


/* ---- R7: theme editor + restore ---- */
const THEME_COLOURS = [["bg", "Background"], ["bg2", "Background 2"], ["fg", "Text"], ["muted", "Muted text"], ["accent", "Accent"], ["accent2", "Accent 2"], ["good", "Good"], ["bad", "Bad"]];
function themeHex(v, d) { return /^#[0-9a-fA-F]{6}$/.test(v || "") ? v : d; }
function openThemeEditor() {
  const sc = state.scenes || {};
  const t = sc.theme_data || {}, pal = t.palette || {}, fonts = t.fonts || {};
  const hist = sc.theme_history || [];
  const cols = THEME_COLOURS.map(([k, label]) =>
    '<label class="th-col"><span>' + label + '</span><input type="color" id="thc_' + k + '" value="' + themeHex(pal[k], "#808080") + '" data-set="' + (pal[k] ? 1 : 0) + '" oninput="this.dataset.set=1"></label>').join("");
  const sel = (id, opts, cur) => '<select id="' + id + '"><option value="">(unchanged)</option>' + opts.map((o) => '<option' + (cur === o ? " selected" : "") + '>' + o + '</option>').join("") + '</select>';
  const histHtml = hist.length ? '<h4 style="margin:16px 0 6px">Earlier themes</h4><div class="th-hist">' + hist.map((h) =>
    '<div class="th-row"><span class="th-sw">' + ["bg", "accent", "accent2", "fg"].map((k) => '<i style="background:' + themeHex((h.palette || {})[k], "#444") + '"></i>').join("") + '</span>' +
    '<span class="grow"><b>' + esc(h.name) + '</b> <span class="muted">' + esc(new Date(h.saved * 1000).toLocaleString()) + '</span></span>' +
    '<button class="btn small" onclick="restoreTheme(\'' + esc(h.file) + '\')">Restore</button></div>').join("") + '</div>' :
    '<p class="muted" style="margin-top:14px">No earlier themes yet: every save or restore keeps the one it replaces.</p>';
  openModal('<h3 style="margin-top:0">Theme</h3>' +
    '<p class="muted" style="margin-top:0">Colours, fonts and energy for every scene. After saving, run <b>Check scenes</b> so the scenes are redrawn with it. Your edit is never replaced by a theme Claude sends later.</p>' +
    '<label>Name <input id="thName" value="' + esc(t.name || "") + '" maxlength="60"></label>' +
    '<div class="th-cols">' + cols + '</div>' +
    '<div class="grid2"><label>Heading font <input id="thFh" value="' + esc(fonts.heading || "") + '"></label><label>Body font <input id="thFb" value="' + esc(fonts.body || "") + '"></label></div>' +
    '<div class="grid2"><label>Energy ' + sel("thEnergy", ["calm", "punchy", "chaotic"], t.energy) + '</label></div>' +
    '<label>Film grain (0 to 1) <input id="thGrain" type="number" min="0" max="1" step="0.05" value="' + (typeof t.grain === "number" ? t.grain : "") + '" placeholder="(unchanged)"></label>' +
    '<div class="run-bar" style="margin-top:14px"><button class="btn primary" onclick="saveTheme()">Save theme</button><button class="btn ghost" onclick="closeModal()">Close</button></div>' + histHtml);
}
async function saveTheme() {
  const theme = {};
  const nm = $("thName").value.trim(); if (nm) theme.name = nm;
  const palette = {};
  THEME_COLOURS.forEach(([k]) => { const e = $("thc_" + k); if (e && e.dataset.set === "1") palette[k] = e.value; });
  if (Object.keys(palette).length) theme.palette = palette;
  const fonts = {};
  if ($("thFh").value.trim()) fonts.heading = $("thFh").value.trim();
  if ($("thFb").value.trim()) fonts.body = $("thFb").value.trim();
  if (Object.keys(fonts).length) theme.fonts = fonts;
  if ($("thEnergy").value) theme.energy = $("thEnergy").value;
  if ($("thGrain").value !== "") theme.grain = parseFloat($("thGrain").value);
  const r = await apiPost("/api/projects/" + enc(state.current) + "/theme", { action: "save", theme });
  if (r.error) { toast(r.error); return; }
  toast(r.message || "Theme saved");
  state.scenes = null; await loadScenes(); if (state.tab === "scenes") renderTab(); openThemeEditor();
}
async function restoreTheme(file) {
  const r = await apiPost("/api/projects/" + enc(state.current) + "/theme", { action: "restore", file });
  if (r.error) { toast(r.error); return; }
  toast(r.message || "Theme restored");
  state.scenes = null; await loadScenes(); if (state.tab === "scenes") renderTab(); openThemeEditor();
}

/* ------------------------------------------------------------------ */
/* footage (collect + upload)                                          */
/* ------------------------------------------------------------------ */
async function loadMissing() {
  const m = await apiGet("/api/projects/" + enc(state.current) + "/missing");
  state.missing = Array.isArray(m) ? m : [];
  if (m && m.error) state.missing = [{ id: "error", missing: true, why: m.error }];
}

function searchLinks(queries) {
  const kinds = [
    "https://www.youtube.com/results?search_query=",
    "https://x.com/search?f=video&q=",
    "https://www.google.com/search?tbm=isch&q=",
  ];
  return (queries || []).slice(0, 3).map((q, i) =>
    '<a href="' + kinds[i] + encodeURIComponent(q) + '" target="_blank" rel="noopener">' + esc(q) + '</a>').join("");
}

// POST a file with a live percentage (fetch cannot report upload progress)
function xhrUpload(url, file, label) {
  return new Promise((resolve) => {
    const x = new XMLHttpRequest();
    x.open("POST", url);
    x.upload.onprogress = (e) => {
      if (!e.lengthComputable) return;
      toast(e.loaded >= e.total ? label + " - processing…" : label + "  " + Math.round(e.loaded / e.total * 100) + "%");
    };
    x.onload = () => { try { resolve(JSON.parse(x.responseText)); } catch (err) { resolve({ error: "Unexpected reply from the Studio." }); } };
    x.onerror = () => resolve({ error: "Upload failed (lost connection to the Studio)." });
    x.send(file);
  });
}

async function uploadFile(folder, file, id) {
  folder = folder || "footage";
  const url = "/api/projects/" + enc(state.current) + "/upload?folder=" + enc(folder) +
    "&name=" + enc(file.name) + (id ? "&id=" + enc(id) : "");
  const j = await xhrUpload(url, file, "Uploading " + file.name);
  if (j.error) { toast(j.error); return; }
  if (id) {
    if (j.ok) toast("Attached to shot " + id + " ✓");
    else {
      const why = ((j.stderr || "") + "\n" + (j.stdout || "")).split("\n").map((x) => x.trim()).filter(Boolean).pop();
      toast("Attach failed" + (why ? ": " + why : ""));
    }
    await loadMissing();
  } else {
    toast("Uploaded ✓");
    await loadDetail();
  }
  renderTab();
}

function uploadFileInput(input, folder, id) {
  const files = Array.from(input.files || []);
  input.value = "";
  if (!files.length) return;
  if (files.length === 1 || id) uploadFile(folder, files[0], id);
  else uploadMany(folder, files);
}

// several files at once (e.g. all episodes of a season): sent one after another, with progress
async function uploadMany(folder, files, quiet) {
  files.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
  let ok = 0;
  for (let i = 0; i < files.length; i++) {
    const url = "/api/projects/" + enc(state.current) + "/upload?folder=" + enc(folder) + "&name=" + enc(files[i].name);
    const j = await xhrUpload(url, files[i], "Uploading " + (i + 1) + " of " + files.length + ": " + files[i].name);
    if (j.error) { toast(files[i].name + ": " + j.error); continue; }
    ok++;
  }
  if (!quiet) toast("Uploaded " + ok + " of " + files.length + " ✓");
  await loadDetail();
  renderTab();
  return ok;
}

/* ---- drag and drop (Footage tab) ---- */
const DROP_VIDEO = /\.(mp4|mkv|mov|avi|webm|m4v|ts|m2ts|mpg|mpeg|wmv|flv)$/i;
const DROP_IMAGE = /\.(png|jpe?g|webp|gif|bmp)$/i;
const DROP_AUDIO = /\.(mp3|wav|m4a|aac|ogg|flac|opus)$/i;

function dzOver(ev) { ev.preventDefault(); if (ev.currentTarget && ev.currentTarget.classList) ev.currentTarget.classList.add("over"); }
function dzLeave(ev) { if (ev.currentTarget && ev.currentTarget.classList) ev.currentTarget.classList.remove("over"); }

// the files of a drop (read synchronously: the browser empties the list after the first await); folders are refused
function droppedFiles(ev) {
  ev.preventDefault();
  if (ev.currentTarget && ev.currentTarget.classList) ev.currentTarget.classList.remove("over");
  const out = []; let folders = 0;
  const items = ev.dataTransfer && ev.dataTransfer.items;
  if (items && items.length && items[0].webkitGetAsEntry) {
    for (const it of Array.from(items)) {
      if (it.kind !== "file") continue;
      const ent = it.webkitGetAsEntry();
      if (ent && ent.isDirectory) { folders++; continue; }
      const f = it.getAsFile();
      if (f) out.push(f);
    }
  } else if (ev.dataTransfer) out.push(...Array.from(ev.dataTransfer.files || []));
  if (folders) toast("Folders can't be dropped - open the folder and select the files inside.");
  return out;
}

// a video / image dropped on one missing shot: it becomes that shot's footage
async function dropShot(ev, id) {
  const files = droppedFiles(ev);
  if (!files.length) return;
  if (!DROP_VIDEO.test(files[0].name) && !DROP_IMAGE.test(files[0].name)) { toast(files[0].name + " is not a video or image."); return; }
  await uploadFile(null, files[0], id);
  if (files.length > 1) toast("Attached " + files[0].name + " to " + id + " - the other " + (files.length - 1) + " dropped file(s) were ignored (one file per shot).");
}

// files sorted by type into footage/, images/, music/ ("auto"), or all into one folder ("root" = the film itself)
async function uploadRouted(files, folder) {
  if (!files.length) return;
  if (folder !== "auto") { await uploadMany(folder, files); return; }
  const g = { footage: [], images: [], music: [] }; const skipped = [];
  files.forEach((f) => {
    if (DROP_VIDEO.test(f.name)) g.footage.push(f);
    else if (DROP_IMAGE.test(f.name)) g.images.push(f);
    else if (DROP_AUDIO.test(f.name)) g.music.push(f);
    else skipped.push(f.name);
  });
  let ok = 0, all = 0;
  for (const k of ["footage", "images", "music"]) {
    if (!g[k].length) continue;
    all += g[k].length;
    ok += await uploadMany(k, g[k], true);
  }
  toast("Uploaded " + ok + " of " + all + " ✓" + (skipped.length ? "  (skipped, not video / image / audio: " + skipped.join(", ") + ")" : ""));
}
function dropFiles(ev, folder) { const files = droppedFiles(ev); if (files.length) uploadRouted(files, folder); }
function pickFiles(input, folder) { const files = Array.from(input.files || []); input.value = ""; uploadRouted(files, folder); }

// a file dropped anywhere else must not make the browser leave the Studio (it would lose the running console)
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => e.preventDefault());

async function downloadShot(id) {
  const urlEl = document.querySelector('[data-shot-url="' + id + '"]');
  const rngEl = document.querySelector('[data-shot-range="' + id + '"]');
  const url = urlEl ? urlEl.value.trim() : "";
  if (!url) { toast("Paste a URL first."); return; }
  const res = await apiPost("/api/projects/" + enc(state.current) + "/download",
    { id, url, range: rngEl ? rngEl.value.trim() : "" });
  if (res.error) { toast(res.error); return; }
  activeJob = res.job;
  openConsole("Download " + id);
  pollJob();
}

async function skipShot(id) {
  const res = await apiPost("/api/projects/" + enc(state.current) + "/skip", { id });
  if (res.error) { toast(res.error); return; }
  activeJob = res.job;
  openConsole("Skip " + id);
  pollJob();
}

function mediaItem(name, kind, url) {
  let inner;
  if (kind === "image") inner = '<img class="thumb" src="' + url + '" loading="lazy">';
  else if (kind === "video") inner = '<div class="thumb" style="display:grid;place-items:center">🎞️</div>';
  else if (kind === "audio") inner = '<div class="thumb" style="display:grid;place-items:center">🎵</div>';
  else inner = '<div class="thumb" style="display:grid;place-items:center">📄</div>';
  return '<div class="media-item" onclick="previewModal(\'' + url + '\',\'' + kind + '\')">' + inner +
    '<div class="mname" title="' + esc(name) + '">' + esc(name) + '</div></div>';
}

function episodesSection(d) {
  const eps = (d.files.footage || []).filter((f) => f.kind === "video");
  return '<div class="section"><h3>Episodes</h3>' +
    '<div class="card">' +
      '<p class="muted" style="margin-top:0">Select <b>all the episodes at once</b> (Ctrl+A in the file picker). ' +
      'They are saved in footage/. For a whole season, <b>📂 Open folder</b> and drag them into <code>footage</code> is faster. ' +
      'Then go to <b>Run steps → Extract subtitles</b>: it does every episode in one go.</p>' +
      '<label class="btn primary small" style="display:inline-block">⬆ Upload episodes (many at once)' +
        '<input type="file" multiple accept="video/*,.mkv,.ts,.m2ts" style="display:none" onchange="uploadFileInput(this,\'footage\')"></label>' +
      '<div class="muted" style="margin-top:10px"><b>' + eps.length + '</b> episode file(s) in footage/' +
        (eps.length ? ': ' + eps.map((f) => esc(f.name)).join(", ") : "") + '</div>' +
    '</div></div>';
}

function folderSection(title, folder, files, allowUpload) {
  const items = (files || []).map((f) =>
    mediaItem(f.name, f.kind, fileUrl(folder + "/" + f.name))).join("");
  return '<div class="section"><h3>' + title + '</h3>' +
    (allowUpload ? '<label class="btn small" style="margin-bottom:8px;display:inline-block">⬆ Upload ' +
      '<input type="file" multiple style="display:none" onchange="uploadFileInput(this,\'' + folder + '\')"></label>' : "") +
    '<div class="media-grid">' + (items || '<div class="muted">empty</div>') + '</div></div>';
}

let comicShown = 24;
async function renderComic(c) {
  const d = state.detail;
  let meta = null;
  try {
    const r = await fetch(fileUrl("pages/panels.json") + "?t=" + Date.now());
    if (r.ok) meta = await r.json();
  } catch (e) { meta = null; }
  const pages = (meta && meta.pages) || [];
  const npan = pages.reduce((a, p) => a + (p.panels || []).length, 0);
  const comicFiles = (d.root_media || []).filter((f) => /\.(cbz|cbr|cb7|zip|rar|7z|pdf|epub)$/i.test(f.name));
  const review = (d.files.comic_review || []);
  const pdfs = review.filter((f) => /\.pdf$/i.test(f.name));
  const imgs = review.filter((f) => f.kind === "image");
  const shown = imgs.slice(0, comicShown);
  c.innerHTML =
    '<div class="section"><h3>1 · The comic file</h3><div class="card">' +
      '<p class="muted" style="margin-top:0">Upload a <b>.cbz</b>, <b>.cbr</b> or <b>.pdf</b> (or a .zip of page images). ' +
      'You can also just drop the file into the project folder. Then run <b>Import comic / manga</b>.</p>' +
      '<label class="btn small" style="margin-bottom:8px;display:inline-block">⬆ Upload comic' +
        '<input type="file" accept=".cbz,.cbr,.cb7,.zip,.rar,.7z,.pdf,.epub" style="display:none" onchange="uploadFileInput(this,\'root\')"></label> ' +
      '<button class="btn primary small" onclick="runStep(\'comic\')">▶ Import comic / manga</button> ' +
      '<button class="btn ghost small" onclick="apiPost(\'/api/projects/' + enc(state.current) + '/open\')">📂 Open folder</button>' +
      '<div class="media-grid" style="margin-top:8px">' +
        (comicFiles.map((f) => mediaItem(f.name, f.kind, fileUrl(f.name))).join("") || '<div class="muted">no comic file in the project folder yet</div>') +
      '</div></div></div>' +
    '<div class="section"><h3>2 · Imported: ' + pages.length + ' page(s), ' + npan + ' panel(s) ' +
      (meta ? '<span class="badge">' + (meta.reading === "rtl" ? "right-to-left" : "left-to-right") + '</span>' : "") + '</h3>' +
      (pdfs.length
        ? '<div class="card"><p class="muted" style="margin-top:0">Give <b>one PDF per message</b> to Claude together with the prompt (Script tab → prompt). ' +
          'Panel numbers in these PDFs are what <code>segments.json</code> points at.</p>' +
          pdfs.map((f) => '<a class="btn small" style="margin:0 6px 6px 0" href="' + fileUrl("comic_review/" + f.name) + '" download>⬇ ' + esc(f.name) + ' (' + (f.size / 1e6).toFixed(1) + ' MB)</a>').join("") + '</div>'
        : '<div class="card muted">Nothing imported yet.</div>') +
      (shown.length
        ? '<div class="media-grid" style="margin-top:10px">' + shown.map((f) => mediaItem(f.name, f.kind, fileUrl("comic_review/" + f.name))).join("") + '</div>' +
          (imgs.length > shown.length ? '<p><button class="btn small" onclick="comicShown+=48;renderTab()">Show more (' + (imgs.length - shown.length) + ' left)</button></p>' : "") +
          '<p class="muted">Wrong split on a page? Edit <code>pages/panels.json</code> (pixel boxes, reading order) and run the import again <i>without</i> Force.</p>'
        : "") +
    '</div>' +
    folderSection("Music", "music", d.files.music, true);
}

async function renderFootage(c) {
  await loadMissing();
  const d = state.detail;
  const missing = state.missing.filter((m) => m.missing);
  const shotHtml = missing.length
    ? missing.map((m) => {
        const st = m.status === "skipped" ? '<span class="badge amber">skipped</span>'
                 : m.status === "done" ? '<span class="badge good">done</span>' : "";
        return '<div class="shot">' +
          '<div class="seg-head"><span class="seg-id" data-seek="' + esc(m.id) + '" title="Show this segment in the preview">' + esc(m.id) + '</span>' + st + '</div>' +
          (m.description ? '<div class="desc">' + esc(m.description) + '</div>' : "") +
          (m.narration ? '<div class="muted">' + esc(m.narration) + '</div>' : "") +
          (m.queries && m.queries.length ? '<div class="queries">' + searchLinks(m.queries) + '</div>' : "") +
          (m.fallback ? '<div class="muted">Fallback: ' + esc(m.fallback) + '</div>' : "") +
          '<div class="row" style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap">' +
            '<input data-shot-url="' + esc(m.id) + '" placeholder="https://…  (with optional range)" style="flex:1;min-width:200px">' +
            '<input data-shot-range="' + esc(m.id) + '" placeholder="1:42-1:51" style="width:110px">' +
            '<button class="btn primary small" onclick="downloadShot(\'' + esc(m.id) + '\')">Download</button>' +
            '<button class="btn small" onclick="skipShot(\'' + esc(m.id) + '\')">Skip</button>' +
            '</div>' +
          '<label class="dropzone compact" title="Drop a video or image here, or click to choose one" ondragover="dzOver(event)" ondragleave="dzLeave(event)" ondrop="dropShot(event,\'' + esc(m.id) + '\')">' +
            '⬇ Drop a video or image here for <b>' + esc(m.id) + '</b> (or click to choose a file)' +
            '<input type="file" accept="video/*,image/*,.mkv,.ts,.m2ts" style="display:none" onchange="uploadFileInput(this,null,\'' + esc(m.id) + '\')">' +
          '</label>' +
        '</div>';
      }).join("")
    : '<div class="card">All segments have footage. 🎉</div>';

  c.innerHTML =
    '<div class="section"><h3>Add files</h3>' +
      '<label class="dropzone" ondragover="dzOver(event)" ondragleave="dzLeave(event)" ondrop="dropFiles(event,\'auto\')" style="display:block">' +
        '⬇ Drop videos, images or music here (many at once) - they are sorted into footage / images / music, or click to choose' +
        '<input type="file" multiple accept="video/*,image/*,audio/*,.mkv,.ts,.m2ts" style="display:none" onchange="pickFiles(this,\'auto\')">' +
      '</label></div>' +
    '<div class="section"><h3>Missing shots (' + missing.length + ')</h3>' + shotHtml + '</div>' +
    (d.project.module === "show_recap" ? episodesSection(d) : "") +
    folderSection("Footage", "footage", d.files.footage, true) +
    folderSection("Images", "images", d.files.images, true) +
    folderSection("Music", "music", d.files.music, true) +
    '<div class="section"><h3>' + (isRecap() ? "The film / episode (project root)" : "Project root media") + '</h3>' +
      (isRecap() ? '<p class="muted">Recaps: put the film here. "Extract subtitles" and single-film recaps look in this folder, ' +
        'not in Footage. Several episodes: see the Show recap guide.</p>' : "") +
      '<label class="dropzone compact" style="display:block;margin-bottom:8px" ondragover="dzOver(event)" ondragleave="dzLeave(event)" ondrop="dropFiles(event,\'root\')">⬇ Drop the film / video here (or click to choose)' +
        '<input type="file" multiple accept="video/*,.mkv,.ts,.m2ts" style="display:none" onchange="uploadFileInput(this,\'root\')"></label>' +
      '<div class="media-grid">' + ((d.root_media || []).map((f) => mediaItem(f.name, f.kind, fileUrl(f.name))).join("") ||
        '<div class="muted">empty</div>') + '</div></div>';
}

/* ------------------------------------------------------------------ */
/* F1: the Edit tab (edit.js) */
function renderEdit(c) {
  c.innerHTML = "";
  if (window.editMount) window.editMount(c);
}

/* Sound tab: the cues of this project (sound_cues.js, E2) above the shared sound library (sounds.js, E1). */
function renderSound(c) {
  c.innerHTML = '<div class="section" style="margin-bottom:12px"><p class="muted" style="margin:0"><b>Cues in this project</b> are the sound effects of this film. ' +
    '<b>Sounds</b> below is the library, shared by every project: import packs, trim sounds and copy the list for your LLM.</p></div>';
  if (window.soundsMount) window.soundsMount(c);        // builds the library box synchronously, then loads it
  if (window.soundCuesMount) window.soundCuesMount(c);  // inserts itself above the library
}

/* ------------------------------------------------------------------ */
/* characters: the rig-character card (rigchars.js) is the whole tab since D3; the old PNG cut-out library was removed. */
function renderCharacters(c) {
  c.innerHTML = '<div class="section"><h3>Characters</h3><p class="muted" style="margin:0">Characters are made in the rig HTML and imported below as kits; the tool draws them on its own layer. ' +
    'Old PNG cut-outs (characters/) are no longer used: re-make a character in the rig and import its kit.</p></div>';
  if (window.rigcharsMount) window.rigcharsMount(c);
}

/* ------------------------------------------------------------------ */
/* per-segment voice: ▶ TTS audition and ↻ RE-SYNTH (Script and Voice tabs) */
/* ------------------------------------------------------------------ */
state.aud = {};              // segment id -> {kind: "audition" | "saved" | "error", url, label, text, autoplay}
state.pendingResynth = null; // {id, project} while a single-clip job runs

function allSegmentsFlat() {
  const out = [], sg = state.segments || {};
  (sg.youtube || []).forEach((x) => out.push(x));
  Object.keys(sg.tiktok || {}).forEach((k) => (sg.tiktok[k] || []).forEach((x) => out.push(x)));
  return out;
}
function savedSegment(id) { return allSegmentsFlat().find((x) => x.id === id) || null; }
function segSavedClip(id) { return ((state.detail && state.detail.files && state.detail.files.audio) || []).find((f) => f.name === id + ".mp3") || null; }

function segAudioHTML(id) {
  const a = state.aud[id];
  if (!a) return "";
  if (a.kind === "error") return '<div class="sv-cap bad" style="color:var(--red)">' + esc(a.text) + '</div>';
  const ap = a.autoplay; a.autoplay = false;
  return '<div class="sv-cap">' + (a.kind === "saved" ? "Saved clip" : "Audition (not saved)") + ' · ' + esc(a.label || "") + '</div>' +
    '<audio controls ' + (ap ? "autoplay " : "") + 'src="' + a.url + '"></audio>';
}

function segVoiceBar(id, where) {
  const clip = segSavedClip(id);
  return '<div class="seg-voice" data-vid="' + esc(id) + '" data-where="' + where + '">' +
      '<span class="mono-tag">[VOICE]</span>' +
      '<button type="button" class="btn tiny" data-vact="aud" title="Hear this line with ' + (where === "voice" ? "the voice settings on this screen" : "the project\'s voice") + ' (nothing is saved)">▶ TTS</button>' +
      '<button type="button" class="btn tiny ghost" data-vact="resynth" title="Voice ONLY this line again and replace its saved clip (' + (where === "voice" ? "saves the voice settings on this screen first" : "saves the script first if you edited it") + ')">↻ RE-SYNTH</button>' +
      (clip ? '<button type="button" class="btn tiny ghost" data-vact="saved" title="Play the clip the film will use">▶ SAVED</button>' : '<span class="badge amber" title="No audio/' + esc(id) + '.mp3 yet">NO CLIP</span>') +
      '<span class="sv-status"></span>' +
    '</div>' +
    '<div class="seg-audio" data-aid="' + esc(id) + '">' + segAudioHTML(id) + '</div>';
}

function voiceSegmentsHTML() {
  const segs = allSegmentsFlat().filter((x) => x.id && (x.narration || "").trim());
  if (!segs.length) return '<div class="section" style="margin-top:20px"><h3>Segments · audition &amp; re-synth</h3><div class="card"><p class="muted" style="margin:0">No segments with narration yet. Paste or write the script first.</p></div></div>';
  return '<div class="section" style="margin-top:20px"><h3>Segments · audition &amp; re-synth</h3>' +
    '<div class="card"><p class="muted" style="margin:0 0 6px">One line sounds robotic? <b>▶ TTS</b> plays it with the settings above (even unsaved). <b>↻ RE-SYNTH</b> voices only that line again and keeps every other clip.</p>' +
    '<div class="vseg-list">' + segs.map((x) =>
      '<div class="vseg" data-vid="' + esc(x.id) + '"><div class="vseg-head">' +
        '<span class="seg-id" data-seek="' + esc(x.id) + '" title="Show this segment in the monitor">' + esc(x.id) + '</span>' +
        '<span class="vseg-text" title="' + esc(x.narration) + '">' + esc(x.narration) + '</span>' +
        '<span class="seg-est">~' + wordsToSec(x.narration) + 's</span>' +
        '</div>' + segVoiceBar(x.id, "voice") + '</div>').join("") + '</div></div></div>';
}

function segVoiceCtx(btn) {
  const bar = btn.closest(".seg-voice"), id = bar.dataset.vid, where = bar.dataset.where;
  const holder = btn.closest(".seg, .vseg");
  const ta = holder && holder.querySelector("textarea.narration");
  const saved = savedSegment(id);
  const text = ta ? ta.value : ((saved && saved.narration) || "");
  return { bar, id, where, text: text.trim(), saved, status: bar.querySelector(".sv-status"), box: holder.querySelector(".seg-audio") };
}
function svBusy(ctx, on, msg) {
  ctx.bar.querySelectorAll("button").forEach((b) => { b.disabled = on; });
  if (ctx.btn) ctx.btn.classList.toggle("working", on);
  ctx.status.classList.remove("bad"); ctx.status.textContent = msg || "";
}
function svShow(ctx) { ctx.box.innerHTML = segAudioHTML(ctx.id); }

async function segAudition(ctx) {
  if (!ctx.text) { toast("This segment has no narration to voice."); return; }
  let engine, tts;
  if (ctx.where === "voice" && document.getElementById("vEngine")) ({ engine, tts } = readTts("v"));      // the settings on screen, saved or not
  else {
    const defs = (state.bootstrap.default_config && state.bootstrap.default_config.tts) || {};
    tts = Object.assign({}, defs, (state.detail.config && state.detail.config.tts) || {});
    engine = tts.engine || "edge";
  }
  const sg = ctx.saved || {};
  svBusy(ctx, true, "Voicing…");
  const t0 = Date.now(), tick = setInterval(() => { ctx.status.textContent = "Voicing… " + Math.round((Date.now() - t0) / 1000) + " s"; }, 500);
  let res;
  try {
    res = await apiPost("/api/voicelab/say", { engine, text: ctx.text, project: state.current, tts: Object.assign({}, tts, { seg_speed: sg.speed || 1 }) });
  } catch (e) { res = { error: String(e.message || e) }; }
  clearInterval(tick);
  svBusy(ctx, false, "");
  if (res.error) { ctx.status.classList.add("bad"); ctx.status.textContent = "failed"; state.aud[ctx.id] = { kind: "error", text: res.error }; svShow(ctx); toast(res.error); return; }
  ctx.status.textContent = "done in " + ((Date.now() - t0) / 1000).toFixed(1) + " s";
  state.aud[ctx.id] = { kind: "audition", url: res.url, label: ttsLabel(engine, tts), autoplay: true };
  svShow(ctx);
}

function segPlaySaved(ctx) {
  state.aud[ctx.id] = { kind: "saved", url: fileUrl("audio/" + ctx.id + ".mp3") + "?t=" + Date.now(), label: "audio/" + ctx.id + ".mp3", autoplay: true };
  svShow(ctx);
}

async function segResynth(ctx) {
  if (!state.current) return;
  if (!ctx.text) { toast("This segment has no narration to voice."); return; }
  if (ctx.where === "script") {
    // the engine reads segments.json: a line you just edited (or a new one) must be saved first
    if (!ctx.saved || (ctx.saved.narration || "").trim() !== ctx.text) {
      await saveScript();
      if (!savedSegment(ctx.id)) { toast("Could not save the script, so nothing was re-voiced."); return; }
    }
  } else if (document.getElementById("vEngine")) {
    await saveVoiceConfig();                      // the engine reads config.json: use what is on screen
  }
  const engine = (state.detail.config.tts && state.detail.config.tts.engine) || "edge";
  state.pendingResynth = { id: ctx.id, project: state.current };
  startJob("tts", { engine, only: ctx.id }, "Re-synth " + ctx.id);     // --only <id> (never --force: that would wipe every clip)
}

document.addEventListener("click", (e) => {
  const btn = e.target.closest && e.target.closest("[data-vact]");
  if (!btn || !btn.closest(".seg-voice")) return;
  const ctx = segVoiceCtx(btn); ctx.btn = btn;
  const act = btn.dataset.vact;
  if (act === "aud") segAudition(ctx);
  else if (act === "resynth") segResynth(ctx);
  else if (act === "saved") segPlaySaved(ctx);
});

/* the "~Ns voice" label on a Script card follows what you type; for a voiced segment whose text is unchanged it shows the real length and pace */
function segPace(card) {
  const ta = card.querySelector("textarea.narration"), el = card.querySelector(".seg-est");
  if (!ta || !el) return;
  const words = ta.value.split(/\s+/).filter(Boolean).length, id = card.dataset.id;
  const saved = savedSegment(id), same = saved && (saved.narration || "").trim() === ta.value.trim();
  const row = same && window.pvSegRow ? window.pvSegRow(id) : null;
  let badge = card.querySelector(".pace-badge");
  if (row && !row.estimated && row.seconds > 0.5) {
    const wpm = Math.round(words / row.seconds * 60);
    const cls = wpm > 175 ? "fast" : wpm < 125 ? "slow" : "opt", lbl = wpm > 175 ? "FAST" : wpm < 125 ? "SLOW" : "OPTIMAL";
    el.textContent = words + "w · " + row.seconds.toFixed(1) + "s · " + wpm + " WPM";
    if (!badge) { badge = document.createElement("span"); el.after(badge); }
    badge.className = "pace-badge " + cls; badge.textContent = lbl; badge.title = "Real voice-over length from the last preview build";
  } else {
    el.textContent = "~" + wordsToSec(ta.value) + "s voice";
    if (badge) badge.remove();
  }
}
window.segPaceAll = function () { document.querySelectorAll("#tabContent .seg[data-id]").forEach(segPace); };
document.addEventListener("input", (e) => {
  const ta = e.target;
  if (ta && ta.matches && ta.matches("textarea.narration")) { const card = ta.closest(".seg"); if (card) segPace(card); }
});

/* ------------------------------------------------------------------ */
/* voice                                                               */
/* ------------------------------------------------------------------ */
function renderVoice(c) {
  const cfg = state.detail.config || {};
  const t = cfg.tts || {};
  const engine = t.engine || "edge";
  const engOpts = state.bootstrap.engines.map(e =>
    '<option value="' + e[0] + '"' + (e[0] === engine ? " selected" : "") + '>' + esc(e[1]) + '</option>').join("");
  const keys = state.bootstrap.tools.keys;
  const keyBits = [];
  if (keys.ELEVENLABS_API_KEY) keyBits.push("ElevenLabs keys: " + keys.ELEVENLABS_API_KEY);
  if (keys.MINIMAX_API_KEY) keyBits.push("MiniMax keys: " + keys.MINIMAX_API_KEY);

  const staleWarn = (cfg.preview || {}).stale_warnings !== false && state.detail.timeline_stale;
  const staleIds = state.detail.timeline_stale_ids || [];
  const staleBanner = staleWarn
    ? '<div id="voiceTimelineStale" class="voice-stale-banner" role="status">' +
        '<div><b>Film is out of date</b> — audio for ' + esc(staleIds.slice(0, 6).join(", ") + (staleIds.length > 6 ? " +" + (staleIds.length - 6) : "")) +
        ' is newer than <code>timeline.json</code>. Press <b>Update film</b> before rendering.</div>' +
        '<button class="btn primary small" id="voiceUpdateFilmBtn" type="button" onclick="startJob(\'timeline\', {}, \'Update film\')">Update film</button>' +
      '</div>'
    : '';

  c.innerHTML =
    staleBanner +
    '<div class="voice-layout">' +
      '<div class="card voice-main">' +
        '<div class="card-head"><h3>Voice</h3><button class="btn primary small" onclick="saveVoiceConfig()">Save voice settings</button></div>' +
        vField("Engine", '<select id="vEngine" onchange="voiceEngineChange()">' + engOpts + '</select>') +
        '<div class="engine-body">' + ttsControlsHTML("v", t, engine) + '</div>' +
      '</div>' +
      '<div class="voice-side">' +
        '<div class="card">' +
          '<div class="card-head"><h3>🎧 Try it</h3><span id="vHearStatus" class="muted"></span></div>' +
          '<p class="muted" style="margin:0 0 8px">Plays here with the settings on the left, even before you save them. ElevenLabs and MiniMax use credits.</p>' +
          '<textarea id="vHearText" rows="3" placeholder="Type something to hear…">' + esc(((((state.segments && state.segments.youtube) || [])[0] || {}).narration || "").slice(0, 400)) + '</textarea>' +
          '<div class="btn-row"><button class="btn primary" onclick="hearHere()">▶ Play this text</button>' +
            '<button class="btn" onclick="hearSegments()" title="Voices the first 3 segments of your script and plays them here">▶ First 3 segments</button></div>' +
          '<div id="vHearList"></div>' +
        '</div>' +
        '<div class="card">' +
          '<div class="card-head"><h3>Generate voice-over</h3></div>' +
          '<p class="muted" style="margin:0 0 10px">Only new or edited segments are voiced. Try a few first, then generate.</p>' +
          '<div class="btn-row"><button class="btn primary" onclick="runVoice(false)">🎙 Generate (changed only)</button>' +
            '<button class="btn danger" onclick="runVoice(false, true)" title="Voices every segment again (spends credits on paid engines)">Regenerate all</button></div>' +
          '<div class="muted foot">' + esc(keyBits.join(" · ")) +
            (state.bootstrap.tools.edge_tts ? "" : ' <span class="bad">edge-tts missing (run SETUP.bat)</span>') +
            ' <button class="btn small ghost" onclick="keysModal()">🔑 API keys</button></div>' +
        '</div>' +
        (window.voiceExtrasHTML ? window.voiceExtrasHTML() : '') +
      '</div>' +
    '</div>' +
    voiceSegmentsHTML();
  if (window.voiceExtrasMount) window.voiceExtrasMount();
}

function voiceEngineChange() { ttsEngineChange("v"); }

async function saveVoiceConfig() {
  const { tts } = readTts("v");
  const res = await apiPost("/api/projects/" + enc(state.current) + "/config", { config: { tts } });
  if (res.error) { toast(res.error); return; }
  toast("Voice settings saved ✓");
  await loadDetail();
}

async function fetchElevenLabsVoices(p) {
  p = p || "v";
  const res = await apiPost("/api/elevenlabs/voices", {});
  if (res.error) { toast(res.error); return; }
  const opts = res.voices.map(v => '<option value="' + esc(v.voice_id) + '">' + esc(v.name) + '</option>').join("");
  const el = document.getElementById(p + "ElVoice");
  const cur = el.value;
  el.outerHTML = '<select id="' + p + 'ElVoice">' + opts + '</select>';
  if (cur) document.getElementById(p + "ElVoice").value = cur;
  toast("Loaded " + res.voices.length + " voices");
}

/* ---- reference-voice field: type a name (autocomplete from voices/) or upload a clip ---- */
function voiceRefField(inputId, listId, value, names) {
  return '<div style="display:flex;gap:8px;align-items:center">' +
    '<input id="' + inputId + '" list="' + listId + '" value="' + esc(value) + '" placeholder="e.g. narrator  (file in voices/)">' +
    '<datalist id="' + listId + '">' + (names || []).map(n => '<option value="' + esc(n.replace(/\.[^.]+$/, "")) + '">').join("") + '</datalist>' +
    '<label class="btn small" style="margin:0;cursor:pointer">⬆ Upload clip<input type="file" accept="audio/*" style="display:none" ' +
      'onchange="uploadVoiceRef(this,\'' + inputId + '\',\'' + listId + '\')"></label>' +
  '</div>';
}

/* ---- Pocket TTS voice: a real dropdown (built-in voices + your clips + Custom) with Upload clip beside it ---- */
function pocketVoiceField(p, value, builtins, files) {
  const stem = n => n.replace(/\.[^.]+$/, "");
  const clips = (files || []).map(stem);
  const names = (builtins || []).map(v => v[0]);
  const known = names.includes(value) || clips.includes(value);
  const id = p + "PkVoice";
  return '<div style="display:flex;gap:8px;align-items:center">' +
      '<select id="' + id + 'Sel" onchange="pocketVoicePick(\'' + id + '\')">' +
        '<optgroup label="Built-in voices">' +
          (builtins || []).map(v => '<option value="' + esc(v[0]) + '"' + (v[0] === value ? " selected" : "") + '>' + esc(v[1] || v[0]) + '</option>').join("") +
        '</optgroup>' +
        '<optgroup label="My clips (voices folder)" id="' + id + 'Clips">' +
          clips.map(c => '<option value="' + esc(c) + '"' + (c === value ? " selected" : "") + '>' + esc(c) + '</option>').join("") +
        '</optgroup>' +
        '<option value="__custom__"' + (known ? "" : " selected") + '>Custom… (file path or hf:// link)</option>' +
      '</select>' +
      '<label class="btn small" style="margin:0;cursor:pointer">⬆ Upload clip<input type="file" accept="audio/*" style="display:none" ' +
        'onchange="uploadVoiceRef(this,\'' + id + '\',\'\')"></label>' +
    '</div>' +
    '<input id="' + id + '" value="' + esc(value) + '" placeholder="path to a clip, or hf://…" style="margin-top:8px' + (known ? ";display:none" : "") + '">';
}

function pocketVoicePick(id) {
  const sel = document.getElementById(id + "Sel"), inp = document.getElementById(id);
  if (sel.value === "__custom__") { inp.style.display = ""; inp.focus(); }
  else { inp.value = sel.value; inp.style.display = "none"; }
}

/* called after an uploaded clip is saved: add it to the Pocket dropdown and select it */
function voiceRefUploaded(inputId, stem) {
  const sel = document.getElementById(inputId + "Sel");
  if (!sel) return;
  if (!Array.from(sel.options).some(o => o.value === stem)) {
    const o = document.createElement("option");
    o.value = stem; o.textContent = stem;
    document.getElementById(inputId + "Clips").appendChild(o);
  }
  sel.value = stem;
  const inp = document.getElementById(inputId);
  inp.value = stem; inp.style.display = "none";
}

async function uploadVoiceRef(input, inputId, listId) {
  const f = input.files && input.files[0];
  if (!f) return;
  toast("Uploading " + f.name + "…");
  try {
    const r = await fetch("/api/voices/upload?name=" + encodeURIComponent(f.name), { method: "POST", body: f });
    const j = await r.json();
    if (j.error) { toast(j.error); return; }
    state.bootstrap.voice_files = j.voice_files || [];
    document.getElementById(inputId).value = j.file.replace(/\.[^.]+$/, "");
    const dl = document.getElementById(listId);
    if (dl) {
      const have = Array.from(dl.options).map(o => o.value);
      (j.voice_files || []).forEach(n => { const b = n.replace(/\.[^.]+$/, ""); if (!have.includes(b)) dl.insertAdjacentHTML("beforeend", '<option value="' + esc(b) + '">'); });
    }
    voiceRefUploaded(inputId, j.file.replace(/\.[^.]+$/, ""));
    toast("Saved to voices/" + j.file + " ✓" + (j.note ? " " + j.note : ""));
  } catch (e) { toast("Upload failed: " + e); }
  input.value = "";
}

function cbVariantChange(p) {
  const v = document.getElementById(p + "CbVariant").value;
  document.getElementById(p + "CbLangRow").classList.toggle("hidden", v !== "multilingual");
  document.getElementById(p + "CbEmoRow").classList.toggle("hidden", v === "turbo" || v === "nano");
}

/* ---- shared voice controls (project Voice tab + Voice Lab) ---- */
// field helpers: a label, the control, one line of help underneath
function vField(label, control, hint, cls) {
  return '<div class="field' + (cls ? " " + cls : "") + '"><div class="field-head">' + label + '</div>' + control + (hint ? '<div class="field-hint">' + hint + '</div>' : "") + '</div>';
}
// a slider that shows its value; the <input> keeps the id the save code reads, and a saved value outside the range widens the range
function vSlider(id, label, value, o) {
  const v = parseFloat(value);
  const cur = isNaN(v) ? o.def : v;
  const lo = Math.min(o.min, cur), hi = Math.max(o.max, cur);
  return '<div class="field"><div class="field-head"><span>' + label + '</span><output id="' + id + 'Out">' + esc(String(cur)) + (o.unit || "") + '</output></div>' +
    '<input type="range" id="' + id + '" min="' + lo + '" max="' + hi + '" step="' + o.step + '" value="' + cur + '" ' +
      'oninput="document.getElementById(\'' + id + 'Out\').textContent=this.value+\'' + (o.unit || "") + '\'">' +
    (o.hint ? '<div class="field-hint">' + o.hint + '</div>' : "") + '</div>';
}
function vTune(inner, title) {
  return '<details class="tune"><summary>' + (title || "Fine-tuning") + '</summary><div class="tune-grid">' + inner + '</div></details>';
}
function vNote(inner) {
  return '<details class="tune note"><summary>About this engine</summary><div class="tune-text">' + inner + '</div></details>';
}
function vWarn(msg) { return '<div class="alert">' + msg + '</div>'; }

function ttsControlsHTML(p, t, engine) {
  const bs = state.bootstrap;
  const opts = (list, cur) => list.map(v => '<option value="' + v[0] + '"' + (v[0] === cur ? " selected" : "") + '>' + esc(v[1]) + '</option>').join("");
  const hid = (e) => (engine === e ? "" : "hidden");
  const num = (v, d) => (v != null ? v : d);
  const cbVar = t.chatterbox_variant || "turbo";
  return (
    '<div id="' + p + 'Edge" class="' + hid("edge") + '">' +
      vField("Voice", '<select id="' + p + 'EdgeVoice">' + opts(bs.edge_voices, t.edge_voice) + '</select>') +
      vField("Rate", '<input id="' + p + 'EdgeRate" value="' + esc(t.edge_rate || "+0%") + '">', 'Like <code>+10%</code> (faster) or <code>-10%</code> (slower).') +
    '</div>' +

    '<div id="' + p + 'Kokoro" class="' + hid("kokoro") + '">' +
      vField("Voice", '<select id="' + p + 'KokoroVoice">' + opts(bs.kokoro_voices, t.kokoro_voice || "am_michael") + '</select>') +
      vSlider(p + "KokoroSpeed", "Speed", num(t.kokoro_speed, 1.0), {min: 0.6, max: 1.6, step: 0.05, def: 1.0, unit: "×", hint: "1.0 is normal, 1.15 is brisker."}) +
      vTune(
        vField("Blend in a second voice", '<select id="' + p + 'KokoroVoice2"><option value="">none</option>' + opts(bs.kokoro_voices, t.kokoro_voice2 || "") + '</select>', "Optional: mixes two voices into a new one.") +
        vSlider(p + "KokoroMix", "How much of voice 2", num(t.kokoro_mix, 0), {min: 0, max: 100, step: 5, def: 0, unit: "%", hint: "0 = off. 30 to 50 gives an in-between voice."}) +
        vSlider(p + "KokoroPS", "Pause after a sentence", num(t.kokoro_sentence_pause, 0.25), {min: 0, max: 1, step: 0.05, def: 0.25, unit: " s", hint: "Lower sounds more conversational."}) +
        vSlider(p + "KokoroPC", "Pause after a comma", num(t.kokoro_clause_pause, 0.1), {min: 0, max: 0.6, step: 0.05, def: 0.1, unit: " s"})
      ) +
      (bs.tools.kokoro ? "" : vWarn("kokoro-onnx is missing: run SETUP.bat.")) +
      vNote("Runs on your PC. The first run downloads the ~350 MB model once. No audio tags: they are stripped.") +
    '</div>' +

    '<div id="' + p + 'Chatter" class="' + hid("chatterbox") + '">' +
      vField("Model", '<select id="' + p + 'CbVariant" onchange="cbVariantChange(\'' + p + '\')">' + opts(bs.chatterbox_variants, cbVar) + '</select>') +
      '<div id="' + p + 'CbLangRow" class="' + (cbVar === "multilingual" ? "" : "hidden") + '">' +
        vField("Language", '<select id="' + p + 'CbLang">' + opts(bs.chatterbox_langs, t.chatterbox_language || "en") + '</select>') + '</div>' +
      vField("Reference voice", voiceRefField(p + "CbVoice", p + "CbList", t.chatterbox_voice || "", bs.voice_files), "Clone any voice from a 5 to 15 s clip, best as .wav. Blank = the built-in voice.") +
      vSlider(p + "CbSpeed", "Speed", num(t.chatterbox_speed, 1.0), {min: 0.6, max: 1.6, step: 0.05, def: 1.0, unit: "×"}) +
      vTune(
        '<div id="' + p + 'CbEmoRow" class="tune-pair ' + (["turbo", "nano"].includes(cbVar) ? "hidden" : "") + '">' +
          vSlider(p + "CbExag", "Exaggeration", num(t.chatterbox_exaggeration, 0.5), {min: 0, max: 2, step: 0.05, def: 0.5, hint: "0.25 flat · 0.5 normal · 1+ dramatic."}) +
          vSlider(p + "CbCfg", "Pacing (CFG)", num(t.chatterbox_cfg_weight, 0.5), {min: 0, max: 1, step: 0.05, def: 0.5, hint: "Lower = slower, more deliberate."}) +
        '</div>' +
        vSlider(p + "CbTemp", "Variation (temperature)", num(t.chatterbox_temperature, 0.8), {min: 0.1, max: 1.5, step: 0.05, def: 0.8}) +
        vSlider(p + "CbPause", "Pause between sentences", num(t.chatterbox_sentence_pause, 0.25), {min: 0, max: 1.5, step: 0.05, def: 0.25, unit: " s"}) +
        vField("Seed", '<input type="number" id="' + p + 'CbSeed" value="' + esc(num(t.chatterbox_seed, 0)) + '">', "0 = random. A fixed number repeats the same take.") +
        vField("Device", '<select id="' + p + 'CbDevice">' + ["auto", "cuda", "mps", "cpu"].map(d => '<option' + (((t.chatterbox_device || "auto") === d) ? " selected" : "") + '>' + d + '</option>').join("") + '</select>') +
        '<label class="chk tune-wide"><input type="checkbox" id="' + p + 'CbNorm"' + (t.tts_normalize === false ? "" : " checked") + '> Level every clip to the same loudness</label>'
      ) +
      (bs.tools.chatterbox ? "" : vWarn("Not installed: run SETUP.bat, pick Chatterbox, then reload this page.")) +
      vNote('Runs on your PC (an NVIDIA GPU is strongly recommended). <b>Nano and Turbo</b> perform tags written in the script: ' +
        bs.chatterbox_tags.map(x => '<code>[' + x + ']</code>').join(" ") +
        ' (set the project voice style to light/heavy). <code>[pause]</code> works on every model. Output carries Resemble AI\'s inaudible Perth watermark.') +
    '</div>' +

    '<div id="' + p + 'Pocket" class="' + hid("pocket") + '">' +
      vField("Voice", pocketVoiceField(p, t.pocket_voice || "alba", bs.pocket_voices, bs.voice_files), "A built-in voice, one of your clips, or Custom to clone from a path / hf:// link.") +
      vSlider(p + "PkSpeed", "Speed", num(t.pocket_speed, 1.0), {min: 0.6, max: 1.6, step: 0.05, def: 1.0, unit: "×"}) +
      vTune(
        vSlider(p + "PkTemp", "Variation (temperature)", num(t.pocket_temperature, 0.7), {min: 0.1, max: 1.5, step: 0.05, def: 0.7}) +
        vSlider(p + "PkSteps", "Quality steps", num(t.pocket_lsd_steps, 1), {min: 1, max: 8, step: 1, def: 1, hint: "1 is fast, 3 to 5 is cleaner."}) +
        vSlider(p + "PkEos", "Stop sensitivity", num(t.pocket_eos_threshold, -4.0), {min: -8, max: 0, step: 0.5, def: -4, hint: "-4 default. Higher ends sooner."}) +
        vSlider(p + "PkPause", "Pause between sentences", num(t.pocket_sentence_pause, 0.25), {min: 0, max: 1.5, step: 0.05, def: 0.25, unit: " s"}) +
        '<label class="chk tune-wide"><input type="checkbox" id="' + p + 'PkNorm"' + (t.tts_normalize === false ? "" : " checked") + '> Level every clip to the same loudness</label>'
      ) +
      (bs.tools.pocket ? "" : vWarn("Not installed: run SETUP.bat, pick Pocket TTS, then reload this page.")) +
      vNote('Tiny 100M model that runs faster than real time on a normal CPU. English only, no emotion tags (they are stripped); <code>[pause]</code> works. ' +
        'Cloning needs only a short clean clip, best as a 16-bit <b>.wav</b> (Upload clip converts mp3/m4a/flac/ogg for you). If you see <i>soundfile is required</i>, see the guide: Clip format.') +
    '</div>' +

    '<div id="' + p + 'Mini" class="' + hid("minimax") + '">' +
      vField("Voice", '<select id="' + p + 'MiniVoice">' + opts(bs.minimax_voices, t.minimax_voice) + '</select>') +
    '</div>' +

    '<div id="' + p + 'Eleven" class="' + hid("elevenlabs") + '">' +
      vField("Voice ID", '<div class="inline"><input id="' + p + 'ElVoice" value="' + esc(t.elevenlabs_voice_id || "") + '" placeholder="voice id">' +
        '<button class="btn small" onclick="fetchElevenLabsVoices(\'' + p + '\')">Fetch my voices</button></div>') +
      vField("Model", '<input id="' + p + 'ElModel" value="' + esc(t.elevenlabs_model || "eleven_v3") + '">', "<code>eleven_v3</code> understands [tags] like [excited].") +
      vTune(vSlider(p + "ElStab", "Stability", num(t.elevenlabs_stability, 0.5), {min: 0, max: 1, step: 0.05, def: 0.5, hint: "Lower is more expressive, higher is steadier."})) +
    '</div>'
  );
}

function ttsEngineChange(p) {
  const e = document.getElementById(p + "Engine").value;
  document.getElementById(p + "Edge").classList.toggle("hidden", e !== "edge");
  document.getElementById(p + "Mini").classList.toggle("hidden", e !== "minimax");
  document.getElementById(p + "Kokoro").classList.toggle("hidden", e !== "kokoro");
  document.getElementById(p + "Chatter").classList.toggle("hidden", e !== "chatterbox");
  document.getElementById(p + "Pocket").classList.toggle("hidden", e !== "pocket");
  document.getElementById(p + "Eleven").classList.toggle("hidden", e !== "elevenlabs");
}

function readTts(p) {
  const g = (id) => document.getElementById(p + id).value;
  const engine = g("Engine");
  const tts = { engine };
  if (engine === "edge") {
    tts.edge_voice = g("EdgeVoice");
    tts.edge_rate = g("EdgeRate");
  } else if (engine === "kokoro") {
    tts.kokoro_voice = g("KokoroVoice");
    tts.kokoro_speed = parseFloat(g("KokoroSpeed")) || 1.0;
    tts.kokoro_voice2 = g("KokoroVoice2");
    tts.kokoro_mix = parseFloat(g("KokoroMix")) || 0;
    const ps = parseFloat(g("KokoroPS")), pc = parseFloat(g("KokoroPC"));
    tts.kokoro_sentence_pause = isNaN(ps) ? 0.25 : ps;
    tts.kokoro_clause_pause = isNaN(pc) ? 0.1 : pc;
  } else if (engine === "chatterbox") {
    const n = (id, d) => { const v = parseFloat(g(id)); return isNaN(v) ? d : v; };
    tts.chatterbox_variant = g("CbVariant");
    tts.chatterbox_language = g("CbLang");
    tts.chatterbox_voice = g("CbVoice").trim();
    tts.chatterbox_exaggeration = n("CbExag", 0.5);
    tts.chatterbox_cfg_weight = n("CbCfg", 0.5);
    tts.chatterbox_temperature = n("CbTemp", 0.8);
    tts.chatterbox_speed = n("CbSpeed", 1.0);
    tts.chatterbox_seed = Math.round(n("CbSeed", 0));
    tts.chatterbox_sentence_pause = n("CbPause", 0.25);
    tts.chatterbox_device = g("CbDevice");
    tts.tts_normalize = document.getElementById(p + "CbNorm").checked;
  } else if (engine === "pocket") {
    const n = (id, d) => { const v = parseFloat(g(id)); return isNaN(v) ? d : v; };
    tts.pocket_voice = g("PkVoice").trim() || "alba";
    tts.pocket_temperature = n("PkTemp", 0.7);
    tts.pocket_lsd_steps = Math.max(1, Math.round(n("PkSteps", 1)));
    tts.pocket_eos_threshold = n("PkEos", -4.0);
    tts.pocket_speed = n("PkSpeed", 1.0);
    tts.pocket_sentence_pause = n("PkPause", 0.25);
    tts.tts_normalize = document.getElementById(p + "PkNorm").checked;
  } else if (engine === "minimax") {
    tts.minimax_voice = g("MiniVoice");
  } else {
    tts.elevenlabs_voice_id = g("ElVoice").trim();
    tts.elevenlabs_model = g("ElModel").trim();
    tts.elevenlabs_stability = parseFloat(g("ElStab") || "0.5");
  }
  return { engine, tts };
}

function ttsLabel(engine, t) {
  if (engine === "edge") return "Edge · " + (t.edge_voice || "");
  if (engine === "kokoro") return "Kokoro · " + (t.kokoro_voice || "") + (t.kokoro_voice2 && t.kokoro_mix > 0 ? " + " + t.kokoro_voice2 + " " + t.kokoro_mix + "%" : "") + " · ×" + (t.kokoro_speed || 1);
  if (engine === "chatterbox") return "Chatterbox " + (t.chatterbox_variant || "turbo") + " · " + (t.chatterbox_voice || "built-in") + (t.chatterbox_speed && t.chatterbox_speed != 1 ? " · ×" + t.chatterbox_speed : "");
  if (engine === "pocket") return "Pocket TTS · " + (t.pocket_voice || "alba") + (t.pocket_speed && t.pocket_speed != 1 ? " · ×" + t.pocket_speed : "");
  if (engine === "minimax") return "MiniMax · " + (t.minimax_voice || "");
  return "ElevenLabs · " + (t.elevenlabs_voice_id || "") + " · " + (t.elevenlabs_model || "");
}

/* ---- speak text in the browser (used by Voice Lab and the project Voice tab) ---- */
async function speakText(text, engine, tts, extra) {
  const body = { engine, text, tts: Object.assign({}, tts, extra || {}) };
  if (state.current && !(extra && extra.raw)) body.project = state.current;   // inside a project: its pronunciation.json counts too, not only the global rules
  return await apiPost("/api/voicelab/say", body);
}

function playerHTML(item, autoplay) {
  return '<div class="play-item"><div class="play-meta"><b>' + esc(item.label) + '</b></div>' +
    (item.text ? '<div class="muted play-text">' + esc(item.text.length > 220 ? item.text.slice(0, 220) + "…" : item.text) + '</div>' : "") +
    '<audio controls ' + (autoplay ? "autoplay " : "") + 'src="' + item.url + '"></audio>' +
    '<a class="btn small ghost" href="' + item.url + '?download=1" download>⬇ mp3</a></div>';
}

/* ---- project Voice tab: hear it right here ---- */
async function hearHere() {
  const { engine, tts } = readTts("v");
  const text = document.getElementById("vHearText").value.trim();
  const st = document.getElementById("vHearStatus");
  if (!text) { toast("Type some text first"); return; }
  st.textContent = "Generating…";
  const t0 = Date.now();
  const res = await speakText(text, engine, tts);
  if (res.error) { st.textContent = ""; toast(res.error); return; }
  st.textContent = "done in " + ((Date.now() - t0) / 1000).toFixed(1) + " s";
  const list = document.getElementById("vHearList");
  list.insertAdjacentHTML("afterbegin", playerHTML({ url: res.url, label: ttsLabel(engine, tts), text }, true));
}

async function hearSegments() {
  const { engine, tts } = readTts("v");
  const segs = ((state.segments && state.segments.youtube) || []).filter(s => (s.narration || "").trim()).slice(0, 3);
  if (!segs.length) { toast("No segments with narration yet"); return; }
  const st = document.getElementById("vHearStatus");
  const list = document.getElementById("vHearList");
  list.scrollIntoView({ behavior: "smooth", block: "center" });
  for (let i = 0; i < segs.length; i++) {
    const sg = segs[i];
    st.textContent = "Voicing " + sg.id + " (" + (i + 1) + "/" + segs.length + ")…";
    const res = await speakText(sg.narration, engine, tts, { seg_speed: sg.speed || 1 });
    if (res.error) { st.textContent = ""; toast(res.error); return; }
    list.insertAdjacentHTML("beforeend", playerHTML({ url: res.url, label: sg.id + " · " + ttsLabel(engine, tts), text: sg.narration }, i === 0));
  }
  st.textContent = "";
}

/* ---- Voice Lab (no project needed) ---- */
state.lab = { engine: "kokoro", tts: {}, text: "", history: [] };
const LAB_SAMPLES = [
  ["Conversational", "Okay, so here's the thing. Nobody expected him to come back, not after what happened. But he did. And honestly? He looked better than ever."],
  ["Dramatic", "The door slammed shut. Silence. Then, from somewhere deep in the dark... a single, slow footstep."],
  ["Chatterbox tags", "Okay, I am not going to lie, [chuckle] that was not the plan. [sigh] But somehow it worked. [laugh] Honestly, I still cannot believe it."],
  ["Hype", "Three seconds left, down by one, and he pulls up from way downtown. Are you kidding me? It's good!"],
];

function openLab() {
  state.current = null; state.detail = null;
  renderProjectList();
  $("projSwitchLabel").textContent = "SELECT";
  $("emptyState").classList.add("hidden");
  $("projectView").classList.add("hidden");
  $("labView").classList.remove("hidden");
  $("app").classList.remove("is-home");
  renderLab();
}

function renderLab() {
  const L = state.lab;
  const engOpts = state.bootstrap.engines.map(e => '<option value="' + e[0] + '"' + (e[0] === L.engine ? " selected" : "") + '>' + esc(e[1]) + '</option>').join("");
  const defs = (state.bootstrap.default_config && state.bootstrap.default_config.tts) || {};
  $("labView").innerHTML =
    '<div class="lab-head"><h1>🎙 Voice Lab</h1>' +
      '<p class="muted">Type anything, pick an engine and a voice, and listen here. Nothing is saved to a project. ' +
      'ElevenLabs and MiniMax use your credits (keys in 🔑 API keys); Edge needs internet; Kokoro runs on your PC.</p></div>' +
    '<div class="voice-layout lab">' +
      '<div class="voice-side">' +
        '<div class="card">' +
          '<div class="card-head"><h3>Text</h3><span class="muted" id="labCount"></span></div>' +
          '<textarea id="labText" rows="8" placeholder="Type or paste what the voice should say…" oninput="state.lab.text=this.value;labCount()">' + esc(L.text) + '</textarea>' +
          '<div class="chips-row">' + LAB_SAMPLES.map((x, i) => '<button class="chip-btn" onclick="labSample(' + i + ')">' + esc(x[0]) + '</button>').join("") + '</div>' +
          '<div class="btn-row"><button id="labGo" class="btn primary" onclick="labGenerate()">▶ Generate &amp; play</button><span id="labStatus" class="muted"></span></div>' +
          '<div class="field-hint" id="labTagHint"></div>' +
        '</div>' +
        '<div id="labHistory">' + L.history.map((h, i) => playerHTML(h, false)).join("") + '</div>' +
      '</div>' +
      '<div class="card voice-main">' +
        '<div class="card-head"><h3>Voice</h3></div>' +
        vField("Engine", '<select id="labEngine" onchange="ttsEngineChange(\'lab\');state.lab.engine=this.value">' + engOpts + '</select>') +
        '<div class="engine-body">' + ttsControlsHTML("lab", Object.assign({}, defs, L.tts), L.engine) + '</div>' +
      '</div>' +
    '</div>';
  labCount();
}

function labCount() {
  const el = document.getElementById("labCount");
  if (!el) return;
  const n = (state.lab.text || "").length;
  el.textContent = n + " / 5000 characters";
  el.style.color = n > 5000 ? "var(--red)" : "";
  const h = document.getElementById("labTagHint");
  if (h) h.textContent = "Tags like [excited] work on ElevenLabs v3; [laugh] [sigh] [chuckle] on Chatterbox Turbo; other engines drop them.";
}

function labSample(i) {
  state.lab.text = LAB_SAMPLES[i][1];
  document.getElementById("labText").value = state.lab.text;
  labCount();
}

async function labGenerate() {
  const { engine, tts } = readTts("lab");
  state.lab.engine = engine;
  state.lab.tts = tts;
  const text = document.getElementById("labText").value.trim();
  const st = document.getElementById("labStatus");
  const btn = document.getElementById("labGo");
  if (!text) { toast("Type some text first"); return; }
  btn.disabled = true;
  const t0 = Date.now();
  const tick = setInterval(() => {
    st.textContent = "Generating… " + ((Date.now() - t0) / 1000).toFixed(0) + " s" +
      (engine === "kokoro" && Date.now() - t0 > 15000 ? " (first Kokoro run downloads the ~350 MB model)" : "");
  }, 500);
  st.textContent = "Generating…";
  let res;
  try { res = await speakText(text, engine, tts); } finally { clearInterval(tick); btn.disabled = false; }
  if (res.error) { st.textContent = ""; toast(res.error); document.getElementById("labHistory").insertAdjacentHTML("afterbegin", '<div class="play-item bad">⚠ ' + esc(res.error) + '</div>'); return; }
  st.textContent = "done in " + ((Date.now() - t0) / 1000).toFixed(1) + " s";
  const item = { url: res.url, label: ttsLabel(engine, tts), text };
  state.lab.history.unshift(item);
  document.getElementById("labHistory").innerHTML = state.lab.history.map((h, i) => playerHTML(h, i === 0)).join("");
}

function runVoice(preview, force) {
  const engine = (state.detail.config.tts && state.detail.config.tts.engine) || "edge";
  const flags = { engine };
  if (preview) flags.preview = true;
  if (force) { flags.force = true; flags.yes = true; }
  startJob("tts", flags, force ? "Regenerate all audio" : (preview ? "Preview voice" : "Generate voice-over"));
}

/* ------------------------------------------------------------------ */
/* outputs                                                             */
/* ------------------------------------------------------------------ */
function audioList(folder, title) {
  const files = (state.detail.files[folder] || []).filter(f => f.kind === "audio");
  if (!files.length) return "";
  return '<div class="section"><h3>' + title + '</h3><div class="card">' +
    files.map((f) =>
      '<div style="margin-bottom:10px"><div class="muted" style="font-size:11px">' + esc(f.name) + '</div>' +
      '<audio controls style="width:100%" src="' + fileUrl(folder + "/" + f.name) + '"></audio></div>').join("") +
    '</div></div>';
}

function renderOutputs(c) {
  const d = state.detail, out = d.outputs;
  const sheets = (d.files.sheets || []).filter(f => f.kind === "image");
  const clips = (d.files.clips || []).filter(f => f.kind === "video");
  const downloads = [
    ["Premiere XML", "premiere_sequence.xml", out.premiere],
    ["VideoPad project", "videopad_project.vpj", out.videopad],
    ["Subtitles (.srt)", "recap_subtitles.srt", out.srt],
    ["On-screen text (.srt)", "recap_onscreen.srt", out.onscreen_srt],
    ["Chapters", "chapters.txt", out.chapters],
    ["Shot manifest", "shot_manifest.csv", out.shot_manifest],
    ["Credits / source log", "credits.txt", out.credits],
    ["Review sheet (Excel)", "review_sheet.csv", out.review_csv],
  ].filter(([, , ok]) => ok);

  c.innerHTML =
    (out.video
      ? '<div class="section"><h3>Finished video</h3><div class="card">' +
        '<video controls style="width:100%;max-height:420px;border-radius:8px" src="' + fileUrl("recap_final.mp4") + '"></video>' +
        '<div style="margin-top:8px"><a class="btn small" href="' + fileUrl("recap_final.mp4") + '" download>Download</a></div></div></div>'
      : "") +
    (sheets.length
      ? '<div class="section"><h3>Contact sheets</h3><div class="media-grid">' +
        sheets.map((f) => mediaItem(f.name, f.kind, fileUrl("sheets/" + f.name))).join("") + '</div></div>'
      : "") +
    (clips.length
      ? '<div class="section"><h3>Cut clips</h3><div class="media-grid">' +
        clips.map((f) => mediaItem(f.name, f.kind, fileUrl("clips/" + f.name))).join("") + '</div></div>'
      : "") +
    audioList("audio", "Voice-over (audio/)") +
    audioList("audio_preview", "Preview audio (audio_preview/)") +
    (downloads.length
      ? '<div class="section"><h3>Files</h3><div class="card"><div class="row" style="display:flex;gap:8px;flex-wrap:wrap">' +
        downloads.map(([label, file]) =>
          '<a class="btn small" href="' + fileUrl(file) + '" download>' + esc(label) + '</a>').join("") +
        '</div></div></div>'
      : "") +
    (!out.video && !sheets.length && !clips.length && !downloads.length
      ? '<div class="card muted">No outputs yet — run a build step.</div>' : "");
}

/* ------------------------------------------------------------------ */
/* settings                                                            */
/* ------------------------------------------------------------------ */
function moduleOpts(selected) {
  return state.bootstrap.modules.map(m =>
    '<option value="' + m[0] + '"' + (m[0] === selected ? " selected" : "") + '>' + esc(m[1]) + '</option>').join("");
}

function renderSettings(c) {
  const p = state.detail.project, cfg = state.detail.config || {};
  const tk = cfg.tiktok || {}, sub = cfg.subtitles || {}, cap = cfg.captions || {};
  const recap = isRecap();
  c.innerHTML =
    studioLookHTML() +
    '<div class="grid cols2">' +
      '<div class="card">' +
        '<h3 style="margin-top:0">Project</h3>' +
        '<label>Module</label><select id="sModule">' + moduleOpts(p.module) + '</select>' +
        '<label>Topic / title</label><input id="sTopic" value="' + esc(p.topic || "") + '">' +
        (isComic() ? '<label>Reading direction</label><select id="sReading">' +
          [['ltr', 'Left to right (western, manhwa)'], ['rtl', 'Right to left (manga)']].map(r => '<option value="' + r[0] + '"' + ((p.reading || 'ltr') === r[0] ? " selected" : "") + '>' + r[1] + '</option>').join("") + '</select>' : "") +
        (recap ? '<label>Style</label><select id="sStyle">' +
          ['retell', 'commentary', 'mixed'].map(s => '<option value="' + s + '"' + (p.style === s ? " selected" : "") + '>' + s + '</option>').join("") +
          '</select>' : "") +
        '<div class="form-row">' +
          '<div><label>Target length</label><input id="sTarget" value="' + esc(p.target_length || "") + '" placeholder="8:00"></div>' +
          '<div><label>Platform</label><select id="sPlatform">' +
            ['youtube', 'tiktok', 'both'].map(s => '<option value="' + s + '"' + (p.platform === s ? " selected" : "") + '>' + s + '</option>').join("") +
          '</select></div>' +
        '</div>' +
        '<label>Voice text style (tags)</label><select id="sTtsMode">' +
          ['plain', 'light', 'heavy'].map(s => '<option value="' + s + '"' + (p.tts_mode === s ? " selected" : "") + '>' + s + '</option>').join("") +
        '</select>' +
        '<label>Voice card</label><input id="sVoiceCard" value="' + esc(p.voice_card || "") + '">' +
        '<label class="check"><input type="checkbox" id="sMusic"' + (p.music ? " checked" : "") + '> background music bed</label>' +
        '<label class="check"><input type="checkbox" id="sCaptions"' + (p.captions ? " checked" : "") + '> captions</label>' +
        '<button class="btn primary" style="margin-top:14px" onclick="saveProjectSettings()">Save project</button>' +
      '</div>' +
      '<div class="card">' +
        '<h3 style="margin-top:0">Render config</h3>' +
        '<div class="form-row3">' +
          '<div><label>fps</label><input id="cFps" value="' + esc(cfg.fps != null ? cfg.fps : 24) + '"></div>' +
          '<div><label>width</label><input id="cWidth" value="' + esc(cfg.width != null ? cfg.width : 1920) + '"></div>' +
          '<div><label>height</label><input id="cHeight" value="' + esc(cfg.height != null ? cfg.height : 1080) + '"></div>' +
        '</div>' +
        '<div class="form-row">' +
          '<div><label>Fill (different aspect)</label><select id="cFill">' +
            ['pad', 'blur'].map(s => '<option value="' + s + '"' + (cfg.fill === s ? " selected" : "") + '>' + s + '</option>').join("") + '</select></div>' +
          '<div><label>Music volume</label><input id="cMusicVol" value="' + esc(cfg.music_volume != null ? cfg.music_volume : 0.12) + '"></div>' +
        '</div>' +
        '<label>TikTok (w × h × fps)</label>' +
        '<div class="form-row3">' +
          '<div><input id="cTkW" value="' + esc(tk.width != null ? tk.width : 1080) + '" placeholder="width"></div>' +
          '<div><input id="cTkH" value="' + esc(tk.height != null ? tk.height : 1920) + '" placeholder="height"></div>' +
          '<div><input id="cTkFps" value="' + esc(tk.fps != null ? tk.fps : 30) + '" placeholder="fps"></div>' +
        '</div>' +
        '<label>Subtitles (chars/line × lines)</label>' +
        '<div class="form-row">' +
          '<div><input id="cSubChars" value="' + esc(sub.max_chars_per_line != null ? sub.max_chars_per_line : 42) + '" placeholder="chars/line"></div>' +
          '<div><input id="cSubLines" value="' + esc(sub.max_lines != null ? sub.max_lines : 2) + '" placeholder="lines"></div>' +
        '</div>' +
        '<details class="fold" style="margin-top:14px"' + (cfg.captions ? " open" : "") + '><summary>Captions in the Remotion video <span class="hint">style, colours, position, background</span></summary><div class="fold-body">' +
          '<label class="chk" style="margin-top:0"><input type="checkbox" id="capOn"' + (cap.enabled === false ? "" : " checked") + '> Show captions</label>' +
          '<div class="form-row">' +
            '<div><label>Style</label><select id="capStyle">' + ["karaoke", "pill", "oneword", "bold", "clean"].map(v => '<option value="' + v + '"' + ((cap.style || "karaoke") === v ? " selected" : "") + '>' + v + '</option>').join("") + '</select></div>' +
            '<div><label>Position</label><select id="capPos">' + ["bottom", "middle", "top"].map(v => '<option value="' + v + '"' + ((cap.position || "bottom") === v ? " selected" : "") + '>' + v + '</option>').join("") + '</select></div>' +
          '</div>' +
          '<div class="form-row">' +
            '<div><label>Size (1 = normal)</label><input id="capSize" type="number" step="0.05" min="0.4" max="2" value="' + esc(cap.size != null ? cap.size : 1) + '"></div>' +
            '<div><label>Letters</label><select id="capUpper">' + [["", "style default"], ["true", "UPPERCASE"], ["false", "Normal case"]].map(o => '<option value="' + o[0] + '"' + (String(cap.uppercase === undefined || cap.uppercase === null ? "" : cap.uppercase) === o[0] ? " selected" : "") + '>' + o[1] + '</option>').join("") + '</select></div>' +
          '</div>' +
          '<div class="form-row">' +
            '<div><label>Text colour</label><input id="capColor" type="color" value="' + esc(cap.color || "#ffffff") + '"></div>' +
            '<div><label>Spoken-word colour</label><input id="capHi" type="color" data-set="' + (cap.highlight ? "1" : "") + '" value="' + esc(cap.highlight || "#ffd23f") + '"></div>' +
          '</div>' +
          '<div class="form-row"><div><label>Text colour on the box / pill</label><input id="capHiText" type="color" value="' + esc(cap.highlight_text || "#111111") + '"></div><div></div></div>' +
          '<div class="form-row">' +
            '<div><label>Spoken word stands out as</label><select id="capHiMode">' + [["", "style default"], ["box", "a coloured box"], ["text", "coloured text"], ["none", "no highlight"]].map(o => '<option value="' + o[0] + '"' + ((cap.highlight_mode || "") === o[0] ? " selected" : "") + '>' + o[1] + '</option>').join("") + '</select></div>' +
            '<div><label>Panel behind the caption</label><select id="capBg">' + [["", "none"], ["box", "dark box"], ["pill", "dark pill"]].map(o => '<option value="' + o[0] + '"' + ((cap.background || "") === o[0] ? " selected" : "") + '>' + o[1] + '</option>').join("") + '</select></div>' +
          '</div>' +
          '<div class="form-row">' +
            '<div><label>Font (blank = the film font)</label><input id="capFont" value="' + esc(cap.font || "") + '" placeholder="e.g. Impact, Arial Black"></div>' +
            '<div><label>Letter outline</label><select id="capOutline">' + [["", "style default"], ["true", "on"], ["false", "off"]].map(o => '<option value="' + o[0] + '"' + (String(cap.outline === undefined || cap.outline === null ? "" : cap.outline) === o[0] ? " selected" : "") + '>' + o[1] + '</option>').join("") + '</select></div>' +
          '</div>' +
          '<p class="muted" style="margin:8px 0 0">Applies to the whole film; a segment can still override the style in the script (karaoke, pill, oneword, bold, clean, off). Render again to see it; the Voice tab has a caption preview.</p>' +
        '</div></details>' +
        (isComic() ? comicConfigCard(cfg.comic || {}) : "") +
        '<button class="btn primary" style="margin-top:14px" onclick="saveConfigSettings()">Save config</button>' +
      '</div>' +
    '</div>' +
    '<div class="section" style="margin-top:20px">' +
      '<h3>Maintenance</h3>' +
      '<div class="card">' +
        '<span class="badge ' + (state.detail.engine_current ? "good" : "amber") + '">engine ' + (state.detail.engine_current ? "up to date" : "outdated") + '</span>' +
        '<div style="margin-top:10px">' +
          '<button class="btn" onclick="syncEngine()">Update engine (recap.py)</button> ' +
          '<button class="btn ghost" onclick="apiPost(\'/api/projects/' + enc(state.current) + '/open\')">📂 Open folder</button>' +
        '</div>' +
        '<p class="muted" style="margin-top:8px">' + esc(state.detail.folder) + '</p>' +
      '</div>' +
    '</div>';
  studioLookMount(c);
  if (window.presetSettingsMount) window.presetSettingsMount(c);
}

/* ---- Settings > Studio look: dark / light and the accent colour (kept per browser) ---- */
const ACCENT_SWATCHES = [["Signal Green", "#4ADE80"], ["Electric Cobalt", "#3B82F6"], ["Editorial Vermilion", "#C83E2B"], ["Amber Gold", "#F5B83D"], ["Violet", "#A855F7"]];
function studioLookHTML() {
  const cur = localStorageGet("rs_accent"), light = document.documentElement.getAttribute("data-theme") === "light";
  return '<div class="section"><h3>Studio look</h3><div class="card"><div class="accent-controls">' +
      '<div><label style="margin-top:0">Accent colour <span class="hint" style="text-transform:none;letter-spacing:0">playhead, active badges, live tags</span></label>' +
        '<div class="accent-swatches">' + ACCENT_SWATCHES.map(([lbl, hex]) =>
          '<button type="button" class="accent-swatch' + (cur.toLowerCase() === hex.toLowerCase() ? " on" : "") + '" data-hex="' + hex + '">' +
          '<span class="swatch-dot" style="background:' + hex + '"></span><span>' + lbl + '</span></button>').join("") + '</div></div>' +
      '<div class="accent-picker-row"><label style="margin:0">Custom</label>' +
        '<input type="color" id="studioAccentPicker" value="' + esc(cur || (light ? "#166534" : "#4ADE80")) + '">' +
        '<button type="button" class="btn small ghost" id="studioAccentReset">Reset</button></div>' +
      '<div class="accent-picker-row"><label style="margin:0">Theme</label>' +
        '<select id="lookTheme" style="width:auto"><option value="dark"' + (light ? "" : " selected") + '>Dark (Obsidian Cinema)</option><option value="light"' + (light ? " selected" : "") + '>Light (Daylight Print)</option></select></div>' +
    '</div></div></div>';
}
function studioLookMount(c) {
  const sw = c.querySelectorAll(".accent-swatch"), pk = document.getElementById("studioAccentPicker");
  sw.forEach((b) => { b.onclick = () => { setStudioAccent(b.dataset.hex); pk.value = b.dataset.hex; sw.forEach((x) => x.classList.toggle("on", x === b)); }; });
  pk.oninput = () => { setStudioAccent(pk.value); sw.forEach((x) => x.classList.toggle("on", x.dataset.hex.toLowerCase() === pk.value.toLowerCase())); };
  document.getElementById("studioAccentReset").onclick = () => { resetStudioAccent(); sw.forEach((x) => x.classList.remove("on")); pk.value = document.documentElement.getAttribute("data-theme") === "light" ? "#166534" : "#4ADE80"; };
  document.getElementById("lookTheme").onchange = (e) => setTheme(e.target.value);
}

async function saveProjectSettings() {
  const recap = isRecap();
  const project = {
    module: document.getElementById("sModule").value,
    topic: document.getElementById("sTopic").value,
    target_length: document.getElementById("sTarget").value,
    platform: document.getElementById("sPlatform").value,
    tts_mode: document.getElementById("sTtsMode").value,
    voice_card: document.getElementById("sVoiceCard").value,
    music: document.getElementById("sMusic").checked,
    captions: document.getElementById("sCaptions").checked,
  };
  if (recap) project.style = document.getElementById("sStyle").value;
  if (isComic() && document.getElementById("sReading")) project.reading = document.getElementById("sReading").value;
  const res = await apiPost("/api/projects/" + enc(state.current) + "/settings", { project });
  if (res.error) { toast(res.error); return; }
  toast("Project saved ✓");
  await refreshProjects();
  await loadDetail();
  renderHeader();
  renderTab();
}

function comicConfigCard(cm) {
  const sel = (id, val, opts) => '<select id="' + id + '">' + opts.map(o => '<option value="' + o + '"' + (val === o ? " selected" : "") + '>' + o + '</option>').join("") + '</select>';
  return '<label>Comic camera (push-in zoom × swipe seconds × pages per PDF)</label>' +
    '<div class="form-row3">' +
      '<div><input id="cmZoom" value="' + esc(cm.zoom != null ? cm.zoom : 1.12) + '"></div>' +
      '<div><input id="cmEnter" value="' + esc(cm.enter_sec != null ? cm.enter_sec : 0.35) + '"></div>' +
      '<div><input id="cmPdf" value="' + esc(cm.pdf_pages != null ? cm.pdf_pages : 30) + '"></div>' +
    '</div>' +
    '<div class="form-row">' +
      '<div><label>New page entrance</label>' + sel("cmTurn", cm.page_turn || "slide", ["slide", "fade", "pop", "cut"]) + '</div>' +
      '<div><label>Next panel, same page</label>' + sel("cmSame", cm.same_panel_move || "slide", ["slide", "cut"]) + '</div>' +
    '</div>';
}

async function saveConfigSettings() {
  const config = {
    fps: parseFloat(document.getElementById("cFps").value) || 24,
    width: parseInt(document.getElementById("cWidth").value) || 1920,
    height: parseInt(document.getElementById("cHeight").value) || 1080,
    fill: document.getElementById("cFill").value,
    music_volume: parseFloat(document.getElementById("cMusicVol").value) || 0.12,
    tiktok: {
      width: parseInt(document.getElementById("cTkW").value) || 1080,
      height: parseInt(document.getElementById("cTkH").value) || 1920,
      fps: parseInt(document.getElementById("cTkFps").value) || 30,
    },
    subtitles: {
      max_chars_per_line: parseInt(document.getElementById("cSubChars").value) || 42,
      max_lines: parseInt(document.getElementById("cSubLines").value) || 2,
    },
  };
  if (document.getElementById("capStyle")) {
    const v = (id) => document.getElementById(id).value;
    const tri = (x) => (x === "" ? null : x === "true");
    config.captions = {
      enabled: document.getElementById("capOn").checked,
      style: v("capStyle"), position: v("capPos"),
      size: parseFloat(v("capSize")) || 1,
      uppercase: tri(v("capUpper")),
      color: v("capColor") === "#ffffff" ? null : v("capColor"),
      highlight: (!document.getElementById("capHi").dataset.set && v("capHi") === "#ffd23f") ? null : v("capHi"),   // untouched = follow the film accent
      highlight_text: v("capHiText") === "#111111" ? null : v("capHiText"),
      highlight_mode: v("capHiMode") || null,
      background: v("capBg") || null,
      font: v("capFont").trim() || null,
      outline: tri(v("capOutline")),
    };
  }
  if (isComic() && document.getElementById("cmZoom")) {
    config.comic = {
      zoom: parseFloat(document.getElementById("cmZoom").value) || 1.12,
      enter_sec: parseFloat(document.getElementById("cmEnter").value) || 0.35,
      page_turn: document.getElementById("cmTurn").value,
      same_panel_move: document.getElementById("cmSame").value,
      pdf_pages: parseInt(document.getElementById("cmPdf").value) || 30,
    };
  }
  const res = await apiPost("/api/projects/" + enc(state.current) + "/config", { config });
  if (res.error) { toast(res.error); return; }
  toast("Config saved ✓");
  await loadDetail();
}

async function syncEngine() {
  const res = await apiPost("/api/projects/" + enc(state.current) + "/sync", {});
  if (res.error) { toast(res.error); return; }
  toast("Engine updated ✓");
  await loadDetail();
  renderHeader();
}

/* ------------------------------------------------------------------ */
/* new project modal                                                   */
/* ------------------------------------------------------------------ */
function newProjectModal() {
  openModal(
    '<h2>New project</h2>' +
    '<label>Project name</label><input id="npName" placeholder="e.g. Solo Leveling S01E05">' +
    '<div class="form-row">' +
      '<div><label>Module</label><select id="npModule">' + moduleOpts("movie_recap") + '</select></div>' +
      '<div><label>Target length</label><input id="npTarget" placeholder="8:00"></div>' +
    '</div>' +
    '<label>Topic / title</label><input id="npTopic" placeholder="e.g. Kobe 81-point game">' +
    '<div class="form-row">' +
      '<div><label>Platform</label><select id="npPlatform">' +
        ['youtube', 'tiktok', 'both'].map(s => '<option value="' + s + '">' + s + '</option>').join("") + '</select></div>' +
      '<div><label>Voice style</label><select id="npTtsMode">' +
        ['plain', 'light', 'heavy'].map(s => '<option value="' + s + '">' + s + '</option>').join("") + '</select></div>' +
    '</div>' +
    '<label class="check"><input type="checkbox" id="npMusic"> background music bed</label>' +
    '<div style="margin-top:16px;display:flex;gap:8px;justify-content:flex-end">' +
      '<button class="btn ghost" onclick="closeModal()">Cancel</button>' +
      '<button class="btn primary" onclick="submitNewProject()">Create project</button>' +
    '</div>');
  document.getElementById("npName").focus();
}

async function submitNewProject() {
  const name = document.getElementById("npName").value.trim();
  if (!name) { toast("Enter a project name."); return; }
  const project = {
    module: document.getElementById("npModule").value,
    topic: document.getElementById("npTopic").value,
    target_length: document.getElementById("npTarget").value,
    platform: document.getElementById("npPlatform").value,
    tts_mode: document.getElementById("npTtsMode").value,
    style: "retell",
    music: document.getElementById("npMusic").checked,
    captions: true,
  };
  const res = await apiPost("/api/projects", { name, project });
  if (res.error) { toast(res.error); return; }
  closeModal();
  await refreshProjects();
  await selectProject(res.name);
}

init();














/* ------------------------------------------------------------------ */
/* API keys                                                            */
/* ------------------------------------------------------------------ */
const KEY_DEFS = [  // [env name, label, help, optional placeholder]
  ["ELEVENLABS_API_KEY", "ElevenLabs", "Best quality voices. Several keys allowed (comma-separated): the tool switches key when one runs out of credits."],
  ["MINIMAX_API_KEY", "MiniMax", "Alternative voice engine (speech-2.6-hd). Several keys allowed."],
  ["HF_TOKEN", "Hugging Face token (Pocket TTS voice cloning)", "Free. First accept the terms at huggingface.co/kyutai/pocket-tts, then make a Read token at huggingface.co/settings/tokens and paste it here (one token, starts with hf_). Restart Recap Studio after saving; the first cloning run downloads the weights, so it needs internet once.", "hf_..."],
];

function keyChips(list) {
  return list.length
    ? list.map((x) => '<span class="badge good">' + esc(x) + "</span>").join(" ")
    : '<span class="badge">not set</span>';
}

async function keysModal() {
  const data = await apiGet("/api/keys");
  const keys = data.keys || {};
  openModal(
    '<h2 style="margin-top:0">🔑 API keys</h2>' +
    '<p class="muted">Saved on this computer in <code>keys.env</code> and used by every project. ' +
    'Saved keys are never shown in full (only the last 4 characters). ' +
    '<b>Edge-TTS needs no key</b> - it is free.</p>' +
    KEY_DEFS.map(([name, label, help, ph]) =>
      '<div class="card" style="margin-bottom:12px">' +
        '<div style="display:flex;justify-content:space-between;align-items:center"><b>' + label + '</b>' +
        '<span>' + keyChips(keys[name] || []) + '</span></div>' +
        '<div class="muted" style="margin:6px 0">' + help + '</div>' +
        '<label>' + ((keys[name] || []).length ? "Replace with (leave blank to keep what is saved)" : "Paste key(s)") + '</label>' +
        '<div style="display:flex;gap:8px">' +
          '<input type="password" autocomplete="off" spellcheck="false" data-key-input="' + name + '" placeholder="' + (ph || "key1, key2, ...") + '" style="flex:1">' +
          '<button class="btn small" type="button" onclick="toggleKeyVisible(\'' + name + '\')">Show</button>' +
          ((keys[name] || []).length
            ? '<button class="btn danger small" type="button" onclick="removeKey(\'' + name + '\')">Remove</button>' : "") +
        '</div>' +
      '</div>').join("") +
    '<div style="display:flex;gap:8px;justify-content:flex-end">' +
      '<button class="btn ghost" onclick="closeModal()">Close</button>' +
      '<button class="btn primary" onclick="saveKeysFromModal()">Save keys</button>' +
    '</div>');
}

function toggleKeyVisible(name) {
  const el = document.querySelector('[data-key-input="' + name + '"]');
  if (el) el.type = el.type === "password" ? "text" : "password";
}

async function postKeys(payload) {
  const r = await apiPost("/api/keys", payload);
  if (r.error) { toast(r.error); return false; }
  state.bootstrap.tools = r.tools;
  renderTools();
  if (state.detail && state.tab === "voice") renderTab();
  return true;
}

async function saveKeysFromModal() {
  const payload = {};
  document.querySelectorAll("[data-key-input]").forEach((el) => {
    if (el.value.trim()) payload[el.dataset.keyInput] = el.value.trim();
  });
  if (!Object.keys(payload).length) { toast("Nothing to save - paste a key first."); return; }
  if (await postKeys(payload)) { toast("Keys saved."); keysModal(); }
}

async function removeKey(name) {
  if (!confirm("Remove the saved " + name + " key(s) from keys.env?")) return;
  if (await postKeys({ [name]: "" })) { toast("Removed."); keysModal(); }
}
