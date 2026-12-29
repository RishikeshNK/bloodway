#!/bin/bash
# Step 1: print tool versions, then run the sql.pg probe against a throwaway cluster.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "${1:-}" != inside ]; then
    blood build bloodway.probe.main -o .blood/probe
    exec scripts/with-pg.sh "$0" inside
fi

blood --version
postgres --version; psql --version; pg_dump --version
# Empty cwd and user.home, and a cleared environment, so no Flyway config on this machine is read.
mkdir -p "$BW_TMP/home"
(cd "$BW_TMP/home" && env -i PATH=/usr/bin:/bin HOME="$BW_TMP/home" JAVA_ARGS="-Duser.home=$BW_TMP/home" \
    REDGATE_DISABLE_TELEMETRY=true /opt/homebrew/bin/flyway -v) | sed '/^$/d'
echo
.blood/probe
