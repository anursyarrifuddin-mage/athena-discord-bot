#!/bin/sh
set -eu
mkdir -p "$HOME/.tmp"
export TMPDIR="$HOME/.tmp"
cd "$(dirname "$0")/athenaa"
python3 -m pip install --no-cache-dir -r requirements.txt
exec sh start.sh
