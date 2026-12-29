#!/bin/sh
# Everything that must pass before a commit. The slower Flyway comparison is harness/compare.py check.
set -eu
cd "$(dirname "$0")/.."
blood check
blood lint
blood test
