#!/bin/bash
# Fallback launcher — use this if double-clicking the .app doesn't work.
# Opens Terminal briefly, then the GUI window appears.

DIR="$(cd "$(dirname "$0")" && pwd)"
LOG="$HOME/InternetTester/logs/gui_launch.log"
mkdir -p "$(dirname "$LOG")"

# Remove macOS "downloaded from internet" lock on first run.
xattr -dr com.apple.quarantine "$DIR" 2>/dev/null || true

echo "=== command launch $(date) ===" >> "$LOG"

if ! PYTHON="$("$DIR/ensure_environment.sh" --gui" 2>>"$LOG")"; then
  osascript -e 'display alert "Internet Monitor setup failed" message "See ~/InternetTester/logs/setup.log for details." as critical' 2>/dev/null || true
  echo "Press Enter to close."
  read -r _
  exit 1
fi

exec "$PYTHON" "$DIR/internet_monitor_gui.py" 2>>"$LOG"
