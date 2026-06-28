#!/bin/bash
# Start the internet monitor, keeping the Mac awake and restarting on crash.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MONITOR="$SCRIPT_DIR/internet_monitor.py"
LOG_DIR="${HOME}/InternetTester/logs"
PID_FILE="${LOG_DIR}/monitor.pid"
SUPERVISOR_PID_FILE="${LOG_DIR}/supervisor.pid"
RUN_LOG="${LOG_DIR}/monitor_runner.log"

mkdir -p "$LOG_DIR"

if [[ ! -f "$MONITOR" ]]; then
  echo "Cannot find internet_monitor.py at $MONITOR" >&2
  exit 1
fi

chmod +x "$MONITOR" "$SCRIPT_DIR/ensure_environment.sh" 2>/dev/null || true

PYTHON_CACHE="${HOME}/InternetTester/.python_bin"
if [[ -f "$PYTHON_CACHE" ]]; then
  PYTHON="$(tr -d '[:space:]' < "$PYTHON_CACHE")"
  if ! "$PYTHON" -c "import sys; assert sys.version_info >= (3, 9)" 2>/dev/null; then
    PYTHON=""
  fi
fi
if [[ -z "${PYTHON:-}" ]]; then
  PYTHON="$("$SCRIPT_DIR/ensure_environment.sh" --monitor)" || exit 1
fi

runner_log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$*" >> "$RUN_LOG"
}

pid_is_alive() {
  [[ -n "${1:-}" ]] && kill -0 "$1" 2>/dev/null
}

first_matching_pid() {
  local pattern="$1"
  local pid
  while IFS= read -r pid; do
    if [[ -n "$pid" && "$pid" != "$$" ]]; then
      printf '%s\n' "$pid"
      return 0
    fi
  done < <(pgrep -f "$pattern" 2>/dev/null || true)
  return 1
}

kill_matching() {
  local pattern="$1"
  local pid
  while IFS= read -r pid; do
    [[ -z "$pid" || "$pid" == "$$" ]] && continue
    kill -TERM "$pid" 2>/dev/null || true
  done < <(pgrep -f "$pattern" 2>/dev/null || true)
}

stop_monitor() {
  if [[ -f "$PID_FILE" ]]; then
    local pid
    pid="$(cat "$PID_FILE")"
    if pid_is_alive "$pid"; then
      runner_log "Stopping monitor (PID $pid)"
      kill -TERM "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
    fi
    rm -f "$PID_FILE"
  fi
}

case "${1:-start}" in
  start)
    shift
    if [[ -f "$SUPERVISOR_PID_FILE" ]] && pid_is_alive "$(cat "$SUPERVISOR_PID_FILE")"; then
      echo "Monitor already running (supervisor PID $(cat "$SUPERVISOR_PID_FILE"))"
      exit 0
    fi
    if [[ -f "$PID_FILE" ]] && pid_is_alive "$(cat "$PID_FILE")"; then
      echo "Monitor already running (PID $(cat "$PID_FILE"))"
      exit 0
    fi
    if existing_pid="$(first_matching_pid "$MONITOR")"; then
      echo "$existing_pid" > "$PID_FILE"
      echo "Monitor already running (PID $existing_pid)"
      exit 0
    fi
    rm -f "$PID_FILE" "$SUPERVISOR_PID_FILE"
    runner_log "Starting internet monitor (supervised loop)"
    # caffeinate -i prevents idle sleep so monitoring continues overnight
    (
      while true; do
        runner_log "Launching internet_monitor.py"
        caffeinate -i "$PYTHON" "$MONITOR" "$@" >> "$RUN_LOG" 2>&1 &
        child=$!
        echo "$child" > "$PID_FILE"
        wait "$child" || true
        runner_log "Monitor exited; restarting in 5 seconds"
        sleep 5
      done
    ) >> "$RUN_LOG" 2>&1 </dev/null &
    sup=$!
    echo "$sup" > "$SUPERVISOR_PID_FILE"
    disown "$sup" 2>/dev/null || true
    echo "Internet monitor started."
    echo "  Logs:    $LOG_DIR"
    echo "  Runner:  $RUN_LOG"
    echo "  Stop with: $0 stop"
    ;;
  stop)
    if [[ -f "$SUPERVISOR_PID_FILE" ]]; then
      sup="$(cat "$SUPERVISOR_PID_FILE")"
      if pid_is_alive "$sup"; then
        kill -TERM "$sup" 2>/dev/null || true
      fi
      rm -f "$SUPERVISOR_PID_FILE"
    fi
    stop_monitor
    kill_matching "$SCRIPT_DIR/start_monitor.sh start"
    kill_matching "caffeinate -i .*${MONITOR}"
    kill_matching "$MONITOR"
    rm -f "$PID_FILE" "$SUPERVISOR_PID_FILE"
    runner_log "Monitor stopped by user"
    echo "Monitor stopped."
    ;;
  status)
    if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
      echo "Monitor running (PID $(cat "$PID_FILE"))"
      echo "Logs: $LOG_DIR"
    else
      echo "Monitor not running."
      exit 1
    fi
    ;;
  *)
    echo "Usage: $0 {start|stop|status} [monitor.py options...]" >&2
    exit 1
    ;;
esac
