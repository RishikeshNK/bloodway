#!/bin/sh
# Migrates a throwaway database with bloodway, then lets Flyway validate it. Nothing is left behind.
set -eu
cd "$(dirname "$0")/.."
[ -n "${BW_PORT:-}" ] || exec scripts/with-pg.sh scripts/demo.sh
mkdir -p "$BW_TMP/demo/sql"
echo 'CREATE TABLE people (id int, name text);' > "$BW_TMP/demo/sql/V1__people.sql"
echo 'CREATE OR REPLACE VIEW names AS SELECT name FROM people;' > "$BW_TMP/demo/sql/R__names.sql"
tool="$PWD/bloodway"
cd "$BW_TMP/demo"
# A cleared environment and an empty home keep both tools away from this machine's Flyway settings.
clean() {
    env -i PATH=/usr/bin:/bin HOME="$PWD" JAVA_ARGS="-Duser.home=$PWD" REDGATE_DISABLE_TELEMETRY=true FLYWAY_PASSWORD="$BW_PASSWORD" \
        "$@" "-url=jdbc:postgresql://127.0.0.1:$BW_PORT/$BW_DB" "-user=$BW_USER" -locations=filesystem:sql
}
clean "$tool" migrate
clean "$tool" info
clean "$tool" validate
printf "\n\n== Flyway checks Bloodway's work ==\n"
clean /opt/homebrew/bin/flyway validate
