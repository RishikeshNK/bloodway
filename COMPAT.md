# Compatibility with Flyway

Compared with Flyway OSS 13.12.0 on PostgreSQL 17.12, macOS arm64, by the cases in `harness/cases.py`. Each case runs with Flyway alone, `bloodway` alone, and the two taking turns. After every step the exit status, all history columns except the time and duration, the `pg_dump` of the schema, the rows and the `info` output must match.

## Where the spec and Flyway disagreed

Flyway's behavior won.

- **Repeatable checksums** cover the text after placeholders are replaced. Versioned checksums cover the raw file. For a repeatable migration the raw file's checksum is accepted too.
- **Failed migrations outside a transaction** leave a failed row only when Flyway runs with `postgresql.transactional.lock=false`. With its default lock they leave no row and show as pending.
- **An empty history table** is created by `migrate` even when there is nothing to run.

## Different on purpose

| Situation | Flyway | bloodway |
|---|---|---|
| `CREATE INDEX CONCURRENTLY` with default settings | Waits forever for its own lock's transaction | Works. If it fails, a failed row is recorded, as Flyway does with `postgresql.transactional.lock=false` |
| History row of a migration in a transaction | Written in a second transaction after the migration commits | Written in the migration's own transaction, so one can't exist without the other |
| A script that commits or rolls back by itself | Recorded in a separate transaction | The same. If it fails later, the message says earlier statements may have taken effect; Flyway says it was rolled back |
| `SET TRANSACTION READ ONLY` in a migration | Works | Fails and is rolled back, because the history row is in the same transaction |
| A statement or result row over 64 MiB | Works | Fails: a limit of Blood's `pg` package |
| More than 1,024 notices from one statement | All shown | Only the last 1,024 |
| A migration that changes `client_encoding` | Fails | Fails, with a clearer message |
| `/*` comment that is never closed | Drops the rest of the file silently and reports success | Refused before anything runs |
| `(SELECT 1);`, a comment starting `/*/`, `$1` or a `CASE` directly inside a `CASE` in a `BEGIN ATOMIC` body | Splits the script in the wrong place | Works |
| `REINDEX SCHEMA`, `VACUUM (FULL) pg_class` or a lock on the history table, with the default lock | Waits for itself (stopped after 60 seconds) | Works |
| A stray `)` between statements | Dropped silently | Syntax error from PostgreSQL |
| Emoji in repeatable descriptions | Sorted by UTF-16 code unit | Sorted by code point, so they can run in another order next to a few rare characters |
| A version with non-ASCII digits (`V٣__x.sql`) | Runs it | Ignored with a warning |
| File names with decomposed accents on macOS, or a backslash | Stored composed, and with `/` | Stored as they are, so use composed names if both tools share a database |
| `e'it\'s; ok'` with a lower-case `e` | Splits the string in the wrong place and fails | Works |
| `repair` with a description over 200 characters | Fails | Works |
| `COPY ... FROM STDIN`, callbacks (`beforeMigrate.sql` and so on), script files (`.sh`, `.py`, ..., or no extension), `B` baseline files, versions with a sign (`V-1__x.sql`) | Run them | Refused before anything runs |
| `U` undo files | Ignored silently | Ignored with a warning, like other near-miss names |
| History rows of type `SQL_BASELINE` or `UNDO_*` | Understood | Refused |
| No locations configured | Looks in its own installation folder | Refused |
| `repair` and `baseline` during another run | Don't wait | Wait for the lock |
| `validate` in JSON mode | Exits 0 even when validation fails | No JSON mode; always exits 1 on failure |
| Statement of a failed migration | Hidden unless `-X` is given | Shown, with long placeholder values turned back into `${name}` and the database password masked |
| A `V` version over 50 characters, or a NUL byte in a file | Fails when reached | Refused before anything runs |
| PostgreSQL error context (`CONTEXT:`, the line inside a function) | Shown | Not shown: Blood's `pg` package drops it |

## Settings

- Only `flyway.toml` and `flyway.user.toml` in the working directory, or the files in `-configFiles`, are read. Flyway also looks in the home and installation folders.
- `flyway.conf` is refused when there is no TOML file. A missing `-configFiles` file is an error; Flyway ignores it.
- Resolvers such as `${env.NAME}` are refused everywhere. Flyway looks them up.
- `-environments.NAME.*` flags are refused; use `-url`, `-user`, `-password` and `-schemas`.
- Settings bloodway doesn't have are errors unless they hold Flyway's default. Unknown `FLYWAY_*` variables give a warning; Flyway ignores them.
- Location wildcards and locations other than `filesystem:` are refused.
- In a URL, parameters that only tune the Java driver are ignored and other unknown ones are refused. `.pgpass` is not read.
- **TLS:** a remote connection requires a verified certificate unless the URL says `sslmode=disable` or `prefer`. With `prefer`, a server without TLS gets a plain connection, but one with a bad certificate is refused. The Java driver defaults to `prefer` and doesn't verify. A local connection uses no TLS unless the URL asks for it.

## The lock

Confirmed against a live Flyway, in both directions: whichever starts second waits. The key is Flyway's own (a fixed number plus Java's `hashCode` of the quoted table name), also for custom schema and table names. Flyway holds it for a transaction, `bloodway` for the session, which can't work through a transaction-mode pooler. `migrate` checks for one and stops before changing anything. This was tested with a small stand-in, not with PgBouncer itself.

`bloodway` sends the session's `DateStyle` and `TimeZone` in the `options` startup field, which old poolers may reject.

## Untested

- PostgreSQL versions other than 17.12. In Flyway, `ALTER TYPE ... ADD VALUE` counts as non-transactional before PostgreSQL 12; `bloodway` always runs it in a transaction.
- Linux and Windows.
- The two tools reading the same `flyway.toml`: its settings are tested one tool at a time.
- A successful TLS connection to a real certificate. Refusing a self-signed one is confirmed.
- IPv6: Blood's `pg` package can't connect to an IPv6 address.
- `standard_conforming_strings = off`: known not to work for plain strings with backslash escapes, which are refused or fail.
- Databases whose encoding is not UTF-8.
