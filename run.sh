#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
RUN_DIR="$ROOT_DIR/.run"
LOG_DIR="$RUN_DIR/logs"
PID_BACKEND="$RUN_DIR/backend.pid"
PID_FRONTEND="$RUN_DIR/frontend.pid"

BACKEND_HOST="${BACKEND_HOST:-0.0.0.0}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_HOST="${FRONTEND_HOST:-0.0.0.0}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"

mkdir -p "$LOG_DIR"

port_in_use() {
  local port="$1"
  ss -ltn "( sport = :$port )" 2>/dev/null | rg -q ":$port\\b"
}

pids_on_port() {
  local port="$1"
  ss -ltnp "( sport = :$port )" 2>/dev/null \
    | rg -o "pid=[0-9]+" \
    | cut -d= -f2 \
    | sort -u
}

free_port() {
  local port="$1"
  local name="$2"
  local pids=()

  mapfile -t pids < <(pids_on_port "$port")
  if [[ "${#pids[@]}" -eq 0 ]]; then
    return 0
  fi

  echo "$name port $port is occupied, stopping process(es): ${pids[*]}"
  local pid
  for pid in "${pids[@]}"; do
    kill "$pid" 2>/dev/null || true
  done

  sleep 1
  for pid in "${pids[@]}"; do
    if kill -0 "$pid" 2>/dev/null; then
      kill -9 "$pid" 2>/dev/null || true
    fi
  done

  if port_in_use "$port"; then
    echo "failed to release $name port $port"
    return 1
  fi
  echo "$name port $port released"
}

get_lan_ip() {
  local ip
  ip="$(hostname -I 2>/dev/null | awk '{print $1}')"
  if [[ -n "${ip:-}" ]]; then
    echo "$ip"
  else
    echo "127.0.0.1"
  fi
}

is_running() {
  local pid_file="$1"
  if [[ ! -f "$pid_file" ]]; then
    return 1
  fi
  local pid
  pid="$(cat "$pid_file" 2>/dev/null || true)"
  if [[ -z "${pid:-}" ]]; then
    return 1
  fi
  if kill -0 "$pid" 2>/dev/null; then
    return 0
  fi
  return 1
}

start_backend() {
  if is_running "$PID_BACKEND"; then
    echo "backend already running (pid=$(cat "$PID_BACKEND"))"
    return
  fi

  if [[ ! -d "$BACKEND_DIR/venv" ]]; then
    python3 -m venv "$BACKEND_DIR/venv"
  fi

  if port_in_use "$BACKEND_PORT"; then
    echo "backend port $BACKEND_PORT is already in use; stop conflicting process first"
    return 1
  fi

  # shellcheck disable=SC1091
  source "$BACKEND_DIR/venv/bin/activate"
  pip -q install -r "$BACKEND_DIR/requirements.txt"

  nohup uvicorn app.main:app \
    --app-dir "$BACKEND_DIR" \
    --host "$BACKEND_HOST" \
    --port "$BACKEND_PORT" \
    >"$LOG_DIR/backend.log" 2>&1 &
  echo $! > "$PID_BACKEND"
  echo "backend started: http://$(get_lan_ip):$BACKEND_PORT (pid=$(cat "$PID_BACKEND"))"
}

start_frontend() {
  if is_running "$PID_FRONTEND"; then
    echo "frontend already running (pid=$(cat "$PID_FRONTEND"))"
    return
  fi

  if [[ ! -d "$FRONTEND_DIR/node_modules" ]]; then
    (cd "$FRONTEND_DIR" && npm install)
  fi

  free_port "$FRONTEND_PORT" "frontend"

  local lan_ip
  lan_ip="$(get_lan_ip)"
  local frontend_cmd
  if [[ -n "${VITE_API_BASE_URL:-}" ]]; then
    frontend_cmd="cd '$FRONTEND_DIR' && BACKEND_PORT='$BACKEND_PORT' VITE_API_BASE_URL='$VITE_API_BASE_URL' npm run dev -- --host '$FRONTEND_HOST' --port '$FRONTEND_PORT' --strictPort"
  else
    # Default to same-origin /api and let Vite proxy forward to backend.
    frontend_cmd="cd '$FRONTEND_DIR' && BACKEND_PORT='$BACKEND_PORT' npm run dev -- --host '$FRONTEND_HOST' --port '$FRONTEND_PORT' --strictPort"
  fi

  nohup bash -lc "$frontend_cmd" \
    >"$LOG_DIR/frontend.log" 2>&1 &
  echo $! > "$PID_FRONTEND"
  echo "frontend started: http://$lan_ip:$FRONTEND_PORT (pid=$(cat "$PID_FRONTEND"))"
  if [[ -n "${VITE_API_BASE_URL:-}" ]]; then
    echo "frontend API base override: $VITE_API_BASE_URL"
  else
    echo "frontend API base: /api (proxied by Vite to 127.0.0.1:$BACKEND_PORT)"
  fi
}

stop_one() {
  local name="$1"
  local pid_file="$2"
  if ! is_running "$pid_file"; then
    rm -f "$pid_file"
    echo "$name not running"
    return
  fi

  local pid
  pid="$(cat "$pid_file")"
  kill "$pid" 2>/dev/null || true
  sleep 1
  if kill -0 "$pid" 2>/dev/null; then
    kill -9 "$pid" 2>/dev/null || true
  fi
  rm -f "$pid_file"
  echo "$name stopped"
}

status_one() {
  local name="$1"
  local pid_file="$2"
  if is_running "$pid_file"; then
    echo "$name: running (pid=$(cat "$pid_file"))"
  else
    echo "$name: stopped"
  fi
}

show_logs() {
  echo "==== backend.log ===="
  tail -n 40 "$LOG_DIR/backend.log" 2>/dev/null || true
  echo
  echo "==== frontend.log ===="
  tail -n 40 "$LOG_DIR/frontend.log" 2>/dev/null || true
}

start_all() {
  start_backend
  start_frontend
}

stop_all() {
  stop_one "frontend" "$PID_FRONTEND"
  stop_one "backend" "$PID_BACKEND"
}

status_all() {
  status_one "backend" "$PID_BACKEND"
  status_one "frontend" "$PID_FRONTEND"
  echo "logs: $LOG_DIR"
}

usage() {
  cat <<EOF
Usage: $0 [start|stop|restart|status|logs]

Defaults to 'start' when no argument is provided.
EOF
}

cmd="${1:-start}"
case "$cmd" in
  start)
    start_all
    ;;
  stop)
    stop_all
    ;;
  restart)
    stop_all
    start_all
    ;;
  status)
    status_all
    ;;
  logs)
    show_logs
    ;;
  *)
    usage
    exit 1
    ;;
esac
