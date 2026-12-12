"""R7 budget + theme checks: python tests/test_r7_extras.py   (stdlib only)"""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, ".."))
n_ok = 0
def check(name, cond):
    global n_ok
    print(("PASS " if cond else "FAIL ") + name)
    if not cond: sys.exit(1)
    n_ok += 1
import r7_budget as Bd, r7_theme as T, authoring as A

# ---- cost budget
check("allowed 'high' scenes: 1 for small films, 2 at most", [Bd.allowed_high(n) for n in (1, 6, 12, 20, 40)] == [1, 1, 2, 2, 2])
def res(**cost): return {sid: {"status": "ok", "cost": c, "message": "", "messages": []} for sid, c in cost.items()}
r = res(d_01="high", d_02="medium", d_03="high", d_04="high", d_05="low", d_06="high")
over = Bd.enforce(r, ["d_01", "d_02", "d_03", "d_04", "d_05", "d_06"], 6)
check("6 segments: the first 'high' scene is kept, the later three fall back", over == ["d_03", "d_04", "d_06"] and r["d_01"]["status"] == "ok")
check("... with a plain reason that names the limit and the switch", r["d_03"]["status"] == "budget" and "may have 1" in r["d_03"]["message"] and "cost_budget" in r["d_03"]["message"])
check("medium and low scenes are never touched", r["d_02"]["status"] == "ok" and r["d_05"]["status"] == "ok")
r = res(a="high", b="high", c="high"); over = Bd.enforce(r, ["a", "b", "c"], 16)
check("16 segments allow two 'high' scenes", over == ["c"])
r = res(a="high", b="high"); r["a"]["status"] = "failed"
check("a scene that already failed does not use up the budget", Bd.enforce(r, ["a", "b"], 6) == [] and r["b"]["status"] == "ok")
r = res(a="high", b="high")
check("switch off: r7.cost_budget=false changes nothing", Bd.enforce(r, ["a", "b"], 6, {"r7": {"cost_budget": False}}) == [] and r["b"]["status"] == "ok")
check("switch default is on (no r7 section, or other r7 keys)", Bd.enabled({}) and Bd.enabled({"r7": {"plate_cache": False}}))

# ---- theme editor / restore
root = tempfile.mkdtemp()
A._write_json(os.path.join(root, "theme.json"), {"name": "Claude blue", "palette": {"bg": "#001122", "accent": "#3399ff"}, "energy": "calm", "_source": "claude"})
ok, msg = T.save_edit(root, {"palette": {"accent": "#ff0000", "fg": "#ffffff"}, "name": "Warm"})
cur = T.current(root)
check("save_edit merges palette colours one by one and keeps the rest", ok and cur["palette"] == {"bg": "#001122", "accent": "#ff0000", "fg": "#ffffff"} and cur["energy"] == "calm" and cur["name"] == "Warm")
check("... marks the theme as yours (a later Claude theme will not replace it)", cur["_source"] == "you")
h = T.list_history(root)
check("... and the old theme went to theme_history/ first", len(h) == 1 and h[0]["name"] == "Claude blue" and h[0]["palette"]["accent"] == "#3399ff")
check("the message names what changed", "colours changed: accent, fg" in msg and "Check scenes" in msg)
ok, msg = T.save_edit(root, {"palette": {"accent": "red"}})
check("an invalid colour is refused, nothing is saved", not ok and T.current(root)["palette"]["accent"] == "#ff0000" and len(T.list_history(root)) == 1)
ok, msg = T.save_edit(root, {"name": "Warm"})
check("saving the same values changes nothing and adds no history", ok and msg == "nothing changed" and len(T.list_history(root)) == 1)
ok, msg = T.restore(root, h[0]["file"])
cur = T.current(root)
check("restore brings the older theme back, marked 'restored'", ok and cur["name"] == "Claude blue" and cur["palette"]["accent"] == "#3399ff" and cur["_source"] == "restored")
check("... and the theme it replaced is kept too (restore is undoable)", len(T.list_history(root)) == 2 and any(x["name"] == "Warm" for x in T.list_history(root)))
check("restore refuses names that are not saved themes (no path tricks)", not T.restore(root, "../config.json")[0] and not T.restore(root, "theme_x.json")[0] and not T.restore(root, "nope")[0])
A.apply_theme(root, {"theme": {"name": "Claude new", "palette": {"bg": "#000000"}}})
check("a theme pasted from Claude does not replace a restored / edited one", T.current(root)["name"] == "Claude blue" and os.path.isfile(os.path.join(root, A.THEME_PROPOSED_FILE)))
empty = tempfile.mkdtemp()
ok, msg = T.save_edit(empty, {"name": "First", "palette": {"bg": "#101010"}})
check("a project with no theme gets one from the editor (no history to keep)", ok and T.current(empty)["name"] == "First" and T.list_history(empty) == [])
check("no theme and no history: restore says so", not T.restore(empty, "theme_20200101_000000.json")[0])
print(f"\n{n_ok} checks passed")
