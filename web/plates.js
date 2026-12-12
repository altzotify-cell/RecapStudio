/* C2 / R9.4: motion plates for editors. A card at the bottom of the Run steps tab.
   Export motion plates renders each eligible scene as its own clip (transparent for overlay scenes without a camera move,
   opaque for inset / replace scenes); Build Premiere XML / Build VideoPad project then put them on their own tracks.
   Hook called by app.js: platesMount(container) from renderPipeline. Uses startJob / apiGet / apiPost / toast from app.js. */
(function () {
  let data = null;
  let wasRunning = false;
  let timer = null;
  const url = () => "/api/projects/" + enc(state.current) + "/plates";

  async function load() {
    try { data = await apiGet(url()); } catch (e) { data = null; }
    if (data && data.error) data = null;
    return data;
  }
  const kb = (n) => (n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.round(n / 1024) + " KB");

  function resultButtons(c) {
    const r = (data && data.results) || {};
    return ["videopad", "premiere"].map((ed) => {
      const v = r[c + "|" + ed];
      const label = ed === "videopad" ? "VideoPad" : "Premiere";
      return '<span style="margin-right:12px">' + label + ": " +
        '<button class="btn small' + (v === "ok" ? " primary" : " ghost") + '" onclick="platesResult(\'' + c + "','" + ed + "','ok')\">worked</button> " +
        '<button class="btn small' + (v === "bad" ? " primary" : " ghost") + '" onclick="platesResult(\'' + c + "','" + ed + "','bad')\">black / wrong</button></span>";
    }).join("");
  }

  function paint() {
    const el = document.getElementById("platesCard");
    if (!el) return;
    if (!data) { el.remove(); return; }
    if (!data.enabled) {
      el.innerHTML = '<h3>Motion plates for editors</h3><div class="card"><p class="muted" style="margin:0">Switched off (config.json "plates": {"enabled": false}).</p></div>';
      return;
    }
    const m = data.manifest;
    const nA = data.eligible.filter((x) => x.mode === "alpha").length;
    const nO = data.eligible.length - nA;
    const done = {};
    ((m && m.items) || []).forEach((p) => { done[p.id] = p; });
    const rows = data.eligible.map((x) => {
      const p = done[x.id];
      return "<tr><td><b>" + esc(x.id) + "</b></td><td>" + (x.mode === "alpha" ? "transparent graphics (PLATES track)" : "opaque scene (SCENES track)") + "</td><td>" + esc(x.composition) + "</td><td>" + (p ? "exported · " + p.frames + " frames" : '<span class="muted">not yet</span>') + "</td></tr>";
    }).join("");
    const skips = data.skipped.map((x) => "<tr><td><b>" + esc(x.id) + "</b></td><td colspan=\"3\" class=\"muted\">" + esc(x.reason) + "</td></tr>").join("");
    const opts = data.codecs.map((c) => '<option value="' + c.id + '"' + (c.id === data.codec ? " selected" : "") + (c.available ? "" : " disabled") + ">" + c.id + (c.available ? "" : " (your ffmpeg lacks it)") + "</option>").join("");
    const cur = data.codecs.find((c) => c.id === data.codec);
    el.innerHTML = "<h3>Motion plates for editors <span class=\"hint\">scenes as clips you can move in Premiere / VideoPad</span></h3><div class=\"card\">" +
      '<p class="muted" style="margin:0 0 8px">Each scene is rendered on its own, without footage, captions or finish. <b>Overlay</b> scenes without a camera move become <b>transparent</b> clips; <b>inset</b> and <b>replace</b> scenes become ordinary opaque clips. Then <b>Build Premiere XML</b> / <b>Build VideoPad project</b> place them on their own tracks above the picture. Needs <b>Build timeline.json</b> and <b>Check scenes</b> first.</p>' +
      '<div class="run-bar" style="margin:0 0 8px"><label style="margin:0"><b>Layer codec</b></label> <select id="platesCodec" onchange="platesCodec(this.value)">' + opts + "</select> " +
      '<span class="muted">' + esc(cur ? cur.note : "") + "</span></div>" +
      '<div class="btn-row">' +
      '<button class="btn primary" onclick="platesRun()"' + (data.has_timeline && data.eligible.length ? "" : " disabled") + '>Export motion plates</button> ' +
      '<button class="btn" onclick="platesRun(true)">Make test overlays (1 s)</button> ' +
      '<button class="btn ghost" onclick="apiPost(\'/api/projects/\' + enc(state.current) + \'/open\', {sub: \'motion_plates\'})">📂 Open plates folder</button> ' +
      '<button class="btn ghost" onclick="platesRefresh()">Refresh list</button></div>' +
      '<p class="muted" style="margin:8px 0 0">' + (!data.has_timeline ? "No timeline.json yet: run <b>Build timeline.json</b> first." :
        data.eligible.length ? nA + " transparent + " + nO + " opaque exportable" + (m ? " · last export " + esc(m.made) + " as " + esc(m.codec) + " (" + ((m.items || []).length) + " clip(s))" : " · nothing exported yet") + "." :
        "No exportable scene yet: a segment needs a generated overlay (no camera move), inset or replace scene that passed <b>Check scenes</b>.") + "</p>" +
      (rows || skips ? '<details class="fold" style="margin-top:8px"><summary>Per segment <span class="hint">' + data.eligible.length + " exportable, " + data.skipped.length + ' not</span></summary><div class="fold-body"><table class="tbl"><tbody>' + rows + skips + "</tbody></table></div></details>" : "") +
      '<details class="fold" style="margin-top:8px"><summary>Does my editor read the transparency? <span class="hint">1 minute, once</span></summary><div class="fold-body">' +
      '<p class="muted" style="margin:0 0 8px">Press <b>Make test overlays</b>, open the plates folder, drop <code>test_overlays/alpha-test-qtrle.mov</code> on a track above any video. The video must show through except the orange frame, the square and the label. Tell the Studio what you saw:</p>' +
      data.codecs.map((c) => '<div style="margin:4px 0"><b style="display:inline-block;width:64px">' + c.id + "</b>" + resultButtons(c.id) + "</div>").join("") +
      "</div></details></div>";
  }

  async function refresh() { await load(); paint(); }
  window.platesRefresh = refresh;

  window.platesRun = async function (test) {
    if (test) { await startJob("motion_plates", { test_overlay: true }, "Test overlays (1 s)"); }
    else { await startJob("motion_plates", {}, "Export motion plates"); }
    watch();
  };
  window.platesCodec = async function (c) {
    const r = await apiPost(url(), { codec: c });
    if (r.error) { toast(r.error); return; }
    data = r;
    paint();
    toast("Layer codec: " + c + ". Export the plates again to use it.");
  };
  window.platesResult = async function (codec, editor, result) {
    const cur = data && data.results && data.results[codec + "|" + editor];
    const r = await apiPost(url(), { result: { codec, editor, result: cur === result ? "clear" : result } });
    if (r.error) { toast(r.error); return; }
    data = r;
    paint();
  };

  /* refresh the card once when the job that was running ends */
  function watch() {
    clearInterval(timer);
    wasRunning = true;
    timer = setInterval(async () => {
      if (!document.getElementById("platesCard")) { clearInterval(timer); return; }
      const running = typeof activeJob !== "undefined" && !!activeJob;
      if (wasRunning && !running) { wasRunning = false; clearInterval(timer); await refresh(); }
    }, 1500);
  }

  window.platesMount = async function (c) {
    if (!c || !state.current) return;
    const box = document.createElement("div");
    box.id = "platesCard";
    box.className = "section";
    box.style.marginTop = "20px";
    c.appendChild(box);
    await load();
    paint();
  };
})();
