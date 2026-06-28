#!/bin/bash
# Copy the latest scripts into Internet Monitor.app so double-click works on macOS.
# (macOS blocks apps from running scripts outside their own bundle.)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$SCRIPT_DIR/Internet Monitor.app"
RES="$APP/Contents/Resources"

if [[ ! -d "$APP" ]]; then
  echo "Cannot find Internet Monitor.app" >&2
  exit 1
fi

mkdir -p "$RES"

for file in internet_monitor.py internet_monitor_gui.py read_outages.py ensure_environment.sh start_monitor.sh requirements.txt; do
  cp "$SCRIPT_DIR/$file" "$RES/$file"
  chmod +x "$RES/$file" 2>/dev/null || true
done

# Launcher script — only runs files inside the app bundle (macOS security requirement).
cat > "$APP/Contents/MacOS/InternetMonitor" << 'LAUNCHER'
#!/bin/bash
LOG="$HOME/InternetTester/logs/gui_launch.log"
mkdir -p "$(dirname "$LOG")"

APP_BUNDLE="$(cd "$(dirname "$0")/../.." && pwd)"
RES="$APP_BUNDLE/Contents/Resources"
GUI="$RES/internet_monitor_gui.py"

{
  echo "=== launch $(date) ==="
  echo "RES=$RES"
} >> "$LOG"

if [[ ! -f "$GUI" ]]; then
  osascript -e 'display alert "Internet Monitor is broken" message "Missing files inside the app. Re-download from GitHub or run build_app.sh." as critical' 2>/dev/null || true
  exit 1
fi

cd "$RES" || exit 1

PYTHON=$("$RES/ensure_environment.sh" --gui 2>>"$LOG")
RC=$?
if [[ $RC -ne 0 || -z "$PYTHON" ]]; then
  osascript -e 'display alert "Internet Monitor setup failed" message "See ~/InternetTester/logs/gui_launch.log and setup.log for details." as critical' 2>/dev/null || true
  exit 1
fi

echo "Using $PYTHON" >> "$LOG"
exec "$PYTHON" "$GUI" 2>>"$LOG"
LAUNCHER

chmod +x "$APP/Contents/MacOS/InternetMonitor"

# Ad-hoc sign so macOS will launch the app bundle after the user approves it once.
if command -v codesign >/dev/null 2>&1; then
  codesign --force --deep --sign - "$APP"
  codesign --verify --deep --strict "$APP" 2>/dev/null || true
fi

# Downloaded copies get quarantine; strip it after every build.
xattr -dr com.apple.quarantine "$APP" 2>/dev/null || true

echo "Built Internet Monitor.app"
echo "First launch on this Mac: Right-click the app → Open → Open (one time only)."
