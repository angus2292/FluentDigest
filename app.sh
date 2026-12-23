#!/usr/bin/env bash
# Start and stop the whole app: the local speech-to-text server on this Mac (when
# LOCAL_STT=1 in .env) and the Docker Compose services (Postgres, API, web).
#
#   ./app.sh start      start everything (builds images if the code changed)
#   ./app.sh stop       stop everything
#   ./app.sh restart    stop, then start
#   ./app.sh status     show what is running
#   ./app.sh logs [stt|backend|web|db]    follow logs (default: all Docker services)
#   ./app.sh export-recordings DIR        copy saved answer recordings out of Docker
#
# The speech-to-text server runs on the Mac rather than in Docker because only the Mac
# can use the Apple GPU. Its first start downloads the model (about 3.4 GB).
set -euo pipefail
cd "$(dirname "$0")"

RUN_DIR=.run
STT_PID="$RUN_DIR/stt.pid"
STT_LOG="$RUN_DIR/stt.log"
STT_VENV=stt/.venv

[ -f .env ] || cp .env.example .env

# Read one setting from .env without sourcing it (values may contain shell characters).
setting() {
  local value
  value=$(grep -E "^$1=" .env | tail -1 | cut -d= -f2- || true)
  echo "${value:-$2}"
}

LOCAL_STT=$(setting LOCAL_STT 0)
STT_PORT=$(setting LOCAL_STT_PORT 8790)
STT_MODEL=$(setting STT_MODEL Qwen/Qwen3-ASR-1.7B)
WEB_PORT=$(setting WEB_PORT 8080)

stt_running() {
  [ -f "$STT_PID" ] && kill -0 "$(cat "$STT_PID")" 2>/dev/null
}

stt_healthy() {
  curl -fsS "http://127.0.0.1:$STT_PORT/health" >/dev/null 2>&1
}

install_stt() {
  if [ ! -x "$STT_VENV/bin/mlx-qwen3-asr" ]; then
    echo "Installing the speech-to-text server into ${STT_VENV}…"
    uv venv "$STT_VENV" --python 3.12 -q
    uv pip install --python "$STT_VENV/bin/python" -q "mlx-qwen3-asr[serve]==0.4.4"
  fi
  # Browsers record webm or mp4, which the server decodes with ffmpeg.
  command -v ffmpeg >/dev/null || { echo "ffmpeg is missing: brew install ffmpeg" >&2; exit 1; }
}

start_stt() {
  if stt_running; then
    echo "Speech-to-text server already running (pid $(cat "$STT_PID"))."
    return
  fi
  install_stt
  mkdir -p "$RUN_DIR"
  echo "Starting the speech-to-text server ($STT_MODEL) on port ${STT_PORT}…"
  # The key goes through the environment so it does not show up in `ps`.
  # Docker Desktop forwards host.docker.internal to 127.0.0.1, so the server stays off the network.
  MLX_ASR_API_KEY=$(setting STT_API_KEY "") nohup "$STT_VENV/bin/mlx-qwen3-asr" serve \
    --host 127.0.0.1 --port "$STT_PORT" --model "$STT_MODEL" >>"$STT_LOG" 2>&1 &
  echo $! >"$STT_PID"
  # The first start downloads and loads the model, which can take several minutes.
  for _ in $(seq 1 600); do
    if stt_healthy; then
      echo "Speech-to-text server is ready."
      return
    fi
    if ! stt_running; then
      echo "The speech-to-text server exited. Last log lines:" >&2
      tail -20 "$STT_LOG" >&2
      rm -f "$STT_PID"
      exit 1
    fi
    sleep 1
  done
  echo "The speech-to-text server did not become ready in 10 minutes; see $STT_LOG" >&2
  exit 1
}

stop_stt() {
  if stt_running; then
    local pid
    pid=$(cat "$STT_PID")
    echo "Stopping the speech-to-text server (pid $pid)…"
    kill "$pid"
    for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
    kill -0 "$pid" 2>/dev/null && kill -9 "$pid"
  fi
  rm -f "$STT_PID"
}

start() {
  [ "$LOCAL_STT" = 1 ] && start_stt
  echo "Starting the Docker services…"
  docker compose up -d --build
  echo "The app is at http://localhost:$WEB_PORT"
}

stop() {
  echo "Stopping the Docker services…"
  docker compose down
  # Stopped even when LOCAL_STT was turned off after it was started.
  stop_stt
}

status() {
  if stt_running; then
    if stt_healthy; then
      echo "Speech-to-text: running and ready (pid $(cat "$STT_PID"), port $STT_PORT)"
    else
      echo "Speech-to-text: running, still loading (pid $(cat "$STT_PID"))"
    fi
  else
    echo "Speech-to-text: stopped$([ "$LOCAL_STT" = 1 ] || echo " (LOCAL_STT=0, using $(setting STT_BASE_URL ''))")"
  fi
  docker compose ps
}

case "${1:-}" in
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) status ;;
  logs)
    if [ "${2:-}" = stt ]; then tail -f "$STT_LOG"; else docker compose logs -f ${2:+"$2"}; fi
    ;;
  export-recordings)
    [ -n "${2:-}" ] || { echo "usage: $0 export-recordings DIR" >&2; exit 1; }
    mkdir -p "$2"
    docker compose cp backend:/data/audio/. "$2"
    echo "Recordings copied to $2, one folder per session. Add a .txt of what was said next"
    echo "to each one you want to use with backend/scripts/compare_stt.py."
    ;;
  *)
    sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'
    exit 1
    ;;
esac
