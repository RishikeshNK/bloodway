# Working on bloodway

`bloodway` runs Flyway SQL migrations against PostgreSQL. It is a Blood package (`package.blood` and `.blood` files). Blood is new, so don't write it from memory: run `blood guide` for the syntax, `blood guide std` for the standard library, and `blood guide list` for the other topics.

## Rules

- **Flyway decides.** The right answer is whatever Flyway OSS 13.12.0 does. Run it before you change behavior. List a deliberate difference in [COMPAT.md](COMPAT.md), and call anything you haven't tested untested.
- **Never test on an existing database.** `scripts/with-pg.sh COMMAND` gives a command a throwaway PostgreSQL cluster and deletes it afterwards.
- **Keep this machine's settings out of tests.** Run both tools with a cleared environment and an empty home folder, as `harness/compare.py` does. Don't read `FLYWAY_*` variables, Flyway configs or `.env` files.
- **Never print a password**, also not in an error or a URL. `bloodway.fault.hide` masks it.
- **Refuse what isn't supported** before the database changes. Never skip it silently.
- **No `clean` command**, and no remote host without `--allow-remote`.
- **Don't weaken a test** or edit `harness/fixtures/` by hand. `harness/compare.py record` writes those from Flyway.
- **Stay on Blood 0.0.26**, and ask before adding a package that isn't Blood's own.
- **Keep [the notices](THIRD-PARTY-NOTICES.md) true** when you port more code from another project.

## Where things are

| File in `src/` | What it does |
| --- | --- |
| `names.blood`, `version.blood`, `checksum.blood`, `placeholders.blood` | What a file is, from its name and text |
| `splitter.blood` | A script to statements, and which can't run in a transaction |
| `plan.blood` | Files and history rows to states, problems and what runs next |
| `config.blood` | Settings from flags, variables and TOML |
| `files.blood` | Finds and reads migration files |
| `history.blood` | The history table, the lock and the queries around them |
| `migrate.blood` | Runs pending migrations |
| `render.blood`, `main.blood`, `fault.blood` | `info` output, the command line, and errors |
| `*_tests.blood` | Unit and property tests |

The first four rows never touch files, the network or the clock. Keep it that way.

## Check a change

```sh
blood check && blood test     # while you work
scripts/check.sh              # before you finish
```

| If you change | Also |
| --- | --- |
| Anything in `src/` that could change a result | Run `harness/compare.py check`, and add a case to `harness/cases.py` |
| Locking, connections, errors or signals | Run `harness/behavior.py` |
| Anything that could affect speed | Run `harness/benchmark.py` before and after |
| A setting or a command | Update `docs/settings.md`, `README.md` and the help text in `src/main.blood` |
