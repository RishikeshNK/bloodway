"""Migration scenarios shared by Flyway and bloodway.

A case is a list of (command, files) steps. `files` are written under sql/ before the command runs and
stay for later steps; None deletes one. "sql: ..." runs setup SQL directly. Contents may be bytes.
"""

T = "CREATE TABLE %s (id integer PRIMARY KEY, note text);\n"
MIGRATE, INFO, VALIDATE, REPAIR = ("migrate", {}), ("info", {}), ("validate", {}), ("repair", {})
# Flyway's default lock transaction makes CREATE INDEX CONCURRENTLY wait forever; its docs prescribe this.
SESSION_LOCK = "migrate -postgresql.transactional.lock=false"
BASE = {"V1__one.sql": T % "one", "V2__two.sql": T % "two"}

CASES = {
    # --- ordinary use ---
    "basic": [("info", {
        "V1__create_users.sql": T % "users",
        "V2__add_rows.sql": "INSERT INTO users VALUES (1, 'a');\nINSERT INTO users VALUES (2, 'b');\n",
        "R__user_view.sql": "CREATE OR REPLACE VIEW user_view AS SELECT id FROM users;\n",
    }), VALIDATE, MIGRATE, INFO, VALIDATE, MIGRATE, INFO],
    "handoff": [
        ("migrate", dict(BASE, **{"V3__three.sql": T % "three"})),
        ("migrate", {"V4__four.sql": T % "four", "V5__five.sql": "ALTER TABLE one ADD COLUMN extra date;\n"}),
        VALIDATE, INFO, MIGRATE, VALIDATE],
    "no_migrations": [INFO, VALIDATE, MIGRATE, INFO],
    "missing_location": [("migrate -locations=filesystem:nowhere", {})],
    "nested_folders": [("migrate", {"b/V1__one.sql": T % "one", "a/deep/V2__two.sql": T % "two",
                                    "a/R__view.sql": "CREATE OR REPLACE VIEW v AS SELECT id FROM one;\n"}), INFO],
    "two_locations": [("migrate -locations=filesystem:sql/a,filesystem:sql/b",
                       {"a/V2__two.sql": T % "two", "b/V1__one.sql": T % "one", "c/V3__no.sql": T % "no"}),
                      ("info -locations=filesystem:sql/a,filesystem:sql/b", {})],
    "overlapping_locations": [("migrate -locations=filesystem:sql,filesystem:sql/a", {"a/V1__one.sql": T % "one"})],

    # --- names and versions ---
    "version_order": [("migrate", {"V%s__t.sql" % v: "CREATE TABLE t%d ();\n" % i for i, v in enumerate(
        ["10", "2", "1.1", "1_0_1", "1", "2.10", "2.9", "003", "20240101120000", "99999999999999999999"])}), INFO, VALIDATE],
    "version_trailing_zero": [("migrate", {"V1.0__one.sql": T % "one", "V2_0_0__two.sql": T % "two"}), INFO,
                              ("info", {"V1.0__one.sql": None, "V1__one.sql": T % "one"}), VALIDATE, MIGRATE],
    "duplicate_versions": [("info", {"V1__one.sql": T % "one", "V1_0__again.sql": T % "again"}), VALIDATE, MIGRATE],
    "duplicate_repeatables": [("migrate", {"a/R__x.sql": "SELECT 1;\n", "b/R__x.sql": "SELECT 2;\n"})],
    "odd_names": [("migrate", {
        "V1__Mixed__double_under score.sql": T % "one", "V2__.sql": T % "two", "V3_no_separator.sql": T % "three",
        "v4__lower_prefix.sql": T % "four", "V5__upper_suffix.SQL": T % "five", "notes.txt": "x", "loose.sql": T % "six",
        "V__no_version.sql": T % "seven"}), INFO],
    "bad_version": [("migrate", {"V1a__letters.sql": T % "one"}), INFO],
    "long_description": [("migrate", {"V1__%s.sql" % ("long_" * 45): T % "one"}), INFO, VALIDATE],
    "repeatable_order": [("migrate", {"R__%s.sql" % n: "INSERT INTO log(who) VALUES ('%s');\n" % n
                                      for n in ["b", "a", "C", "B2", "a_b", "10", "9", "é", "z"]} |
                          {"V1__log.sql": "CREATE TABLE log (n serial, who text);\n"}), INFO],

    # --- checksums ---
    "checksums": [("migrate", {
        "V01__lf.sql": b"CREATE TABLE lf (\n  id int\n);\n", "V02__crlf.sql": b"CREATE TABLE crlf (\r\n  id int\r\n);\r\n",
        "V03__cr_only.sql": b"CREATE TABLE cr_only (\r  id int\r);\r", "V04__no_final_newline.sql": b"CREATE TABLE nfn (\n  id int\n);",
        "V05__blank_lines.sql": b"\n\nCREATE TABLE blank (\n\n  id int\n\n);\n\n\n",
        "V06__trailing_spaces.sql": b"CREATE TABLE spaces (  \n  id int\t\n);   \n",
        "V07__non_ascii.sql": "CREATE TABLE utf8 (t text);\nINSERT INTO utf8 VALUES ('é 日本 🩸');\n".encode(),
        "V08__bom.sql": b"\xef\xbb\xbfCREATE TABLE bom (id int);\n", "V09__mixed_endings.sql": b"SELECT 1;\r\nSELECT 2;\nSELECT 3;\r\n\r\n",
        "R__crlf.sql": b"CREATE OR REPLACE VIEW rv AS\r\n  SELECT id FROM lf;\r\n",
        "R__bom.sql": b"\xef\xbb\xbfCREATE OR REPLACE VIEW rb AS SELECT id FROM lf;\n"}), VALIDATE],
    "line_endings_changed": [("migrate", {"V1__one.sql": b"CREATE TABLE one (\n  id int\n);\n"}),
                             ("validate", {"V1__one.sql": b"CREATE TABLE one (\r\n  id int\r\n);"})],
    "invalid_utf8": [("migrate", {"V1__latin1.sql": b"SELECT 'caf\xe9';\n"})],
    "empty_file": [("migrate", {"V1__empty.sql": "", "V2__comment.sql": "-- nothing here\n", "V3__semi.sql": ";;\n;\n"}), INFO, VALIDATE],

    # --- placeholders ---
    "placeholders": [("migrate -placeholders.who=ann -placeholders.tbl=people", {
        "V1__p.sql": "CREATE TABLE ${tbl} (who text);\nINSERT INTO ${tbl} VALUES ('${who}'), ('${WHO}');\n-- ${who}\n",
        "R__p.sql": "INSERT INTO people VALUES ('r ${who}');\n"}),
        ("validate -placeholders.who=ann -placeholders.tbl=people", {}),
        ("migrate -placeholders.who=ann -placeholders.tbl=people", {}),
        ("info -placeholders.who=bob -placeholders.tbl=people", {}),
        ("validate -placeholders.who=bob -placeholders.tbl=people", {}),
        ("migrate -placeholders.who=bob -placeholders.tbl=people", {})],
    "placeholder_undefined": [("migrate", {"V1__one.sql": T % "one", "V2__p.sql": "SELECT '${nope}';\n"}), INFO],
    "placeholder_undefined_in_comment": [("migrate", {"V1__p.sql": "-- ${nope}\nSELECT 1;\n"})],
    "placeholder_undefined_repeatable": [("migrate", {"V1__one.sql": T % "one", "R__p.sql": "SELECT '${nope}';\n"}), INFO],
    "placeholder_builtins": [("migrate", {"V1__p.sql":
        "CREATE TABLE p AS SELECT '${flyway:defaultSchema}|${flyway:user}|${flyway:table}|${flyway:filename}' AS v;\n"})],
    "placeholder_other_dollars": [("migrate -placeholders.a=1", {"V1__p.sql":
        "CREATE TABLE p AS SELECT '$a $1 $ {a} ${a}$${a}' AS v;\nPREPARE q(int) AS SELECT $1;\nEXECUTE q(${a});\n"})],

    # --- changed history ---
    "edited_file": [("migrate", BASE), ("validate", {"V1__one.sql": T % "one" + "-- edited\n"}), INFO,
                    ("migrate", {"V3__three.sql": T % "three"})],
    "renamed_file": [("migrate", BASE), ("info", {"V1__one.sql": None, "V1__uno.sql": T % "one"}), VALIDATE, MIGRATE],
    "pending_fails_validate": [("migrate", {"V1__one.sql": T % "one"}), ("validate", {"V2__two.sql": T % "two"})],
    "repeatable_changed": [("migrate", {"V1__one.sql": T % "one", "R__v.sql": "CREATE OR REPLACE VIEW v AS SELECT id FROM one;\n",
                                        "R__same.sql": "INSERT INTO one SELECT count(*) FROM one;\n"}),
                           ("info", {"R__v.sql": "CREATE OR REPLACE VIEW v AS SELECT id, note FROM one;\n"}),
                           VALIDATE, MIGRATE, INFO, MIGRATE,
                           ("migrate", {"R__v.sql": "CREATE OR REPLACE VIEW v AS SELECT id, note, 1 AS n FROM one;\n"}), INFO],
    "repeatable_removed": [("migrate", {"V1__one.sql": T % "one", "R__a.sql": "SELECT 1;\n", "R__b.sql": "SELECT 2;\n"}),
                           ("info", {"R__a.sql": None}), VALIDATE, MIGRATE],
    "out_of_order": [("migrate", {"V1__one.sql": T % "one", "V3__three.sql": T % "three"}), ("info", {"V2__two.sql": T % "two"}),
                     VALIDATE, MIGRATE, ("info -outOfOrder=true", {}), ("validate -outOfOrder=true", {}),
                     ("migrate -outOfOrder=true", {}), INFO, ("info -outOfOrder=true", {}), VALIDATE, MIGRATE],
    "out_of_order_with_new": [("migrate", {"V1__one.sql": T % "one", "V3__three.sql": T % "three"}),
                              ("migrate -outOfOrder=true", {"V2__two.sql": T % "two", "V4__four.sql": T % "four"}), INFO],
    "missing": [("migrate", dict(BASE, **{"V3__three.sql": T % "three"})), ("info", {"V2__two.sql": None}), VALIDATE,
                ("migrate", {"V4__four.sql": T % "four"})],
    "future": [("migrate", BASE), ("info", {"V2__two.sql": None}), VALIDATE, MIGRATE],
    "all_files_removed": [("migrate", BASE), ("info", {"V1__one.sql": None, "V2__two.sql": None}), VALIDATE, MIGRATE],
    "future_repeatable_pending": [("migrate", BASE), ("migrate", {"V2__two.sql": None, "R__x.sql": "SELECT 1;\n"}), INFO],

    # --- failures ---
    "fails_halfway": [("migrate", dict(BASE, **{
        "V2__two.sql": T % "two" + "INSERT INTO two VALUES (1);\nSELECT nope;\n" + T % "never", "V3__three.sql": T % "three"})),
        INFO, VALIDATE, MIGRATE, ("migrate", {"V2__two.sql": T % "two"}), INFO],
    "syntax_error": [("migrate", {"V1__bad.sql": "SELECT 'é';\n\n-- note\nCREATE TABEL x();\n"}), INFO],
    "error_in_function": [("migrate", {"V1__f.sql": "DO $$\nBEGIN\n  RAISE EXCEPTION 'boom; %', 1;\nEND $$;\n"})],
    "repeatable_fails": [("migrate", {"V1__one.sql": T % "one", "R__a.sql": "SELECT nope;\n", "R__b.sql": "SELECT 1;\n"}), INFO,
                         ("migrate", {"R__a.sql": "SELECT 1;\n"}), INFO],
    "unterminated_string": [("migrate", {"V1__one.sql": T % "one", "V2__bad.sql": "SELECT 'oops;\n"}), INFO],
    "no_final_semicolon": [("migrate", {"V1__one.sql": "CREATE TABLE one ();\nCREATE TABLE two ()"})],
    "deferred_constraint_fails_at_commit": [("migrate", {"V1__one.sql":
        "CREATE TABLE a (id int PRIMARY KEY, b int REFERENCES a DEFERRABLE INITIALLY DEFERRED);\nINSERT INTO a VALUES (1, 99);\n"}), INFO],

    # --- outside a transaction ---
    "concurrent_index": [(SESSION_LOCK, {"V1__one.sql": T % "one", "V2__idx.sql": "CREATE INDEX CONCURRENTLY one_note ON one (note);\n",
                                      "V3__drop.sql": "-- first a comment\ndrop   index\n concurrently one_note;\n",
                                      "V4__uniq.sql": "CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS u ON one (note);\n"}), INFO, VALIDATE],
    "concurrent_index_fails": [(SESSION_LOCK, {"V1__one.sql": T % "one" + "INSERT INTO one VALUES (1, 'x'), (2, 'x');\n",
                                            "V2__idx.sql": "CREATE UNIQUE INDEX CONCURRENTLY u ON one (note);\n",
                                            "V3__three.sql": T % "three"}), INFO, VALIDATE, (SESSION_LOCK, {})],
    "concurrent_two_then_fails": [(SESSION_LOCK, {"V1__one.sql": T % "one",
        "V2__idx.sql": "CREATE INDEX CONCURRENTLY i1 ON one (note);\nCREATE INDEX CONCURRENTLY i2 ON one (nope);\n"}), INFO, (SESSION_LOCK, {})],
    "concurrent_repeatable_fails": [(SESSION_LOCK, {"V1__one.sql": T % "one", "R__idx.sql": "CREATE INDEX CONCURRENTLY i ON one (nope);\n"}), INFO,
                                    (SESSION_LOCK, {"R__idx.sql": "CREATE INDEX CONCURRENTLY i ON one (note);\n"}), INFO],
    "mixed_file": [(SESSION_LOCK, {"V1__one.sql": T % "one", "V2__mix.sql": T % "two" + "CREATE INDEX CONCURRENTLY i ON one (note);\n"}),
                   INFO, (SESSION_LOCK, {})],
    "mixed_file_index_first": [(SESSION_LOCK, {"V1__one.sql": T % "one", "V2__mix.sql": "CREATE INDEX CONCURRENTLY i ON one (note);\n" + T % "two"}), INFO],
    "mixed_with_set": [(SESSION_LOCK, {"V1__one.sql": T % "one", "V2__mix.sql": "SET lock_timeout = '5s';\nCREATE INDEX CONCURRENTLY i ON one (note);\n"}), INFO],
    "vacuum": [("migrate", {"V1__one.sql": T % "one", "V2__v.sql": "VACUUM one;\n"}), ("migrate", {"V3__v.sql": "VACUUM;\n"}), INFO],
    "reindex_concurrently": [("migrate", {"V1__one.sql": T % "one", "V2__r.sql": "REINDEX TABLE CONCURRENTLY one;\n"}), INFO],
    "enum_add_value": [("migrate", {"V1__e.sql": "CREATE TYPE mood AS ENUM ('ok');\n", "V2__add.sql": "ALTER TYPE mood ADD VALUE 'sad';\n"}),
                       ("migrate", {"V3__use.sql": "ALTER TYPE mood ADD VALUE 'mad';\nCREATE TABLE m AS SELECT 'mad'::mood;\n"})],
    "own_transaction": [("migrate", {"V1__tx.sql": "BEGIN;\n" + T % "one" + "COMMIT;\n" + T % "two"}), INFO],
    "own_transaction_fails": [("migrate", {"V1__tx.sql": T % "one" + "COMMIT;\nSELECT nope;\n"}), INFO],
    "script_config": [("migrate", {"V1__one.sql": T % "one", "V2__two.sql": T % "two" + "SELECT nope;\n",
                                   "V2__two.sql.conf": "executeInTransaction=false\n"}), INFO],

    # --- splitting ---
    "split_quotes": [("migrate", {"V1__q.sql": r"""CREATE TABLE q (n serial, v text);
INSERT INTO q(v) VALUES ('a;b'), ('it''s; ok'), ('back\'), (E'esc\'; \\'), (e'x\\');
INSERT INTO q(v) VALUES ('multi
line; -- not a comment
/* nor this */'), (U&'\0061;'), ($$dollar; 'quote$$), ($t$tag; $$ $x$ ;$t$);
CREATE TABLE "semi;colon ""quoted"" -- name" ("a;b" int);
"""})],
    "split_comments": [("migrate", {"V1__c.sql": """-- leading; comment 'with quote
/* block; /* nested; */ still; ' */ CREATE TABLE a (id int); -- trailing; "
CREATE TABLE b ( -- inside; it's
  id int /* ; */
);
/* last; */
CREATE TABLE c (id int) -- no semicolon; at end"""})],
    "split_functions": [("migrate", {"V1__f.sql": """CREATE FUNCTION f(n int) RETURNS text LANGUAGE plpgsql AS $body$
DECLARE s text := $$in;ner$$;
BEGIN
  IF n > 0 THEN RETURN 'pos;'; END IF;
  /* ; */ RETURN s; -- ;
END;
$body$;
CREATE FUNCTION g(a int, b int) RETURNS int LANGUAGE sql IMMUTABLE
BEGIN ATOMIC
  SELECT CASE WHEN a > b THEN a ELSE b END;
  SELECT a + b;
END;
CREATE FUNCTION h(int) RETURNS int LANGUAGE sql AS 'SELECT $1; SELECT $1 + 1;';
CREATE PROCEDURE p() LANGUAGE plpgsql AS $$ BEGIN NULL; END $$;
DO $$ BEGIN PERFORM f(1); END $$;
CREATE TABLE done AS SELECT f(1) AS a, f(0) AS b, g(1, 2) AS c, h(1) AS d;
"""})],
    "split_tricky_names": [("migrate", {"V1__n.sql": """CREATE TABLE a$b (c$d$e int);
CREATE TABLE begin_atomic ("end" int, "begin" text);
CREATE RULE r AS ON INSERT TO a$b DO ALSO (SELECT 1; SELECT 2);
CREATE TABLE last_one (case_ text DEFAULT CASE WHEN true THEN 'x;' ELSE 'y' END);
"""})],

    # --- schemas and tables ---
    "default_schema": [("migrate -defaultSchema=app", BASE), ("info -defaultSchema=app", {}), ("migrate -defaultSchema=app", {})],
    "schemas_two": [("migrate -schemas=app,other", BASE), ("info -schemas=app,other", {})],
    "default_schema_exists": [("sql: CREATE SCHEMA app", {}), ("migrate -defaultSchema=app", BASE), ("info -defaultSchema=app", {})],
    "odd_schema_and_table": [('migrate -defaultSchema="My App" -table="His Tory"', BASE), ('info -defaultSchema="My App" -table="His Tory"', {})],
    "custom_table": [("migrate -table=my_history", BASE), ("info -table=my_history", {})],
    "non_empty_schema": [("sql: CREATE TABLE old (id int)", BASE), INFO, VALIDATE, MIGRATE],
    "search_path_leak": [("migrate", {"V1__s.sql": "CREATE SCHEMA other;\nSET search_path TO other;\n" + T % "one", "V2__two.sql": T % "two"}), INFO],
    "role_leak": [("migrate", {"V1__r.sql": "GRANT CREATE ON SCHEMA public TO pg_monitor;\nSET ROLE pg_monitor;\n" + T % "one", "V2__two.sql": T % "two"}), INFO],

    # --- more of the above ---
    "vacuum_fails": [("migrate", dict(BASE, **{"V3__v.sql": "VACUUM nope;\n"})), INFO, VALIDATE],
    "vacuum_fails_session_lock": [(SESSION_LOCK, dict(BASE, **{"V3__v.sql": "VACUUM nope;\n"})), INFO, (SESSION_LOCK, {})],
    "drop_index_concurrently": [("migrate", {"V1__one.sql": T % "one", "V2__i.sql": "CREATE INDEX i ON one (note);\n",
                                             "V3__d.sql": "DROP INDEX CONCURRENTLY i;\n", "V4__d.sql": "DROP INDEX CONCURRENTLY i;\n"}), INFO],
    "hidden_and_undo_files": [("migrate", {".h/V1__a.sql": T % "a", ".V2__b.sql": T % "b", "V3__c.sql": T % "c", "U3__c.sql": "DROP TABLE c;\n"}), INFO, VALIDATE],
    "toml_config": [("migrate", {"../flyway.toml": '[flyway]\ntable = "tt"\noutOfOrder = true\n[flyway.placeholders]\nName = "x"\n',
                                 "V1__one.sql": T % "one", "V3__three.sql": T % "${name}"}), ("migrate", {"V2__two.sql": T % "two"}), INFO, VALIDATE],
    "script_config_forces_transaction": [("migrate", {"V1__one.sql": T % "one", "V2__v.sql": "VACUUM one;\n", "V2__v.sql.conf": "# why\nexecuteInTransaction = true\n"}), INFO],
    "domain_types_and_rules": [("migrate", {"V1__x.sql": T % "one" + "CREATE DOMAIN pos AS int CHECK (VALUE > 0);\nCREATE TABLE lg (n int);\n"
        "CREATE RULE r AS ON DELETE TO one DO ALSO (INSERT INTO lg VALUES (1); INSERT INTO lg VALUES (2));\nDELETE FROM one;\n"}), INFO],
    "schemas_one_exists": [("sql: CREATE SCHEMA b", {}), ("migrate -schemas=a,b", {"V1__one.sql": T % "one"}), ("info -schemas=a,b", {})],
    "default_schema_not_listed": [("migrate -defaultSchema=a -schemas=b,c", {"V1__one.sql": T % "one"}), ("info -defaultSchema=a -schemas=b,c", {})],
    "extension_only_schema": [("sql: CREATE EXTENSION pg_trgm", {}), ("migrate", {"V1__one.sql": T % "one"}), INFO],
    "type_blocks": [("sql: CREATE TYPE mood AS ENUM ('ok')", {}), ("migrate", {"V1__one.sql": T % "one"})],
    "function_blocks": [("sql: CREATE FUNCTION f() RETURNS int LANGUAGE sql AS 'SELECT 1'", {}), ("migrate", {"V1__one.sql": T % "one"})],
    "sequence_blocks": [("sql: CREATE SEQUENCE s", {}), ("migrate", {"V1__one.sql": T % "one"})],
    "session_user_leak": [("migrate", {"V1__r.sql": "GRANT CREATE ON SCHEMA public TO pg_monitor;\nSET SESSION AUTHORIZATION pg_monitor;\n" + T % "one", "V2__two.sql": T % "two"}), INFO],
    "history_only_view_blocks": [("sql: CREATE VIEW v AS SELECT 1", {}), ("migrate", {"V1__one.sql": T % "one"}), INFO],
    "settings_leak_between_files": [("migrate", {"V1__one.sql": T % "one" + "SET statement_timeout = '7s';\n",
        "V2__two.sql": "CREATE TABLE two AS SELECT current_setting('statement_timeout') AS v;\n"})],
    "failed_row_from_before": [(SESSION_LOCK, dict(BASE, **{"V3__v.sql": "VACUUM nope;\n"})), ("migrate", {"V3__v.sql": "VACUUM one;\n", "V4__x.sql": T % "x"}), INFO],

    # --- baseline ---
    "baseline": [("sql: CREATE TABLE old ()", {}), ("migrate", BASE), ("baseline", {}), INFO, VALIDATE, MIGRATE, INFO, VALIDATE,
                 ("baseline", {}), ("baseline -baselineVersion=2", {}), ("baseline -baselineDescription=other", {})],
    "baseline_options": [("baseline -baselineVersion=2_0 -baselineDescription=start", {"V%d__t.sql" % i: T % ("t%d" % i) for i in (1, 2, 3)}),
                         INFO, MIGRATE, INFO, ("validate", {"V1__t.sql": "changed", "V2__t.sql": "changed"})],
    "baseline_new_schemas": [("baseline -schemas=app,b", BASE), ("info -schemas=app,b", {}), ("migrate -schemas=app,b", {}), ("baseline -schemas=app,b", {})],
    "baseline_after_migrate": [("migrate", BASE), ("baseline", {})],
    "baseline_empty_history": [MIGRATE, ("baseline", {})],
    "baseline_after_schema_creation": [("migrate -schemas=app", {}), ("baseline -schemas=app -baselineVersion=0", {}), ("baseline -schemas=app", {})],
    "baseline_ignores_files": [("baseline", {"V1__one.sql": T % "one", "V1_0__again.sql": T % "again", "R__u.sql": "${nope}"})],
    "baseline_bad_version": [("baseline -baselineVersion=abc", {})],
    "baseline_table_and_repeatable": [("baseline -table=h -baselineVersion=5", dict(BASE, **{"V6__x.sql": T % "x", "R__r.sql": "SELECT 1;\n"})),
                                      ("migrate -table=h", {}), ("info -table=h", {})],

    # --- repair ---
    "repair_nothing": [REPAIR, ("repair", BASE), MIGRATE, REPAIR, INFO],
    "repair_failed": [(SESSION_LOCK, dict(BASE, **{"V3__v.sql": "VACUUM nope;\n", "R__r.sql": "SELECT 1;\n"})), REPAIR, INFO,
                      ("migrate", {"V3__v.sql": "VACUUM one;\n"}), INFO, VALIDATE],
    "repair_failed_repeatable": [(SESSION_LOCK, dict(BASE, **{"R__r.sql": "VACUUM nope;\n"})), VALIDATE, REPAIR, INFO, ("migrate", {"R__r.sql": "VACUUM one;\n"}), INFO],
    "repair_edited": [("migrate", dict(BASE, **{"R__r.sql": "SELECT 1;\n"})),
                      ("repair", {"V1__one.sql": T % "one" + "-- edited\n", "V2__two.sql": None, "V2__zwei.sql": T % "two", "R__r.sql": "SELECT 2;\n"}),
                      INFO, VALIDATE, MIGRATE, VALIDATE],
    "repair_missing": [("migrate", dict(BASE, **{"V3__three.sql": T % "three", "R__r.sql": "SELECT 1;\n"})), ("repair", {"V2__two.sql": None, "R__r.sql": None}),
                       INFO, VALIDATE, MIGRATE, REPAIR, INFO, ("info", {"V2__two.sql": "SELECT 'again';\n", "R__r.sql": "SELECT 1;\n"}),
                       MIGRATE, ("migrate -outOfOrder=true", {}), INFO, VALIDATE],
    "null_checksum": [("migrate", BASE), ("sql: UPDATE flyway_schema_history SET checksum = NULL", {}), VALIDATE, ("validate", {"V2__two.sql": "SELECT 'edited';\n"}), MIGRATE, INFO, REPAIR, VALIDATE],
    "null_checksum_repeatable": [("migrate", {"R__r.sql": "SELECT 1;\n"}), ("sql: UPDATE flyway_schema_history SET checksum = NULL", {}), VALIDATE, MIGRATE, INFO],
    "bare_r_file": [("migrate", {"V1__one.sql": T % "one", "R.sql": T % "never"}), INFO],
    "invisible_characters": [("migrate", {"V1__one.sql": "SELECT 1;\n\ufeff" + T % "one" + "\u00a0\n", "V2__two.sql": "\u00a0" + T % "two" + "\x1a", "V3__three.sql": "\u2003\n\u3000" + T % "three" + "\x01\n"}), INFO],
    "same_file_twice": [("migrate -locations=filesystem:sql/a,filesystem:sql/b", {"a/V1__one.sql": T % "one", "b/V1__one.sql": T % "one", "a/R__r.sql": "SELECT 1;\n", "b/R__r.sql": "SELECT 1;\n"}),
                        ("info -locations=filesystem:sql/a,filesystem:sql/b", {})],
    "same_name_other_text": [("migrate -locations=filesystem:sql/a,filesystem:sql/b", {"a/V1__one.sql": T % "one", "b/V1__one.sql": T % "two"})],
    "conf_with_colon": [("migrate", {"V1__one.sql": "BEGIN;\n" + T % "one" + "COMMIT;\n", "V1__one.sql.conf": "\ufeffexecuteInTransaction: false\n"}), INFO],
    "own_begin_fails": [(SESSION_LOCK, {"V1__one.sql": "BEGIN;\n" + T % "one" + "SELECT nope;\nCOMMIT;\n", "V1__one.sql.conf": "executeInTransaction=false\n"}), INFO],
    "schemas_repeated": [("migrate -schemas=a,a", {"V1__one.sql": T % "one"}), ("info -schemas=a,a", {})],
    "repair_future": [("migrate", dict(BASE, **{"V3__three.sql": T % "three"})), ("repair", {"V3__three.sql": None}), INFO, VALIDATE],
    "repair_deleted_newest": [("migrate", dict(BASE, **{"V3__three.sql": T % "three"})), ("repair", {"V3__three.sql": None, "V4__four.sql": T % "four"}), INFO,
                              ("info", {"V2_5__mid.sql": T % "mid"}), VALIDATE, MIGRATE, INFO],
    "repair_failed_and_missing": [(SESSION_LOCK, dict(BASE, **{"V3__v.sql": "VACUUM nope;\n"})), ("repair", {"V1__one.sql": None, "V3__v.sql": None}), INFO, VALIDATE],
    "repair_all_files_gone": [("migrate", dict(BASE, **{"R__r.sql": "SELECT 1;\n"})), ("repair", {"V1__one.sql": None, "V2__two.sql": None, "R__r.sql": None}), INFO, VALIDATE],
    "repair_type_and_checksum": [("migrate", BASE), ("sql: UPDATE flyway_schema_history SET type = 'JDBC' WHERE installed_rank = 1", {}),
                                 ("sql: UPDATE flyway_schema_history SET checksum = NULL WHERE installed_rank = 2", {}), INFO, VALIDATE, REPAIR, INFO, VALIDATE],
    "repair_repeatable_raw_checksum": [("migrate -placeholders.who='${who}'", {"R__r.sql": "SELECT '${who}';\n"}), ("info -placeholders.who=ann", {}),
                                       ("repair -placeholders.who=ann", {}), ("info -placeholders.who=ann", {}), ("info -placeholders.who=bob", {})],
    "repair_out_of_order": [("migrate", {"V1__one.sql": T % "one", "V3__three.sql": T % "three"}), ("migrate -outOfOrder=true", {"V2__two.sql": T % "two"}),
                            ("repair", {"V2__two.sql": T % "two" + "-- x\n"}), INFO, VALIDATE],
    "repair_with_schema_and_baseline": [("baseline -schemas=app -baselineVersion=1", BASE), ("migrate -schemas=app", {}),
                                        ("repair -schemas=app", {"V1__one.sql": "changed\n", "V2__two.sql": "changed\n"}), ("info -schemas=app", {}), ("validate -schemas=app", {})],
    "repair_unapplied_problem_files": [("migrate", BASE), ("repair", {"V3__p.sql": "${nope}", "V4__v.sql": "VACUUM;\nSELECT 1;\n"}), INFO],
    "schemas_added_later": [("migrate -schemas=a", {"V1__one.sql": T % "one"}), ("info -schemas=a,b", {}), ("migrate -schemas=a,b", {"V2__two.sql": T % "b.two"}),
                            ("info -schemas=a,b", {}), ("migrate -schemas=a,b,c", {}), ("baseline -schemas=a,b,c,d", {}), ("info -schemas=a", {})],
}
