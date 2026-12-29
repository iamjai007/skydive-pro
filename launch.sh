#!/usr/bin/env zsh
# Launch Skydive Pro on macOS using the isolated .venv interpreter.
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -x "./.venv/bin/python" ]]; then
  echo ".venv not found. Run ./setup.sh first." >&2
  exit 1
fi

exec ./.venv/bin/python -m skydive_pro "$@"
