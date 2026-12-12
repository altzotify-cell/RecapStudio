/* R9.7: "Music mix and loudness" card in the Voice tab: duck on/off, depth, attack, release, loudness target, and a mix preview
   player (voice + music for 5-20 s, built on demand, so you can hear the settings before a render).
   Hooks into voice_extras.js (voiceExtrasHTML / voiceExtrasMount). Uses app.js helpers: $, esc, enc, apiGet, apiPost, toast, state. */
(function () {
  let mx = null;
  const url = () => "/api/projects/" + enc(state.current) + "/mix";
  const g = (id) => document.getElementById(id);

  function vals() {
    const off = g("mxLufsOff").checked;
    return { music_duck: g("mxDuck").checked, duck_db: parseFloat(g("mxDepth").value), attack: parseFloat(g("mxAttack").value),
             release: parseFloat(g("mxRelease").value), master_lufs: off ? "off" : parseFloat(g("mxLufs").value) };
  }
  function labels() {
    g("mxDepthV").textContent = parseFloat(g("mxDepth").value).toFixed(1) + " dB";
    g("mxAttackV").textContent = parseFloat(g("mxAttack").value).toFixed(2) + " s";
    g("mxReleaseV").textContent = parseFloat(g("mxRelease").value).toFixed(2) + " s";
    const on = g("mxDuck").checked;
    ["mxDepth", "mxAttack", "mxRelease"].forEach((id) => { g(id).disabled = !on; });
    g("mxLufs").disabled = g("mxLufsOff").checked;
  }

  function html() {
    return '<div class="section" id="mixCard" style="margin-top:20px"><h3>Music mix and loudness <span class="hint">ducking, final loudness, and a mix preview</span></h3>' +
      '<div class="card"><p class="muted" style="margin:0 0 10px">The music dips under the voice and comes back in the pauses. Switch it off if you want the music at one steady level. Applies to the next <b>Build timeline.json</b> / render.</p>' +
      '<label class="check"><input type="checkbox" id="mxDuck"> Duck the music under the voice</label>' +
      '<div class="grid2" style="margin-top:8px">' +
        '<div><label>Duck depth <b id="mxDepthV"></b></label><input type="range" id="mxDepth" min="0" max="12" step="0.5"></div>' +
        '<div><label>Attack (music dips in) <b id="mxAttackV"></b></label><input type="range" id="mxAttack" min="0.01" max="1" step="0.01"></div>' +
        '<div><label>Release (music returns) <b id="mxReleaseV"></b></label><input type="range" id="mxRelease" min="0.1" max="2" step="0.05"></div>' +
        '<div><label>Loudness target (LUFS)</label><input type="number" id="mxLufs" min="-30" max="-8" step="0.5" style="width:90px"> ' +
          '<label class="check" style="display:inline-flex;margin-left:8px"><input type="checkbox" id="mxLufsOff"> leave as rendered</label></div>' +
      '</div>' +
      '<div class="btn-row"><button class="btn primary" id="mxSave">Save</button><button class="btn ghost" id="mxReset">Reset to defaults</button></div>' +
      '<hr style="border:0;border-top:1px solid var(--line,#333);margin:14px 0">' +
      '<div class="run-bar" style="margin:0 0 8px"><b>Mix preview</b> ' +
        '<label style="margin:0">from <input type="number" id="mxStart" min="0" value="0" step="1" style="width:70px"> s</label> ' +
        '<label style="margin:0">for <input type="number" id="mxLen" min="2" max="20" value="15" step="1" style="width:60px"> s</label> ' +
        '<label class="check" style="display:inline-flex;margin:0"><input type="checkbox" id="mxFx" checked> with sound effects</label> ' +
        '<button class="btn" id="mxBuild">Build preview</button> <span class="muted" id="mxState"></span></div>' +
      '<audio id="mxAudio" controls class="hidden" style="width:100%"></audio>' +
      '<p class="muted" id="mxInfo" style="margin:8px 0 0"></p></div></div>';
  }

  function paint() {
    if (!mx || !g("mixCard")) return;
    const s = mx.settings;
    g("mxDuck").checked = !!s.music_duck;
    g("mxDepth").value = s.duck_db; g("mxAttack").value = s.attack; g("mxRelease").value = s.release;
    g("mxLufsOff").checked = s.master_lufs === null || s.master_lufs === false;
    g("mxLufs").value = s.master_lufs === null || s.master_lufs === false ? mx.defaults.master_lufs : s.master_lufs;
    g("mxLen").max = Math.min(20, Math.max(2, Math.floor(mx.seconds || 20)));
    g("mxBuild").disabled = !mx.has_timeline || !mx.engine;
    g("mxState").textContent = !mx.has_timeline ? "Needs the voice-over and Build timeline.json first." : (mx.seconds ? "film length " + mx.seconds + " s" : "");
    labels(); showLast(mx.last);
  }

  function showLast(r) {
    const a = g("mxAudio"), info = g("mxInfo");
    if (!r) { a.classList.add("hidden"); info.textContent = ""; return; }
    a.classList.remove("hidden");
    const src = "/api/projects/" + enc(state.current) + "/file/" + r.file + "?t=" + Date.now();
    a.src = src;
    const bits = [];
    bits.push(r.start + "–" + (r.start + r.seconds).toFixed(1) + " s");
    if (!r.has_music) bits.push("no music in this project");
    else if (r.duck) bits.push("music dips " + r.duck_db + " dB under the voice (attack " + r.attack + " s, release " + r.release + " s)");
    else bits.push("ducking off");
    bits.push(r.sfx_count ? r.sfx_count + " sound effect" + (r.sfx_count === 1 ? "" : "s") + " in this part" : "no sound effects in this part");
    if (r.lufs_after !== null && r.lufs_after !== undefined) bits.push("loudness " + r.lufs_after + " LUFS" + (r.target !== null && r.target !== false ? " (target " + r.target + ")" : " (not levelled)"));
    info.textContent = bits.join(" · ");
  }

  async function load() {
    try { mx = await apiGet(url()); } catch (e) { mx = null; }
    if (mx && mx.error) mx = null;
    paint();
  }

  function bind() {
    ["mxDuck", "mxDepth", "mxAttack", "mxRelease", "mxLufsOff"].forEach((id) => g(id).addEventListener("input", labels));
    g("mxSave").onclick = async () => {
      const r = await apiPost(url(), { save: vals() });
      if (r.error) { toast(r.error); return; }
      mx = r; paint(); toast("Music mix saved ✓");
    };
    g("mxReset").onclick = async () => {
      const r = await apiPost(url(), { reset: true });
      if (r.error) { toast(r.error); return; }
      mx = r; paint(); toast("Back to the default mix ✓");
    };
    g("mxBuild").onclick = async () => {
      g("mxBuild").disabled = true; g("mxState").textContent = "building the preview…";
      const v = vals(); v.sfx_cues = !!g("mxFx").checked;
      const r = await apiPost(url(), { build: { start: parseFloat(g("mxStart").value) || 0, length: parseFloat(g("mxLen").value) || 15, overrides: v } });
      g("mxBuild").disabled = false;
      if (r.error) { g("mxState").textContent = ""; toast(r.error); return; }
      mx = Object.assign(mx || {}, r); g("mxState").textContent = "";
      showLast(r.built || r.last);
      if (g("mxAudio") && !g("mxAudio").classList.contains("hidden")) { try { g("mxAudio").play(); } catch (e) { /* needs a click */ } }
    };
  }

  const prevHTML = window.voiceExtrasHTML, prevMount = window.voiceExtrasMount;
  window.voiceExtrasHTML = function () { return (prevHTML ? prevHTML() : "") + html(); };
  window.voiceExtrasMount = function () {
    if (prevMount) prevMount();
    if (!g("mixCard")) return;
    bind(); load();
  };
})();
