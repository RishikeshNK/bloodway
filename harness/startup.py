#!/usr/bin/env python3
"""Median time of 10 `info` runs for Flyway and bloodway, taking turns, on the same applied history."""
import os, statistics, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if "BW_PORT" not in os.environ:
    os.execv(str(ROOT / "scripts/with-pg.sh"), ["with-pg.sh", sys.executable, __file__])

work = Path(os.environ["BW_TMP"]).resolve() / "startup"
(work / "sql").mkdir(parents=True)
for i in range(1, 21):
    (work / "sql" / ("V%d__t.sql" % i)).write_text("CREATE TABLE t%d (id int);\n" % i)
env = {"PATH": "/usr/bin:/bin", "HOME": str(work), "JAVA_ARGS": "-Duser.home=%s" % work, "REDGATE_DISABLE_TELEMETRY": "true",
       "FLYWAY_PASSWORD": os.environ["BW_PASSWORD"]}
flags = ["-url=jdbc:postgresql://127.0.0.1:%s/%s" % (os.environ["BW_PORT"], os.environ["BW_DB"]), "-user=" + os.environ["BW_USER"], "-locations=filesystem:sql"]
tools = {"flyway": "/opt/homebrew/bin/flyway", "bloodway": str(ROOT / "bloodway")}


def run(tool, command):
    started = time.perf_counter()
    subprocess.run([tools[tool], command] + flags, cwd=work, env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return (time.perf_counter() - started) * 1000


run("bloodway", "migrate")
times = {t: [] for t in tools}
for n in range(11):
    for t in tools:
        ms = run(t, "info")
        if n:  # the first round only warms the disk cache
            times[t].append(ms)
for t in tools:
    print("%-9s median %7.1f ms   (%.1f to %.1f)" % (t, statistics.median(times[t]), min(times[t]), max(times[t])))
