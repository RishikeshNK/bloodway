#!/usr/bin/env python3
"""Compare bloodway with real Flyway on identical migrations in separate fresh databases.

  harness/compare.py record            run Flyway and save its results in harness/fixtures/
  harness/compare.py check             run Flyway and bloodway, compare everything
  options: -k TEXT (only cases containing TEXT), --tool CMD (default ./bloodway),
           --quick (check bloodway alone against the saved results, without running Flyway)

`check` runs every case with bloodway alone, then twice more with the tools taking turns after each
change, once starting with each. All must match Flyway alone, and Flyway must match its fixture.

Compared after every step: success or failure, all history columns except installed_on and
execution_time, `pg_dump` of the schema plus user-table rows, and `info` output.
Recorded for reference but not compared: `flyway_says`, Flyway's own error text.
"""
import argparse, difflib, json, os, re, shlex, shutil, signal, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "harness" / "fixtures"
FLYWAY = "/opt/homebrew/bin/flyway"
CHANGES = ("migrate", "baseline", "repair")
INFO_FIELDS = ["category", "version", "description", "type", "state", "filepath"]

if "BW_PORT" not in os.environ:
    os.execv(str(ROOT / "scripts/with-pg.sh"), ["with-pg.sh", sys.executable, __file__] + sys.argv[1:])

sys.path.insert(0, str(ROOT / "harness"))
from cases import CASES

TMP = Path(os.environ["BW_TMP"]).resolve()


def psql(db, sql):
    cmd = ["psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-d", db, "-c", sql]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def run_tool(tool, db, work, command):
    """Run one Flyway-style command in a cleared environment. Returns (ok, stdout, all output)."""
    args = shlex.split(command)
    if not any(a.startswith("-locations=") for a in args):
        args.append("-locations=filesystem:sql")
    if args[0] == "info":
        args.append("-outputType=json" if tool == FLYWAY else "--json")
    args += ["-url=jdbc:postgresql://127.0.0.1:%s/%s" % (os.environ["BW_PORT"], db), "-user=" + os.environ["BW_USER"]]
    # An empty HOME, user.home and cwd keep Flyway away from any config on this machine.
    env = {"PATH": "/usr/bin:/bin", "HOME": str(work), "JAVA_ARGS": "-Duser.home=%s" % work,
           "REDGATE_DISABLE_TELEMETRY": "true", "FLYWAY_PASSWORD": os.environ["BW_PASSWORD"]}
    try:
        p = subprocess.Popen(shlex.split(tool) + args, cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        out, err = p.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)  # Flyway is a wrapper script; its Java process would keep its locks
        p.communicate()
        return False, "", "ERROR: timed out"
    output = out + err
    if os.environ["BW_PASSWORD"] in output:
        raise SystemExit("PASSWORD LEAKED by %s %s" % (tool, command))
    return p.returncode == 0, out, output


def clean_text(text, db, work):
    text = text.replace(str(work), "<work>").replace(os.environ["BW_PORT"], "<port>").replace(db, "<db>")
    return [line.rstrip() for line in text.strip().splitlines()]


def observe(db):
    tables = psql(db, "SELECT format('%I.%I', table_schema, table_name) FROM information_schema.columns "
                      "WHERE column_name = 'installed_rank' ORDER BY 1").splitlines()
    history = {}
    for t in tables:
        rows = psql(db, "SELECT to_jsonb(h) - 'installed_on' - 'execution_time' FROM %s h ORDER BY installed_rank" % t)
        history[t] = [json.loads(line) for line in rows.splitlines()]
    dump = ["pg_dump", "--inserts", "--restrict-key=bloodway"] + ["--exclude-table-data=" + t for t in tables]
    schema = subprocess.run(dump + [db], check=True, capture_output=True, text=True).stdout
    return {"history": history, "schema": [l for l in schema.splitlines() if l]}


