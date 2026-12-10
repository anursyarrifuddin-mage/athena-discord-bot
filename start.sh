#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/athenaa"
python3 -m pip install -r requirements.txt
exec bash start.sh
