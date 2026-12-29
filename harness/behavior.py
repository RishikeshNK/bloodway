#!/usr/bin/env python3
"""Tests of what compare.py can't show: concurrency, killed runs, locking against a live Flyway,
refusals, settings and password leaks. Usage: harness/behavior.py [TEXT] (only tests containing TEXT)
"""
import itertools, os, re, signal, subprocess, sys, time, traceback
import pooler
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FLYWAY = "/opt/homebrew/bin/flyway"
TOOL = str(ROOT / "bloodway")

if "BW_PORT" not in os.environ:
    os.execv(str(ROOT / "scripts/with-pg.sh"), ["with-pg.sh", sys.executable, __file__] + sys.argv[1:])

TMP, PORT, USER, PW = Path(os.environ["BW_TMP"]).resolve(), os.environ["BW_PORT"], os.environ["BW_USER"], os.environ["BW_PASSWORD"]
SLOW = "CREATE TABLE slow (id int);\nINSERT INTO slow VALUES (1);\nSELECT pg_sleep(%s);\n"
ids = itertools.count()


class Box:
    """A fresh database and an empty working folder."""

    def __init__(self, files=()):
        self.db = "b%d" % next(ids)
        self.dir = TMP / "behavior" / self.db
        (self.dir / "sql").mkdir(parents=True)
        self.sql("CREATE DATABASE %s TEMPLATE template0" % self.db, "postgres")
        self.write(files)

    def write(self, files):
        for name, text in dict(files).items():
            path = self.dir / "sql" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def sql(self, text, db=None):
        cmd = ["psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-d", db or self.db, "-c", text]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()

    def url(self):
        return "jdbc:postgresql://127.0.0.1:%s/%s" % (PORT, self.db)

    def start(self, *args, tool=TOOL, env=None, plain=False):
        """Start a run. `plain` leaves out the usual connection flags and password."""
        full = {"PATH": "/usr/bin:/bin", "HOME": str(self.dir), "JAVA_ARGS": "-Duser.home=%s" % self.dir, "REDGATE_DISABLE_TELEMETRY": "true"}
        flags = list(args)
        if not plain:
            full["FLYWAY_PASSWORD"] = PW
            flags += ["-url=" + self.url(), "-user=" + USER, "-locations=filesystem:sql"]
        full.update(env or {})
        return subprocess.Popen([tool] + flags, cwd=self.dir, env=full, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def run(self, *args, **kw):
        return finish(self.start(*args, **kw))

    def history(self, table="flyway_schema_history"):
        return self.sql("SELECT string_agg(installed_rank || ':' || coalesce(version, 'R') || ':' || success, ' ' ORDER BY installed_rank) FROM " + table)

    def tables(self):
        return self.sql("SELECT coalesce(string_agg(relname, ' ' ORDER BY relname), '') FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'")

    def wait_for(self, query, seconds=20):
        for _ in range(seconds * 20):
            if self.sql(query) == "t":
                return
            time.sleep(0.05)
        raise AssertionError("never became true: " + query)

    def sleeping(self):
        self.wait_for("SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE datname = current_database() AND query LIKE '%pg_sleep%' AND pid <> pg_backend_pid() AND state = 'active')")

    def locks(self):
        return self.sql("SELECT string_agg(DISTINCT classid || '/' || objid, ' ') FROM pg_locks WHERE locktype = 'advisory' "
                        "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())")


def finish(p):
    out, _ = p.communicate(timeout=90)
    if PW in out:
        raise AssertionError("PASSWORD LEAKED: " + out.replace(PW, "<PW>"))
    return p.returncode, out


def ok(result):
    assert result[0] == 0, result[1]
    return result[1]


def fails(result, *texts):
    assert result[0] != 0, "should have failed: " + result[1]
    for t in texts:
        assert t in result[1], "missing %r in: %s" % (t, result[1])
    return result[1]


# --- concurrency ---

def test_two_bloodways_apply_each_migration_once():
    files = {"V%d__m.sql" % i: "CREATE TABLE IF NOT EXISTS log (v int);\nSELECT pg_sleep(0.1);\nINSERT INTO log VALUES (%d);\n" % i for i in range(1, 7)}
    files["R__r.sql"] = "INSERT INTO log VALUES (100);\n"
    b = Box(files)
    for p in [b.start("migrate", "-schemas=public,extra") for _ in range(4)]:
        ok(finish(p))
    assert b.sql("SELECT string_agg(v::text, ' ' ORDER BY v) FROM log") == "1 2 3 4 5 6 100"
    assert b.history() == "0:R:true 1:1:true 2:2:true 3:3:true 4:4:true 5:5:true 6:6:true 7:R:true", b.history()


def one_waits_for_other(first, second):
    b = Box({"V1__slow.sql": SLOW % 3, "V2__two.sql": "CREATE TABLE two ();\n"})
    a = b.start("migrate", tool=first)
    b.sleeping()
    started = time.time()
    c = b.start("migrate", tool=second)
    ok(finish(a)), ok(finish(c))
    assert b.sql("SELECT count(*) FROM slow") == "1" and b.history() == "1:1:true 2:2:true", b.history()
    assert time.time() - started > 1.5, "the second run did not wait"
    ok(b.run("validate", tool=FLYWAY)), ok(b.run("validate"))


def test_flyway_waits_for_bloodway():
    one_waits_for_other(TOOL, FLYWAY)


def test_bloodway_waits_for_flyway():
    one_waits_for_other(FLYWAY, TOOL)


def lock_seen(tool, *flags):
    b = Box({"V1__slow.sql": SLOW % 2})
    p = b.start("migrate", *flags, tool=tool)
    b.sleeping()
    seen = b.locks()
    ok(finish(p))
    return seen


def test_lock_key_equals_flyways():
    for flags in [[], ["-table=Ünï 🩸"], ["-defaultSchema=other", "-table=h"]]:
        mine, theirs = lock_seen(TOOL, *flags), lock_seen(FLYWAY, *flags)
        assert mine == theirs and "/" in mine, (flags, mine, theirs)


def test_gives_up_when_lock_is_held():
    b = Box({"V1__slow.sql": SLOW % 4})
    p = b.start("migrate")
    b.sleeping()
    fails(b.run("migrate", "-lockRetryCount=1"), "still holds the lock")
    ok(finish(p))


def test_script_cannot_release_the_lock():
    b = Box({"V1__x.sql": "SELECT pg_advisory_unlock_all();\n" + SLOW % 2})
    p = b.start("migrate")
    b.sleeping()
    assert "/" in b.locks(), "the lock was released"
    ok(finish(p))


def test_failure_by_another_run_stops_the_waiting_one():
    b = Box({"V1__v.sql": SLOW % 2 + "SELECT nope;\n", "V1__v.sql.conf": "executeInTransaction=false\n", "V2__two.sql": "CREATE TABLE two ();\n"})
    a = b.start("migrate", "-postgresql.transactional.lock=false")
    b.sleeping()
    c = b.start("migrate")
    fails(finish(a), "nope"), fails(finish(c), "failed migration to version 1")
    assert b.tables() == "flyway_schema_history slow", b.tables()


# --- killed runs ---

def test_killed_in_a_transaction_leaves_nothing():
    for sig in (signal.SIGKILL, signal.SIGINT, signal.SIGTERM):
        b = Box({"V1__one.sql": "CREATE TABLE one ();\n", "V2__slow.sql": SLOW % 2})
        p = b.start("migrate")
        b.sleeping()
        p.send_signal(sig)
        assert finish(p)[0] != 0
        # Postgres notices only once the running statement ends; until then the old work is invisible.
        assert b.tables() == "flyway_schema_history one" and b.history() == "1:1:true"
        ok(b.run("migrate"))
        assert b.history() == "1:1:true 2:2:true" and b.sql("SELECT count(*) FROM slow") == "1"
        ok(b.run("validate", tool=FLYWAY))


def test_killed_outside_a_transaction_can_be_recovered():
    b = Box({"V1__one.sql": "CREATE TABLE one (a int);\n"})
    ok(b.run("migrate"))
    b.write({"V2__i.sql": "CREATE INDEX CONCURRENTLY i ON one (a);\n"})
    # An open transaction that has written to the table keeps the index build waiting.
    blocker = subprocess.Popen(["psql", "-Xq", "-d", b.db, "-c", "BEGIN; INSERT INTO one VALUES (1); SELECT pg_sleep(3); COMMIT"], stdout=subprocess.DEVNULL)
    b.sleeping()
    p = b.start("migrate")
    b.wait_for("SELECT EXISTS (SELECT 1 FROM pg_index WHERE indexrelid = to_regclass('i') AND NOT indisvalid)")
    p.kill()
    assert finish(p)[0] != 0
    assert b.history() == "1:1:true"
    blocker.wait()
    b.wait_for("SELECT NOT EXISTS (SELECT 1 FROM pg_stat_activity WHERE datname = current_database() AND query LIKE 'CREATE INDEX%')")
    # The server finished or abandoned the index on its own; either way no row records it.
    fails(b.run("migrate"), '"i" already exists')
    b.sql("DROP INDEX i")
    b.sql("DELETE FROM flyway_schema_history WHERE NOT success")
    ok(b.run("migrate"))
    assert b.history() == "1:1:true 2:2:true"


def test_lost_connection_is_an_error():
    b = Box({"V1__slow.sql": SLOW % 20})
    p = b.start("migrate")
    b.sleeping()
    b.sql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()")
    fails(finish(p), "ERROR")
    assert b.tables() == "flyway_schema_history"


# --- non-transactional ---

def test_concurrent_index_works_without_flags():
    b = Box({"V1__one.sql": "CREATE TABLE one (a int);\n", "V2__i.sql": "CREATE INDEX CONCURRENTLY i ON one (a);\n"})
    ok(b.run("migrate"))
    assert b.sql("SELECT indisvalid FROM pg_index WHERE indexrelid = 'i'::regclass") == "t"
    ok(b.run("validate", tool=FLYWAY))


def test_failed_concurrent_index_leaves_a_failed_row():
    b = Box({"V1__one.sql": "CREATE TABLE one (a int);\nINSERT INTO one VALUES (1), (1);\n", "V2__i.sql": "CREATE UNIQUE INDEX CONCURRENTLY i ON one (a);\n"})
    fails(b.run("migrate"), "V2__i.sql", "could not create unique index", "may have taken effect")
    assert b.history() == "1:1:true 2:2:false"
    fails(b.run("migrate"), "failed migration to version 2")
    fails(b.run("migrate", tool=FLYWAY), "failed migration to version 2")


# --- errors ---

def test_failure_shows_file_line_statement_and_error():
    b = Box({"V1__bad.sql": "CREATE TABLE ok ();\n\n-- é\nSELECT 'é',\n       nope\n  FROM ok;\n"})
    out = fails(b.run("migrate"), "V1__bad.sql", "SELECT 'é',", '42703', 'column "nope" does not exist')
    assert re.search(r"line: +5\b", out), out


def test_checksum_mismatch_shows_both():
    b = Box({"V1__one.sql": "CREATE TABLE one ();\n"})
    ok(b.run("migrate"))
    was = b.sql("SELECT checksum FROM flyway_schema_history")
    b.write({"V1__one.sql": "CREATE TABLE one (); -- changed\n"})
    now = (re.search(r"Resolved locally +: (-?\d+)", b.run("validate", tool=FLYWAY)[1]).group(1))
    fails(b.run("validate"), "version 1", ": %s\n" % was, ": %s\n" % now)


def test_unsupported_things_fail_before_any_change():
    one = {"V1__one.sql": "CREATE TABLE one ();\n"}
    for name, text, says in [
        ("V2__c.sql", "COPY one FROM STDIN;\n1\n\\.\n", "line 1: COPY"), ("V2__u.sql", "SELECT 1;\n/* oops\nSELECT 2;\n", "line 2: this /* comment"),
        ("beforeMigrate.sql", "SELECT 1;\n", "callbacks"), ("B2__b.sql", "SELECT 1;\n", "baseline migration"), ("V2__s.sh", "exit 0\n", "script"),
        ("V2__x.sql.conf", "shouldExecute=false\n", "shouldExecute"), ("V-1__n.sql", "SELECT 1;\n", "signed"), ("R__c.sql", "COPY one FROM STDIN;\n", "COPY"),
    ]:
        files = dict(one, **{name: text})
        if name.endswith(".conf"):
            files["V2__x.sql"] = "SELECT 1;\n"
        b = Box(files)
        fails(b.run("migrate"), says, name.replace(".conf", ""))
        assert b.tables() == "", (name, b.tables())


def test_info_and_validate_change_nothing():
    b = Box({"V1__one.sql": "CREATE TABLE one ();\n"})
    ok(b.run("info", "-schemas=nope")), fails(b.run("validate")), fails(b.run("validate", "-schemas=nope"))
    assert b.tables() == "" and b.sql("SELECT to_regnamespace('nope') IS NULL") == "t"


def test_changed_client_encoding_is_refused():
    for files in [{"V1__e.sql": "SET client_encoding = 'LATIN1';\n"}, {"V1__e.sql": "SELECT set_config('client_encoding', 'LATIN1', false);\nCREATE TABLE t AS SELECT 'é'::text;\n"}]:
        b = Box(files)
        for tool in (TOOL, FLYWAY):
            fails(b.run("migrate", tool=tool), "client_encoding")
            assert b.tables() == "flyway_schema_history" and not b.history()


def test_files_that_cannot_run_are_refused_early():
    for name, text, says in [("V2__n.sql", "SELECT '\0';\n", "NUL"), ("V%s__v.sql" % ("1" * 51), "SELECT 1;\n", "50 characters")]:
        b = Box({"V1__one.sql": "CREATE TABLE one ();\n", name: text})
        fails(b.run("migrate"), says)
        assert b.tables() == ""
    b = Box({"V1__one.sql": "CREATE TABLE one ();\n"})
    os.mkfifo(b.dir / "sql" / "V2__f.sql")
    fails(b.run("info"), "not a regular file")


def test_locations_through_links():
    b = Box({"V1__wrong.sql": "SELECT 1;\n", "../far/sql/V1__right.sql": "SELECT 1;\n", "../far/d/x": ""})
    os.symlink("far/d", b.dir / "link")
    os.symlink("sql", b.dir / "same")
    for tool in (TOOL, FLYWAY):
        assert "right" in ok(b.run("info", "-locations=filesystem:link/../sql", "-url=" + b.url(), "-user=" + USER, plain=True, env={"FLYWAY_PASSWORD": PW}, tool=tool))
    ok(b.run("info", "-locations=filesystem:sql,filesystem:same", "-url=" + b.url(), "-user=" + USER, plain=True, env={"FLYWAY_PASSWORD": PW}))


def test_secret_placeholders_are_not_printed():
    b = Box({"V1__u.sql": "CREATE ROLE a_%s PASSWORD '${app_pw}' NOPE;\n" % PW[:8]})
    assert "app-secret" not in fails(b.run("migrate", env={"FLYWAY_PLACEHOLDERS_APP_PW": "app-secret"}), "'${app_pw}'")


def test_login_in_url_wins_and_bad_bytes_are_refused():
    b = Box()
    url = "%s?user=%s&password=%s" % (b.url(), USER, PW)
    for tool in (TOOL, FLYWAY):
        ok(b.run("info", "-url=" + url, "-locations=filesystem:sql", plain=True, env={"FLYWAY_USER": "nobody", "FLYWAY_PASSWORD": "x"}, tool=tool))
    fails(b.run("info", env={"FLYWAY_TABLE": b"caf\xe9"}), "FLYWAY_TABLE", "UTF-8")


OUTSIDE = "executeInTransaction=false\n"


def test_long_repeatable_description_runs_once():
    for tool in (TOOL, FLYWAY):
        b = Box({"V1__log.sql": "CREATE TABLE log ();\n", "R__%s.sql" % ("x" * 210): "INSERT INTO log DEFAULT VALUES;\n"})
        ok(b.run("migrate", tool=tool))
        assert b.sql("SELECT count(*) FROM log") == "1"
        fails(b.run("migrate", tool=tool))


def test_scripts_with_their_own_transactions_match_flyway():
    scripts = [
        ("BEGIN; CREATE TABLE a ();", OUTSIDE), ("BEGIN; CREATE TABLE a (); COMMIT; CREATE TABLE c ();", OUTSIDE),
        ("CREATE TABLE a (); SET default_transaction_read_only = on; COMMIT;", None),
        ("CREATE TABLE a (); SET default_transaction_read_only = on; COMMIT; SELECT 1;", None),
        ("CREATE TABLE a (); ROLLBACK; CREATE TABLE c ();", None), ("CREATE TABLE a (); COMMIT; CREATE TABLE c (); SELECT 1/0;", None), ("-- nothing\n", None),
    ]
    for script, conf in scripts:
        seen = []
        for tool in (TOOL, FLYWAY):
            b = Box({"V1__a.sql": script})
            if conf:
                b.write({"V1__a.sql.conf": conf})
            code, out = b.run("migrate", tool=tool)
            assert not (tool == TOOL and code and "a" in b.tables().split()) or "may have taken effect" in out, out
            seen.append((code, b.history(), b.tables()))
        assert seen[0] == seen[1], (script, seen)


def test_idle_session_timeout_does_not_lose_the_lock():
    b = Box({"V1__log.sql": "CREATE TABLE log ();\n", "V2__s.sql": "INSERT INTO log DEFAULT VALUES;\nSELECT pg_sleep(2);\n", "V2__s.sql.conf": OUTSIDE})
    b.sql("ALTER DATABASE %s SET idle_session_timeout = '700ms'" % b.db)
    ok(b.run("migrate"))
    assert b.sql("SELECT count(*) FROM log") == "1" and b.history() == "1:1:true 2:2:true"


def test_closed_output_does_not_stop_a_migration():
    b = Box({"V1__n.sql": "DO $$ BEGIN RAISE NOTICE 'one'; END $$;\nSELECT pg_sleep(0.5);\nDO $$ BEGIN RAISE NOTICE 'two'; END $$;\nCREATE TABLE last ();\n",
             "V1__n.sql.conf": OUTSIDE, "V2__m.sql": "CREATE TABLE more ();\n"})
    p = b.start("migrate")
    p.stdout.close()
    assert p.wait(timeout=60) == 0 and b.history() == "1:1:true 2:2:true" and b.tables() == "flyway_schema_history last more"


def test_dates_mean_the_same_as_under_flyway():
    script = "CREATE TABLE t AS SELECT '01/02/2020 00:00'::timestamptz AS at, current_setting('DateStyle') AS style, current_setting('TimeZone') AS zone;\n"
    for env in ({}, {"TZ": "Asia/Kolkata"}):
        seen = []
        for tool in (TOOL, FLYWAY):
            b = Box({"V1__t.sql": script})
            for setting in ("DateStyle = 'SQL, DMY'", "TimeZone = 'Pacific/Apia'"):
                b.sql("ALTER DATABASE %s SET %s" % (b.db, setting))
            ok(b.run("migrate", tool=tool, env=env))
            seen.append(b.sql("SELECT extract(epoch FROM at), style, zone FROM t"))
        assert seen[0] == seen[1], seen


def test_transaction_mode_pooler_is_refused():
    b = Box({"V1__t.sql": "CREATE TABLE t ();\n"})
    hba = TMP / "data" / "pg_hba.conf"
    hba.write_text("host %s all 127.0.0.1/32 trust\n" % b.db + hba.read_text())  # the pooler can't do SCRAM
    before = b.sql("SELECT pg_conf_load_time() FROM pg_reload_conf()")
    b.wait_for("SELECT pg_conf_load_time() > '%s'" % before)
    for newest_first in (False, True):
        pool = pooler.Pool(int(PORT), USER, b.db, newest_first)
        fails(b.run("migrate", "-url=jdbc:postgresql://127.0.0.1:%d/%s" % (pool.port, b.db), "-user=" + USER, "-locations=filesystem:sql", plain=True, env={"FLYWAY_PASSWORD": PW}), "session-mode")
        assert b.tables() == ""


def test_waiting_is_said_once():
    b = Box({"V1__s.sql": SLOW % 3})
    first = b.start("migrate")
    b.sleeping()
    assert ok(b.run("migrate", "-lockRetryCount=-1")).count("Waiting for") == 1
    ok(finish(first))


def test_long_failing_statement_is_cut():
    b = Box({"V1__long.sql": "SELECT nope, '%s';\n" % ("é" * 100000)})
    assert len(fails(b.run("migrate"), "SELECT nope, 'éé", "é ... (200015 bytes)", "does not exist")) < 3000


def test_notices_are_shown():
    b = Box({"V1__n.sql": "DO $$ BEGIN RAISE NOTICE 'look here'; END $$;\n"})
    assert "look here" in ok(b.run("migrate"))


def test_info_table():
    b = Box({"V1__one.sql": "CREATE TABLE one ();\n", "V2__日本.sql": "SELECT 1;\n"})
    out = ok(b.run("info"))
    assert "| Versioned | 1       | one " in out and "日本" in out and "<< Empty Schema >>" in out, out


def test_history_from_unsupported_flyway_features_is_refused():
    b = Box({"V1__one.sql": "CREATE TABLE one ();\n"})
    ok(b.run("migrate"))
    b.sql("INSERT INTO flyway_schema_history VALUES (2, '2', 'b', 'SQL_BASELINE', 'B2__b.sql', 1, 'x', now(), 0, true)")
    fails(b.run("migrate"), "SQL_BASELINE")


def test_repair_accepts_long_names():
    # Flyway 13.12 fails here: it writes the uncut description back into a 200-character column.
    b = Box({"V1__%s.sql" % ("long_" * 45): "SELECT 1;\n"})
    ok(b.run("migrate"))
    fails(b.run("repair", tool=FLYWAY), "Unable to repair")
    ok(b.run("repair")), ok(b.run("validate", tool=FLYWAY))


def test_baseline_and_repair_wait_for_a_running_migration():
    for command in ("baseline", "repair"):
        b = Box({"V1__slow.sql": SLOW % 2})
        p = b.start("migrate")
        b.sleeping()
        assert "Waiting for another" in b.run(command)[1]
        ok(finish(p))
        assert b.history() == "1:1:true"


def test_folders():
    b = Box({"V1__one.sql": "CREATE TABLE one ();\n", "../other/V2__two.sql": "CREATE TABLE two ();\n"})
    (b.dir / "sql" / "linked").symlink_to(b.dir / "other")
    env = {"FLYWAY_URL": b.url(), "FLYWAY_USER": USER, "FLYWAY_PASSWORD": PW}
    ok(b.run("migrate"))
    assert b.tables() == "flyway_schema_history one two"
    fails(b.run("info", "-locations=filesystem:s*l", plain=True, env=env), "wildcards")
    (b.dir / "sql" / "loop").symlink_to(b.dir / "sql")
    fails(b.run("info"), "form a loop")


# --- settings, hosts and passwords ---

def test_settings_priority():
    env = '[environments.default]\nurl = "@URL"\nuser = "%s"\npassword = "%s"\n[flyway]\nlocations = ["filesystem:sql"]\ntable = "%s"\n'
    b = Box({"V1__one.sql": "SELECT 1;\n"})
    b.write({"../flyway.toml": env.replace("@URL", b.url()) % (USER, PW, "from_file")})
    for tool in (TOOL, FLYWAY):
        b.sql("DROP TABLE IF EXISTS from_flag, from_env, from_file, from_user")
        ok(b.run("migrate", "-table=from_flag", plain=True, env={"FLYWAY_TABLE": "from_env"}, tool=tool))
        assert b.tables() == "from_flag", b.tables()
        b.sql("DROP TABLE from_flag")
        ok(b.run("migrate", plain=True, env={"FLYWAY_TABLE": "from_env"}, tool=tool))
        assert b.tables() == "from_env"
        b.sql("DROP TABLE from_env")
        ok(b.run("migrate", plain=True, tool=tool))
        assert b.tables() == "from_file"
    b.write({"../conf/a.toml": '[flyway]\ntable = "a"\n', "../conf/b.toml": '[flyway]\ntable = "b"\n'})
    b.sql("DROP TABLE from_file")
    ok(b.run("migrate", "-configFiles=conf/a.toml,conf/b.toml"))
    assert b.tables() == "b"


def test_old_conf_file_is_refused():
    b = Box({"../flyway.conf": "flyway.table=x\n"})
    fails(b.run("info"), "flyway.conf")


def test_non_local_host_is_refused():
    b = Box()
    # 0.0.0.0 reaches this test's own server, so a missing check would show up as a successful run.
    for host in ["0.0.0.0", "db.example.com", "127.0.0.1.example.com", "10.1.2.3"]:
        url = "-url=postgresql://%s:%s@%s:%s/%s?sslmode=disable" % (USER, PW, host, PORT, b.db)
        fails(b.run("info", url, "-locations=sql", plain=True), "--allow-remote", host)
    url = "-url=postgresql://%s:%s@0.0.0.0:%s/%s?sslmode=disable" % (USER, PW, PORT, b.db)
    ok(b.run("info", "--allow-remote", url, "-locations=sql", plain=True))
    # Without sslmode a remote connection must not fall back to plain text; this server has no TLS.
    fails(b.run("info", "--allow-remote", url.replace("?sslmode=disable", ""), "-locations=sql", plain=True), "ERROR")


def test_no_password_in_any_output():
    # Every other test checks this too, in finish().
    b = Box({"V1__p.sql": "CREATE ROLE r_%s PASSWORD '%s' NOPE;\n" % (PW, PW)})
    fails(b.run("migrate"), "********", "unrecognized role option")
    b = Box({"V1__p.sql": "DO $$ BEGIN RAISE EXCEPTION '%s' USING DETAIL = '%s', HINT = '%s'; END $$;\n" % (PW, PW, PW)})
    fails(b.run("migrate"), "********")
    b = Box({"V1__p.sql": "DO $$ BEGIN RAISE NOTICE '%s'; END $$;\n" % PW})
    ok(b.run("migrate"))
    for args in [
        ["info", "-url=postgresql://nobody:%s@127.0.0.1:%s/%s" % (PW, PORT, b.db), "-locations=sql"],
        ["info", "-url=postgresql://%s:%s@127.0.0.1:%s/nodb" % (USER, PW, PORT), "-locations=sql"],
        ["info", "-url=postgresql://%s:%s@127.0.0.1:1/x" % (USER, PW), "-locations=sql"],
        ["info", "-url=postgresql://%s:%s@127.0.0.1:x/x" % (USER, PW), "-locations=sql"],
        ["info", "-url=postgresql://%s:%s@127.0.0.1:%s/x?sslmode=%s" % (USER, PW, PORT, PW), "-locations=sql"],
        ["info", "-passwrod=" + PW], ["info", "postgresql://u:%s@127.0.0.1/x" % PW], ["info", PW], ["info", "--password=" + PW],
    ]:
        fails(b.run(*args, plain=True))
    fails(b.run("info", "-url=" + b.url(), "-user=" + USER, "-password=wrong-pw", "-locations=sql", plain=True), "password authentication failed")


def main():
    wanted = sys.argv[1] if len(sys.argv) > 1 else ""
    tests = [(n[5:], f) for n, f in globals().items() if n.startswith("test_") and wanted in n]
    if not tests:
        sys.exit("no test matches " + wanted)

    def attempt(test):
        try:
            test[1]()
        except Exception:
            return traceback.format_exc()

    failed = 0
    with ThreadPoolExecutor(6) as pool:
        for (name, _), problem in zip(tests, pool.map(attempt, tests)):
            print(("FAIL " if problem else "ok   ") + name)
            if problem:
                failed += 1
                print("     " + problem.strip().replace(PW, "<PW>").replace("\n", "\n     "))
    print("%d tests, %d failed" % (len(tests), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
