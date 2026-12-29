# How it is tested

    scripts/check.sh                 # type check, lint, unit tests, build, comparison with saved Flyway results
    harness/behavior.py              # concurrency, killed runs, locking against Flyway, refusals, password leaks
    harness/compare.py check         # every case again with Flyway itself, and with the two taking turns
    harness/compare.py record        # save Flyway's results after adding a case to harness/cases.py
    harness/benchmark.py             # the figures in benchmarks.md

All of them start a throwaway PostgreSQL cluster on a free port and delete it afterwards. They need PostgreSQL 17, and all but the first need Flyway 13.12.0.

## The comparison

Each of the 118 cases in `harness/cases.py` is a list of files and commands. It runs with Flyway alone and with `bloodway` alone, and most run again with the two taking turns, once starting with each. After every step these must match:

- whether the command succeeded
- every history column except the time and duration
- the `pg_dump` of the schema, and the rows in it
- each migration's category, version, description, type, state and file in `info`

The wording of messages is not compared. [COMPAT.md](../COMPAT.md) lists what differs on purpose and what is untested.
