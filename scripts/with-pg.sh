#!/bin/bash
# Run a command against a throwaway Postgres cluster, then delete the cluster.
# Usage: scripts/with-pg.sh COMMAND [ARGS...]
# The command gets BW_HOST, BW_PORT, BW_USER, BW_PASSWORD, BW_DB, BW_TMP, and PG* for psql/pg_dump.
set -euo pipefail

for v in $(compgen -e); do
    case "$v" in FLYWAY_*|BLOODWAY_*|PG*|DATABASE_URL) unset "$v" ;; esac
done

PG_BIN="${BW_PG_BIN:-/opt/homebrew/opt/postgresql@17/bin}"
export PATH="$PG_BIN:$PATH" # the default psql/pg_dump may be another major version
BW_TMP="$(mktemp -d "${TMPDIR:-/tmp}/bloodway-pg.XXXXXX")"
cleanup() {
    status=$?
    [ -f "$BW_TMP/data/postmaster.pid" ] && "$PG_BIN/pg_ctl" -D "$BW_TMP/data" -m immediate stop >/dev/null 2>&1
    rm -rf "$BW_TMP"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

BW_HOST=127.0.0.1
BW_USER=bw_test
BW_DB=postgres
BW_PASSWORD="$(LC_ALL=C openssl rand -hex 16)"

(umask 077; printf '%s\n' "$BW_PASSWORD" > "$BW_TMP/pw")
"$PG_BIN/initdb" -D "$BW_TMP/data" -U "$BW_USER" -A scram-sha-256 --pwfile="$BW_TMP/pw" \
    -E UTF8 --locale=C >"$BW_TMP/initdb.log" 2>&1 || { cat "$BW_TMP/initdb.log" >&2; exit 1; }
rm "$BW_TMP/pw"
# Picked last, so another process has the least time to take it.
BW_PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')"
[ "$BW_PORT" != 5432 ] || { echo "picked the default port by chance; run again" >&2; exit 1; }
# TCP on loopback only, no Unix socket, so nothing can mistake this for a real server.
"$PG_BIN/pg_ctl" -D "$BW_TMP/data" -w -l "$BW_TMP/pg.log" \
    -o "-p $BW_PORT -c listen_addresses=$BW_HOST -c unix_socket_directories='' -c fsync=off" \
    start >/dev/null || { cat "$BW_TMP/pg.log" >&2; exit 1; }

export BW_HOST BW_PORT BW_USER BW_PASSWORD BW_DB BW_TMP
export PGHOST="$BW_HOST" PGPORT="$BW_PORT" PGUSER="$BW_USER" PGPASSWORD="$BW_PASSWORD" PGDATABASE="$BW_DB"
export PGPASSFILE=/dev/null PGSERVICEFILE=/dev/null
"$@"
