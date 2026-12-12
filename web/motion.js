/* Recap Studio UI helpers: image viewer, jump palette (Ctrl+K), the home-screen aperture.
   Loaded last. Pure progressive enhancement: if this file fails, the Studio still works.
   The old "film slate" effects (aurora backdrop, cursor glow and ring, spotlight, tilt, magnetic buttons, ripple, staggered entrance,
   sliding tab marker, floating preview) were removed with the redesign. The only animation left is the aperture on the home screen,
   and it stops by itself for people whose system asks for reduced motion. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = document.documentElement;
  const reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ------------------------------ home aperture (monochrome, home screen only) ------------------------------ */
  const aperture = $("homeAperture"), gOuter = $("gyroOuter"), gMid = $("gyroMid"), gPrism = $("gyroPrism");
  let tx = 0, ty = 0, cx = 0, cy = 0, px = 0, py = 0, vel = 0, rot = 0, apOn = false;
  const onHome = () => $("app").classList.contains("is-home");
  window.addEventListener("mousemove", (e) => {
    if (!onHome()) return;
    tx = (e.clientX / Math.max(1, innerWidth) - 0.5) * 2;
    ty = (e.clientY / Math.max(1, innerHeight) - 0.5) * 2;
  }, { passive: true });
  function tickAp() {
    if (!onHome() || document.hidden) { apOn = false; return; }
    cx += (tx - cx) * 0.075; cy += (ty - cy) * 0.075;
    const iv = Math.min(0.4, Math.hypot(cx - px, cy - py) * 3.5);
    vel += (iv - vel) * 0.1; px = cx; py = cy;
    const mainEl = $("main");
    const scrollDeg = mainEl ? mainEl.scrollTop * 0.18 : 0;
    rot += 0.08 + vel * 0.9;
    aperture.style.transform = "perspective(900px) rotateX(" + (-cy * 14).toFixed(2) + "deg) rotateY(" + (cx * 14).toFixed(2) + "deg) scale(" + (1 + vel * 0.14).toFixed(4) + ")";
    gOuter.setAttribute("transform", "translate(320 320) rotate(" + (rot * 0.35 + cx * 14 + scrollDeg).toFixed(2) + ") translate(-320 -320)");
    gMid.setAttribute("transform", "translate(320 320) rotate(" + (-rot * 0.55 - cy * 18).toFixed(2) + ") translate(-320 -320)");
    gPrism.setAttribute("transform", "translate(" + (cx * 12).toFixed(1) + " " + (cy * 10).toFixed(1) + ")");
    requestAnimationFrame(tickAp);
  }
  window.homeFxStart = function () { if (!reduce && aperture && !apOn && onHome()) { apOn = true; requestAnimationFrame(tickAp); } };
  document.addEventListener("visibilitychange", () => { if (!document.hidden) window.homeFxStart(); });
  window.homeFxStart();

  /* ------------------------------ image viewer ------------------------------ */
  const lb = $("lightbox"), lbImg = $("lbImg");
  let lbList = [], lbIdx = 0;
  function lbShow(i) {
    lbIdx = (i + lbList.length) % lbList.length;
    const a = lbList[lbIdx];
    lbImg.src = a.href;
    const name = decodeURIComponent((a.getAttribute("href") || "").split("?")[0].split("/").pop() || "");
    $("lbCap").textContent = name + (lbList.length > 1 ? "   ·   " + (lbIdx + 1) + " of " + lbList.length + "   (← → to browse)" : "");
  }
  function lbOpen(a) {
    lbList = Array.from(document.querySelectorAll("a[data-zoom]"));
    const i = lbList.indexOf(a);
    if (i < 0) lbList = [a];
    lb.querySelector(".lb-stage").classList.remove("actual");
    lb.classList.remove("hidden"); lbShow(Math.max(0, i));
  }
  function lbClose() { lb.classList.add("hidden"); lbImg.removeAttribute("src"); }
  window.openLightbox = function (src, cap) {
    const a = document.createElement("a"); a.href = src; if (cap) a.setAttribute("title", cap);
    lbList = [a]; lb.classList.remove("hidden"); lbShow(0);
  };
  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest("a[data-zoom]");
    if (a) { e.preventDefault(); lbOpen(a); }
  });
  $("lbClose").onclick = lbClose;
  $("lbFit").onclick = () => lb.querySelector(".lb-stage").classList.toggle("actual");
  lbImg.onclick = () => lb.querySelector(".lb-stage").classList.toggle("actual");
  lb.addEventListener("click", (e) => { if (e.target === lb || e.target.classList.contains("lb-stage")) lbClose(); });

  /* ------------------------------ jump palette (Ctrl+K) ------------------------------ */
  const pal = $("palette"), palIn = $("palInput"), palList = $("palList");
  let palItems = [], palSel = 0;
  function palBuild() {
    const items = [];
    document.querySelectorAll("#tabs .tab").forEach((b) => { if (b.offsetParent !== null) items.push({ k: "Tab", t: b.textContent.replace(/^\[\d+\]/, "").trim(), run: () => b.click() }); });
    ((window.state && state.projects) || []).forEach((p) => items.push({ k: "Project", t: p.name, run: () => selectProject(p.name) }));
    const act = (k, t, id) => { const el = $(id); if (el && el.offsetParent !== null) items.push({ k, t, run: () => el.click() }); };
    act("Action", "New project", "homeNewBtn"); act("Action", "New project", "newProjectBtn");
    act("Action", "Voice Lab", "labBtn"); act("Action", "API keys", "keysBtn");
    act("Action", "Show / hide the monitor", "pvToggle"); act("Action", "Open project folder", "openFolderBtn");
    items.push({ k: "View", t: "Home", run: () => goHome() });
    items.push({ k: "View", t: "Switch to the " + (root.getAttribute("data-theme") === "light" ? "dark" : "light") + " theme", run: () => $("themeToggle").click() });
    items.push({ k: "View", t: "Guide (opens in a new tab)", run: () => window.open("/guide", "_blank") });
    return items;
  }
  function palRender() {
    const q = palIn.value.trim().toLowerCase();
    const score = (s) => { s = s.toLowerCase(); if (!q) return 1; if (s.startsWith(q)) return 3; if (s.includes(q)) return 2; let i = 0; for (const c of s) if (c === q[i]) i++; return i === q.length ? 1 : 0; };
    palItems = palBuild().map((x) => ({ x, s: score(x.t) })).filter((o) => o.s).sort((a, b) => b.s - a.s).map((o) => o.x);
    palSel = Math.min(palSel, Math.max(0, palItems.length - 1));
    palList.innerHTML = palItems.length ? palItems.map((x, i) => '<div class="pal-item' + (i === palSel ? " on" : "") + '" data-i="' + i + '"><span class="k">' + x.k + "</span><span>" + x.t.replace(/</g, "&lt;") + "</span></div>").join("") : '<div class="pal-item"><span class="muted">Nothing matches.</span></div>';
    const on = palList.querySelector(".on"); if (on) on.scrollIntoView({ block: "nearest" });
  }
  function palOpen() { pal.classList.remove("hidden"); palIn.value = ""; palSel = 0; palRender(); palIn.focus(); }
  function palClose() { pal.classList.add("hidden"); }
  function palGo(i) { const it = palItems[i]; if (!it) return; palClose(); setTimeout(it.run, 30); }
  palIn.addEventListener("input", () => { palSel = 0; palRender(); });
  palList.addEventListener("click", (e) => { const r = e.target.closest(".pal-item[data-i]"); if (r) palGo(+r.dataset.i); });
  pal.addEventListener("click", (e) => { if (e.target === pal) palClose(); });
  palIn.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { palSel = Math.min(palItems.length - 1, palSel + 1); palRender(); e.preventDefault(); }
    else if (e.key === "ArrowUp") { palSel = Math.max(0, palSel - 1); palRender(); e.preventDefault(); }
    else if (e.key === "Enter") { palGo(palSel); e.preventDefault(); }
  });
  $("paletteBtn").onclick = palOpen;
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); pal.classList.contains("hidden") ? palOpen() : palClose(); return; }
    if (e.key === "Escape") {
      if (!pal.classList.contains("hidden")) palClose();
      else if (!lb.classList.contains("hidden")) lbClose();
      else if (!$("modal").classList.contains("hidden") && typeof closeModal === "function") closeModal();
      return;
    }
    if (!lb.classList.contains("hidden") && lbList.length > 1) {
      if (e.key === "ArrowRight") lbShow(lbIdx + 1); else if (e.key === "ArrowLeft") lbShow(lbIdx - 1);
    }
  });
})();
