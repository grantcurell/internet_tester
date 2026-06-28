#!/bin/bash
# Install the monitor as a LaunchAgent (starts at login, restarts on crash).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLIST_SRC="$SCRIPT_DIR/com.grantcurell.internet-monitor.plist"
PLIST_DEST="${HOME}/Library/LaunchAgents/com.grantcurell.internet-monitor.plist"
LABEL="com.grantcurell.internet-monitor"

mkdir -p "${HOME}/InternetTester/logs"
mkdir -p "${HOME}/Library/LaunchAgents"

sed \
  -e "s|REPLACE_WITH_SCRIPT_DIR|${SCRIPT_DIR}|g" \
  -e "s|REPLACE_WITH_HOME|${HOME}|g" \
  "$PLIST_SRC" > "$PLIST_DEST"

chmod +x "${SCRIPT_DIR}/start_monitor.sh"
chmod +x "${SCRIPT_DIR}/internet_monitor.py"
chmod +x "${SCRIPT_DIR}/ensure_environment.sh"

# Make sure Python (and any pip packages) are ready before registering the service.
"${SCRIPT_DIR}/ensure_environment.sh" --monitor >> "${HOME}/InternetTester/logs/setup.log" 2>&1 || true

launchctl bootout "gui/$(id -u)/${LABEL}" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST_DEST"
launchctl enable "gui/$(id -u)/${LABEL}"
launchctl kickstart -k "gui/$(id -u)/${LABEL}"

echo "Installed LaunchAgent: $PLIST_DEST"
echo "Logs: ${HOME}/InternetTester/logs/"
echo ""
echo "Commands:"
echo "  launchctl kickstart -k gui/$(id -u)/${LABEL}   # restart"
echo "  launchctl bootout gui/$(id -u)/${LABEL}       # uninstall"
echo "  ${SCRIPT_DIR}/start_monitor.sh stop           # stop supervised process"
