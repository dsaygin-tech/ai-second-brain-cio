#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export BRAIN_COMMAND="install.sh"
exec python3 -B "$root/scripts/manage.py" install "$@"
