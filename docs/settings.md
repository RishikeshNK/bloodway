# Settings and files

## Migration files

- `V<version>__<description>.sql` runs once, in version order. `1.2` and `1_2` are the same version, and so are `1` and `1.0`.
- `R__<description>.sql` runs after those, in description order, whenever its content changes.
- `V1__x.sql.conf` next to a file may hold `executeInTransaction=false`.

Locations are searched recursively, following symbolic links and skipping hidden folders. `${name}` placeholders are replaced in both kinds, along with Flyway's own `${flyway:defaultSchema}`, `user`, `database`, `timestamp`, `filename`, `workingDirectory`, `table` and `environment`.

Statements that can't run in a transaction, such as `CREATE INDEX CONCURRENTLY` and `VACUUM`, run without one. A file may not mix them with ordinary statements.

## Settings

The names are Flyway's. A flag beats a variable, which beats the config file.

| Flag | Variable | `flyway.toml` |
| --- | --- | --- |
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

## Connecting

Database URLs may be `jdbc:postgresql://host:port/db` or `postgresql://user:password@host:port/db`. Prefer `FLYWAY_PASSWORD` to `-password` or a password in the URL: other users of the machine can see a process's arguments.

Any host but this machine needs `--allow-remote`. Blood's TLS code has not been audited; [COMPAT.md](../COMPAT.md#settings) says when a certificate is checked.

Connect straight to PostgreSQL or through a session-mode pooler, because the lock that keeps two runs apart belongs to the session.
