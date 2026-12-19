#!/bin/sh
set -eu
cd "$(dirname "$0")/athenaa"
python3 -m pip install -r requirements.txt
exec sh start.sh
