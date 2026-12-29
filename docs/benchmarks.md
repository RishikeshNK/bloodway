# Benchmarks

![Bars for bloodway and Flyway. The table below has the same figures.](images/benchmark.svg)

Times are the median, with the fastest and slowest run in brackets. Memory is the peak of the largest process.

| Command | Migrations | Flyway, ms | bloodway, ms | Speedup | Flyway, MB | bloodway, MB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `migrate` | 1 | 805 (782–839) | 19 (17–41) | 42× | 219 | 3 |
| `info` | 1 | 800 (768–808) | 13 (9–19) | 64× | 212 | 3 |
| `migrate` | 100 | 1165 (1087–1213) | 125 (114–150) | 9× | 268 | 3 |
| `info` | 100 | 831 (806–851) | 18 (12–20) | 47× | 227 | 4 |
| `migrate` | 1,000 | 3683 (3448–4043) | 1080 (1039–1115) | 3× | 471 | 4 |
| `info` | 1,000 | 908 (903–930) | 32 (27–39) | 28× | 283 | 6 |

## How it was measured

- Flyway OSS 13.12.0 and `bloodway` 0.1.0 on an Apple M4 Max with PostgreSQL 17.12, on 29 December 2026.
- 10 runs of each, or 5 with 1,000 migrations, after one that isn't counted. The tools take turns, and swap who goes first.
- Every `migrate` starts with an empty database. Each migration creates one small table.
- Both tools get the same files, flags and cleared environment. Flyway's telemetry is off.

## What it doesn't show

- **Slow SQL.** PostgreSQL does that work, so it takes about as long with either tool.
- **A real server.** The database is on the same machine with `fsync` off. Commits and network delay would add time to both tools, so the lead in `migrate` would probably be smaller.
- **A quiet machine.** Other programs were running (load average 23 on 14 cores), so treat the ratios as approximate.

## Run it

    harness/benchmark.py             # about 90 seconds; --save also redraws the chart
