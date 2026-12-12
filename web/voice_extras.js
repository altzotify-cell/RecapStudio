/* R9.1 / R9.2 cards for the Voice tab: Caption preview (drawn by the real Captions component), SRT / VTT export,
   Pronunciation rules. Loaded after app.js; renderVoice() calls voiceExtrasMount(). Uses app.js helpers ($, esc, apiGet,
   apiPost, enc, toast, startJob, state, readTts, speakText, playerHTML). */
(function () {
  const LOOKS = [["karaoke", "karaoke (spoken word on a box)"], ["pill", "pill (spoken word on a round pill)"], ["oneword", "one word at a time"],
                 ["bold", "bold"], ["clean", "clean"]];
  let cp = { idx: null, look: null, asp: "16x9", timer: null, playing: false, i: 0 };

  const projUrl = (p) => "/api/projects/" + enc(state.current) + "/" + p;

  /* ------------------------------ pronunciation ------------------------------ */
  function rulesToText(d) {
    return Object.keys(d || {}).map((w) => {
      const v = d[w];
      if (typeof v === "string") return w + " = " + v;
      const eng = Object.keys(v.engines || {}).map((e) => " | " + e + " = " + v.engines[e]).join("");
      return w + " = " + (v.default || "") + eng;
    }).join("\n");
  }
  function textToRules(t) {
    const out = {};
    String(t || "").split(/\r?\n/).forEach((line) => {
      const parts = line.split("|");
      const m = parts[0].match(/^\s*(.+?)\s*=\s*(.*?)\s*$/);
      if (!m || !m[1]) return;
      const engines = {};
      parts.slice(1).forEach((p) => { const e = p.match(/^\s*([A-Za-z0-9_]+)\s*=\s*(.+?)\s*$/); if (e) engines[e[1]] = e[2]; });
      if (Object.keys(engines).length) out[m[1]] = { default: m[2], engines };
      else if (m[2]) out[m[1]] = m[2];
    });
    return out;
  }
  async function pronLoad() {
    const r = await apiGet(projUrl("pronunciation"));
    if (!r || r.error) return;
    if ($("pronGlobal")) $("pronGlobal").value = rulesToText(r.global);
    if ($("pronProject")) $("pronProject").value = rulesToText(r.project);
  }
  window.pronSave = async function () {
    const r = await apiPost(projUrl("pronunciation"), { global: textToRules($("pronGlobal").value), project: textToRules($("pronProject").value) });
    if (r.error) { toast(r.error); return; }
    $("pronGlobal").value = rulesToText(r.global);
    $("pronProject").value = rulesToText(r.project);
    toast("Pronunciation rules saved ✓ - segments whose spoken text changes will be re-voiced next time");
  };
  window.pronTest = async function () {
    const raw = $("pronTestWord").value.trim();
    if (!raw) { toast("Type a word, or  Word = respelling"); return; }
    const m = raw.match(/^(.+?)\s*=\s*(.+)$/);
    const text = m ? m[2] : raw;                  // "Nginx = engine ex": speak the respelling exactly as typed, rules off
    const { engine, tts } = readTts("v");
    const st = $("pronTestStatus");
    st.textContent = "Generating…";
    const body = { engine, text, tts, raw: !!m };
    if (!m && state.current) body.project = state.current;     // "with your saved rules" = the project's dictionary over the global one
    const res = await apiPost("/api/voicelab/say", body);
    if (res.error) { st.textContent = ""; toast(res.error); return; }
    st.textContent = "";
    $("pronTestPlayer").innerHTML = playerHTML({ url: res.url, label: m ? "Test: " + m[2] : "Test: " + raw + " (with your saved rules)", text: "" }, true);
  };
  window.pronSuggest = async function () {
    const have = Object.keys(textToRules($("pronGlobal").value)).concat(Object.keys(textToRules($("pronProject").value)));
    const r = await apiPost(projUrl("pronunciation/suggest"), { have });
    const box = $("pronChips");
    if (!r || r.error) { toast((r && r.error) || "Could not look at the script"); return; }
    box.innerHTML = r.words.length ? r.words.map((w) => '<button class="btn small ghost" type="button" onclick="pronAddWord(this)" data-w="' + esc(w) + '" title="Add to this project\'s rules">' + esc(w) + "</button>").join(" ")
      : '<span class="muted">No obvious candidates: the names, acronyms and numbers of your script are covered or absent.</span>';
  };
  window.pronAddWord = function (btn) {
    const ta = $("pronProject");
    ta.value = (ta.value.trim() ? ta.value.replace(/\s*$/, "\n") : "") + btn.dataset.w + " = ";
    ta.focus();
    btn.remove();
  };

  function pronCard() {
    return '<div class="card">' +
      '<div class="card-head"><h3>🗣 Pronunciation</h3><button class="btn primary small" onclick="pronSave()">Save rules</button></div>' +
      '<p class="muted" style="margin:0 0 8px">Changes only what the voice says, never the caption spelling. One rule per line: <code>Nguyen = win</code>. ' +
        'Add <code>| elevenlabs = respelling</code> for one engine. This project\'s rules win over the global ones.</p>' +
      '<label>This project</label><textarea id="pronProject" rows="4" placeholder="Nguyen = win"></textarea>' +
      '<label>All projects (global)</label><textarea id="pronGlobal" rows="3" placeholder="Nginx = engine ex"></textarea>' +
      '<div class="btn-row" style="margin-top:8px"><input id="pronTestWord" placeholder="Test: Nginx   or   Nginx = engine ex" style="min-width:230px">' +
        '<button class="btn" onclick="pronTest()">▶ Test word</button><button class="btn ghost" onclick="pronSuggest()">Suggest candidates</button>' +
        '<span id="pronTestStatus" class="muted"></span></div>' +
      '<div id="pronTestPlayer"></div><div id="pronChips" style="margin-top:6px"></div>' +
      '<p class="muted foot">Test word does not save anything. With <code>Word = respelling</code> it speaks the respelling exactly as typed; with a bare word it uses your saved rules.</p>' +
    '</div>';
  }

  /* ------------------------------ caption preview ------------------------------ */
  function curStyle() { return (((state.detail || {}).config || {}).captions || {}).style || "karaoke"; }

  async function cpLoad() {
    cp.idx = null;
    try {
      const r = await apiGet(projUrl("caption_state"));
      cp.idx = (r && r.preview) || null;
      cp.files = (r && r.files) || [];
    } catch (e) { cp.idx = null; cp.files = []; }
    cpShow();
    exportLinks();
  }
  function cpFrames() {
    const L = cp.idx && cp.idx.looks && cp.idx.looks[cp.look];
    return (L && L[cp.asp]) || null;
  }
  function cpShow(i) {
    const box = $("cpStage");
    if (!box) return;
    cpStop();
    if (!cp.idx || !cp.idx.looks || !Object.keys(cp.idx.looks).length) {
      box.innerHTML = '<p class="muted">No preview yet. Choose a look and press <b>Draw preview</b> (the first time takes about a minute).</p>';
      $("cpControls").innerHTML = "";
      return;
    }
    if (!cp.look || !cp.idx.looks[cp.look]) cp.look = Object.keys(cp.idx.looks)[0];
    const asps = Object.keys(cp.idx.looks[cp.look]);
    if (!asps.includes(cp.asp)) cp.asp = asps[0];
    const fr = cpFrames();
    cp.i = Math.max(0, Math.min((fr && fr.frames.length - 1) || 0, i || 0));
    $("cpControls").innerHTML =
      Object.keys(cp.idx.looks).map((l) => '<button class="btn small' + (l === cp.look ? " primary" : "") + '" onclick="cpPick(\'' + l + '\')">' + esc(l) + "</button>").join(" ") + " &nbsp; " +
      asps.map((a) => '<button class="btn small' + (a === cp.asp ? " primary" : "") + '" onclick="cpAsp(\'' + a + '\')">' + (a === "16x9" ? "16:9" : "9:16") + "</button>").join(" ") + " &nbsp; " +
      '<button class="btn small" id="cpPlay" onclick="cpTogglePlay()">▶ Play</button> ' +
      '<button class="btn small ghost" onclick="cpSetStyle()" title="Use this look for the whole film (Settings > Captions)">Use for the film</button>';
    cpPaint();
  }
  function cpPaint() {
    const fr = cpFrames();
    const box = $("cpStage");
    if (!fr || !fr.frames.length) { box.innerHTML = '<p class="muted">No pictures for this look.</p>'; return; }
    const f = fr.frames[cp.i];
    box.innerHTML = '<img id="cpImg" alt="caption preview" style="max-width:100%;max-height:' + (cp.asp === "9x16" ? "420px" : "300px") + ';border-radius:6px;display:block;margin:0 auto" src="' + projUrl("file/caption_preview/" + f.file) + '">' +
      '<div style="margin-top:6px;text-align:center">' + fr.frames.map((x, k) => '<button class="btn small ghost' + (k === cp.i ? " primary" : "") + '" onclick="cpSeek(' + k + ')">' + esc(x.word) + "</button>").join(" ") + "</div>" +
      '<p class="muted foot">' + (cp.idx.source === "sample" ? "Sample sentence (no voice-over words yet). " : "Words of segment " + esc(cp.idx.source) + ". ") +
      "Each picture is the real caption drawing at the start of that word; the little pop-in is not animated here.</p>";
  }
  window.cpPick = (l) => { cp.look = l; cpShow(0); };
  window.cpAsp = (a) => { cp.asp = a; cpShow(0); };
  window.cpSeek = (k) => { cpStop(); cp.i = k; cpPaint(); };
  function cpStop() {
    clearTimeout(cp.timer);
    cp.playing = false;
    if ($("cpPlay")) $("cpPlay").textContent = "▶ Play";
  }
  window.cpTogglePlay = function () {
    if (cp.playing) { cpStop(); return; }
    const fr = cpFrames();
    if (!fr || !fr.frames.length) return;
    cp.playing = true;
    $("cpPlay").textContent = "❚❚ Pause";
    cp.i = 0;
    const tick = () => {
      if (!cp.playing) return;
      cpPaint();
      const cur = fr.frames[cp.i], nxt = fr.frames[cp.i + 1];
      const wait = Math.max(60, (((nxt ? nxt.t : fr.end) - cur.t)) * 1000);
      cp.timer = setTimeout(() => {
        if (!cp.playing) return;
        if (nxt) { cp.i += 1; tick(); } else { cp.i = 0; tick(); }       // loop
      }, wait);
    };
    tick();
  };
  window.cpDraw = function () {
    const v = $("cpLook").value;
    const styles = v === "all" ? LOOKS.map((l) => l[0]).join(",") : v;
    const asp = $("cpAspSel").value;
    cp.look = v === "all" ? null : v;
    startJob("caption_preview", { styles, aspects: asp, sample: $("cpSample").checked }, "Caption preview");
  };
  window.cpSetStyle = async function () {
    const cap = Object.assign({}, (((state.detail || {}).config || {}).captions) || {}, { style: cp.look });
    const r = await apiPost(projUrl("config"), { config: { captions: cap } });
    if (r.error) { toast(r.error); return; }
    toast("Film caption style: " + cp.look + " ✓ (render again to see it)");
    await loadDetail();
  };
  window.capExport = function () { startJob("captions_export", {}, "Export SRT / VTT"); };

  function exportLinks() {
    const box = $("capExportLinks");
    if (!box) return;
    const have = cp.files || [];
    box.innerHTML = have.length ? have.map((f) => '<a class="btn small ghost" href="' + projUrl("file/" + f) + '" download="' + f + '">⬇ ' + f + "</a>").join(" ")
      : '<span class="muted">No file yet.</span>';
  }

  /* ================= Caption Studio (v2 UI) =================
     One screen: pick a look from a gallery of LIVE moving examples, adjust everything beside a big preview that is drawn
     right here in the card (no preview pane, no job, no log). Nothing is saved until "Use for the film". */
  const CS_LOOKS = [
    ["karaoke", "Word box", "The word being spoken sits in a coloured box. The classic recap look."],
    ["pill", "Round pill", "Same idea, with a soft rounded pill that moves word to word."],
    ["oneword", "One word at a time", "Big single words that pop. Made for phones and Shorts."],
    ["bold", "Bold and loud", "Heavy outlined letters; the spoken word changes colour."],
    ["clean", "Clean subtitles", "Quiet, soft text with no outline. Good for calm, serious films."],
  ];
  const CS_SAMPLE = "Nobody expected the mayor to be the one behind it".split(" ");
  const cq = { draft: null, asp: "16x9", safe: false, i: 0, timer: null, play: true, words: CS_SAMPLE, src: "sample sentence" };
  const csBase = () => (((state.detail || {}).config || {}).captions) || {};
  const csDefaults = { enabled: true, style: "karaoke", position: "bottom", size: 1, uppercase: null, color: "#ffffff", highlight: "#ffd23f", highlight_text: "#111111", highlight_mode: "", background: "", font: "", outline: null };
  function csCur() { return Object.assign({}, csDefaults, csBase(), cq.draft || {}); }
  const csNorm = (c) => JSON.stringify([c.enabled !== false, c.style, c.position, +c.size, c.uppercase === undefined ? null : c.uppercase, c.color, c.highlight, c.highlight_text, c.highlight_mode || "", c.background || "", c.font || "", c.outline === undefined ? null : c.outline]);
  const csDirty = () => csNorm(csCur()) !== csNorm(Object.assign({}, csDefaults, csBase()));

  /* draw one caption line into `box` (H = stage height in px). Shared by the big stage and the gallery tiles. */
  function csDraw(box, c, words, active, H) {
    const style = c.style || "karaoke";
    const one = style === "oneword";
    const per = one ? 1 : 5;
    const start = Math.floor(active / per) * per;
    const chunk = words.slice(start, start + per);
    const size = Math.round(H * (one ? 0.1 : 0.062) * (+c.size || 1));
    const upper = c.uppercase === null || c.uppercase === undefined ? (style === "oneword" || style === "bold") : c.uppercase === true || c.uppercase === "true";
    const outlineOn = c.outline === null || c.outline === undefined ? (style !== "clean") : (c.outline === true || c.outline === "true");
    const mode = c.highlight_mode || (style === "karaoke" || style === "pill" ? "box" : style === "clean" ? "none" : "text");
    const weight = style === "clean" ? 600 : style === "bold" ? 900 : 800;
    box.style.cssText = "font:" + weight + " " + size + "px/1.2 " + (c.font ? '"' + c.font + '",' : "") + "system-ui,sans-serif;color:" + c.color + ";" + (upper ? "text-transform:uppercase;" : "") +
      (outlineOn ? "text-shadow:0 0 " + Math.max(2, size * .14) + "px #000,0 " + Math.max(1, size * .06) + "px 0 #000,0 0 " + size * .3 + "px rgba(0,0,0,.7);-webkit-text-stroke:" + Math.max(.6, size * .035) + "px rgba(0,0,0,.65);paint-order:stroke fill;" : "text-shadow:0 1px " + size * .25 + "px rgba(0,0,0,.55);");
    const pos = c.position === "top" ? "top:" + Math.round(H * .08) + "px;bottom:auto" : c.position === "middle" ? "top:50%;bottom:auto;transform:translateY(-50%)" : "bottom:" + Math.round(H * .11) + "px;top:auto";
    box.style.cssText += ";" + pos;
    const bg = c.background === "box" ? "background:rgba(0,0,0,.62);border-radius:" + size * .25 + "px;" : c.background === "pill" ? "background:rgba(0,0,0,.62);border-radius:999px;" : "";
    let html = chunk.map((w, k) => {
      const on = start + k === active;
      let st = "";
      if (on && mode === "box") st = "background:" + c.highlight + ";color:" + c.highlight_text + ";text-shadow:none;-webkit-text-stroke:0;border-radius:" + (style === "pill" ? "999px" : size * .2 + "px") + ";padding:0 .28em;margin:0 -.1em;transform:scale(1.06);";
      else if (on && mode === "text") st = "color:" + c.highlight + ";transform:scale(1.08);";
      else if (!on && style === "clean") st = "opacity:.72;";
      return '<span class="w" style="' + st + '">' + esc(w) + "</span>";
    }).join(" ");
    box.innerHTML = '<span style="display:inline-block;padding:' + (bg ? ".18em .6em" : "0") + ";" + bg + '">' + html + "</span>";
  }
  function csDims() { return cq.asp === "9x16" ? [190, 338] : [380, 214]; }
  function csPaint() {
    const stage = $("csStage"), cap = $("csCap");
    if (!stage || !cap) return;
    const c = csCur(), d = csDims();
    stage.style.width = d[0] + "px"; stage.style.height = d[1] + "px"; stage.classList.toggle("safe", cq.safe);
    if (c.enabled === false) { cap.innerHTML = '<span style="font:600 12px system-ui;color:#9a9aa6">Captions are off</span>'; cap.style.cssText = "bottom:44%;top:auto"; }
    else csDraw(cap, c, cq.words, cq.i % cq.words.length, d[1]);
    document.querySelectorAll("#csTiles .cs-tile").forEach((b) => b.classList.toggle("on", (c.enabled !== false && b.dataset.look === c.style) || (c.enabled === false && b.dataset.look === "off")));
    const seg = (id, key, val) => document.querySelectorAll("#" + id + " button").forEach((b) => b.classList.toggle("on", b.dataset.v === String(val)));
    seg("csPos", "position", c.position); seg("csBg", "background", c.background || ""); seg("csMode", "highlight_mode", c.highlight_mode || "");
    seg("csUp", "uppercase", c.uppercase === null || c.uppercase === undefined ? "" : String(c.uppercase)); seg("csOut", "outline", c.outline === null || c.outline === undefined ? "" : String(c.outline)); seg("csAsp", "asp", cq.asp);
    if ($("csSize")) { $("csSize").value = c.size; $("csSizeV").textContent = Number(c.size).toFixed(2) + "×"; }
    ["csColor:color", "csHi:highlight", "csHiText:highlight_text"].forEach((p) => { const [id, k] = p.split(":"); if ($(id) && $(id) !== document.activeElement) $(id).value = c[k]; });
    if ($("csFont") && $("csFont") !== document.activeElement) $("csFont").value = c.font || "";
    const dirty = csDirty(), bar = $("csSaved");
    if (bar) {
      bar.className = "cs-saved" + (dirty ? "" : " clean");
      bar.querySelector(".grow").innerHTML = dirty ? "<b>Not saved yet.</b> This is how the film will look once you press the button." : "✓ This is what the film uses now.";
      $("csSave").disabled = !dirty; $("csUndo").disabled = !dirty;
    }
  }
  function csTick() {
    clearInterval(cq.timer);
    cq.timer = setInterval(() => {
      if (!$("csStage")) { clearInterval(cq.timer); return; }
      if (!cq.play) return;
      cq.i = (cq.i + 1) % cq.words.length; csPaint(); csTiles();
    }, 520);
  }
  function csTiles() {
    document.querySelectorAll("#csTiles .cs-tile .t").forEach((t) => {
      const look = t.parentNode.parentNode.dataset.look;
      if (look === "off") return;
      csDraw(t, Object.assign({}, csDefaults, { style: look, color: csCur().color, highlight: csCur().highlight, highlight_text: csCur().highlight_text }), ["Nobody", "expected", "this"], cq.i % 3, 74 * 2.4);
      t.style.position = "static"; t.style.transform = "none"; t.style.textAlign = "center"; t.style.padding = "0 8px";
    });
  }
  window.csSet = function (k, v) {
    cq.draft = Object.assign({}, cq.draft || {});
    if (k === "look") { if (v === "off") cq.draft.enabled = false; else { cq.draft.enabled = true; cq.draft.style = v; } }
    else cq.draft[k] = v;
    csPaint();
    if (window.pvCaptions) { try { window.pvCaptions(csCur(), true); } catch (e) { /* the pane is optional */ } }
  };
  window.csAsp = (a) => { cq.asp = a; csPaint(); };
  window.csTogglePlay = () => { cq.play = !cq.play; $("csPlay").textContent = cq.play ? "❚❚ Pause" : "▶ Play"; };
  window.csSafe = () => { cq.safe = !cq.safe; $("csSafeBtn").classList.toggle("primary", cq.safe); csPaint(); };
  window.csUndo = () => { cq.draft = null; csPaint(); if (window.pvCaptions) { try { window.pvCaptions(csCur(), false); } catch (e) { /* optional */ } } };
  window.csSave = async function () {
    const c = csCur();
    const cap = Object.assign({}, csBase(), { enabled: c.enabled !== false, style: c.style, position: c.position, size: +c.size, uppercase: c.uppercase === "" ? null : c.uppercase,
      color: c.color, highlight: c.highlight, highlight_text: c.highlight_text, highlight_mode: c.highlight_mode || null, background: c.background || null, font: c.font || null, outline: c.outline === "" ? null : c.outline });
    const r = await apiPost(projUrl("config"), { config: { captions: cap } });
    if (r.error) { toast(r.error); return; }
    toast("Captions saved for the film ✓");
    cq.draft = null;
    await loadDetail();
    csPaint();
  };
  async function csWords() {
    try {
      const r = await apiGet(projUrl("segments"));
      const list = (r && (r.youtube || r.segments)) || [];
      const first = list.find((s) => (s.narration || s.text || "").trim().split(/\s+/).length >= 4);
      if (first) { cq.words = (first.narration || first.text).trim().split(/\s+/).slice(0, 12); cq.src = "words of " + first.id; csPaint(); if ($("csSrc")) $("csSrc").textContent = "Showing " + cq.src; }
    } catch (e) { /* sample sentence stays */ }
  }

  function capCard() {
    const segb = (id, opts, call) => '<span class="cs-seg" id="' + id + '">' + opts.map((o) => '<button type="button" data-v="' + o[0] + '" onclick="' + call.split("%").join(o[0]) + '">' + o[1] + "</button>").join("") + "</span>";
    const tile = (l) => '<button type="button" class="cs-tile" data-look="' + l[0] + '" onclick="csSet(\'look\',\'' + l[0] + '\')"><div class="mini"><div class="t"></div></div><div class="lbl"><b>' + l[1] + "</b><span>" + l[2] + "</span></div></button>";
    return '<div class="card"><div class="card-head"><h3>💬 Captions</h3><span class="muted" style="font-size:12px">Pick a look. Everything moves so you can see it before you choose.</span></div>' +
      '<div class="cs-host"><div class="cs"><div class="cs-stage-wrap">' +
        '<div class="cs-stage" id="csStage"><div class="cs-safe"></div><div class="cs-cap" id="csCap"></div></div>' +
        '<div class="cs-bar">' + segb("csAsp", [["16x9", "16:9"], ["9x16", "9:16 phone"]], "csAsp('%')") +
          '<button class="btn small" id="csPlay" onclick="csTogglePlay()">❚❚ Pause</button><button class="btn small ghost" id="csSafeBtn" onclick="csSafe()" title="Show the area phones keep clear of buttons">Safe zone</button></div>' +
        '<div class="cs-src" id="csSrc">Showing sample sentence</div></div>' +
      '<div><div class="cs-gallery" id="csTiles">' + CS_LOOKS.map(tile).join("") + tile(["off", "No captions", "The film has no text on screen."]) + "</div>" +
        '<div style="margin-top:14px">' +
          '<div class="cs-row"><span>Where<small>on the picture</small></span>' + segb("csPos", [["top", "Top"], ["middle", "Middle"], ["bottom", "Bottom"]], "csSet('position','%')") + "</div>" +
          '<div class="cs-row"><span>Behind the text<small>for busy footage</small></span>' + segb("csBg", [["", "Nothing"], ["box", "Dark box"], ["pill", "Dark pill"]], "csSet('background','%')") + "</div>" +
          '<div class="cs-row"><span>Spoken word<small>how it stands out</small></span>' + segb("csMode", [["", "Look\'s own"], ["box", "Box"], ["text", "Colour"], ["none", "Nothing"]], "csSet('highlight_mode','%')") + "</div>" +
          '<div class="cs-row"><span>Letters</span>' + segb("csUp", [["", "Look\'s own"], ["true", "UPPER"], ["false", "Normal"]], "csSet('uppercase', '%'===''?null:'%'==='true')") + "</div>" +
          '<div class="cs-row"><span>Outline<small>helps on light footage</small></span>' + segb("csOut", [["", "Look\'s own"], ["true", "On"], ["false", "Off"]], "csSet('outline', '%'===''?null:'%'==='true')") + "</div>" +
          '<div class="cs-row"><span>Size</span><span style="display:flex;gap:10px;align-items:center"><input id="csSize" type="range" min="0.6" max="1.6" step="0.05" oninput="csSet(\'size\', parseFloat(this.value))"><b id="csSizeV" class="mono"></b></span></div>' +
          '<div class="cs-row"><span>Colours</span><div class="cs-colors"><label><input id="csColor" type="color" oninput="csSet(\'color\', this.value)">Text</label><label><input id="csHi" type="color" oninput="csSet(\'highlight\', this.value)">Spoken word</label><label><input id="csHiText" type="color" oninput="csSet(\'highlight_text\', this.value)">Text on the box</label></div></div>' +
          '<div class="cs-row"><span>Font<small>blank = the film\'s font</small></span><input id="csFont" placeholder="e.g. Impact, Arial Black" oninput="csSet(\'font\', this.value)"></div>' +
        "</div>" +
        '<div class="cs-saved clean" id="csSaved"><span class="grow"></span><button class="btn small ghost" id="csUndo" onclick="csUndo()">Undo</button><button class="btn primary small" id="csSave" onclick="csSave()">Use for the film</button></div>' +
        '<p class="muted" style="margin:10px 0 0;font-size:12px">A single segment can still use another look: set <code>captions</code> on it in the script. The preview pane (top right) shows the real film; this card never needs it.</p>' +
      "</div></div></div>" +
      '<details class="fold" style="margin-top:16px"><summary>Check the 9:16 safe zone on real frames <span class="hint">draws still pictures: slower, shows a log</span></summary><div class="fold-body">' +
      '<div class="btn-row" style="margin-top:0"><select id="cpLook" style="width:auto">' + LOOKS.map((l) => '<option value="' + l[0] + '"' + (l[0] === curStyle() ? " selected" : "") + ">" + esc(l[1]) + "</option>").join("") + '<option value="all">compare all five looks</option></select>' +
        '<select id="cpAspSel" style="width:auto"><option value="9x16">9:16 only</option><option value="16x9,9x16">16:9 and 9:16</option><option value="16x9">16:9 only</option></select>' +
        '<label class="chk" style="margin:0"><input type="checkbox" id="cpSample"> sample sentence</label>' +
        '<button class="btn" onclick="cpDraw()">Draw stills</button></div>' +
      '<div id="cpControls" class="btn-row"></div><div id="cpStage" style="margin-top:6px"></div></div></details>' +
      '<details class="fold"><summary>Subtitle files <span class="hint">SRT / VTT for other editors</span></summary><div class="fold-body">' +
      '<p class="muted" style="margin:0 0 8px">Cut with the same rules as the on-screen captions, from the word timings of timeline.json (needs voice-over and Build timeline.json).</p>' +
      '<div class="btn-row" style="margin-top:0"><button class="btn small" onclick="capExport()">Export SRT + VTT</button></div><div id="capExportLinks" style="margin-top:8px"></div></div></details>' +
    "</div>";
  }

  window.voiceExtrasHTML = function () { return '<div id="voiceExtras">' + capCard() + pronCard() + "</div>"; };
  window.voiceExtrasMount = function () {
    if (!$("voiceExtras")) return;
    cp.look = cp.look || null;
    cq.draft = null; cq.i = 0; cq.words = CS_SAMPLE; cq.src = "sample sentence";
    csPaint(); csTiles(); csTick(); csWords();
    pronLoad();
    cpLoad();
  };
})();
