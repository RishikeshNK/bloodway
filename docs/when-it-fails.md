# When a migration fails

The error names the file, line, statement and PostgreSQL's message.

- **In a transaction (the usual case):** everything is rolled back, including the history row. Fix the file and run `migrate` again.
- **Outside one:** earlier statements in the file have taken effect. `bloodway` says so. Clean up, run `repair` if `info` shows the migration as failed, then `migrate`. A failed `CREATE INDEX CONCURRENTLY` leaves an invalid index that has to be dropped first.
- **`bloodway` was killed:** a migration in a transaction is rolled back by the server and shows as pending. One outside a transaction may have finished without its history row; check what it did before running it again.

Two runs at once are safe, also when one of them is Flyway: both take the same advisory lock.

## When `validate` fails

An applied file was edited. Both checksums are shown:

```console
$ bloodway validate
ERROR: Validate failed: Migrations have failed validation
Migration checksum mismatch for migration version 1
-> Applied to database : -236603366
-> Resolved locally    : -119901070
Either revert the changes to the migration, or run repair to update the schema history.
```

`repair` accepts the edited file as it is. It doesn't run it again.
