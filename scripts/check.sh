#!/bin/bash
# The quick checks. Before a commit also run harness/behavior.py, and harness/compare.py check for the full Flyway comparison.
set -euo pipefail
cd "$(dirname "$0")/.."
blood check
lint="$(blood lint)"
echo "$lint"
[ "$lint" = "ok: 0 lint findings" ]
blood test
scripts/build.sh
harness/compare.py check --quick | grep -v '^ok '
