#!/bin/bash
# Prepare Internet Monitor for local use on this Mac.
# Run from Terminal (Gatekeeper does not block scripts launched this way):
#   bash "/Users/grantcurell/Documents/code/Internet Tester/install_local.sh"

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$SCRIPT_DIR/Internet Monitor.app"
COMMAND="$SCRIPT_DIR/Open Internet Monitor.command"

echo "==> Syncing app bundle..."
bash "$SCRIPT_DIR/build_app.sh"

echo "==> Removing quarantine flags..."
xattr -dr com.apple.quarantine "$SCRIPT_DIR" 2>/dev/null || true

echo "==> Ad-hoc signing app..."
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

chmod +x "$COMMAND" "$SCRIPT_DIR/install_local.sh" 2>/dev/null || true

cat <<'EOF'

Done. macOS still requires a one-time manual approval for unsigned apps.

FIRST TIME ONLY — pick ONE:

  A) Finder: Right-click "Internet Monitor.app" → Open → click Open
  B) Or: System Settings → Privacy & Security → scroll down → Open Anyway

After that, double-clicking the app works normally.

If the .app still fights you, use the fallback launcher instead:
  Double-click "Open Internet Monitor.command"
  (or run: bash "Open Internet Monitor.command")

For sharing with others without this step, you need Apple Developer ID signing
and notarization (see README "Gatekeeper" section).
EOF
