#!/bin/sh
# One-time setup for the plain-writing skill.
#
# Claude Code skills have no install lifecycle, so dependencies are set up
# explicitly, once, by the user. This creates .venv/ inside the skill
# directory, installs spaCy from requirements.txt, downloads the small
# English model, and smoke-tests the result. Nothing is installed into
# the system Python. Re-running is safe (idempotent).
set -eu
DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$DIR"

if ! command -v python3 >/dev/null 2>&1; then
    echo "error: python3 not found. Install Python 3.11 or newer first." >&2
    exit 1
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || {
    echo "error: Python 3.11 or newer is required (tomllib, spaCy)." >&2
    python3 --version >&2
    exit 1
}

if [ ! -x .venv/bin/python ]; then
    echo "==> Creating virtual environment in $DIR/.venv"
    python3 -m venv .venv
fi

echo "==> Installing spaCy (requirements.txt)"
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt

echo "==> Downloading the en_core_web_sm model"
.venv/bin/python -m spacy download en_core_web_sm

echo "==> Smoke test"
.venv/bin/python - <<'PY'
import spacy
nlp = spacy.load("en_core_web_sm")
doc = nlp("Open the file and save your work.")
tok = [t for t in doc if t.dep_ == "ROOT"][0]
print(f"    spaCy OK: root={tok.text!r} tag={tok.tag_} lemma={tok.lemma_!r}")
PY

echo "Setup complete. Run the checker with: scripts/check.sh FILE"
