# bloodway

Runs existing [Flyway](https://github.com/flyway/flyway) SQL migrations against PostgreSQL without Java. It reads the same files and the same history table, so a database can move between Flyway and `bloodway` in either direction.

It is written in [Blood](https://github.com/anomalyco/blood) and compared, case by case, with Flyway OSS 13.12.0 on PostgreSQL 17. Anything that differs or has not been tested is in [COMPAT.md](COMPAT.md).

**Before you rely on it:** Blood is pre-alpha, and its TLS code has not been audited. `bloodway` refuses to connect to any host but this machine unless you pass `--allow-remote`.

## Build

Needs Blood 0.0.26 exactly (pinned in `package.blood`).

    scripts/build.sh      # writes ./bloodway
    scripts/demo.sh       # tries it on a throwaway database, then has Flyway validate the result

## Use

    export FLYWAY_PASSWORD=...
    ./bloodway info     -url=jdbc:postgresql://localhost:5432/app -user=app -locations=filesystem:sql
    ./bloodway migrate  -url=jdbc:postgresql://localhost:5432/app -user=app -locations=filesystem:sql
    ./bloodway validate -url=jdbc:postgresql://localhost:5432/app -user=app -locations=filesystem:sql

| Command | What it does |
|---|---|
| `migrate` | Runs pending migrations, each in its own transaction together with its history row |
| `info` | Shows every migration and its state; `--json` prints JSON |
| `validate` | Checks the applied migrations against the files |
| `baseline` | Starts a history for a database that already has objects |
| `repair` | Removes failed rows, marks missing migrations as deleted, accepts edited files |

The exit status is 0 on success and 1 on any failure. Errors and warnings go to standard error.

### Migration files

- `V<version>__<description>.sql` runs once, in version order. `1.2` and `1_2` are the same version, and so are `1` and `1.0`.
- `R__<description>.sql` runs after those, in description order, whenever its content changes.
- `V1__x.sql.conf` next to a file may hold `executeInTransaction=false`.

Locations are searched recursively, following symbolic links and skipping hidden folders. `${name}` placeholders are replaced in both kinds, along with Flyway's own `${flyway:defaultSchema}`, `user`, `database`, `timestamp`, `filename`, `workingDirectory`, `table` and `environment`.

Statements that can't run in a transaction, such as `CREATE INDEX CONCURRENTLY` and `VACUUM`, run without one. A file may not mix them with ordinary statements.

## Settings

The names are Flyway's. A flag beats a variable, which beats the config file.

| Flag | Variable | `flyway.toml` |
|---|---|---|
| `-url` | `FLYWAY_URL` | `url` in `[environments.default]` |
| `-user` | `FLYWAY_USER` | `user` in `[environments.default]` |
| `-password` | `FLYWAY_PASSWORD` | `password` in `[environments.default]` |
| `-schemas` | `FLYWAY_SCHEMAS` | `schemas` in `[environments.default]` |
| `-locations` | `FLYWAY_LOCATIONS` | `locations` in `[flyway]` |
| `-defaultSchema` | `FLYWAY_DEFAULT_SCHEMA` | `defaultSchema` in `[flyway]` |
| `-table` | `FLYWAY_TABLE` | `table` in `[flyway]` |
| `-outOfOrder` | `FLYWAY_OUT_OF_ORDER` | `outOfOrder` in `[flyway]` |
| `-placeholders.NAME` | `FLYWAY_PLACEHOLDERS_NAME` | `NAME` in `[flyway.placeholders]` |
| `-lockRetryCount` | `FLYWAY_LOCK_RETRY_COUNT` | `lockRetryCount` in `[flyway]` |
| `-baselineVersion` | `FLYWAY_BASELINE_VERSION` | `baselineVersion` in `[flyway]` |
| `-baselineDescription` | `FLYWAY_BASELINE_DESCRIPTION` | `baselineDescription` in `[flyway]` |
| `-environment` | `FLYWAY_ENVIRONMENT` | `environment` in `[flyway]` |
| `-configFiles` | `FLYWAY_CONFIG_FILES` | |

`flyway.toml` and then `flyway.user.toml` are read from the working directory, unless `-configFiles` names others. Flyway 13 treats TOML as its current format, so the older `flyway.conf` is not supported: if one is there with no TOML file, `bloodway` stops and says so.

Any other Flyway setting is refused unless it has Flyway's default value. Unknown `FLYWAY_*` variables only give a warning. As in Flyway, TOML outside `[flyway]` and `[environments]` is not looked at.

As under Flyway, the session uses this machine's time zone (or `TZ`), not the server's.

Database URLs may be `jdbc:postgresql://host:port/db` or `postgresql://user:password@host:port/db`. Prefer `FLYWAY_PASSWORD` to `-password` or a password in the URL: other users of the machine can see a process's arguments.

## When a migration fails

The error names the file, line, statement and PostgreSQL's message.

- **In a transaction (the usual case):** everything is rolled back, including the history row. Fix the file and run `migrate` again.
- **Outside one:** earlier statements in the file have taken effect. `bloodway` says so. Clean up, run `repair` if `info` shows the migration as failed, then `migrate`. A failed `CREATE INDEX CONCURRENTLY` leaves an invalid index that has to be dropped first.
- **`bloodway` was killed:** a migration in a transaction is rolled back by the server and shows as pending. One outside a transaction may have finished without its history row; check what it did before running it again.

Two runs at once are safe, also when one of them is Flyway: both take the same advisory lock. Connect straight to PostgreSQL or through a session-mode pooler, because the lock belongs to the session.

## Develop

    scripts/check.sh                 # type check, lint, unit tests, build, comparison with saved Flyway results
    harness/behavior.py              # concurrency, killed runs, locking against Flyway, refusals, password leaks
    harness/compare.py check         # every case again with Flyway itself, and with the two taking turns
    harness/compare.py record        # save Flyway's results after adding a case to harness/cases.py

All of them start a throwaway PostgreSQL cluster on a free port and delete it afterwards. They need PostgreSQL 17, and the last three need Flyway 13.12.0.
