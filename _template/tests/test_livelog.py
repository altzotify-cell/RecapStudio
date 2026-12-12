import os, sys, time, json, tempfile, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import studio
tmp = tempfile.mkdtemp()
studio.PROJECTS = tmp
os.makedirs(os.path.join(tmp, "zz"))
open(os.path.join(tmp, "zz", "recap.py"), "w").write('''
import sys, time
print("Rendering with Remotion...", flush=True)
for i in range(1, 41):
    print("\\r  Rendered %d/40, time remaining: %ds" % (i, 40 - i), end="", flush=True)
    print("", flush=True)
    time.sleep(0.05)
print("Encoded 40/40", flush=True)
for i in range(4200):                      # flood: pushes the log past the 4000-line cap
    print("line %d" % i, flush=True)
print("last line", flush=True)
''')
ok = True
def check(name, cond):
    global ok
    print(("PASS " if cond else "FAIL ") + name); ok &= bool(cond)

jid = studio.start_job("zz", "remotion", [])
# --- mimic the browser: remember `committed`, ask since=committed, keep the newest line as a tail
committed = 0; shown = []; tail = None; seen_counts = set(); prog_seen = []
t0 = time.time()
while time.time() - t0 < 60:
    p = studio.job_payload(jid, committed)
    lines = p["log"]; frm = p["log_from"]
    if frm > committed: committed = frm
    elif frm < committed: lines = lines[committed - frm:]
    if lines:
        shown.extend(lines[:-1]); committed += len(lines) - 1; tail = lines[-1]
        if tail.strip().startswith("Rendered"): seen_counts.add(tail.split()[1])
    if p["progress"]: prog_seen.append((p["progress"]["done"], p["progress"]["total"], p["progress"]["label"]))
    if p["status"] != "running": break
    time.sleep(0.03)
p = studio.job_payload(jid, committed)
if p["log"]: shown.extend(p["log"][:-1]); tail = p["log"][-1]
check("job finished ok", p["status"] == "done")
check("Rendered counter was seen changing live (>= 15 distinct values)", len(seen_counts) >= 15)
check("progress parsed from Rendered lines (40/40 seen)", (40, 40, "frames rendered") in prog_seen or (40,40,"frames encoded") in prog_seen)
check("progress label while rendering", any(l == "frames rendered" for _,_,l in prog_seen))
check("tail line is the final line", tail == "last line")
check("log capped at 4000 and log_start advanced", len(studio.JOBS[jid]["log"]) == 4000 and studio.JOBS[jid]["log_start"] > 0)
check("log_total consistent", p["log_total"] == studio.JOBS[jid]["log_start"] + 4000)
check("since beyond total -> empty, no crash", studio.job_payload(jid, 10**9)["log"] == [])
check("no since -> whole log (old clients)", len(studio.job_payload(jid)["log"]) == 4000)
check("jobs_summary has no log", "log" not in studio.jobs_summary()[0])
# HTTP route
import threading, http.server
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), studio.Handler) if hasattr(studio, "Handler") else None
if srv:
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    r = json.load(urllib.request.urlopen("http://127.0.0.1:%d/api/jobs/%s?since=%d" % (port, jid, studio.JOBS[jid]["log_start"] + 3995)))
    check("HTTP ?since= returns the last 5 lines", len(r["log"]) == 5 and r["log_from"] == studio.JOBS[jid]["log_start"] + 3995)
    srv.shutdown()
else:
    print("SKIP HTTP (handler class name differs)")
sys.exit(0 if ok else 1)
