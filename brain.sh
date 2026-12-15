#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export BRAIN_COMMAND="brain.sh"
exec python3 -B "$root/scripts/brain.py" "$@"
