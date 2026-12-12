/* D1: rig characters (South Park Rig Studio kits). A card at the top of the Characters tab.
   Import a kit zip (one character or a cast), switch the layer on, Check characters (a picture of every pose, drawn by the real
   film code), and a plain performance.json box (who is on screen in which segment, which preset action). The old PNG
   character system was removed in D3; nothing here changes a film until the switch is on.
   Hook called by app.js: rigcharsMount(container) from renderCharacters. Uses apiGet / apiPost / startJob / fileUrl / toast / esc / enc. */
(function () {
  let data = null, timer = null, wasRunning = false, last = null;
  const url = () => "/api/projects/" + enc(state.current) + "/rigchars";

  async function load() {
    try { data = await apiGet(url()); } catch (e) { data = null; }
    if (data && data.error) data = null;
    return data;
  }

  const EXAMPLE = '{\n  "version": 1,\n  "segments": {\n    "d_01": [\n      { "id": "ID", "pos": "right", "size": "m", "speaker": true,\n        "cues": [ { "action": "wave", "at": 12 } ],\n        "face": [ { "at": 30, "eyes": "angry", "until": 60 },\n                  { "at": 70, "mouth": "oh_round", "hold": 6 } ] }\n    ],\n    "d_02": false\n  }\n}';

  function sheetHtml() {
    const s = data.sheet;
    if (!s || !s.characters) return '<p class="muted" style="margin:8px 0 0">No sheet yet. Press <b>Check characters</b>: it draws every head, eye, mouth, hand, leg pose and preset action, and the placement in 16:9 and 9:16.</p>';
    return Object.keys(s.characters).map((id) => {
      const ch = s.characters[id];
      return '<details class="fold" style="margin-top:8px" open><summary>' + esc(ch.name) + ' <span class="hint">drawn ' + esc(s.made || "") + '</span></summary><div class="fold-body">' +
        '<p class="muted" style="margin:0 0 6px">' + esc(ch.note || "") + "</p>" +
        ch.groups.map((g) => '<h4 style="margin:10px 0 4px">' + esc(g.title) + '</h4><div style="display:flex;flex-wrap:wrap;gap:8px">' +
          g.cells.map((c) => '<a data-zoom href="' + fileUrl("character_sheet/" + c.file) + '" title="' + esc(c.label) + '" style="text-decoration:none;text-align:center;font-size:11px">' +
            '<img loading="lazy" src="' + fileUrl("character_sheet/" + c.file) + '" style="height:' + (c.portrait ? 150 : 110) + 'px;border-radius:6px;display:block"><span class="muted">' + esc(c.label) + "</span></a>").join("") +
          "</div>").join("") + "</div></details>";
    }).join("");
  }

  function reportHtml() {
    if (!last) return "";
    const rig = last.rig || {};
    const rows = (last.characters || []).map((c) => "<li><b>" + esc(c.name) + "</b>: " + (c.replaced ? "updated" : "imported") + ", " + c.files + " images</li>").join("");
    const note = rig.action === "older" ? " <b>(older kit)</b>" : rig.action === "newer" ? " <b>(newer kit)</b>" : "";
    return '<div class="card" style="margin:8px 0"><b>Imported.</b><ul style="margin:6px 0 0 18px">' + rows + "</ul>" +
      (rig.note ? '<p class="muted" style="margin:6px 0 0">' + esc(rig.note) + note + "</p>" : "") +
      (last.warnings || []).map((w) => '<p class="muted" style="margin:4px 0 0">[!] ' + esc(w) + "</p>").join("") + "</div>";
  }

  function paint() {
    const el = document.getElementById("rigcharsCard");
    if (!el) return;
    if (!data) { el.remove(); return; }
    const chars = data.characters.map((c) =>
      '<div class="card" style="margin:6px 0;display:flex;flex-wrap:wrap;gap:12px;align-items:center"><div style="min-width:150px"><b>' + esc(c.name) + '</b> <span class="muted">(' + esc(c.id) + ")</span><br>" +
      '<span class="muted">' + c.caps.heads + " heads · " + c.caps.eyes + " eyes · " + c.caps.mouths + " mouths · " + c.caps.hands + " hands · " + c.caps.legs + " legs</span></div>" +
      '<label style="margin:0">Speech <select onchange="rigcharsUpdate(\'' + esc(c.id) + "', {speech: this.value || null})\">" +
      [["", "not chosen yet (mouth moves)"], ["mouth", "mouth moves"], ["bob", "head bob (mouth covered)"], ["none", "silent"]].map((o) => '<option value="' + o[0] + '"' + ((c.speech || "") === o[0] ? " selected" : "") + ">" + o[1] + "</option>").join("") + "</select></label>" +
      '<label class="check" style="margin:0"><input type="checkbox"' + (c.visible ? " checked" : "") + " onchange=\"rigcharsUpdate('" + esc(c.id) + "', {visible: this.checked})\"> shown</label>" +
      '<button class="btn small ghost" onclick="rigcharsDelete(\'' + esc(c.id) + "')\">Delete</button></div>").join("");
    const msgs = (data.messages || []).map((m) => '<p class="muted" style="margin:4px 0 0">[!] ' + esc(m) + "</p>").join("");
    el.innerHTML = '<h3>Rig characters <span class="hint">South Park Rig Studio kits · off until you switch it on</span></h3><div class="card">' +
      '<p class="muted" style="margin:0 0 8px">Characters made in the rig HTML (<b>Export PasteCut Kit</b> for one, <b>Export Entire Cast PasteCut ZIP</b> for several) are imported as they are: parts, one shared rig, and the pose lists. ' +
      "The tool draws them on its own layer, under the captions, inside the safe zones of 16:9 and 9:16.</p>" +
      '<label class="check" style="margin:0 0 10px"><input type="checkbox" id="rigEnabled"' + (data.enabled ? " checked" : "") + ' onchange="rigcharsEnable(this.checked)"> <b>Draw rig characters in the film</b> ' +
      '<span class="muted">(off = every render is exactly as before)</span></label>' +
      '<div class="btn-row"><button class="btn primary" onclick="document.getElementById(\'rigZip\').click()">Import kit (zip)</button>' +
      '<input type="file" id="rigZip" accept=".zip" style="display:none" onchange="rigcharsImport(this)"> ' +
      '<button class="btn" onclick="rigcharsCheck()"' + (data.characters.length ? "" : " disabled") + ">Check characters</button></div>" +
      '<p class="muted" style="margin:8px 0 0">' + (data.rig ? "Installed rig " + esc(data.rig.hash) + " (" + data.rig.poses + " pose props)." : "No rig installed.") + "</p>" +
      '<div id="rigReport">' + reportHtml() + "</div>" +
      (chars || '<p class="muted" style="margin:8px 0 0">No rig character imported yet.</p>') +
      '<details class="fold" style="margin-top:10px"' + (data.performance ? " open" : "") + '><summary>Who is on screen where <span class="hint">performance.json</span></summary><div class="fold-body">' +
      '<p class="muted" style="margin:0 0 6px">One entry per segment id. A segment that is not listed (or set to <code>false</code>) has no character. Actions: <b>' + data.actions.join(", ") + "</b>. " +
      "<code>pos</code> left / center / right, <code>size</code> s / m / l, <code>speaker</code> true makes the mouth move with the words, <code>at</code> is a frame inside the segment. <code>face</code> cues: <code>eyes</code> holds an expression until <code>until</code>, <code>look</code> (left, right, up, down or [x, y]) moves the pupils, <code>mouth</code> + <code>hold</code> is a one-off mouth shape. Lip sync from the words, blinks and idle are automatic.</p>" +
      '<textarea id="rigPerf" rows="9" style="width:100%;font-family:monospace;font-size:12px" spellcheck="false" placeholder="(nothing on screen yet)">' + esc(data.performance || "") + "</textarea>" +
      '<div class="btn-row" style="margin-top:6px"><button class="btn primary small" onclick="rigcharsSavePerf()">Save and check</button> ' +
      '<button class="btn ghost small" onclick="rigcharsExample()">Insert an example</button></div>' + msgs + "</div></details>" +
      editorHtml() + sheetHtml() + "</div>";
  }


  /* ---------------- D3: per-segment editor, character pass, custom actions ---------------- */
  const openSegs = new Set();
  const LOOKS = ["left", "right", "up", "down", "center"];
  const opt = (list, cur, blank) => (blank ? '<option value="">' + esc(blank) + "</option>" : "") + list.map((o) => '<option value="' + esc(o) + '"' + (o === cur ? " selected" : "") + ">" + esc(o) + "</option>").join("");
  const capsOf = (cid) => { const c = (data.characters || []).find((x) => x.id === cid); return (c && c.capsList) || {}; };

  function segEntries(i) {          // the segment's entries as a list of objects, short form turned into cues; [] when none
    const sg = data.segments[i];
    let v = data.perfSegments[sg.id];
    if (v && !Array.isArray(v) && Array.isArray(v.characters)) v = v.characters;
    if (!Array.isArray(v)) return [];
    return v.map((e) => {
      if (typeof e === "string") e = { id: e };
      if (e.cues == null && e.action != null) { e.cues = [{ action: e.action, at: e.at || 0 }]; delete e.action; delete e.at; }
      return e;
    });
  }
  async function segSave(i, entries, repaintToo) {
    const sg = data.segments[i];
    data.perfSegments[sg.id] = entries.length ? entries : false;
    const r = await apiPost(url(), { action: "segment_set", segment: sg.id, entries: entries.length ? entries : false });
    if (r.error) { toast(r.error); return; }
    data = r;
    if (repaintToo) paint();
  }
  function walk(entries, path) {      // "0.cues.1" -> the object (parent of the last key) and the last key
    const keys = path.split(".");
    let o = entries;
    for (let k = 0; k < keys.length - 1; k++) o = o[keys[k]];
    return [o, keys[keys.length - 1]];
  }
  window.rigSetV = async function (i, path, val, kind) {      // kind: "n" number, "b" boolean, default string
    const ents = segEntries(i);
    const [o, k] = walk(ents, path);
    if (kind === "n") { const n = parseInt(val, 10); if (isNaN(n) || val === "") delete o[k]; else o[k] = Math.max(0, n); }
    else if (kind === "b") { if (val) o[k] = true; else delete o[k]; }
    else if (val === "" || val == null) delete o[k]; else o[k] = val;
    await segSave(i, ents, kind === "b" || k === "id");
  };
  window.rigAdd = async function (i, what, ei) {
    const ents = segEntries(i);
    if (what === "char") {
      const used = ents.map((e) => e.id);
      const c = data.characters.find((x) => used.indexOf(x.id) < 0) || data.characters[0];
      if (!c) { toast("Import a rig character first."); return; }
      ents.push({ id: c.id, pos: ents.length ? "left" : "right", size: "m", speaker: !ents.some((e) => e.speaker), cues: [] });
    } else if (what === "cue") {
      (ents[ei].cues = ents[ei].cues || []).push({ action: "idle", at: 0 });
    } else if (what === "face") {
      (ents[ei].face = ents[ei].face || []).push({ at: 0, eyes: "neutral" });
    }
    openSegs.add(data.segments[i].id);
    await segSave(i, ents, true);
  };
  window.rigDel = async function (i, path) {
    const ents = segEntries(i);
    const [o, k] = walk(ents, path);
    if (Array.isArray(o)) o.splice(parseInt(k, 10), 1); else delete o[k];
    openSegs.add(data.segments[i].id);
    await segSave(i, ents, true);
  };
  window.rigToggleSeg = function (id, open) { if (open) openSegs.add(id); else openSegs.delete(id); };
  const openFolds = new Set();       // "pass" / "acts": these folds stay open across a repaint (saving an action must not close its editor)
  window.rigFold = function (id, open) { if (open) openFolds.add(id); else openFolds.delete(id); };
  const foldAttr = (id) => (openFolds.has(id) ? " open" : "") + ' ontoggle="rigFold(\'' + id + "', this.open)\"";

  function inp(i, path, val, w, kind, ph) {
    return '<input type="number" min="0" style="width:' + (w || 58) + 'px" value="' + (val == null ? "" : val) + '" placeholder="' + (ph || "") + '" onchange="rigSetV(' + i + ",'" + path + "',this.value,'n')\">";
  }
  function lockBox(i, path, on, what) {
    return '<label class="check" style="margin:0" title="Locked: a regeneration (the LLM pass) never changes or removes this ' + what + '"><input type="checkbox"' + (on ? " checked" : "") +
      ' onchange="rigSetV(' + i + ",'" + path + ".lock',this.checked,'b')\"> lock</label>";
  }
  function entryHtml(i, ei, e) {
    const caps = capsOf(e.id);
    const actions = (data.presets || []).concat((data.customActions || []).filter((a) => a.ok).map((a) => a.name));
    const P = ei + "";
    const cues = (e.cues || []).map((c, ci) => {
      const bad = c.action && actions.indexOf(c.action) < 0;
      return '<div class="row" style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:3px 0">' +
        '<span class="muted" style="width:44px">action</span><select onchange="rigSetV(' + i + ",'" + P + ".cues." + ci + ".action',this.value)\">" + opt(actions.concat(bad ? [c.action] : []), c.action) + "</select>" +
        ' at ' + inp(i, P + ".cues." + ci + ".at", c.at) + " until " + inp(i, P + ".cues." + ci + ".until", c.until, 58, "n", "auto") +
        lockBox(i, P + ".cues." + ci, c.lock, "action") +
        '<button class="btn ghost small" title="Remove this action" onclick="rigDel(' + i + ",'" + P + ".cues." + ci + "')\">✕</button></div>";
    }).join("");
    const faces = (e.face || []).map((f, fi) => {
      const base = P + ".face." + fi;
      return '<div class="row" style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:3px 0">' +
        '<span class="muted" style="width:44px">face</span> at ' + inp(i, base + ".at", f.at) +
        ' eyes <select onchange="rigSetV(' + i + ",'" + base + ".eyes',this.value)\">" + opt(caps.eyes || [], f.eyes, "(keep)") + "</select>" +
        ' look <select onchange="rigSetV(' + i + ",'" + base + ".look',this.value)\">" + opt(LOOKS, typeof f.look === "string" ? f.look : "", "(keep)") + "</select>" +
        ' mouth <select onchange="rigSetV(' + i + ",'" + base + ".mouth',this.value)\">" + opt(caps.mouths || [], f.mouth, "(none)") + "</select>" +
        " hold " + inp(i, base + ".hold", f.hold, 46) + " until " + inp(i, base + ".until", f.until, 58, "n", "auto") +
        lockBox(i, base, f.lock, "face cue") +
        '<button class="btn ghost small" title="Remove this face cue" onclick="rigDel(' + i + ",'" + base + "')\">✕</button></div>";
    }).join("");
    return '<div class="card" style="margin:6px 0;padding:8px"><div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center">' +
      '<select onchange="rigSetV(' + i + ",'" + P + ".id',this.value)\">" + opt(data.characters.map((c) => c.id), e.id) + "</select>" +
      ' <label style="margin:0">place <select onchange="rigSetV(' + i + ",'" + P + ".pos',this.value)\">" + opt(data.positions || ["left", "center", "right"], e.pos, "(auto)") + "</select></label>" +
      ' <label style="margin:0">size <select onchange="rigSetV(' + i + ",'" + P + ".size',this.value)\">" + opt(data.sizes || ["s", "m", "l"], e.size || "m") + "</select></label>" +
      ' <label class="check" style="margin:0"><input type="checkbox"' + (e.speaker ? " checked" : "") + " onchange=\"rigSetV(" + i + ",'" + P + ".speaker',this.checked,'b')\"> speaker</label>" +
      lockBox(i, P, e.lock, "character in this segment") +
      '<button class="btn ghost small" onclick="rigDel(' + i + ",'" + P + "')\">Remove character</button></div>" +
      cues + faces +
      '<div class="btn-row" style="margin-top:4px"><button class="btn small" onclick="rigAdd(' + i + ",'cue'," + ei + ')">+ action</button> ' +
      '<button class="btn small" onclick="rigAdd(' + i + ",'face'," + ei + ')">+ face cue</button></div></div>';
  }
  function stripHtml(sg) {
    const pv = (data.previews || {})[sg.id];
    if (!pv) return "";
    const row = (key, label, h) => (pv[key] || []).length ? '<div class="muted" style="margin:6px 0 2px">' + label + "</div><div style=\"display:flex;flex-wrap:wrap;gap:6px\">" +
      pv[key].map((x) => '<a data-zoom href="' + fileUrl("character_preview/" + x.file) + '" title="frame ' + x.frame + '" style="font-size:11px;text-align:center;text-decoration:none"><img loading="lazy" src="' + fileUrl("character_preview/" + x.file) + '" style="height:' + h + 'px;border-radius:6px;display:block"><span class="muted">f' + x.frame + "</span></a>").join("") + "</div>" : "";
    return '<div style="margin-top:6px"><span class="muted">Drawn ' + esc(pv.made) + (pv.estimated ? " · word timing is estimated until the voice-over exists" : "") + "</span>" + row("h", "16:9", 96) + row("v", "9:16", 150) + "</div>";
  }
  function segHtml(sg, i) {
    const ents = segEntries(i);
    const locks = JSON.stringify(ents).indexOf('"lock":true') >= 0;
    const names = ents.map((e) => e.id).join(", ");
    return '<details class="fold" style="margin-top:4px"' + (openSegs.has(sg.id) ? " open" : "") + ' ontoggle="rigToggleSeg(\'' + esc(sg.id) + "', this.open)\"><summary><b>" + esc(sg.id) + "</b> " +
      (names ? '<span class="hint">' + esc(names) + (locks ? " 🔒" : "") + "</span>" : '<span class="muted">no character</span>') + ' <span class="muted">' + esc(sg.text) + '</span></summary><div class="fold-body">' +
      (ents.length ? ents.map((e, ei) => entryHtml(i, ei, e)).join("") : '<p class="muted" style="margin:0 0 4px">No character in this segment.</p>') +
      '<div class="btn-row"><button class="btn small" onclick="rigAdd(' + i + ",'char')\">+ character</button> " +
      '<button class="btn small" onclick="rigPreviewSeg(' + i + ')"' + (ents.length ? "" : " disabled") + ' title="Draws a strip of frames of this segment (16:9 and 9:16) with the real film code">Preview this segment</button> ' +
      '<button class="btn small ghost" onclick="rigRegen(' + i + ')">Regenerate this segment…</button></div>' +
      '<div id="rigRegen' + i + '" style="display:none;margin-top:6px"></div>' + stripHtml(sg) + "</div></details>";
  }
  function passHtml() {
    return '<details class="fold" style="margin-top:10px"' + foldAttr("pass") + '><summary>Character pass <span class="hint">let your LLM write the performance (a second, small job)</span></summary><div class="fold-body">' +
      '<p class="muted" style="margin:0 0 6px">1. Copy the prompt, paste it to your LLM. 2. Paste its answer back and press Apply. Only the segments it answers change; anything you <b>locked</b> stays. ' +
      "The prompt lists your characters (poses, speech style, brief), the actions (including your custom ones), the face cues and every segment's words with their frame timing.</p>" +
      '<input id="rigInstr" placeholder="Optional instruction, e.g. “skater only in the intro and the finale, angry when the price is said”" style="width:100%;margin-bottom:6px">' +
      '<div class="btn-row"><button class="btn primary small" onclick="rigPrompt(-1)">Copy prompt (whole film)</button></div>' +
      '<textarea id="rigPromptBox" rows="3" readonly style="display:none;width:100%;margin-top:6px;font-family:monospace;font-size:11px"></textarea>' +
      '<textarea id="rigAnswer" rows="5" style="width:100%;margin-top:6px;font-family:monospace;font-size:12px" placeholder="Paste the LLM’s answer here ({&quot;segments&quot;: {...}}; an ACTION block after it is fine)"></textarea>' +
      '<div class="btn-row" style="margin-top:6px"><button class="btn small" onclick="rigApply(-1)">Apply answer</button></div><div id="rigApplied"></div></div></details>';
  }
  function actionsHtml() {
    const rows = (data.customActions || []).map((a) => '<div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:3px 0"><b>' + esc(a.name) + "</b> " +
      (a.ok ? '<span class="hint">ok' + (a.frames ? " · " + a.frames + " frames" : "") + "</span>" : '<span style="color:#d33">rejected (not used)</span>') +
      '<span class="muted">' + esc(a.comment || "") + '</span><button class="btn small" onclick="rigActEdit(\'' + esc(a.name) + "')\">Edit</button>" +
      '<button class="btn ghost small" onclick="rigActDelete(\'' + esc(a.name) + "')\">Delete</button>" +
      (a.ok ? "" : '<div class="muted" style="width:100%">[!] ' + esc((a.errors || []).join(" · ")) + "</div>") + "</div>").join("");
    return '<details class="fold" style="margin-top:10px"' + foldAttr("acts") + '><summary>Custom actions <span class="hint">' + (data.customActions || []).length + " · your own moves, reused in any segment</span></summary><div class=\"fold-body\">" +
      '<p class="muted" style="margin:0 0 6px">One small file per action (rig_characters/actions/&lt;name&gt;.tsx). It is checked before use: no images, random, clock or network. A rejected action is skipped and the character stays idle.</p>' +
      (rows || '<p class="muted" style="margin:0">None yet.</p>') +
      '<div class="btn-row" style="margin-top:6px"><input id="rigActNew" placeholder="new action name, e.g. stomp" style="width:200px"> <button class="btn small" onclick="rigActEdit(document.getElementById(\'rigActNew\').value.trim().toLowerCase())">New action</button></div>' +
      '<div id="rigActEditor"></div></div></details>';
  }
  function editorHtml() {
    if (!data.characters.length) return "";
    const segs = data.segments || [];
    return '<details class="fold" style="margin-top:10px" open><summary>Performance by segment <span class="hint">' + segs.length + " segments · edits save as you go</span></summary><div class=\"fold-body\">" +
      (segs.length ? segs.map(segHtml).join("") : '<p class="muted" style="margin:0">No timeline.json yet. Run <b>Build timeline.json</b> and the segments appear here.</p>') + "</div></details>" + passHtml() + actionsHtml();
  }

  async function copyText(t, boxId) {
    try { await navigator.clipboard.writeText(t); return true; } catch (e) {}
    const b = document.getElementById(boxId);
    if (b) { b.style.display = "block"; b.value = t; b.select(); try { return document.execCommand("copy"); } catch (e) {} }
    return false;
  }
  window.rigPrompt = async function (i) {
    const scope = i >= 0 ? data.segments[i].id : "";
    const instr = (document.getElementById(i >= 0 ? "rigInstr" + i : "rigInstr") || {}).value || "";
    const r = await apiPost(url(), { action: "prompt", scope, instruction: instr });
    if (r.error) { toast(r.error); return; }
    const ok = await copyText(r.prompt, i >= 0 ? "rigPromptBox" + i : "rigPromptBox");
    toast(ok ? "Prompt copied (" + r.prompt.length + " characters). Paste it to your LLM." : "Select the text in the box below and copy it.");
  };
  window.rigApply = async function (i) {
    const scope = i >= 0 ? data.segments[i].id : "";
    const ta = document.getElementById(i >= 0 ? "rigAnswer" + i : "rigAnswer");
    const r = await apiPost(url(), { action: "apply", scope, text: ta ? ta.value : "" });
    if (r.error) { toast(r.error); return; }
    if (scope) openSegs.add(scope);
    data = r; paint();
    const a = r.applied || {};
    const box = document.getElementById(i >= 0 ? "rigApplied" + i : "rigApplied");
    const notes = (a.messages || []).concat((r.messages || []));
    if (box) box.innerHTML = notes.map((m) => '<p class="muted" style="margin:4px 0 0">[!] ' + esc(m) + "</p>").join("");
    toast("Applied ✓" + (notes.length ? " " + notes.length + " note(s)." : ""));
  };
  window.rigRegen = function (i) {
    const box = document.getElementById("rigRegen" + i);
    if (!box) return;
    if (box.style.display === "block") { box.style.display = "none"; return; }
    openSegs.add(data.segments[i].id);
    box.style.display = "block";
    box.innerHTML = '<input id="rigInstr' + i + '" placeholder="What should change? e.g. “make him more annoyed” (optional)" style="width:100%;margin-bottom:6px">' +
      '<div class="btn-row"><button class="btn primary small" onclick="rigPrompt(' + i + ')">Copy prompt for this segment</button></div>' +
      '<textarea id="rigPromptBox' + i + '" rows="3" readonly style="display:none;width:100%;margin-top:6px;font-family:monospace;font-size:11px"></textarea>' +
      '<textarea id="rigAnswer' + i + '" rows="4" style="width:100%;margin-top:6px;font-family:monospace;font-size:12px" placeholder="Paste the LLM’s answer for this segment"></textarea>' +
      '<div class="btn-row" style="margin-top:6px"><button class="btn small" onclick="rigApply(' + i + ')">Apply to this segment</button></div><div id="rigApplied' + i + '"></div>';
  };
  window.rigPreviewSeg = async function (i) {
    openSegs.add(data.segments[i].id);
    await startJob("character_preview", { segment: data.segments[i].id }, "Preview " + data.segments[i].id);
    watch();
  };
  window.rigActEdit = async function (name) {
    if (!name) { toast("Type a name first (lower-case letters, digits, _)."); return; }
    const r = await apiPost(url(), { action: "action_get", name });
    if (r.error) { toast(r.error); return; }
    const ed = document.getElementById("rigActEditor");
    ed.innerHTML = '<h4 style="margin:10px 0 4px">' + esc(name) + (r.isNew ? " (new)" : "") + '</h4><textarea id="rigActText" rows="12" style="width:100%;font-family:monospace;font-size:12px" spellcheck="false">' + esc(r.text) + "</textarea>" +
      '<div class="btn-row" style="margin-top:6px"><button class="btn primary small" onclick="rigActSave(\'' + esc(name) + "')\">Save and check</button></div><div id=\"rigActMsg\"></div>";
  };
  window.rigActSave = async function (name) {
    const r = await apiPost(url(), { action: "action_save", name, text: document.getElementById("rigActText").value });
    if (r.error) { toast(r.error); const m = document.getElementById("rigActMsg"); if (m) m.innerHTML = '<p class="muted">[!] ' + esc(r.error) + "</p>"; return; }
    data = r; paint();
    const sv = r.saved || {};
    toast(sv.ok ? "Action saved ✓ it passes the check." : "Saved, but rejected: " + (sv.errors || []).join(" · "));
    window.rigActEdit(name);
  };
  window.rigActDelete = async function (name) {
    if (!confirm("Delete the custom action '" + name + "'? Cues that use it will fall back to idle.")) return;
    const r = await apiPost(url(), { action: "action_delete", name });
    if (r.error) { toast(r.error); return; }
    data = r; paint();
  };

  async function refresh() { await load(); paint(); }

  window.rigcharsEnable = async function (on) {
    const r = await apiPost(url(), { action: "enabled", value: !!on });
    if (r.error) { toast(r.error); return; }
    data = r; paint();
    toast(on ? "Rig characters are ON for this project." : "Rig characters are off.");
  };
  window.rigcharsUpdate = async function (id, ch) {
    const r = await apiPost(url(), Object.assign({ action: "update", id }, ch));
    if (r.error) { toast(r.error); return; }
    data = r; paint();
  };
  window.rigcharsDelete = async function (id) {
    if (!confirm("Delete the rig character '" + id + "' and its images from this project? (Your kit zip is not touched.)")) return;
    const r = await apiPost(url(), { action: "delete", id });
    if (r.error) { toast(r.error); return; }
    data = r; paint();
  };
  window.rigcharsImport = async function (input) {
    const f = input.files && input.files[0];
    input.value = "";
    if (!f) return;
    toast("Importing " + f.name + " ...");
    let j;
    try {
      j = await (await fetch(url() + "/import?name=" + enc(f.name), { method: "POST", body: f })).json();
    } catch (e) { toast("The import failed: " + e); return; }
    if (j.error) { last = null; await refresh(); toast(j.error); const r = document.getElementById("rigReport"); if (r) r.innerHTML = '<div class="card" style="margin:8px 0"><b>Not imported.</b> ' + esc(j.error) + "</div>"; return; }
    last = j.report; data = j.view; paint();
    toast("Imported " + last.characters.map((c) => c.name).join(", ") + " ✓");
  };
  window.rigcharsSavePerf = async function () {
    const r = await apiPost(url(), { action: "performance", text: document.getElementById("rigPerf").value });
    if (r.error) { toast(r.error); return; }
    data = r; paint();
    toast(data.messages.length ? "Saved. " + data.messages.length + " note(s) below." : "Saved ✓ no problems found.");
  };
  window.rigcharsExample = function () {
    const ta = document.getElementById("rigPerf");
    const id = data.characters.length ? data.characters[0].id : "skater";
    ta.value = EXAMPLE.replace("ID", id);
  };
  window.rigcharsCheck = async function () {
    await startJob("character_sheet", {}, "Check rig characters");
    watch();
  };

  function watch() {
    clearInterval(timer);
    wasRunning = true;
    timer = setInterval(async () => {
      if (!document.getElementById("rigcharsCard")) { clearInterval(timer); return; }
      const running = typeof activeJob !== "undefined" && !!activeJob;
      if (wasRunning && !running) { wasRunning = false; clearInterval(timer); await refresh(); }
    }, 1500);
  }

  window.rigcharsMount = async function (c) {
    if (!c || !state.current) return;
    const box = document.createElement("div");
    box.id = "rigcharsCard";
    box.className = "section";
    c.insertBefore(box, c.firstChild);
    await load();
    paint();
  };
})();
