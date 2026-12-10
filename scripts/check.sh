#!/bin/sh
# Run the checker with the skill's own virtualenv when it exists
# (created by scripts/setup.sh), otherwise with the system python3
# (stdlib fallback mode). Exit status is the checker's status.
set -u
DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
if [ -x "$DIR/.venv/bin/python" ]; then
    exec "$DIR/.venv/bin/python" "$DIR/scripts/check.py" "$@"
else
    exec python3 "$DIR/scripts/check.py" "$@"
fi
