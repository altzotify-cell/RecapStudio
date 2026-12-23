/* G3: Freestyle tab & project start screen (brief-first vs voice-first, presets, 16:9 / 9:16 aspect toggle, quick jump to Brief / Layouts / Build).
   Hook called by app.js: freestyleMount(container). Uses apiGet / apiPost / startJob / toast / esc / enc / setTab from app.js. */
(function () {
  "use strict";
  let D = null, root = null, lastReport = "";
  const url = () => "/api/projects/" + enc(state.current) + "/edit";
  const q = (s) => root && root.querySelector(s);

  async function load() {
    try { const r = await apiGet(url()); D = r && !r.error ? r : null; } catch (e) { D = null; }
  }
  async function act(body) {
    const r = await apiPost(url(), body);
    if (!r || r.error) { toast((r && r.error) || "Request failed"); return null; }
    if (r.items) D = r; else await load();
    if (r.fs_report) {
      const rep = r.fs_report;
      if (rep.preset) {
        const ch = (rep.changed || []).length ? " (" + rep.changed.join(", ") + ")" : "";
        lastReport = "Applied preset: " + rep.preset + (rep.brief_prefilled ? " · starter brief filled" : "") + ch;
        toast("Preset applied: " + rep.preset);
      } else if (rep.mode) {
        lastReport = "Start mode: " + (rep.mode === "brief_first" ? "Brief-first" : "Voice-first");
        toast(lastReport);
      } else if (rep.aspect) {
        lastReport = "Target aspect: " + rep.aspect;
        toast(lastReport);
      }
    }
    paint();
    return r;
  }

  function jumpEdit(selector) {
    if (typeof setTab === "function") setTab("edit");
    else { const t = document.getElementById("tabEdit"); if (t) t.click(); }
    if (selector) {
      setTimeout(() => {
        const el = document.querySelector(selector);
        if (el && el.scrollIntoView) el.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 350);
    }
  }

  function paint() {
    if (!root) return;
    if (!D || !D.freestyle) {
      root.innerHTML = '<div class="section"><h3>Freestyle</h3><p class="muted">Freestyle could not be loaded. Is the Studio up to date?</p></div>';
      return;
    }
    const fs = D.freestyle;
    if (!fs.enabled) {
      root.innerHTML = '<div class="section"><h3>Freestyle</h3><p class="muted">Freestyle is switched off in <code>config.json</code> (<code>edit.freestyle.enabled = false</code>).</p></div>';
      return;
    }

    const mode = fs.mode || "brief_first";
    const aspect = fs.aspect || "16:9";
    const preset = fs.preset || "";
    const brief = D.brief || {};
    const shots = (brief.sections || []).flatMap((s) => s.shots || []);
    const layouts = (D.other_items || []).filter((x) => x.kind === "layout");
    const canBuild = D.enabled && D.items && D.items.length > 0 && !(D.problems && D.problems.length);

    let h = '<div class="section" id="fsRoot"><h3>Freestyle <span class="badge">' + esc(aspect) + '</span>' +
      (preset ? ' <span class="badge good">' + esc(preset) + '</span>' : '') + '</h3>' +
      '<p class="muted" style="margin:0 0 12px">Start any non-recap video from a written brief or from your own voice &amp; screen recording. Presets only set config values (captions, fit, starter brief) and never touch Recap\'s segment pipeline.</p>';

    // ---- 1. Start mode cards (brief-first vs voice-first)
    h += '<div class="fs-grid">' +
      '<div class="fs-card' + (mode === "brief_first" ? " active" : "") + '" id="fsModeBrief" data-fsmode="brief_first">' +
        '<div class="fs-card-head"><b>Brief-first</b>' + (mode === "brief_first" ? '<span class="badge good">SELECTED</span>' : '') + '</div>' +
        '<p class="muted">Write a short brief → LLM writes the script &amp; shot list → find &amp; approve pictures → build into the edit with generated or mixed voice.</p>' +
        '<div class="btn-row"><button type="button" class="btn small' + (mode === "brief_first" ? " primary" : "") + '" data-fsmode="brief_first">Use brief-first</button>' +
        '<button type="button" class="btn small ghost" id="fsGoBrief">Open Brief box →</button></div>' +
      '</div>' +
      '<div class="fs-card' + (mode === "voice_first" ? " active" : "") + '" id="fsModeVoice" data-fsmode="voice_first">' +
        '<div class="fs-card-head"><b>Voice-first</b>' + (mode === "voice_first" ? '<span class="badge good">SELECTED</span>' : '') + '</div>' +
        '<p class="muted">Import your facecam &amp; screen recording → assign roles &amp; layouts (bubble, split, screen zoom) → sheet-on-request → cut tight around your own voice.</p>' +
        '<div class="btn-row"><button type="button" class="btn small' + (mode === "voice_first" ? " primary" : "") + '" data-fsmode="voice_first">Use voice-first</button>' +
        '<button type="button" class="btn small ghost" id="fsGoLayouts">Open Sources &amp; Layouts →</button></div>' +
      '</div>' +
    '</div>';

    // ---- 2. Freestyle presets
    h += '<h3 style="margin-top:18px">Freestyle presets <span class="muted">config values · click to apply</span></h3>' +
      '<div class="fs-presets">';
    (fs.presets || []).forEach((p) => {
      const on = p.id === preset;
      h += '<div class="fs-preset' + (on ? " active" : "") + '" data-fspreset="' + esc(p.id) + '">' +
        '<div class="fs-card-head"><b>' + esc(p.name) + '</b><span class="badge">' + (p.mode === "brief_first" ? "brief-first" : "voice-first") + '</span></div>' +
        '<p class="muted">' + esc(p.tagline) + '</p>' +
        '<div class="muted" style="font-size:11px;margin-bottom:8px">captions: <code>' + esc(p.caption_style) + '</code> · fit: <code>' + esc(p.fit) + '</code> · layout: <code>' + esc(p.default_layout) + '</code></div>' +
        '<button type="button" class="btn small' + (on ? " primary" : "") + '" data-apply-preset="' + esc(p.id) + '">' + (on ? "Applied ✓ (re-apply)" : "Apply preset") + '</button>' +
      '</div>';
    });
    h += '</div>';
    if (lastReport) h += '<div class="muted" id="fsReport" style="margin-top:8px;font-size:12px">' + esc(lastReport) + '</div>';

    // ---- 3. Aspect ratio (16:9 vs 9:16) & build controls
    h += '<div class="card" style="margin-top:16px">' +
      '<div class="card-head"><h3>Format &amp; Build</h3>' +
        '<div class="btn-row">' +
          '<button type="button" class="btn small' + (aspect === "16:9" ? " primary" : "") + '" id="fsAsp16" data-fsaspect="16:9">16:9 Landscape</button>' +
          '<button type="button" class="btn small' + (aspect === "9:16" ? " primary" : "") + '" id="fsAsp9" data-fsaspect="9:16">9:16 Portrait (Shorts / TikTok)</button>' +
        '</div>' +
      '</div>' +
      '<p class="muted" style="margin:0 0 10px">9:16 builds <code>timeline_9x16.json</code> (1080×1920) with portrait Freestyle layouts (bubble lifted above the Shorts caption zone, split puts face on top and screen below) without touching your 16:9 <code>timeline.json</code>.</p>' +
      '<div class="btn-row">' +
        '<button type="button" class="btn primary" id="fsBuild16"' + (canBuild ? "" : " disabled") + '>Build 16:9 film</button>' +
        '<button type="button" class="btn primary" id="fsBuild9"' + (canBuild ? "" : " disabled") + '>Build 9:16 film</button>' +
        '<button type="button" class="btn ghost" id="fsOpenEdit">Open full Edit workspace →</button>' +
      '</div>' +
      '<div class="muted" style="margin-top:8px;font-size:12px">' +
        'Sources: <b>' + (D.sources || []).length + '</b> · ' +
        'V1 items: <b>' + (D.items || []).length + '</b> · ' +
        'Brief shots: <b>' + shots.length + '</b> · ' +
        'Layouts: <b>' + layouts.length + '</b>' +
        (fs.has_9x16 ? ' · <span class="badge good">timeline_9x16.json ready</span>' : '') +
      '</div>' +
    '</div></div>';

    root.innerHTML = h;

    root.querySelectorAll("[data-fsmode]").forEach((el) => {
      el.addEventListener("click", (e) => {
        if (e.target.closest("#fsGoBrief") || e.target.closest("#fsGoLayouts")) return;
        e.stopPropagation();
        act({ action: "fs_mode", mode: el.dataset.fsmode });
      });
    });
    root.querySelectorAll("[data-apply-preset]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        act({ action: "fs_preset", preset: btn.dataset.applyPreset });
      });
    });
    root.querySelectorAll("[data-fsaspect]").forEach((btn) => {
      btn.addEventListener("click", () => act({ action: "fs_aspect", aspect: btn.dataset.fsaspect }));
    });
    const b16 = q("#fsBuild16"), b9 = q("#fsBuild9");
    if (b16) b16.onclick = () => startJob("edit", {}, "Build 16:9 film from edit");
    if (b9) b9.onclick = () => startJob("edit", { portrait: true }, "Build 9:16 film from edit");
    const goB = q("#fsGoBrief"), goL = q("#fsGoLayouts"), goE = q("#fsOpenEdit");
    if (goB) goB.onclick = (e) => { e.stopPropagation(); jumpEdit("#edBrief"); };
    if (goL) goL.onclick = (e) => { e.stopPropagation(); jumpEdit("#edDrop"); };
    if (goE) goE.onclick = () => jumpEdit("");
  }

  window.freestyleMount = async function (container) {
    root = container;
    await load();
    paint();
  };
})();
