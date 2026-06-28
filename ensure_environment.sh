#!/bin/bash
# Find or install everything needed to run the Internet Outage Monitor.
# Prints the path to a working Python on stdout (one line only).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MARKER="${HOME}/InternetTester/.python_bin"
REQUIREMENTS="$SCRIPT_DIR/requirements.txt"
SETUP_LOG="${HOME}/InternetTester/logs/setup.log"
MODE="gui"  # gui = needs tkinter; monitor = stdlib only

while [[ $# -gt 0 ]]; do
  case "$1" in
    --gui) MODE="gui"; shift ;;
    --monitor) MODE="monitor"; shift ;;
    *) shift ;;
  esac
done

mkdir -p "${HOME}/InternetTester/logs"

log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$*" >> "$SETUP_LOG"
}

alert() {
  local title="$1"
  local message="$2"
  osascript -e "display alert \"${title}\" message \"${message}\" as critical" 2>/dev/null || true
}

python_base_ok() {
  local py="$1"
  [[ -n "$py" && -x "$py" ]] || return 1
  "$py" -c "import sys; assert sys.version_info >= (3, 9)" 2>/dev/null
}

python_gui_ok() {
  local py="$1"
  python_base_ok "$py" || return 1
  "$py" -c "import tkinter" 2>/dev/null
}

python_ok() {
  if [[ "$MODE" == "gui" ]]; then
    python_gui_ok "$1"
  else
    python_base_ok "$1"
  fi
}

collect_candidates() {
  local py path tried="" candidates=""

  add_candidate() {
    local c="$1"
    [[ -n "$c" && -x "$c" ]] || return 0
    case " $tried " in
      *" $c "*) return 0 ;;
    esac
    tried="$tried $c"
    candidates="$candidates $c"
  }

  add_candidate "/usr/bin/python3"

  for py in /Library/Frameworks/Python.framework/Versions/*/bin/python3; do
    add_candidate "$py"
  done

  if command -v brew >/dev/null 2>&1; then
    for ver in 3.14 3.13 3.12 3.11; do
      path="$(brew --prefix "python@${ver}" 2>/dev/null)/bin/python3"
      add_candidate "$path"
    done
    path="$(brew --prefix 2>/dev/null)/bin/python3"
    add_candidate "$path"
  fi

  if command -v python3 >/dev/null 2>&1; then
    add_candidate "$(command -v python3)"
  fi

  for py in $candidates; do
    if python_ok "$py"; then
      echo "$py"
      return 0
    fi
    log "Candidate failed ($MODE): $py"
  done
  return 1
}

install_tk_support() {
  command -v brew >/dev/null 2>&1 || return 1
  log "Attempting to install tkinter support via Homebrew..."
  for pkg in python-tk@3.14 python-tk@3.13 python-tk@3.12 python-tk@3.11 python-tk; do
    if brew install "$pkg" >> "$SETUP_LOG" 2>&1; then
      log "Installed $pkg"
      return 0
    fi
  done
  return 1
}

install_pip_packages() {
  local py="$1"
  [[ -f "$REQUIREMENTS" ]] || return 0

  local has_packages=0
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%%#*}"
    line="$(echo "$line" | xargs 2>/dev/null || true)"
    [[ -n "$line" ]] && has_packages=1 && break
  done < "$REQUIREMENTS"

  [[ "$has_packages" -eq 1 ]] || return 0

  log "Installing pip packages from requirements.txt..."
  "$py" -m ensurepip --upgrade --user >> "$SETUP_LOG" 2>&1 || true
  if ! "$py" -m pip install --user --disable-pip-version-check -r "$REQUIREMENTS" >> "$SETUP_LOG" 2>&1; then
    log "pip install failed — see setup.log"
    return 1
  fi
  log "pip packages installed"
}

resolve_python() {
  local py

  if [[ -f "$MARKER" ]]; then
    py="$(tr -d '[:space:]' < "$MARKER")"
    if python_ok "$py"; then
      echo "$py"
      return 0
    fi
    log "Cached python invalid, re-resolving: $py"
  fi

  if py="$(collect_candidates)"; then
    echo "$py"
    return 0
  fi

  if [[ "$MODE" == "gui" ]]; then
    log "No GUI-capable Python found; trying Homebrew tk install..."
    install_tk_support || true
    if py="$(collect_candidates)"; then
      echo "$py"
      return 0
    fi
  fi

  return 1
}

main() {
  log "=== ensure_environment ($MODE) ==="
  local py
  if ! py="$(resolve_python)"; then
    log "FATAL: no suitable Python found"
    if [[ "$MODE" == "gui" ]]; then
      alert "Setup needed" "Internet Monitor could not find Python with GUI support.

Try this:
1. Open Terminal
2. Run: xcode-select --install
3. Double-click Internet Monitor again

Details: ~/InternetTester/logs/setup.log"
    else
      alert "Setup needed" "Internet Monitor could not find Python 3.9+.

Details: ~/InternetTester/logs/setup.log"
    fi
    exit 1
  fi

  log "Using Python: $py ($("$py" --version 2>&1))"
  install_pip_packages "$py" || true
  echo "$py" > "$MARKER"
  echo "$py"
}

main
