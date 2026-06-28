#!/bin/bash
# Start the internet monitor, keeping the Mac awake and restarting on crash.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MONITOR="$SCRIPT_DIR/internet_monitor.py"
LOG_DIR="${HOME}/InternetTester/logs"
PID_FILE="${LOG_DIR}/monitor.pid"
RUN_LOG="${LOG_DIR}/monitor_runner.log"

mkdir -p "$LOG_DIR"

if [[ ! -f "$MONITOR" ]]; then
  echo "Cannot find internet_monitor.py at $MONITOR" >&2
  exit 1
fi

chmod +x "$MONITOR" "$SCRIPT_DIR/ensure_environment.sh" 2>/dev/null || true

PYTHON="$("$SCRIPT_DIR/ensure_environment.sh" --monitor)" || exit 1

runner_log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$*" >> "$RUN_LOG"
}

stop_monitor() {
  if [[ -f "$PID_FILE" ]]; then
    local pid
    pid="$(cat "$PID_FILE")"
    if kill -0 "$pid" 2>/dev/null; then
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
    if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
      echo "Monitor already running (PID $(cat "$PID_FILE"))"
      exit 0
    fi
    runner_log "Starting internet monitor (supervised loop)"
    # caffeinate -i prevents idle sleep so monitoring continues overnight
    (
      while true; do
        runner_log "Launching internet_monitor.py"
        caffeinate -i "$PYTHON" "$MONITOR" "$@" &
        child=$!
        echo "$child" > "$PID_FILE"
        wait "$child" || true
        runner_log "Monitor exited; restarting in 5 seconds"
        sleep 5
      done
    ) &
    echo $! > "${LOG_DIR}/supervisor.pid"
    echo "Internet monitor started."
    echo "  Logs:    $LOG_DIR"
    echo "  Runner:  $RUN_LOG"
    echo "  Stop with: $0 stop"
    ;;
  stop)
    if [[ -f "${LOG_DIR}/supervisor.pid" ]]; then
      sup="$(cat "${LOG_DIR}/supervisor.pid")"
      if kill -0 "$sup" 2>/dev/null; then
        kill -TERM "$sup" 2>/dev/null || true
      fi
      rm -f "${LOG_DIR}/supervisor.pid"
    fi
    stop_monitor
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
