![bloodway: Flyway SQL migrations for PostgreSQL, without Java. Flyway runs V1 to V3, bloodway runs V4 and V5, on the same database.](docs/images/banner.svg)

# bloodway

Run your existing [Flyway](https://github.com/flyway/flyway) SQL migrations against PostgreSQL, without Java. `bloodway` reads the same
files and writes the same history table, so a database can move between the two tools in either direction.

- **The same results as Flyway.** Real Flyway and `bloodway` are [compared on 118 cases](docs/testing.md), each alone and
  most again with the two taking turns on one database. History, schema, data and success or failure must match.
- **Fast.** With 100 migrations, `info` takes [18 ms instead of 831](#speed).
- **Small.** One 2.2 MB program and 3 to 6 MB of memory. No Java to install.
- **Careful.** A migration that runs in a transaction saves its history row in the same one. Callbacks, scripts and other
  unsupported migrations are refused before your database changes.

> [!WARNING]
> `bloodway` is new, and [Blood](https://github.com/anomalyco/blood), the language it is written in, is pre-alpha. Blood's TLS code has not been audited,
> so `bloodway` only connects to this machine unless you pass `--allow-remote`. Try it on a copy of your database first.

## Switch tools whenever you like

Flyway has already run V1 and V2. `bloodway` picks up from there, building an index with `CREATE INDEX CONCURRENTLY`:

```console
$ bloodway migrate
Applied migration to version 3 - orders index (1 ms)
Applied repeatable migration names (0 ms)
Successfully applied 2 migrations to schema "public"

$ bloodway info
Schema version: 3
+------------+---------+--------------+------+---------------------+---------+
| Category   | Version | Description  | Type | Installed On        | State   |
+------------+---------+--------------+------+---------------------+---------+
| Versioned  | 1       | people       | SQL  | 2026-12-29 08:54:29 | Success |
| Versioned  | 2       | orders       | SQL  | 2026-12-29 08:54:29 | Success |
| Versioned  | 3       | orders index | SQL  | 2026-12-29 08:54:30 | Success |
| Repeatable |         | names        | SQL  | 2026-12-29 08:54:30 | Success |
+------------+---------+--------------+------+---------------------+---------+
```

Then Flyway takes over again, and finds nothing wrong and nothing left to do:

```console
$ flyway migrate
Successfully validated 4 migrations (execution time 00:00.042s)
Current version of schema "public": 3
Schema "public" is up to date. No migration necessary.
```

This is real output. The connection flags and Flyway's version header are left out.

## Speed

Time to run each command, from start to exit. Shorter is better.

[![Bars for bloodway and Flyway. With 100 migrations, info takes 18 ms and 831 ms, and migrate takes 125 ms and 1,165 ms.](docs/images/benchmark.svg)](docs/benchmarks.md)

Most of the difference is startup, so it matters most in CI, containers and tests. Migrations whose SQL is slow take about
as long with either tool, because PostgreSQL does that work. [Benchmarks](docs/benchmarks.md) has every figure, how it was measured and what it
doesn't show.

## Build

You need Blood 0.0.26 exactly.

```sh
git clone https://github.com/RishikeshNK/bloodway && cd bloodway
scripts/build.sh      # writes ./bloodway
scripts/demo.sh       # tries it on a throwaway database, then has Flyway check the result
```

The demo also needs PostgreSQL 17 and Flyway 13.12.0, both from Homebrew.

## Use

Settings have Flyway's names, and `flyway.toml` works too. Start with `info`, which changes nothing:

```sh
export FLYWAY_PASSWORD=...
./bloodway info    -url=jdbc:postgresql://localhost:5432/app -user=app -locations=filesystem:sql
./bloodway migrate -url=jdbc:postgresql://localhost:5432/app -user=app -locations=filesystem:sql
```

| Command | What it does |
| --- | --- |
| `migrate` | Runs pending migrations |
| `info` | Shows every migration and its state; `--json` prints JSON |
| `validate` | Checks the applied migrations against the files |
| `baseline` | Starts a history for a database that already has objects |
| `repair` | Removes failed rows, marks missing migrations as deleted, accepts edited files |

The exit status is 0 on success and 1 on any failure. Errors and warnings go to standard error.

## Will it work for my project?

| Your project has | |
| --- | --- |
| `V` and `R` SQL files, placeholders, `flyway.toml` | Yes |
| `CREATE INDEX CONCURRENTLY`, `VACUUM` and other statements that can't run in a transaction | Yes, in a file of their own |
| Several `migrate` runs at once, even with Flyway | Yes, they wait for each other |
| Java or script migrations, callbacks, `B` baseline files, `COPY ... FROM STDIN` | No, refused before anything runs |
| `flyway.conf` as the only config file | No, move it to `flyway.toml` |
| `clean` or `undo` | No; `U` files are ignored with a warning |
| A transaction-mode connection pooler | No, connect to PostgreSQL directly |

[COMPAT.md](COMPAT.md) lists every known difference.

## Documentation

| Page | Read it to |
| --- | --- |
| [Settings and files](docs/settings.md) | See every flag, variable and `flyway.toml` key, and how files are named and found |
| [When a migration fails](docs/when-it-fails.md) | Recover from an error or a killed run |
| [Compatibility](COMPAT.md) | See what differs from Flyway, and what is untested |
| [Benchmarks](docs/benchmarks.md) | See every figure, and run them yourself |
| [How it is tested](docs/testing.md) | Run the checks, or add a case |

## Status

Version 0.1.0, tested only on macOS (Apple silicon) with PostgreSQL 17.12 and Flyway OSS 13.12.0. Linux, Windows and other
PostgreSQL versions are [untested](COMPAT.md#untested).

## Licence

[Apache 2.0](LICENSE). `bloodway` is an independent project, not made or endorsed by Redgate, who make Flyway. Parts of it derive from Flyway's
source, whose notice is in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
