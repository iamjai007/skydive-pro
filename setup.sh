#!/usr/bin/env zsh
# Reproducible macOS setup script for Skydive Pro.
# NOTE: Marked UNTESTED on the Windows build host. Verify on Apple silicon macOS 14+ first.
set -euo pipefail
cd "$(dirname "$0")"

if command -v brew >/dev/null 2>&1 && brew --prefix python@3.12 >/dev/null 2>&1; then
  PY="$(brew --prefix python@3.12)/bin/python3.12"
elif command -v python3.12 >/dev/null 2>&1; then
  PY="$(command -v python3.12)"
else
  echo "Install Python 3.12 first (e.g. brew install python@3.12 or python.org official installer)." >&2
  exit 1
fi

"$PY" -m venv .venv
./.venv/bin/python -m pip install setuptools -r requirements.txt
./.venv/bin/python -m pip install "sounddevice>=0.4.6" "websockets>=13.0"
./.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
./.venv/bin/python -m pip check
echo "Setup complete! Launch with: ./launch.sh"
