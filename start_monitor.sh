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

terminate_pid() {
  local pid="$1"
  local attempt
  [[ -n "$pid" && "$pid" != "$$" ]] || return 0
  kill -TERM "$pid" 2>/dev/null || return 0
  for attempt in {1..10}; do
    if ! pid_is_alive "$pid"; then
      return 0
    fi
    sleep 0.2
  done
  kill -KILL "$pid" 2>/dev/null || true
}

process_args() {
  ps -p "$1" -o args= 2>/dev/null || true
}

is_monitor_process() {
  local args
  args="$(process_args "$1")"
  [[ "$args" == *"$MONITOR"* ]] || return 1
  [[ "$args" != *" -c "* ]] || return 1
  [[ "$args" != *"start_monitor.sh"* ]]
}

is_supervisor_process() {
  local args
  args="$(process_args "$1")"
  [[ "$args" == "/bin/bash $SCRIPT_DIR/start_monitor.sh start"* ]] ||
    [[ "$args" == "bash $SCRIPT_DIR/start_monitor.sh start"* ]]
}

first_monitor_pid() {
  local pid
  while IFS= read -r pid; do
    if [[ -n "$pid" && "$pid" != "$$" ]] && is_monitor_process "$pid"; then
      printf '%s\n' "$pid"
      return 0
    fi
  done < <(pgrep -f "$MONITOR" 2>/dev/null || true)
  return 1
}

kill_monitor_processes() {
  local pid
  while IFS= read -r pid; do
    [[ -z "$pid" || "$pid" == "$$" ]] && continue
    if is_monitor_process "$pid"; then
      terminate_pid "$pid"
    fi
  done < <(pgrep -f "$MONITOR" 2>/dev/null || true)
}

kill_supervisor_processes() {
  local pid
  while IFS= read -r pid; do
    [[ -z "$pid" || "$pid" == "$$" ]] && continue
    if is_supervisor_process "$pid"; then
      terminate_pid "$pid"
    fi
  done < <(pgrep -f "start_monitor.sh start" 2>/dev/null || true)
}

stop_monitor() {
  if [[ -f "$PID_FILE" ]]; then
    local pid
    pid="$(cat "$PID_FILE")"
    if pid_is_alive "$pid"; then
      runner_log "Stopping monitor (PID $pid)"
      terminate_pid "$pid"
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
    if existing_pid="$(first_monitor_pid)"; then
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
        caffeinate -i "$PYTHON" "$MONITOR" "$@" >> "$RUN_LOG" 2>/dev/null &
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
        terminate_pid "$sup"
      fi
      rm -f "$SUPERVISOR_PID_FILE"
    fi
    stop_monitor
    kill_supervisor_processes
    kill_monitor_processes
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
