#!/usr/bin/env bash
# Run on the UNO Q after fast-forwarding the main checkout.
# Deploy only the committed Python app into the existing App Lab project.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
target="${1:-$HOME/ArduinoApps/suiz}"
if [[ $# -gt 1 || ! -d "$target/python" || -L "$target/python" ]] ||
   [[ ! -f "$target/app.yaml" && ! -f "$target/app.yml" ]]; then
    echo "Expected an existing suiz App Lab directory with a real python/ directory." >&2
    exit 1
fi
target="$(cd "$target" && pwd -P)"
if [[ "$(basename "$target")" != suiz || "$(git -C "$repo" branch --show-current)" != main ]]; then
    echo "Deploy the main checkout to the existing suiz app." >&2
    exit 1
fi
# App Lab can compile and upload its local sketch when starting the Python app.
# Refuse to touch the app if that sketch differs from the committed main sketch.
sketch="$target/sketch/sketch.ino"
if [[ ! -f "$sketch" ]]; then
    echo "Missing App Lab sketch.ino at $sketch; deployment cancelled." >&2
    exit 1
fi
if ! git -C "$repo" show HEAD:uno-q-app/sketch/sketch.ino | cmp -s - "$sketch"; then
    echo "App Lab sketch.ino differs from main HEAD; verify the MCU sketch before deploying." >&2
    exit 1
fi
command -v arduino-app-cli >/dev/null
parent="$(dirname "$target")"
stage="$(mktemp -d "$parent/.suiz-python-stage.XXXXXX")"
trap 'rm -rf -- "$stage"' EXIT

git -C "$repo" archive HEAD app uno-q-app/python/main.py | tar -x -C "$stage"

# Stop the previous process before replacing its importable Python code.
arduino-app-cli app stop user:suiz
backup="$(mktemp -d "$parent/.suiz-python-backup.XXXXXX")"
echo "Previous Python files will be retained in $backup."
for entry in app main.py; do
    if [[ -e "$target/python/$entry" || -L "$target/python/$entry" ]]; then
        mv "$target/python/$entry" "$backup/$entry"
    fi
done
mv "$stage/app" "$target/python/app"
mv "$stage/uno-q-app/python/main.py" "$target/python/main.py"

# App Lab owns the MCU sketch. The existing manifest and data directory stay in place.
arduino-app-cli app start user:suiz
echo "SuIz Python deployment started. Check App Lab logs and SQLite recordings."
