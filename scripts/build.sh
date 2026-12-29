#!/bin/sh
# Builds ./bloodway.
set -eu
cd "$(dirname "$0")/.."
exec blood build bloodway.main.main -o bloodway --release
