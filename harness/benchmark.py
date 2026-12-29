#!/usr/bin/env python3
"""Time Flyway and bloodway on the same migrations, taking turns, in fresh databases. Takes about 90 seconds.

  harness/benchmark.py           print the medians as a Markdown table
  harness/benchmark.py --save    also redraw docs/images/benchmark.svg
"""
import os, statistics, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if "BW_PORT" not in os.environ:
    os.execv(str(ROOT / "scripts/with-pg.sh"), ["with-pg.sh", sys.executable, __file__] + sys.argv[1:])

TMP = Path(os.environ["BW_TMP"]).resolve()
TOOLS = {"flyway": "/opt/homebrew/bin/flyway", "bloodway": str(ROOT / "bloodway")}
SIZES = ((1, 10), (100, 10), (1000, 5))  # migrations, rounds
STYLE = (".ground{fill:#fff}text{fill:#24272d;font-weight:500}.soft{fill:#5d6470;font-weight:400}.flyway{fill:#7d8490}.bloodway{fill:#d3203a}"
         "@media(prefers-color-scheme:dark){.ground{fill:#0e0f11}text{fill:#eceef1}.soft{fill:#a3a9b3}.flyway{fill:#a3a9b3}.bloodway{fill:#f23b53}}")


def psql(db, sql):
    cmd = ["psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-d", db, "-c", sql]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()


def run(tool, command, db, work):
    """Returns milliseconds and the peak memory of the largest process, in MB."""
    env = {"PATH": "/usr/bin:/bin", "HOME": str(work), "JAVA_ARGS": "-Duser.home=%s" % work,
           "REDGATE_DISABLE_TELEMETRY": "true", "FLYWAY_PASSWORD": os.environ["BW_PASSWORD"]}
    url = "-url=jdbc:postgresql://127.0.0.1:%s/%s" % (os.environ["BW_PORT"], db)
    started = time.perf_counter()
    p = subprocess.Popen([TOOLS[tool], command, url, "-user=" + os.environ["BW_USER"], "-locations=filesystem:sql"],
                         cwd=work, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _, status, usage = os.wait4(p.pid, 0)
    ms = (time.perf_counter() - started) * 1000
    p.returncode = os.waitstatus_to_exitcode(status)
    if p.returncode:
        sys.exit("%s %s failed" % (tool, command))
    return ms, usage.ru_maxrss / (1e6 if sys.platform == "darwin" else 1e3)


def measure():
    runs = {}
    for size, rounds in SIZES:
        work = TMP / ("bench%d" % size)
        (work / "sql").mkdir(parents=True)
        for i in range(1, size + 1):
            (work / "sql" / ("V%d__t.sql" % i)).write_text("CREATE TABLE t%d (id int PRIMARY KEY, name text);\n" % i)
        for n in range(rounds + 1):
            order = list(TOOLS)[:: 1 if n % 2 else -1]
            for tool in order:
                psql("postgres", "CREATE DATABASE %s_%d_%d TEMPLATE template0" % (tool, size, n))
            for command in ("migrate", "info"):
                for tool in order:
                    result = run(tool, command, "%s_%d_%d" % (tool, size, n), work)
                    if n:  # the first round only warms the disk cache
                        runs.setdefault((command, size), {}).setdefault(tool, []).append(result)
            for tool in order:
                db = "%s_%d_%d" % (tool, size, n)
                assert psql(db, "SELECT count(*) FROM flyway_schema_history WHERE success") == str(size)
                psql("postgres", "DROP DATABASE %s WITH (FORCE)" % db)
    return runs


def median(results, column=0):
    return statistics.median(r[column] for r in results)


def spread(results):
    return "%.0f (%.0f–%.0f)" % (median(results), min(results)[0], max(results)[0])


def plural(size):
    return "{:,} migration{}".format(size, "s" * (size > 1))


def draw(runs):
    longest = max(median(r["flyway"]) for r in runs.values())
    rows = []
    for i, ((command, size), r) in enumerate(runs.items()):
        y = 24 + i * 66
        rows.append('<text x="20" y="%d">%s</text><text class="soft" font-size="13" x="20" y="%d">%s</text>' % (y + 16, command, y + 34, plural(size)))
        for j, tool in enumerate(("bloodway", "flyway")):
            ms = median(r[tool])
            width = max(ms / longest * 400, 2)
            rows.append('<rect class="%s" x="170" y="%d" width="%.1f" height="18"/><text font-size="14" x="%.1f" y="%d">%s <tspan class="soft">%s</tspan></text>'
                        % (tool, y + j * 22, width, 178 + width, y + j * 22 + 14, "{:,.0f} ms".format(ms), tool))
        rows.append('<text text-anchor="end" x="780" y="%d">%.0f× faster</text>' % (y + 25, median(r["flyway"]) / median(r["bloodway"])))
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 %d" font-family="system-ui, sans-serif" font-size="16" role="img">\n'
            '<title>How long bloodway and Flyway take to run each command</title>\n<style>%s</style>\n'
            '<rect class="ground" width="100%%" height="100%%" rx="8"/>\n%s\n</svg>\n') % (24 + len(runs) * 66, STYLE, "\n".join(rows))


load = os.getloadavg()[0]
runs = measure()
print("| Command | Migrations | Flyway, ms | bloodway, ms | Speedup | Flyway, MB | bloodway, MB |\n| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
for (command, size), r in runs.items():
    f, b = r["flyway"], r["bloodway"]
    print("| `%s` | %s | %s | %s | %.0f× | %.0f | %.0f |" % (command, format(size, ","), spread(f), spread(b), median(f) / median(b), median(f, 1), median(b, 1)))
print("\nLoad average %.0f before, %.0f after, on %d cores." % (load, os.getloadavg()[0], os.cpu_count()))
if "--save" in sys.argv:
    (ROOT / "docs/images").mkdir(parents=True, exist_ok=True)
    (ROOT / "docs/images/benchmark.svg").write_text(draw(runs))
