/* R9.3: export presets (YouTube, Shorts, Instagram, GIF, Draft). A preset only sets options the Remotion render already
   has; "no preset" renders exactly as before. The choice is remembered per project (config.json "render_preset").
   Hooks called by app.js: presetBarMount(container) from renderPipeline, presetSettingsMount(container) from renderSettings,
   currentPreset() from runStep. */
(function () {
  let data = null;       // {presets: {name: {...}}, order: [...], chosen: ""}
  const url = () => "/api/projects/" + enc(state.current) + "/render_presets";

  async function load() {
    try { data = await apiGet(url()); } catch (e) { data = null; }
    if (data && data.error) data = null;
    return data;
  }
  function summary(p) {
    return (p.aspect === "9x16" ? "9:16" : "16:9") + " · " + (p.codec === "gif" ? "GIF, every " + p.every_nth + " frame(s)" : "h264 crf " + p.crf) +
      " · " + (p.scale !== 1 ? Math.round(p.scale * 100) + "% size · " : "full size · ") + "finish " + (p.finish ? "on" : "off") +
      (p.max_seconds ? " · first " + p.max_seconds + " s" : "");
  }
  window.currentPreset = function () { return (data && data.chosen) || ""; };

  window.presetChoose = async function (name) {
    const r = await apiPost("/api/projects/" + enc(state.current) + "/config", { config: { render_preset: name } });
    if (r.error) { toast(r.error); return; }
    if (data) data.chosen = name;
    paintBar();
    if (state.detail && state.detail.config) state.detail.config.render_preset = name;
  };

  /* Render from: "" = the usual (YouTube film, or the TikTok clips when that is all there is), "youtube", "tiktok:all", "tiktok:<part>" */
  window.currentPick = function () { return (data && data.pick) || ""; };
  window.pickFlags = function () {
    const p = window.currentPick();
    if (!p) return {};
    if (p === "youtube") return { source: "youtube" };
    if (p.indexOf("tiktok") === 0) { const part = p.indexOf(":") > 0 ? p.split(":").slice(1).join(":") : "all"; return part === "all" ? { source: "tiktok" } : { source: "tiktok", part: part }; }
    return {};
  };
  window.pickChoose = async function (v) {
    const r = await apiPost("/api/projects/" + enc(state.current) + "/config", { config: { render_pick: v } });
    if (r.error) { toast(r.error); return; }
    if (data) data.pick = v;
    if (state.detail && state.detail.config) state.detail.config.render_pick = v;
  };
  window.finishChoose = async function (on) {
    const r = await apiPost("/api/projects/" + enc(state.current) + "/config", { config: { film_finish: !!on } });
    if (r.error) { toast(r.error); return; }
    if (data) data.film_finish = !!on;
    if (state.detail && state.detail.config) state.detail.config.film_finish = !!on;
    paintBar();
  };
  window.burnChoose = async function (kind, on) {
    const r = await apiPost("/api/projects/" + enc(state.current) + "/config", { config: { burn_captions: { [kind]: !!on } } });
    if (r.error) { toast(r.error); return; }
    if (data && data.burn) data.burn[kind] = !!on;
    if (state.detail && state.detail.config) state.detail.config.burn_captions = Object.assign({}, state.detail.config.burn_captions || {}, { [kind]: !!on });
  };

  function paintBar() {
    const el = $("presetBar");
    if (!el || !data) return;
    const ch = data.chosen || "";
    const p = ch && data.presets[ch];
    const parts = data.tiktok_parts || [];
    const pick = data.pick || "";
    let partSel = "";
    if (parts.length) {
      const opts = [["", data.has_youtube ? "YouTube film (the usual)" : "TikTok · all parts"]];
      if (data.has_youtube) { opts.push(["youtube", "YouTube film"]); opts.push(["tiktok:all", "TikTok · all parts"]); }
      parts.forEach((n) => opts.push(["tiktok:" + n, "TikTok · " + n + " only"]));
      partSel = ' &nbsp; <label style="margin:0" title="Which clips Render with Remotion and Build timeline.json use. One TikTok part renders in a fraction of the time of all parts."><b>Part</b></label> <select id="pickSel" onchange="pickChoose(this.value)">' +
        opts.map((o) => '<option value="' + esc(o[0]) + '"' + (o[0] === pick ? " selected" : "") + ">" + esc(o[1]) + "</option>").join("") + "</select>";
    }
    const burn = data.burn || {};
    el.innerHTML = '<label style="margin:0"><b>Export preset</b></label> <select id="presetSel" onchange="presetChoose(this.value)">' +
      '<option value=""' + (ch ? "" : " selected") + '>none (the usual render)</option>' +
      data.order.map((n) => '<option value="' + n + '"' + (n === ch ? " selected" : "") + ">" + esc(data.presets[n].label || n) + "</option>").join("") + "</select>" +
      partSel + " &nbsp; " +
      '<label style="margin:0;cursor:pointer" title="Grade, vignette and grain. About 47% of the Remotion render time. Off = faster, flatter picture."><input type="checkbox" ' + (data.film_finish ? "checked " : "") + 'onchange="finishChoose(this.checked)"> <b>Film finish</b></label> &nbsp; ' +
      '<label style="margin:0;cursor:pointer" title="Build full video / Build TikTok draw the word-by-word captions onto the mp4 with FFmpeg (one extra minute or two). Needs Show captions on in Settings."><b>Burn captions:</b> <input type="checkbox" ' + (burn.video ? "checked " : "") + 'onchange="burnChoose(\'video\', this.checked)"> full video <input type="checkbox" ' + (burn.tiktok ? "checked " : "") + 'onchange="burnChoose(\'tiktok\', this.checked)"> TikTok</label> ' +
      '<div class="muted" style="margin-top:4px">' + (p ? esc(summary(p)) + ". Used by <b>Render with Remotion</b> and <b>Cached render</b>; the file is named recap_remotion_" + esc(ch) + (p.codec === "gif" ? ".gif" : ".mp4") + "." : "Presets change how <b>Render with Remotion</b> and <b>Cached render</b> are written; none = exactly as before.") + (data.film_finish ? "" : " Film finish is OFF for every render.") + "</div>";
  }


  /* ---- warn before a render that is probably not what the person wants (unwritten scenes, a 40 minute full-size render) ---- */
  function dialog(g, fastName) {
    return new Promise((resolve) => {
      const back = document.createElement("div");
      back.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:grid;place-items:center";
      const box = document.createElement("div");
      box.style.cssText = "background:var(--panel,#1d2026);color:var(--text,#eee);border:1px solid var(--line,#444);border-radius:10px;padding:18px 20px;max-width:560px;width:92%";
      const done = (v) => { back.remove(); resolve(v); };
      box.innerHTML = "<h3 style=\"margin:0 0 8px\">Before you start this render</h3>" +
        g.reasons.map((r) => "<p style=\"margin:6px 0\">• " + esc(r) + "</p>").join("") +
        "<p class=\"muted\" style=\"margin:8px 0 12px\">A Draft (half size, no film finish) or a Fast 720p render of the same film takes a small part of that time.</p>" +
        "<div class=\"btn-row\" style=\"display:flex;gap:8px;flex-wrap:wrap\">" +
        "<button class=\"btn primary\" data-v=\"fast\">Fast 720p instead</button>" +
        "<button class=\"btn\" data-v=\"draft\">Draft instead</button>" +
        "<button class=\"btn ghost\" data-v=\"go\">Render anyway</button>" +
        "<button class=\"btn ghost\" data-v=\"cancel\">Cancel</button></div>";
      box.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => done(b.dataset.v)));
      back.addEventListener("click", (e) => { if (e.target === back) done("cancel"); });
      back.appendChild(box);
      document.body.appendChild(back);
    });
  }
  /* -> the flags to run with (the person's choice may swap the preset for this one run), or null for "cancel". */
  window.renderGuardCheck = async function (flags, opts) {
    opts = opts || {};
    let g = null;
    try {
      g = await apiGet("/api/projects/" + enc(state.current) + "/render_guard?preset=" + encodeURIComponent(flags.preset || "") + "&pick=" + encodeURIComponent(window.currentPick()));
    } catch (e) { g = null; }
    if (!g || g.error || !g.risky) return flags;
    const portrait = !!opts.portrait || String(window.currentPick()).indexOf("tiktok") === 0;
    const v = await dialog(g, portrait ? "shorts_fast" : "youtube_fast");
    if (v === "cancel") return null;
    const out = Object.assign({}, flags);
    if (v === "fast") { if (opts.cached) { out.preset = portrait ? "shorts_fast" : "youtube_fast"; } else out.preset = portrait ? "shorts_fast" : "youtube_fast"; }
    if (v === "draft") { if (opts.cached) out.draft = true; else out.preset = "draft"; }
    return out;
  };

  window.presetBarMount = async function (c) {
    if (!c || !state.current) return;
    const bar = document.createElement("div");
    bar.id = "presetBar";
    bar.className = "run-bar";
    c.insertBefore(bar, c.firstChild);
    await load();
    if (data) paintBar(); else bar.remove();
  };

  /* ---- Settings: the numbers behind each preset ---- */
  function row(n, p) {
    const f = (k, v, w) => '<input data-k="' + k + '" value="' + esc(v) + '" style="width:' + (w || 58) + 'px">';
    return "<tr data-n=\"" + n + "\"><td><b>" + esc(p.label || n) + "</b></td>" +
      '<td><select data-k="aspect"><option value="16x9"' + (p.aspect === "16x9" ? " selected" : "") + '>16:9</option><option value="9x16"' + (p.aspect === "9x16" ? " selected" : "") + ">9:16</option></select></td>" +
      '<td><select data-k="codec"><option value="h264"' + (p.codec === "h264" ? " selected" : "") + '>h264</option><option value="gif"' + (p.codec === "gif" ? " selected" : "") + ">gif</option></select></td>" +
      "<td>" + f("crf", p.crf) + "</td><td>" + f("scale", p.scale) + "</td><td>" + f("every_nth", p.every_nth) + "</td><td>" + f("max_seconds", p.max_seconds) + "</td>" +
      '<td><input type="checkbox" data-k="finish"' + (p.finish ? " checked" : "") + "></td></tr>";
  }
  window.presetSettingsMount = async function (c) {
    if (!c || !state.current) return;
    await load();
    if (!data) return;
    const box = document.createElement("div");
    box.className = "section";
    box.style.marginTop = "20px";
    box.innerHTML = "<h3>Export presets</h3><div class=\"card\">" +
      '<p class="muted" style="margin:0 0 8px">Each preset is only a bundle of render options. crf: h264 quality (lower = bigger file, 18 is the usual). size: 1 = full, 0.5 = half. every n-th: GIF frame skipping. first N s: 0 = the whole film. Pick the preset on the Pipeline tab.</p>' +
      '<div style="overflow-x:auto"><table class="tbl" id="presetTable"><thead><tr><th>Preset</th><th>Shape</th><th>Codec</th><th>crf</th><th>size</th><th>every n-th</th><th>first N s</th><th>finish</th></tr></thead><tbody>' +
      data.order.map((n) => row(n, data.presets[n])).join("") + "</tbody></table></div>" +
      '<div class="btn-row" style="margin-top:10px"><button class="btn primary" onclick="presetSave()">Save presets</button> <button class="btn ghost" onclick="presetReset()">Back to the built-in values</button></div></div>';
    c.appendChild(box);
  };
  window.presetSave = async function () {
    const over = {};
    document.querySelectorAll("#presetTable tbody tr").forEach((tr) => {
      const o = {};
      tr.querySelectorAll("[data-k]").forEach((e) => {
        const k = e.dataset.k;
        o[k] = e.type === "checkbox" ? e.checked : (e.tagName === "SELECT" ? e.value : Number(e.value));
      });
      over[tr.dataset.n] = o;
    });
    const r = await apiPost("/api/projects/" + enc(state.current) + "/config", { config: { render_presets: over } });
    if (r.error) { toast(r.error); return; }
    toast("Export presets saved ✓");
    await load();
    await loadDetail();
    renderTab();
  };
  window.presetReset = async function () {
    if (!confirm("Go back to the built-in preset values for this project?")) return;
    const r = await apiPost("/api/projects/" + enc(state.current) + "/render_presets", { reset: true });
    if (r.error) { toast(r.error); return; }
    toast("Presets reset ✓");
    await load();
    renderTab();
  };
})();