def run_case(name, label, tools):
    """Run a case's steps. `tools` take turns, switching after each change."""
    db = re.sub(r"\W", "_", "%s_%s" % (name, label))
    work = TMP / "work" / db
    (work / "sql").mkdir(parents=True)
    psql("postgres", "CREATE DATABASE %s TEMPLATE template0" % db)
    results, turn = [], 0
    for command, files in CASES[name]:
        for path, content in files.items():
            target = work / "sql" / path
            if content is None:
                target.unlink()
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content if isinstance(content, bytes) else content.encode())
        step = {"run": command}
        if command.startswith("sql: "):
            psql(db, command[5:])
        else:
            tool = tools[turn % len(tools)]
            step["ok"], stdout, output = run_tool(tool, db, work, command)
            if command.startswith("info") and step["ok"]:
                info = json.loads(stdout)
                step["info"] = [{k: m[k].replace(str(work) + "/", "") for k in INFO_FIELDS} for m in info["migrations"]]
                step["schemaVersion"] = info["schemaVersion"]
            if not step["ok"]:
                key = "flyway_says" if tool == FLYWAY else "tool_says"
                step[key] = clean_text(output[max(output.find("ERROR"), 0):], db, work)
            turn += command.startswith(CHANGES)
        step.update(observe(db))
        results.append(step)
    psql("postgres", "DROP DATABASE %s WITH (FORCE)" % db)
    shutil.rmtree(work)
    return results


def to_text(results):
    return json.dumps(results, indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def differences(want, got):
    """Unified diff of everything that must match; each tool's own wording is left out."""
    def comparable(rs):
        return to_text([{k: v for k, v in s.items() if not k.endswith("_says")} for s in rs]).splitlines()
    return list(difflib.unified_diff(comparable(want), comparable(got), "flyway", "got", lineterm="", n=4))


def record(name):
    (FIXTURES / (name + ".json")).write_text(to_text(run_case(name, "flyway", [FLYWAY])))
    return []


def check(name, tool, quick):
    fixture = FIXTURES / (name + ".json")
    saved = json.loads(fixture.read_text()) if fixture.exists() else []
    problems = []
    want = saved if quick else run_case(name, "flyway", [FLYWAY])
    drift = differences(saved, want)
    if drift:
        problems.append((name, "Flyway no longer matches its fixture (run `record` and review)", drift))
    plans = [("tool alone", [tool])]
    if not quick and sum(c.startswith(CHANGES) for c, _ in CASES[name]) and len(CASES[name]) > 1:
        plans += [("flyway then tool", [FLYWAY, tool]), ("tool then flyway", [tool, FLYWAY])]
    for i, (label, tools) in enumerate(plans):
        got = run_case(name, "plan%d" % i, tools)
        diff = differences(want, got)
        if diff:
            says = [l for s in got for l in s.get("tool_says", [])]
            problems.append((name, label, diff + ["tool said:"] * bool(says) + says))
    return problems


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("mode", choices=["record", "check"])
    p.add_argument("-k", default="")
    p.add_argument("--tool", default=str(ROOT / "bloodway"))
    p.add_argument("--quick", action="store_true")
    a = p.parse_args()
    names = [n for n in CASES if a.k in n]
    if not names:
        sys.exit("no case matches " + a.k)
    if a.mode == "check" and not shutil.which(shlex.split(a.tool)[0]):
        sys.exit("tool not found: %s (build bloodway first)" % a.tool)
    FIXTURES.mkdir(exist_ok=True)
    job = record if a.mode == "record" else lambda n: check(n, a.tool, a.quick)
    failed = 0
    with ThreadPoolExecutor(max(2, (os.cpu_count() or 4) * 2 // 3)) as pool:
        for name, problems in zip(names, pool.map(job, names)):
            print(("ok   " if not problems else "FAIL ") + name)
            for _, label, lines in problems:
                print("  -- " + label)
                print("\n".join("     " + l for l in lines[:80]))
            failed += bool(problems)
    if a.mode == "record" and not a.k:
        for stale in set(f.stem for f in FIXTURES.glob("*.json")) - set(CASES):
            (FIXTURES / (stale + ".json")).unlink()
    print("%d cases, %d failed" % (len(names), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
