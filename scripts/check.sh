#!/bin/sh
# Everything that must pass before a commit. The full Flyway comparison is slower: harness/compare.py check.
set -eu
cd "$(dirname "$0")/.."
blood check
lint="$(blood lint)"
echo "$lint"
[ "$lint" = "ok: 0 lint findings" ]
blood test
scripts/build.sh
harness/compare.py check --quick | grep -v '^ok '
