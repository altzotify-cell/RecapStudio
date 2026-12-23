/* F1: the Edit tab (gameplan section 36). Sources (any video / image / audio), the transcript with word numbers, the edit list on the
   picture track V1, "Build film from edit", and the revision log with "what changed since the LLM's last version".
   Hook called by app.js: editMount(container) from renderEdit. Uses apiGet / apiPost / startJob / toast / esc / enc / xhrUpload from app.js.
   Every change is saved at once through /api/projects/<p>/edit and the whole view is redrawn from the answer. */
(function () {
  let D = null, root = null, tsrc = "", T = null, pick = { i: null, o: null };
  // F2: what the Ask / paste-back / suggestions boxes hold; kept here so a redraw (or a job that ends) does not empty them
  const ui = { instr: "", answer: "", report: null, dry: false, promptMsg: "", promptText: "", showRej: false, closeSrc: "", closeFrom: "", closeTo: "",
    bText: null, bAnswer: "", bReport: null, bDry: false, bPromptMsg: "", bPromptText: "", bBuild: null, bOpen: {} };
  const url = () => "/api/projects/" + enc(state.current) + "/edit";
  const fmt = (n) => { n = +n || 0; const m = Math.floor(n / 60); return m + ":" + (n - m * 60).toFixed(2).padStart(5, "0"); };
  const q = (s) => root.querySelector(s);

  async function load() {
    try { const r = await apiGet(url()); D = r.error ? null : r; } catch (e) { D = null; }
  }
  async function act(body) {
    const r = await apiPost(url(), body);
    if (r.error) { toast(r.error); return null; }
    if (r.items) D = r; else await load();
    if (r.messages && r.messages.length) toast(r.messages.join(" "));
    if (r.notes && r.notes.length) toast(r.notes.join(" "));
    if (r.tl_message) toast(r.tl_message);
    paint();
    return r;
  }
  window.edAct = act;                              // F5b: the timeline posts its gestures through this and the tab redraws from the answer
  async function loadTranscript(sid) {
    tsrc = sid; T = null; pick = { i: null, o: null };
    if (!sid) return paintTranscript();
    try { const r = await apiGet(url() + "?transcript=" + enc(sid)); T = r.error ? null : r; } catch (e) { T = null; }
    paintTranscript();
  }

  function srcOptions(sel) {
    return D.sources.map((s) => '<option value="' + esc(s.id) + '"' + (s.id === sel ? " selected" : "") + ">" + esc(s.id + "  " + s.name) + "</option>").join("");
  }

  function paint() {
    if (!root) return;
    if (!D) { root.innerHTML = '<div class="section"><h3>Edit</h3><p class="muted">The Edit module could not be loaded. Is the Studio running the newest version?</p></div>'; return; }
    const on = D.enabled;
    let h = '<div class="section"><h3>Edit <span class="badge">revision ' + D.rev + '</span></h3>' +
      '<p class="muted" style="margin:0 0 8px">Cut footage you bring (video, images, audio) into a film. The original voice plays by default. ' +
      'Everything you touch is locked, so the LLM can never undo your hand edits.</p>' +
      '<label><input type="checkbox" id="edOn"' + (on ? " checked" : "") + '> Use the Edit module in this project ' +
      '<span class="muted">(building a film from the edit writes timeline.json, so keep it off in a normal recap project)</span></label></div>';
    if (!on) { root.innerHTML = h; q("#edOn").onchange = (e) => act({ action: "switch", value: e.target.checked }); return; }

    h += '<div id="edTimeline"></div>';                  // F5a: filled by edit_timeline.js

    // ---- sources
    h += '<div class="section"><h3>Sources</h3>' +
      '<div class="drop" id="edDrop" style="border:2px dashed var(--border,#555);border-radius:8px;padding:14px;text-align:center;margin-bottom:8px">' +
      'Drop videos, images or audio here, or <label class="btn small" style="display:inline-block">Choose files<input type="file" id="edFiles" multiple hidden></label></div>' +
      '<div style="display:flex;gap:6px;margin-bottom:8px"><input type="text" id="edPath" style="flex:1" placeholder="…or paste a full path to a file or a folder (copied in; the original is never touched)">' +
      '<button class="btn small" id="edImport">Import</button><button class="btn ghost small" id="edScan" title="Register files you copied into edit/sources yourself">Rescan</button></div>';
    if (!D.sources.length) h += '<p class="muted">No sources yet.</p>';
    else {
      h += '<table class="tbl"><tr><th>id</th><th>file</th><th>kind</th><th>length</th><th>size</th><th>words</th><th>role</th><th></th></tr>';
      D.sources.forEach((s) => {
        h += "<tr><td><b>" + esc(s.id) + "</b></td><td>" + esc(s.name) + "</td><td>" + esc(s.kind) + "</td><td>" + (s.kind === "image" ? "still" : fmt(s.dur)) +
          "</td><td>" + (s.w ? s.w + "×" + s.h : "") + (s.fps && s.kind === "video" ? " @" + s.fps : "") + "</td><td>" +
          (s.kind === "image" || !s.has_audio ? '<span class="muted">' + (s.kind === "image" ? "-" : "no audio") + "</span>" : (s.word_count ? s.word_count + " ✓" : '<span class="muted">not timed</span>')) +
          '</td><td style="white-space:nowrap">' + roleHtml(s) + '</td><td style="white-space:nowrap">' +
          (s.kind !== "image" && s.has_audio ? '<button class="btn small" data-w="' + esc(s.id) + '">Time words</button> <button class="btn ghost small" data-t="' + esc(s.id) + '">Transcript</button> ' : "") +
          '<button class="btn small" data-add="' + esc(s.id) + '">+ Add whole</button> ' +
          (s.used ? '<span class="muted">used ' + s.used + "×</span>" : '<button class="btn danger small" data-rs="' + esc(s.id) + '">Remove</button>') + "</td></tr>";
      });
      h += "</table>";
    }
    h += '<p class="muted" style="margin:6px 0 0"><b>Time words</b> runs Whisper on the original voice (needs <code>pip install faster-whisper</code>); the words become captions and let you cut by what is said.</p></div>';

    // ---- transcript
    h += '<div class="section"><h3>Transcript</h3><div id="edTr"></div></div>';

    // ---- edit list
    h += '<div class="section"><h3>Edit list <span class="muted">picture track V1 · ' + D.items.length + " item" + (D.items.length === 1 ? "" : "s") + " · " + fmt(D.total_seconds) + "</span></h3>";
    if (!D.items.length) h += '<p class="muted">Empty. Add a whole source above, or pick a range in the transcript.</p>';
    else {
      h += '<table class="tbl"><tr><th>#</th><th>id</th><th>source</th><th>in</th><th>out</th><th>speed</th><th>fit</th><th>starts</th><th>length</th><th>lock</th><th></th></tr>';
      D.items.forEach((it, n) => {
        const img = it.kind === "image";
        h += '<tr data-id="' + esc(it.id) + '"><td>' + (n + 1) + "</td><td><b>" + esc(it.id) + '</b> <span class="muted">' + (it.by === "you" ? "you" : "LLM") + "</span></td><td>" + esc(it.src + " " + (it.src_name || "")) + "</td>" +
          (img ? '<td colspan="2"><input type="number" class="ed-f" data-f="dur" step="0.1" min="0.1" value="' + it.dur + '" style="width:70px"> s still</td>'
               : '<td><input type="number" class="ed-f" data-f="in" step="0.05" min="0" value="' + it["in"] + '" style="width:76px"></td><td><input type="number" class="ed-f" data-f="out" step="0.05" min="0" value="' + it.out + '" style="width:76px"></td>') +
          '<td>' + (img ? "" : '<input type="number" class="ed-f" data-f="speed" step="0.25" min="0.25" max="4" value="' + it.speed + '" style="width:58px">') + "</td>" +
          '<td><select class="ed-f" data-f="fit"><option value="">default</option>' + ["fill", "fit", "blur-fill"].map((m) => '<option' + (it.fit === m ? " selected" : "") + ">" + m + "</option>").join("") + "</select></td>" +
          "<td>" + fmt(it.start) + "</td><td>" + it.seconds.toFixed(2) + 's</td><td><input type="checkbox" class="ed-lock"' + (it.lock ? " checked" : "") + ' title="Locked: the LLM cannot move, change or delete it"></td>' +
          '<td style="white-space:nowrap"><button class="btn ghost small" data-up="' + n + '">↑</button><button class="btn ghost small" data-dn="' + n + '">↓</button> <button class="btn danger small" data-rm="' + esc(it.id) + '">✕</button></td></tr>';
      });
      h += "</table>";
    }
    if (D.problems.length) h += '<div class="warn" style="margin-top:8px"><b>Fix before building:</b><ul style="margin:4px 0 0 18px">' + D.problems.map((p) => "<li>" + esc(p) + "</li>").join("") + "</ul></div>";
    h += '<div style="margin-top:10px"><button class="btn primary" id="edBuild"' + (D.items.length && !D.problems.length ? "" : " disabled") + '>Build film from edit</button> ' +
      '<button class="btn" id="edBuild9"' + (D.items.length && !D.problems.length ? "" : " disabled") + ' title="Builds timeline_9x16.json (1080x1920) without touching 16:9 timeline.json">Build 9:16 film</button> ' +
      (D.film_built ? (D.film_stale ? '<span class="badge amber">film is behind the edit</span>' : '<span class="badge">film is up to date</span>') : '<span class="muted">not built yet</span>') +
      ' <span class="muted">then use Run steps → Render, or the preview pane.</span></div>' +
      '<div style="margin-top:8px"><button class="btn" id="edXml"' + (D.items.length && !D.problems.length ? "" : " disabled") + '>Premiere XML</button> <button class="btn" id="edVpj"' + (D.items.length && !D.problems.length ? "" : " disabled") +
      '>VideoPad project</button> <span class="muted">every cut as a real clip, the original voice, music and sound effects (scenes, characters and caption looks are in the Remotion render).</span></div></div>';


    h += voiceHtml();
    h += tracksHtml();

    h += briefHtml();                                     // G2: Freestyle brief-first

    // ---- F2: ask an LLM to edit (prompt, paste-back, plain report)
    h += '<div class="section"><h3>Ask an LLM to edit <span class="muted">you paste, you check, you apply</span></h3>' +
      '<p class="muted" style="margin:0 0 8px">1. Say what you want. 2. <b>Copy prompt</b> and paste it into your LLM chat (it carries the transcript, the edit, your hand edits and the answer format; ' +
      'attach the contact sheets below if the footage has no speech). 3. Paste its answer here, <b>Check</b> it (nothing changes), then <b>Apply</b>. Locked items are never moved, changed or deleted.</p>' +
      '<input type="text" id="edInstr" style="width:100%;margin-bottom:6px" placeholder="e.g. Make it about 60 seconds, keep the part about the budget, remove retakes and dead air" value="' + esc(ui.instr) + '">' +
      '<div style="margin-bottom:8px"><button class="btn primary" id="edCopy">Copy prompt for the LLM</button> <span class="muted" id="edPromptMsg">' + esc(ui.promptMsg) + "</span></div>" +
      (ui.promptText ? '<details open style="margin-bottom:8px"><summary>The prompt (copy it by hand if the button could not)</summary><textarea id="edPromptTxt" rows="6" readonly style="width:100%;font-family:monospace;font-size:12px">' + esc(ui.promptText) + "</textarea></details>" : "") +
      '<textarea id="edAns" rows="6" style="width:100%;font-family:monospace;font-size:12px" placeholder="Paste the LLM\'s answer here (the part starting with { is enough)">' + esc(ui.answer) + "</textarea>" +
      '<div style="margin:6px 0"><button class="btn" id="edCheck">Check answer (changes nothing)</button> <button class="btn primary" id="edApply">Apply answer</button> ' +
      '<button class="btn ghost small" id="edAnsClear">Clear</button></div>' + reportHtml() + "</div>";

    // ---- F2: cut suggestions
    h += '<div class="section"><h3>Cut suggestions <span class="muted">found from the transcript, nothing is cut until you accept</span></h3>' +
      '<div style="margin-bottom:8px"><button class="btn" id="edFind"' + (D.words_ready ? "" : " disabled") + ' title="Fillers (um, uh), long pauses, retakes and stutters">Find suggestions</button> ' +
      (D.words_ready ? "" : '<span class="muted">Needs word timings: use Time words on a source with speech first.</span>') + "</div>" + suggestHtml() + "</div>";

    // ---- F2: contact sheets
    h += '<div class="section"><h3>Contact sheets <span class="muted">stills with times burned in: what an LLM can look at instead of the video</span></h3>' +
      '<div style="margin-bottom:8px"><button class="btn" id="edSheets"' + (D.sources.length ? "" : " disabled") + '>Make contact sheets</button> ' +
      '<label class="muted"><input type="checkbox" id="edSheetsForce"> redo the ones that exist</label> ' +
      '<span class="muted">One sheet per source, and sheets of the edit itself: one tile per cut, with its id and film time.</span></div>' + needHtml() +
      '<div style="margin-bottom:8px">Closer look: <select id="edCloseSrc">' + D.sources.filter((x) => x.kind === "video").map((x) => '<option value="' + esc(x.id) + '"' + (ui.closeSrc === x.id ? " selected" : "") + ">" + esc(x.id + " " + x.name) + "</option>").join("") + "</select> " +
      'from <input type="number" id="edCloseFrom" min="0" step="1" style="width:70px" value="' + esc(ui.closeFrom) + '"> to <input type="number" id="edCloseTo" min="1" step="1" style="width:70px" value="' + esc(ui.closeTo) + '"> seconds ' +
      '<button class="btn small" id="edClose">Make a closer sheet</button></div>' + sheetsHtml() + "</div>";

    // ---- revisions
    h += '<div class="section"><h3>What changed</h3><p class="muted" style="margin:0 0 6px">This block goes into every prompt, so the LLM knows about your hand edits (LLM last saw revision ' + D.llm_seen + ").</p>" +
      '<pre style="white-space:pre-wrap;margin:0 0 8px">' + esc(D.changes_block) + '</pre><details><summary>Revision log (' + D.revisions.length + ")</summary><table class=\"tbl\">" +
      D.revisions.map((r) => "<tr><td>" + r.rev + "</td><td>" + esc(r.t) + "</td><td>" + (r.by === "you" ? "you" : "LLM") + "</td><td>" + esc(r.desc) + "</td></tr>").join("") + "</table></details></div>";
    root.innerHTML = h;
    wire();
    paintTranscript();
    if (window.edTimelineMount) window.edTimelineMount(q("#edTimeline"), D);
  }


  // ---- F4: the replacement voice
  const VSTATE = { ready: ["ready", ""], missing: ["not made yet", "amber"], stale: ["out of date", "amber"], original: ["original", ""] };
  function voiceKindOf(v) { v = v || "original"; return v === "original" ? "original" : (v.indexOf("file:") === 0 ? "file" : v.replace(/^tts:/, "").split(":")[0]); }
  function voiceIdOf(v) { v = v || ""; if (v.indexOf("file:") === 0) return v.slice(5); const p = v.replace(/^tts:/, "").split(":"); return p.slice(1).join(":"); }
  function voiceString(kind, id) { return kind === "original" ? "original" : kind === "file" ? "file:" + id : "tts:" + kind + (id ? ":" + id : ""); }
  function voiceHtml() {
    const V = D.voice;
    if (!V || !D.items.length) return "";
    const engs = V.engines.map((e) => '<option value="' + e + '">' + (e === "tone" ? "tone (a beep per word, offline timing check)" : e) + "</option>").join("");
    const last = (V.last || "tts:tone").replace(/^tts:/, "").split(":");
    let h = '<div class="section"><h3>Voice <span class="badge">' + esc(V.mode) + "</span> " + (V.to_make ? '<span class="badge amber">' + V.to_make + " to make</span>" : "") + "</h3>" +
      '<p class="muted" style="margin:0 0 8px">Every item plays the <b>original voice</b> by default. Give one item (or the whole film) another voice: a computer voice (the engines of this project) or an audio file you imported. ' +
      "The picture stays; the original sound is kept on its own switched-off lane in the exports. The words of captions and everything placed on a word follow the new voice. " +
      "<b>Make voices</b> first, then <b>Build film from edit</b>.</p>" +
      '<label><input type="checkbox" id="edVoiceOn"' + (V.enabled ? " checked" : "") + '> Replacement voices allowed <span class="muted">(config edit.voice.enabled; off = a build refuses items that have one)</span></label>' +
      '<div style="margin:8px 0;display:flex;gap:6px;flex-wrap:wrap;align-items:center"><b>Whole film</b> <select id="edVEng">' + engs + '</select>' +
      '<input type="text" id="edVId" style="width:200px" placeholder="voice id (empty = project voice)" value="' + esc(last.slice(1).join(":")) + '">' +
      '<button class="btn small" id="edVAll">Replace whole film</button> <button class="btn ghost small" id="edVOrigAll">Whole film back to original</button></div>';
    if (V.replaced) {
      h += '<div style="margin:6px 0"><button class="btn primary" id="edVMake">Make voices</button> <label class="muted"><input type="checkbox" id="edVForce"> redo the ones that are made</label></div>';
    }
    h += '<table class="tbl"><tr><th>id</th><th>voice</th><th>id / file</th><th>text to say <span class="muted">(empty = its own words)</span></th><th>length</th><th>state</th><th></th></tr>';
    D.items.forEach((it) => {
      const k = voiceKindOf(it.voice), st = VSTATE[it.voice_state] || VSTATE.original;
      h += '<tr data-vid="' + esc(it.id) + '"><td><b>' + esc(it.id) + "</b></td>" +
        '<td><select class="vd-kind"><option value="original"' + (k === "original" ? " selected" : "") + ">original</option>" +
        V.engines.map((e) => '<option value="' + e + '"' + (k === e ? " selected" : "") + ">" + e + "</option>").join("") +
        '<option value="file"' + (k === "file" ? " selected" : "") + ">audio file</option></select></td>" +
        '<td><input type="text" class="vd-id" list="edVFiles" style="width:150px" value="' + esc(voiceIdOf(it.voice)) + '"></td>' +
        '<td><input type="text" class="vd-say" style="width:100%;min-width:220px" value="' + esc(it.say || "") + '" placeholder="' + esc((it.voice_text || "").slice(0, 80)) + '"></td>' +
        "<td>" + it.seconds.toFixed(2) + 's <select class="vd-fit" title="auto: close to the picture length = stretched to fit, else the picture follows the voice">' +
        ["auto", "grow", "fit"].map((m) => "<option" + ((it.voice_fit || "auto") === m ? " selected" : "") + ">" + m + "</option>").join("") + "</select></td>" +
        '<td><span class="badge ' + st[1] + '">' + st[0] + "</span></td>" +
        '<td style="white-space:nowrap"><button class="btn small" data-vset="' + esc(it.id) + '">Set</button> ' + (k !== "original" ? '<button class="btn ghost small" data-vorig="' + esc(it.id) + '">Original</button>' : "") + "</td></tr>";
    });
    h += "</table><datalist id=\"edVFiles\">" + V.audio_sources.map((x) => '<option value="' + esc(x.id) + '">' + esc(x.name || "") + "</option>").join("") + "</datalist>";
    if (V.problems.length) h += '<div class="warn" style="margin-top:8px">' + V.problems.map(esc).join("<br>") + "</div>";
    return h + "</div>";
  }
  // ---- G2: Freestyle brief-first (freestyle_brief.py): brief -> script + shot list -> find pictures -> approve -> build
  const B_STATE = { wanted: ["needs a picture", "amber"], found: ["picture waiting for your OK", "amber"], approved: ["approved", "green"], skipped: ["skipped", ""] };
  function briefHtml() {
    const B = D.brief;
    if (!B || !B.enabled) return "";
    if (ui.bText === null) ui.bText = B.brief || "";
    const c = B.counts;
    let h = '<div class="section" id="edBrief"><h3>Brief <span class="muted">Freestyle, brief-first: you say what the film is, an LLM writes the script and shot list, you find and approve the pictures</span> ' +
      (c.shots ? '<span class="badge">' + c.shots + " shots</span> " + (c.wanted + c.found ? '<span class="badge amber">' + (c.wanted + c.found) + " need you</span>" : "") : "") + "</h3>" +
      '<p class="muted" style="margin:0 0 8px">1. Write the brief. 2. <b>Copy brief prompt</b>, paste it into your LLM, paste its answer below and <b>Apply</b>. 3. For every shot open a search, paste a link (and a time range) or attach a file, then <b>Approve</b>. ' +
      "4. <b>Build into the edit</b>. Narration is a generated voice (<b>Make voices</b> in the Voice box); shots marked <i>your voice</i> play your own recording. Nothing is downloaded unless you press Download.</p>" +
      '<textarea id="bText" rows="3" style="width:100%" placeholder="e.g. A 60 second explainer about how bees make honey, calm tone, for kids. Use my intro (s1) as it is.">' + esc(ui.bText) + "</textarea>" +
      '<div style="margin:6px 0;display:flex;gap:6px;flex-wrap:wrap;align-items:center"><button class="btn primary" id="bCopy">Copy brief prompt</button> ' +
      'narrator voice <input type="text" id="bVoice" style="width:230px" placeholder="tts:edge:en-US-GuyNeural (empty = project voice)" value="' + esc(B.voice || "") + '"> ' +
      '<span class="muted" id="bPromptMsg">' + esc(ui.bPromptMsg) + "</span></div>" +
      (ui.bPromptText ? '<details open style="margin-bottom:8px"><summary>The brief prompt (copy it by hand if the button could not)</summary><textarea id="bPromptTxt" rows="5" readonly style="width:100%;font-family:monospace;font-size:12px">' + esc(ui.bPromptText) + "</textarea></details>" : "") +
      '<textarea id="bAns" rows="4" style="width:100%;font-family:monospace;font-size:12px" placeholder="Paste the LLM\'s script and shot list here (the part starting with { is enough)">' + esc(ui.bAnswer) + "</textarea>" +
      '<div style="margin:6px 0"><button class="btn" id="bCheck">Check answer (changes nothing)</button> <button class="btn primary" id="bApply">Apply answer</button> <button class="btn ghost small" id="bAnsClear">Clear</button></div>';
    if (ui.bReport) {
      const r = ui.bReport;
      h += '<div class="' + (ui.bDry ? "warn" : "ok") + '" style="margin:6px 0">' + (ui.bDry ? "Checked (nothing changed): " : "Applied: ") + (r.say ? esc(r.say) + " " : "") + r.shots + " shots in " + r.sections +
        " sections (" + r.generated + " generated voice, " + r.original + " your voice)." + ((r.notes || []).length ? "<ul>" + r.notes.map((n) => "<li>" + esc(n) + "</li>").join("") + "</ul>" : "") + "</div>";
    }
    if (B.problems && B.problems.length) h += '<div class="warn">' + B.problems.map(esc).join("<br>") + "</div>";
    B.sections.forEach((sec) => {
      h += '<h4 style="margin:12px 0 4px">' + esc(sec.id) + " " + esc(sec.title) + "</h4>";
      sec.shots.forEach((sh) => { h += shotHtml(sh); });
    });
    if (c.shots) {
      h += '<div style="margin:10px 0;display:flex;gap:6px;flex-wrap:wrap;align-items:center">' +
        '<button class="btn" id="bApproveAll"' + (c.found ? "" : " disabled") + ">Approve all waiting pictures (" + c.found + ")</button> " +
        '<button class="btn primary" id="bBuild"' + (c.to_build ? "" : " disabled") + ">Build into the edit (" + c.to_build + " new or changed)</button> " +
        '<span class="muted">Built shots keep their place; locked items and your hand edits are never touched.</span></div>';
    }
    if (ui.bBuild) {
      const r = ui.bBuild;
      h += '<div class="ok" style="margin:6px 0">Built: film ' + r.seconds_before + " s → " + r.seconds_after + " s. " +
        (r.waiting.length ? "Still waiting for a picture or approval: " + r.waiting.map(esc).join(", ") + ". " : "") +
        (r.skipped.length ? "Skipped: " + r.skipped.map(esc).join(", ") + ". " : "") +
        (r.locked.length ? "Locked, left as they are: " + r.locked.map(esc).join(", ") + ". " : "") +
        (r.voices_to_make ? "Now click <b>Make voices</b> (" + r.voices_to_make + "). " : "") +
        ((r.notes || []).length ? "<ul>" + r.notes.map((n) => "<li>" + esc(n) + "</li>").join("") + "</ul>" : "") + "</div>";
    }
    if (B.log.length) h += '<details style="margin-top:6px"><summary class="muted">Brief history (what the LLM is told changed)</summary><ul class="muted">' + B.log.map((e) => "<li>rev " + e.rev + ", " + (e.by === "you" ? "you" : "LLM") + ": " + esc(e.desc) + "</li>").join("") + "</ul></details>";
    return h + "</div>";
  }
  function shotHtml(sh) {
    const st = sh.original_flag ? ["your own voice, no search needed", "green"] : (B_STATE[sh.status] || ["", ""]);
    let h = '<div class="card" data-shot="' + esc(sh.id) + '" style="border:1px solid var(--border,#444);border-radius:8px;padding:8px;margin:6px 0">' +
      "<div><b>" + esc(sh.id) + '</b> <span class="badge ' + st[1] + '">' + st[0] + "</span>" +
      (sh.built_now ? ' <span class="badge green">in the edit as ' + esc(sh.item) + (sh.item_locked ? " 🔒" : "") + "</span>" : sh.item ? ' <span class="badge amber">in the edit as ' + esc(sh.item) + ", out of date</span>" : "") + "</div>";
    if (sh.original_flag) {
      const o = sh.original;
      return h + '<div class="muted">plays ' + esc(o.src) + " " + esc(o.words || fmt(o.in) + "–" + fmt(o.out)) + " as recorded" + (sh.need ? " · " + esc(sh.need) : "") + "</div></div>";
    }
    h += '<div style="margin:4px 0">Narration <textarea class="b-f" data-f="say" rows="2" style="width:100%">' + esc(sh.say) + "</textarea></div>" +
      '<div class="muted">Picture (' + esc(sh.kind) + "): " + esc(sh.need) + "</div>" +
      '<div style="margin:4px 0">Search words <input type="text" class="b-f" data-f="queries" style="width:70%" value="' + esc((sh.queries || []).join(" | ")) + '"></div>';
    h += '<div style="margin:4px 0">' + (sh.links || []).map((l) => '<a href="' + esc(l.url) + '" target="_blank" rel="noopener">' + esc(l.label) + "</a>").join(" · ") + "</div>";
    if (sh.status === "skipped") return h + '<button class="btn small" data-bact="brief_unskip">Unskip</button></div>';
    if (sh.src) h += '<div style="margin:4px 0">Picture: <b>' + esc(sh.src) + "</b> " + esc(sh.src_name || "") + (sh.url ? ' <span class="muted">' + esc(sh.url.slice(0, 60)) + "</span>" : "") + "</div>";
    h += '<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:4px">';
    if (sh.status === "wanted") {
      h += '<input type="text" class="b-url" placeholder="paste a link (video or image)" style="width:260px"> <input type="text" class="b-rng" placeholder="1:42-1:51 (video)" style="width:110px"> ' +
        '<button class="btn small" data-bdl>Download</button> ' +
        '<input type="text" class="b-path" placeholder="…or a file path" style="width:220px"> <button class="btn small" data-bfile>Attach file</button> ' +
        '<select class="b-src"><option value="">…or a source already imported</option>' + D.sources.filter((x) => x.kind !== "audio").map((x) => '<option value="' + esc(x.id) + '">' + esc(x.id + " " + x.name) + "</option>").join("") + "</select> ";
    }
    if (sh.status === "found") h += '<button class="btn primary small" data-bact="brief_approve">Approve</button> ';
    if (sh.status === "found" || sh.status === "approved") h += '<button class="btn small" data-bact="brief_reject">Pick another</button> ';
    h += '<button class="btn ghost small" data-bact="brief_skip">Skip this shot</button></div></div>';
    return h;
  }
  function wireBrief() {
    const B = D.brief;
    if (!B || !B.enabled || !q("#bText")) return;
    q("#bText").oninput = (e) => { ui.bText = e.target.value; };
    q("#bAns").oninput = (e) => { ui.bAnswer = e.target.value; };
    q("#bAnsClear").onclick = () => { ui.bAnswer = ""; ui.bReport = null; paint(); };
    q("#bCopy").onclick = async () => {
      const r = await apiPost(url(), { action: "brief_prompt", brief: ui.bText, voice: q("#bVoice").value });
      if (r.error) { toast(r.error); return; }
      ui.bPromptText = r.prompt;
      let copied = false;
      try { await navigator.clipboard.writeText(r.prompt); copied = true; } catch (e) { copied = false; }
      ui.bPromptMsg = (copied ? "Copied " : "Prompt ready (copy it from the box below) ") + "(" + r.chars.toLocaleString() + " characters)." + ((r.warnings || []).length ? " " + r.warnings.join(" ") : "");
      if (q("#bVoice").value.trim()) await apiPost(url(), { action: "brief_set", brief: ui.bText, voice: q("#bVoice").value });
      await load(); paint();
      const t = q("#bPromptTxt"); if (t && !copied) { t.focus(); t.select(); }
    };
    const send = async (action) => {
      if (!ui.bAnswer.trim()) { toast("Paste the LLM's answer first."); return; }
      const r = await apiPost(url(), { action, text: ui.bAnswer });
      if (r.error) { toast(r.error); return; }
      D = r; ui.bReport = r.brief_report; ui.bDry = !!r.dry;
      if (!r.dry) ui.bAnswer = "";
      paint();
      toast(r.dry ? "Checked: nothing was changed." : "Script and shot list saved.");
    };
    q("#bCheck").onclick = () => send("brief_check");
    q("#bApply").onclick = () => send("brief_apply");
    const aa = q("#bApproveAll"); if (aa) aa.onclick = () => act({ action: "brief_approve_all" });
    const bb = q("#bBuild");
    if (bb) bb.onclick = async () => {
      const r = await act({ action: "brief_build" });
      if (r && r.brief_build) { ui.bBuild = r.brief_build; paint(); toast(r.changed ? "Built into the edit." : "Nothing needed building."); }
    };
    root.querySelectorAll("#edBrief [data-shot]").forEach((card) => {
      const id = card.dataset.shot;
      card.querySelectorAll("[data-bact]").forEach((b) => b.onclick = () => act({ action: b.dataset.bact, ids: [id] }));
      card.querySelectorAll(".b-f").forEach((el) => el.onchange = () => {
        const body = { action: "brief_edit_shot", id };
        body[el.dataset.f] = el.dataset.f === "queries" ? el.value.split("|").map((x) => x.trim()).filter(Boolean) : el.value;
        act(body);
      });
      const dl = card.querySelector("[data-bdl]");
      if (dl) dl.onclick = () => {
        const u = card.querySelector(".b-url").value.trim();
        if (!u) { toast("Paste a link first."); return; }
        startJob("brief_collect", { only: id, source: u, range: card.querySelector(".b-rng").value.trim() }, "Download a picture for shot " + id);
      };
      const fl = card.querySelector("[data-bfile]");
      if (fl) fl.onclick = () => act({ action: "brief_attach_file", id, path: card.querySelector(".b-path").value });
      const sl = card.querySelector(".b-src");
      if (sl) sl.onchange = () => { if (sl.value) act({ action: "brief_attach_source", id, source: sl.value }); };
    });
  }

  function wireVoice() {
    const on = q("#edVoiceOn");
    if (!on) return;
    on.onchange = () => act({ action: "voice_switch", value: on.checked });
    const eng = q("#edVEng"), last = ((D.voice.last || "tts:tone").replace(/^tts:/, "").split(":")[0]);
    if (eng) eng.value = D.voice.engines.indexOf(last) >= 0 ? last : "tone";
    q("#edVAll").onclick = () => act({ action: "set_voice", all: true, voice: voiceString(eng.value, q("#edVId").value.trim()) });
    q("#edVOrigAll").onclick = () => act({ action: "use_original", all: true });
    const mk = q("#edVMake");
    if (mk) mk.onclick = () => startJob("edit_voice", q("#edVForce").checked ? { force: true } : {}, "Make replacement voices");
    root.querySelectorAll("[data-vset]").forEach((b) => b.onclick = () => {
      const tr = b.closest("tr"), kind = tr.querySelector(".vd-kind").value, id = tr.querySelector(".vd-id").value.trim();
      if (kind === "file" && !id) { toast("Type the audio source id (like s3) in the id / file box."); return; }
      if (kind === "original") { act({ action: "use_original", id: b.dataset.vset }); return; }
      act({ action: "set_voice", id: b.dataset.vset, voice: voiceString(kind, id), say: tr.querySelector(".vd-say").value, fit: tr.querySelector(".vd-fit").value });
    });
    root.querySelectorAll("[data-vorig]").forEach((b) => b.onclick = () => act({ action: "use_original", id: b.dataset.vorig }));
  }

  // ---- G1: source roles and Freestyle layouts
  function roleHtml(s) {
    const have = (s.role || "").split(",").filter(Boolean);
    return (D.roles || []).filter((r) => s.kind !== "audio" ? r !== "music" : r === "music").map((r) =>
      '<label class="muted" style="margin-right:6px"><input type="checkbox" class="ed-role" data-src="' + esc(s.id) + '" data-r="' + r + '"' + (have.includes(r) ? " checked" : "") + "> " + r + "</label>").join("");
  }
  function needHtml() {
    const n = D.need_sheets || [];
    if (!n.length) return "";
    return '<div class="warn" style="margin:8px 0">The LLM asked for closer sheets: ' + n.map((r) => esc(r.source) + " " + r.from + "–" + r.to + " s (a frame about every " + r.every + " s)").join("; ") +
      '. <button class="btn small" id="edNeedBuild">Build the sheets it asked for</button> <button class="btn ghost small" id="edNeedClear">Dismiss</button></div>';
  }
  function layoutWhat(it) {
    const K = D.layouts || [], sc = D.sources.filter((x) => x.kind !== "audio");
    return '<select class="ed-f" data-f="layout">' + opts(K, it.layout) + "</select> screen <select class=\"ed-f\" data-f=\"screen\">" +
      sc.map((x) => '<option value="' + esc(x.id) + '"' + (x.id === it.screen ? " selected" : "") + ">" + esc(x.id + " " + x.name) + "</option>").join("") + "</select> from " + inp("screen_in", it.screen_in || 0, 58, "number", ' step="0.1" min="0"') +
      " s &times;" + inp("screen_speed", it.screen_speed == null ? 1 : it.screen_speed, 46, "number", ' step="0.05" min="0.25" max="4"') +
      ' <select class="ed-f" data-f="shape">' + opts(D.shapes || [], it.shape) + '</select> <select class="ed-f" data-f="corner">' + opts(D.corners || [], it.corner) + "</select> size " + inp("bubble", it.bubble == null ? 0.22 : it.bubble, 50, "number", ' step="0.02" min="0.08" max="0.6"') +
      (it.zoom ? ' <span class="muted">zoom ' + [it.zoom.x, it.zoom.y, it.zoom.w, it.zoom.h].join(", ") + "</span>" : "");
  }

  // ---- F3: the other tracks (b-roll, scenes, caption looks, characters, music, sound effects)
  const TRACK_NAMES = { V2: "b-roll", G1: "graphics", C1: "character", A2: "music", A3: "sound effect" };
  function opts(list, sel, blank) {
    return (blank ? '<option value="">' + esc(blank) + "</option>" : "") + list.map((x) => "<option" + (x === sel ? " selected" : "") + ">" + esc(x) + "</option>").join("");
  }
  function inp(f, v, w, type, extra) {
    return '<input class="ed-f" data-f="' + f + '" type="' + (type || "text") + '" value="' + esc(v == null ? "" : v) + '" style="width:' + (w || 70) + 'px"' + (extra || "") + ">";
  }
  function trackRow(it) {
    const k = it.kind || "clip", K = D.kit || { looks: [], compositions: [], characters: [], sounds: [] };
    let what = "";
    if (k === "scene") what = inp("brief", it.brief, 260) + " " + '<select class="ed-f" data-f="composition">' + opts(K.compositions, it.composition, "auto") + "</select>";
    else if (k === "layout") what = layoutWhat(it);
    else if (k === "captions") what = 'look <select class="ed-f" data-f="look">' + opts(K.looks, it.look) + "</select>";
    else if (k === "character") what = '<select class="ed-f" data-f="character">' + opts(K.characters.concat(K.characters.includes(it.character) ? [] : [it.character]), it.character) + "</select> " +
      '<select class="ed-f" data-f="pos">' + opts(["left", "center", "right"], it.pos, "auto") + '</select> <select class="ed-f" data-f="size">' + opts(["s", "m", "l"], it.size) + "</select> " +
      '<label><input type="checkbox" class="ed-b" data-f="speaker"' + (it.speaker ? " checked" : "") + "> speaks</label>" + (it.cues && it.cues.length ? ' <span class="muted">' + it.cues.map((c) => esc(c.action) + "@" + c.at + "s").join(", ") + "</span>" : "");
    else if (k === "sfx") what = '<input class="ed-f" data-f="sound" list="edSounds" value="' + esc(it.sound) + '" style="width:170px"> vol ' + inp("vol", it.vol == null ? 1 : it.vol, 54, "number", ' step="0.1" min="0" max="3"') + ' <label><input type="checkbox" class="ed-b" data-f="mute"' + (it.mute ? " checked" : "") + "> mute</label>";
    else if (k === "music") what = esc(it.src + " " + ((D.sources.find((x) => x.id === it.src) || {}).name || "")) + " vol " + inp("vol", it.vol == null ? 1 : it.vol, 54, "number", ' step="0.1" min="0" max="3"') + " fade in " + inp("fade_in", it.fade_in || 0, 50, "number", ' step="0.5" min="0"') + " out " + inp("fade_out", it.fade_out || 0, 50, "number", ' step="0.5" min="0"') + ' <label><input type="checkbox" class="ed-b" data-f="loop"' + (it.loop ? " checked" : "") + "> loop</label>";
    else what = esc(it.src + " " + ((D.sources.find((x) => x.id === it.src) || {}).name || "")) + (it.out ? " " + inp("in", it["in"], 60, "number", ' step="0.05" min="0"') + "–" + inp("out", it.out, 60, "number", ' step="0.05" min="0"') : " still");
    const a = it.anchor;
    const when = 'at ' + inp("at", it.at == null ? "" : it.at, 62, "number", ' step="0.1" min="0"') + " s &nbsp;or word " + inp("word", a ? a.word : "", 70) + (a ? " " + inp("offset", a.offset, 52, "number", ' step="0.1"') : "") +
      (k === "sfx" || k === "music" && !it.dur ? "" : " &nbsp;for " + inp("dur", it.dur == null ? "" : it.dur, 58, "number", ' step="0.1" min="0.1"') + " s");
    return '<tr data-id="' + esc(it.id) + '"><td><b>' + esc(it.id) + '</b> <span class="muted">' + (it.by === "you" ? "you" : "LLM") + "</span></td><td>" + (TRACK_NAMES[it.track] || it.track) + "</td><td>" + what + "</td><td>" + when +
      '</td><td><input type="checkbox" class="ed-lock"' + (it.lock ? " checked" : "") + ' title="Locked: the LLM cannot move, change or delete it"></td><td><button class="btn danger small" data-rm="' + esc(it.id) + '">✕</button></td></tr>';
  }
  function tracksHtml() {
    const K = D.kit || { looks: [], compositions: [], characters: [], sounds: [] };
    let h = '<div class="section"><h3>Other tracks <span class="muted">b-roll · graphics · captions look · characters · music · sound effects</span></h3>' +
      '<p class="muted" style="margin:0 0 8px">Things that sit on the film. Time them in film seconds, or put them on a <b>word</b> (like <code>s1:231</code>, see the transcript): they then follow the word when you re-cut the picture. ' +
      'A scene is one plate and cannot cross a cut. The whole-film caption look: <select id="edLook">' + opts(K.looks, (D.captions || {}).look, "film style (settings)") + "</select></p>";
    if (!D.other_items.length) h += '<p class="muted">Nothing here yet. Add something below, or ask the LLM (it knows these tracks).</p>';
    else h += '<table class="tbl"><tr><th>id</th><th>track</th><th>what</th><th>when</th><th>lock</th><th></th></tr>' + D.other_items.map(trackRow).join("") + "</table>";
    (D.place_notes || []).forEach((n) => { h += '<div class="warn" style="margin-top:6px">' + esc(n) + "</div>"; });
    h += '<datalist id="edSounds">' + K.sounds.map((x) => '<option value="' + esc(x) + '">').join("") + "</datalist>";
    h += '<div style="margin-top:10px;display:flex;gap:6px;flex-wrap:wrap;align-items:center"><b>Add</b> <select id="edNewKind"><option value="broll">b-roll</option><option value="scene">scene</option><option value="captions">caption look</option>' +
      '<option value="character">character</option><option value="sfx">sound effect</option><option value="music">music</option><option value="layout">screen layout (Freestyle)</option></select>' +
      '<span id="edNewFields"></span> at <input type="number" id="edNewAt" step="0.1" min="0" style="width:70px" value="0"> s <input type="text" id="edNewWord" placeholder="or word s1:231" style="width:110px">' +
      ' <button class="btn primary small" id="edNewAdd">Add</button></div></div>';
    return h;
  }
  function newFields() {
    const K = D.kit || { looks: [], compositions: [], characters: [], sounds: [] }, k = q("#edNewKind").value, vs = D.sources;
    const so = (kinds) => vs.filter((x) => kinds.includes(x.kind)).map((x) => '<option value="' + esc(x.id) + '">' + esc(x.id + " " + x.name) + "</option>").join("");
    q("#edNewFields").innerHTML = {
      broll: ' source <select id="nfSrc">' + so(["video", "image"]) + '</select> from <input id="nfIn" type="number" step="0.1" value="0" style="width:60px"> to <input id="nfOut" type="number" step="0.1" value="3" style="width:60px"> s (stills: for <input id="nfDur" type="number" step="0.1" value="3" style="width:56px"> s)',
      scene: ' brief <input id="nfBrief" type="text" style="width:240px" placeholder="what should appear and move"> for <input id="nfDur" type="number" step="0.1" value="4" style="width:56px"> s',
      captions: ' look <select id="nfLook">' + opts(K.looks) + '</select> for <input id="nfDur" type="number" step="0.5" value="6" style="width:56px"> s',
      character: ' <select id="nfChar">' + opts(K.characters) + '</select> for <input id="nfDur" type="number" step="0.5" value="4" style="width:56px"> s <label><input type="checkbox" id="nfSpeak"> speaks</label>',
      layout: ' <select id="nfLay">' + opts(D.layouts || []) + '</select> screen <select id="nfScr">' + so(["video", "image"]) + '</select> from <input id="nfSin" type="number" step="0.1" value="0" style="width:60px"> s for <input id="nfDur" type="number" step="0.5" value="6" style="width:56px"> s',
      sfx: ' sound <input id="nfSound" list="edSounds" style="width:170px" placeholder="impact/hit-01">',
      music: ' source <select id="nfSrc">' + so(["audio", "video"]) + '</select> vol <input id="nfVol" type="number" step="0.1" value="0.4" style="width:56px"> fade out <input id="nfFo" type="number" step="0.5" value="2" style="width:50px"> s',
    }[k];
  }
  function newOp() {
    const k = q("#edNewKind").value, g = (id) => (q("#" + id) ? q("#" + id).value : ""), n = (id) => parseFloat(g(id));
    const op = { op: k }, w = q("#edNewWord").value.trim();
    if (w) op.word = w; else op.at = parseFloat(q("#edNewAt").value) || 0;
    if (k === "broll") { op.src = g("nfSrc"); const s = D.sources.find((x) => x.id === op.src); if (s && s.kind === "image") op.dur = n("nfDur"); else { op.in = n("nfIn"); op.out = n("nfOut"); } }
    if (k === "scene") { op.brief = g("nfBrief"); op.dur = n("nfDur"); }
    if (k === "captions") { op.look = g("nfLook"); op.dur = n("nfDur"); }
    if (k === "character") { op.character = g("nfChar"); op.dur = n("nfDur"); op.speaker = q("#nfSpeak").checked; }
    if (k === "layout") { op.layout = g("nfLay"); op.screen = g("nfScr"); op.screen_in = n("nfSin") || 0; op.dur = n("nfDur"); }
    if (k === "sfx") op.sound = g("nfSound");
    if (k === "music") { op.src = g("nfSrc"); op.vol = n("nfVol"); op.fade_out = n("nfFo") || 0; }
    return op;
  }

  function reportHtml() {
    const r = ui.report;
    if (!r) return "";
    let h = '<div class="card" style="margin-top:8px;padding:10px"><b>' + (ui.dry ? "Check only: nothing was changed." : "Applied.") + "</b>";
    if (r.say) h += ' <span class="muted">The LLM says: ' + esc(r.say) + "</span>";
    h += "<div>Film length <b>" + fmt(r.seconds_before) + "</b> → <b>" + fmt(r.seconds_after) + "</b> · " + r.items_before + " → " + r.items_after + " picture item(s)</div>";
    if (r.applied.length) h += '<ul style="margin:6px 0 0 18px">' + r.applied.map((x) => "<li>✓ " + esc(x) + "</li>").join("") + "</ul>";
    else h += '<div class="muted">Nothing in the answer could be applied.</div>';
    if (r.skipped.length) h += '<div style="margin-top:6px"><b>Skipped (and why)</b><ul style="margin:2px 0 0 18px">' + r.skipped.map((x) => "<li>" + esc(x) + "</li>").join("") + "</ul></div>";
    if (r.problems.length) h += '<div class="warn" style="margin-top:6px"><b>Problems:</b> ' + r.problems.map(esc).join(" ") + "</div>";
    return h + "</div>";
  }

  function suggestHtml() {
    const all = D.suggestions || [], live = all.filter((x) => x.status === "new"), rej = all.filter((x) => x.status === "rejected");
    if (!all.length) return '<p class="muted">No suggestions yet. Press <b>Find suggestions</b>' + (D.items.length ? "." : " (and put a source in the edit first: suggestions only show for what is in the film).") + "</p>";
    const KN = { filler: "filler words", silence: "pauses and dead air", retake: "retakes", stutter: "stutters" }, ONE = { filler: "filler word", silence: "pause or dead air", retake: "retake", stutter: "stutter" };
    let h = '<div style="margin-bottom:8px">';
    Object.keys(KN).forEach((k) => {
      const c = (D.suggest_counts || {})[k];
      if (c) h += '<span class="badge" style="margin-right:6px">' + c.n + " " + (c.n === 1 ? ONE[k] : KN[k]) + " · " + c.saves.toFixed(1) + "s</span>" +
        (c.high ? '<button class="btn small" data-sakind="' + k + '" title="Accepts only the sure ones">Accept all sure ' + KN[k] + " (" + c.high + ")</button> " : "") + " ";
    });
    h += "</div>";
    if (!live.length) h += '<p class="muted">Nothing left to decide.</p>';
    else {
      h += '<table class="tbl"><tr><th>kind</th><th>source time</th><th>what</th><th>saves</th><th>sure?</th><th></th></tr>';
      live.forEach((x) => {
        h += '<tr data-sg="' + esc(x.id) + '"><td>' + esc(x.kind) + "</td><td>" + esc(x.src) + " " + fmt(x.a) + " → " + fmt(x.b) + "</td><td>" + (x.text ? "“" + esc(x.text) + "” " : "") +
          '<span class="muted">' + esc(x.reason) + (x.locked_by.length ? " · in locked " + esc(x.locked_by.join(", ")) + ": will be skipped" : "") + "</span></td><td>" + x.saves.toFixed(2) + 's</td><td>' +
          (x.confidence === "high" ? "yes" : '<span class="muted">maybe</span>') + '</td><td style="white-space:nowrap"><button class="btn small" data-sa="' + esc(x.id) + '">Accept</button> <button class="btn ghost small" data-sr="' + esc(x.id) + '">Reject</button></td></tr>';
      });
      h += "</table>";
    }
    if (rej.length) h += '<details' + (ui.showRej ? " open" : "") + ' id="edRej" style="margin-top:6px"><summary>' + rej.length + " rejected</summary>" +
      rej.map((x) => '<div class="muted">' + esc(x.kind + " " + x.src + " " + fmt(x.a) + " → " + fmt(x.b) + " " + (x.text || "")) + ' <button class="btn ghost small" data-su="' + esc(x.id) + '">Undo reject</button></div>').join("") + "</details>";
    return h;
  }

  function sheetsHtml() {
    const sh = D.sheets || [];
    if (!sh.length) return '<p class="muted">No sheets yet.</p>';
    return '<div style="display:flex;flex-wrap:wrap;gap:10px">' + sh.map((x) => '<div style="width:190px"><a data-zoom href="' + fileUrl(x.url) + "?v=" + Math.round(x.mtime) + '" title="' + esc(x.label) + '">' +
      '<img loading="lazy" src="' + fileUrl(x.url) + "?v=" + Math.round(x.mtime) + '" style="width:190px;height:110px;object-fit:contain;background:#111;border:1px solid var(--border,#555);border-radius:4px' + (x.stale ? ";opacity:.45" : "") + '"></a>' +
      '<div class="muted" style="font-size:11px">' + esc(x.label) + (x.stale ? ' <span class="badge amber">out of date</span>' : "") + "</div></div>").join("") + "</div>" +
      '<p class="muted" style="margin:6px 0 0">Click a sheet to see it large (arrow keys browse, Esc closes). Drag the file into your LLM chat.</p>';
  }

  function paintTranscript() {
    const el = q("#edTr");
    if (!el) return;
    const withWords = D.sources.filter((s) => s.word_count);
    if (!withWords.length) { el.innerHTML = '<p class="muted">No word timings yet. Use <b>Time words</b> on a source with speech, or import a transcript as JSON <code>[{"w":"hello","s":0.5,"e":0.8}]</code>.</p>' + importBox(); wireImport(); return; }
    if (!tsrc || !withWords.some((s) => s.id === tsrc)) { loadTranscript(withWords[0].id); return; }
    let h = '<div style="margin-bottom:6px">Source <select id="edTs">' + withWords.map((s) => '<option value="' + esc(s.id) + '"' + (s.id === tsrc ? " selected" : "") + ">" + esc(s.id + " " + s.name) + "</option>").join("") + "</select> " +
      '<span class="muted">Click a word to set <b>in</b>, click another to set <b>out</b>, then add the range.</span></div>';
    if (!T) h += '<p class="muted">Loading…</p>';
    else {
      const lo = pick.i, hi = pick.o;
      h += '<div id="edWords" style="max-height:260px;overflow:auto;line-height:1.9">';
      T.lines.forEach((ln) => {
        h += '<div><span class="muted" style="display:inline-block;width:92px">#' + ln.i0 + " · " + fmt(ln.s) + "</span>";
        for (let i = ln.i0; i <= ln.i1; i++) {
          const sel = lo !== null && hi !== null && i >= lo && i <= hi || (lo !== null && hi === null && i === lo);
          h += '<span class="ed-w" data-i="' + i + '" style="cursor:pointer;padding:0 2px;border-radius:3px;' + (sel ? "background:var(--accent,#e6a700);color:#000" : "") + '">' + esc(T.words[i].w) + "</span> ";
        }
        h += "</div>";
      });
      h += "</div>";
      if (lo !== null && hi !== null) {
        const a = T.words[lo].s, b = T.words[hi].e;
        h += '<div style="margin-top:6px">Range <b>' + fmt(a) + " → " + fmt(b) + "</b> (" + (b - a).toFixed(2) + 's) <label>pad <input type="number" id="edPad" value="0.1" step="0.05" min="0" style="width:60px"> s</label> ' +
          '<button class="btn primary small" id="edAddR">+ Add this range to the edit</button></div>';
      }
    }
    el.innerHTML = h + importBox();
    wireImport();
    const sel = el.querySelector("#edTs");
    if (sel) sel.onchange = () => loadTranscript(sel.value);
    el.querySelectorAll(".ed-w").forEach((w) => w.onclick = () => {
      const i = +w.dataset.i;
      if (pick.i === null || pick.o !== null) pick = { i, o: null };
      else if (i < pick.i) pick = { i, o: pick.i };
      else pick.o = i;
      paintTranscript();
    });
    const add = el.querySelector("#edAddR");
    if (add) add.onclick = () => {
      const pad = +(el.querySelector("#edPad").value) || 0, s = D.sources.find((x) => x.id === tsrc);
      const a = Math.max(0, T.words[pick.i].s - pad), b = Math.min(s.dur || 1e9, T.words[pick.o].e + pad);
      act({ action: "add_item", source: tsrc, in: +a.toFixed(3), out: +b.toFixed(3) });
      pick = { i: null, o: null };
    };
  }
  function importBox() {
    return D.sources.some((s) => s.kind !== "image") ? '<details style="margin-top:8px"><summary>Import a transcript you already have</summary><select id="edIs">' + srcOptions("") +
      '</select> <textarea id="edIt" rows="3" style="width:100%" placeholder=\'[{"w":"hello","s":0.5,"e":0.8}, ...]\'></textarea> <button class="btn small" id="edIb">Import words</button></details>' : "";
  }
  function wireImport() {
    const b = q("#edIb");
    if (b) b.onclick = async () => { const r = await act({ action: "import_words", source: q("#edIs").value, text: q("#edIt").value }); if (r && r.message) toast(r.message); };
  }

  function wire() {
    q("#edOn").onchange = (e) => act({ action: "switch", value: e.target.checked });
    q("#edImport").onclick = () => { const v = q("#edPath").value.trim(); if (v) act({ action: "import_path", path: v }).then(() => { q("#edPath") && (q("#edPath").value = ""); }); };
    q("#edScan").onclick = () => act({ action: "scan" });
    q("#edFiles").onchange = (e) => upload(Array.from(e.target.files));
    const drop = q("#edDrop");
    ["dragover", "dragenter"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.style.opacity = ".6"; }));
    ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.style.opacity = ""; }));
    drop.addEventListener("drop", (e) => upload(Array.from(e.dataTransfer.files || [])));
    root.querySelectorAll("[data-w]").forEach((b) => b.onclick = () => startJob("edit_words", { only: b.dataset.w }, "Time words " + b.dataset.w));
    root.querySelectorAll("[data-t]").forEach((b) => b.onclick = () => loadTranscript(b.dataset.t));
    root.querySelectorAll("[data-add]").forEach((b) => b.onclick = () => act({ action: "add_item", source: b.dataset.add }));
    root.querySelectorAll("[data-rs]").forEach((b) => b.onclick = () => act({ action: "remove_source", id: b.dataset.rs }));
    root.querySelectorAll("[data-rm]").forEach((b) => b.onclick = () => act({ action: "remove_item", id: b.dataset.rm }));
    root.querySelectorAll("[data-up]").forEach((b) => b.onclick = () => act({ action: "move_item", id: D.items[+b.dataset.up].id, to: +b.dataset.up - 1 }));
    root.querySelectorAll("[data-dn]").forEach((b) => b.onclick = () => act({ action: "move_item", id: D.items[+b.dataset.dn].id, to: +b.dataset.dn + 1 }));
    root.querySelectorAll(".ed-f").forEach((el) => el.onchange = () => {
      const id = el.closest("tr").dataset.id, f = {}; f[el.dataset.f] = el.value; act({ action: "set_item", id, fields: f });
    });
    root.querySelectorAll(".ed-role").forEach((el) => el.onchange = () => {
      const id = el.dataset.src, roles = [...root.querySelectorAll('.ed-role[data-src="' + id + '"]')].filter((x) => x.checked).map((x) => x.dataset.r);
      act({ action: "set_role", id, roles });
    });
    const nb2 = q("#edNeedBuild"), nc2 = q("#edNeedClear");
    if (nb2) nb2.onclick = () => startJob("edit_sheets", { range: "requests", force: true }, "Sheets the LLM asked for");
    if (nc2) nc2.onclick = () => act({ action: "clear_need_sheets" });
    root.querySelectorAll(".ed-lock").forEach((el) => el.onchange = () => act({ action: "set_item", id: el.closest("tr").dataset.id, fields: { lock: el.checked } }));
    root.querySelectorAll(".ed-b").forEach((el) => el.onchange = () => { const f = {}; f[el.dataset.f] = el.checked; act({ action: "set_item", id: el.closest("tr").dataset.id, fields: f }); });
    wireVoice();
    wireBrief();
    const lk = q("#edLook");
    if (lk) lk.onchange = () => act({ action: "set_captions", look: lk.value });
    const nk = q("#edNewKind");
    if (nk) { nk.onchange = newFields; newFields(); q("#edNewAdd").onclick = () => act({ action: "add_track_item", op: newOp() }); }
    const bb = q("#edBuild"), bb9 = q("#edBuild9");
    if (bb) bb.onclick = () => startJob("edit", {}, "Build film from edit");
    if (bb9) bb9.onclick = () => startJob("edit", { portrait: true }, "Build 9:16 film from edit");
    const xb = q("#edXml"), vb = q("#edVpj");
    if (xb) xb.onclick = () => startJob("edit_premiere", {}, "Premiere XML of the edit");
    if (vb) vb.onclick = () => startJob("edit_videopad", {}, "VideoPad project of the edit");

    // F2: ask an LLM
    const ins = q("#edInstr");
    if (ins) {
      ins.oninput = () => { ui.instr = ins.value; };
      q("#edAns").oninput = (e) => { ui.answer = e.target.value; };
      q("#edAnsClear").onclick = () => { ui.answer = ""; ui.report = null; paint(); };
      q("#edCopy").onclick = async () => {
        const r = await apiPost(url(), { action: "prompt", instruction: ui.instr });
        if (r.error) { toast(r.error); return; }
        ui.promptText = r.prompt;
        let copied = false;
        try { await navigator.clipboard.writeText(r.prompt); copied = true; } catch (e) { copied = false; }
        ui.promptMsg = (copied ? "Copied " : "Prompt ready (copy it from the box below) ") + "(" + r.chars.toLocaleString() + " characters)." + (r.warnings.length ? " " + r.warnings.join(" ") : "");
        await load(); paint();
        const t = q("#edPromptTxt"); if (t && !copied) { t.focus(); t.select(); }
      };
      const send = async (action) => {
        if (!ui.answer.trim()) { toast("Paste the LLM's answer first."); return; }
        const r = await apiPost(url(), { action, text: ui.answer });
        if (r.error) { if (r.report) { ui.report = r.report; ui.dry = true; paint(); } toast(r.error); return; }
        D = r; ui.report = r.report; ui.dry = !!r.dry;
        if (!r.dry && r.changed) ui.answer = "";
        paint();
        toast(r.dry ? "Checked: nothing was changed." : (r.changed ? "Applied as revision " + r.rev + "." : "Nothing in the answer could be applied."));
      };
      q("#edCheck").onclick = () => send("check_answer");
      q("#edApply").onclick = () => send("apply_answer");
    }
    // F2: suggestions
    const fb = q("#edFind");
    if (fb) fb.onclick = () => act({ action: "suggest" });
    root.querySelectorAll("[data-sa]").forEach((b) => b.onclick = () => act({ action: "suggest_accept", ids: [b.dataset.sa] }));
    root.querySelectorAll("[data-sr]").forEach((b) => b.onclick = () => act({ action: "suggest_reject", ids: [b.dataset.sr] }));
    root.querySelectorAll("[data-su]").forEach((b) => b.onclick = () => { ui.showRej = true; act({ action: "suggest_unreject", ids: [b.dataset.su] }); });
    root.querySelectorAll("[data-sakind]").forEach((b) => b.onclick = () => act({ action: "suggest_accept_kind", kind: b.dataset.sakind }));
    const rj = q("#edRej"); if (rj) rj.ontoggle = () => { ui.showRej = rj.open; };
    // F2: contact sheets
    const sb = q("#edSheets");
    if (sb) sb.onclick = () => startJob("edit_sheets", q("#edSheetsForce").checked ? { force: true } : {}, "Contact sheets of the edit");
    const cb = q("#edClose");
    if (cb) {
      ["#edCloseSrc", "#edCloseFrom", "#edCloseTo"].forEach((id) => q(id).onchange = () => { ui.closeSrc = q("#edCloseSrc").value; ui.closeFrom = q("#edCloseFrom").value; ui.closeTo = q("#edCloseTo").value; });
      cb.onclick = () => {
        const src = q("#edCloseSrc").value, a = q("#edCloseFrom").value, b = q("#edCloseTo").value;
        if (!src || a === "" || b === "" || +b <= +a) { toast("Pick a source and a range in seconds (to must be after from)."); return; }
        ui.closeSrc = src; ui.closeFrom = a; ui.closeTo = b;
        startJob("edit_sheets", { only: src, range: a + "-" + b, force: true }, "Closer sheet " + src);
      };
    }
  }

  async function upload(files) {
    for (const f of files) {
      const j = await xhrUpload("/api/projects/" + enc(state.current) + "/upload?folder=edit&name=" + enc(f.name), f, "Uploading " + f.name);
      if (j && j.error) { toast(j.error); }
    }
    if (files.length) await act({ action: "scan" });
  }

  window.editMount = async function (container) {
    root = document.createElement("div");
    container.appendChild(root);
    root.innerHTML = '<p class="muted">Loading…</p>';
    tsrc = ""; T = null;
    await load();
    paint();
  };
})();
