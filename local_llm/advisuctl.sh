#!/bin/bash
# Local adviSU runtime on macOS, managed by user-level launchd agents.
#
#   local_llm/advisuctl.sh install   write the four agents to ~/Library/LaunchAgents and start them
#   local_llm/advisuctl.sh start|stop|restart [service]
#   local_llm/advisuctl.sh status
#   local_llm/advisuctl.sh logs [service]       (tail -f)
#   local_llm/advisuctl.sh uninstall
#
# Services: mongo (MongoDB 7, 127.0.0.1:27017), llm (MLX Llama, 127.0.0.1:8081),
#           api (FastAPI, 127.0.0.1:8000), web (production build, http://127.0.0.1:5173).
# Agents run while the user is logged in and restart on failure; they survive Claude Code or the
# terminal closing. Paths can be overridden with ADVISU_REPO / ADVISU_RUNTIME / ADVISU_MODEL.
set -euo pipefail

REPO="${ADVISU_REPO:-$(cd "$(dirname "$0")/.." && pwd)}"
RUNTIME="${ADVISU_RUNTIME:-$HOME/advisu-runtime}"
MODEL="${ADVISU_MODEL:-$HOME/models/Llama-3.1-8B-Instruct-mlx-3bit}"
MLX_PY="${ADVISU_MLX_PYTHON:-$HOME/models/.mlx-venv/bin/python}"
MONGOD="${ADVISU_MONGOD:-/opt/homebrew/opt/mongodb-community@7.0/bin/mongod}"
AGENTS="$HOME/Library/LaunchAgents"
LOGS="$RUNTIME/logs"
SERVICES=(mongo llm api web)
PATH_ENV="/opt/homebrew/opt/node@20/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"

label() { echo "com.advisu.$1"; }
plist() { echo "$AGENTS/$(label "$1").plist"; }

command_for() {
  case "$1" in
    mongo) echo "exec '$MONGOD' --dbpath '$RUNTIME/mongo-data' --bind_ip 127.0.0.1 --port 27017 --wiredTigerCacheSizeGB 0.25" ;;
    llm)   echo "exec '$MLX_PY' '$REPO/local_llm/mlx_server.py' --model-path '$MODEL' --port 8081" ;;
    api)   echo "cd '$REPO/server' && exec ../.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000" ;;
    web)   echo "cd '$REPO/frontend' && exec npm run preview -- --host 127.0.0.1 --port 5173 --strictPort" ;;
  esac
}

write_plist() {
  local svc=$1
  cat > "$(plist "$svc")" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$(label "$svc")</string>
  <key>ProgramArguments</key>
  <array><string>/bin/zsh</string><string>-c</string><string>$(command_for "$svc")</string></array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>$PATH_ENV</string>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>$LOGS/$svc.log</string>
  <key>StandardErrorPath</key><string>$LOGS/$svc.log</string>
</dict>
</plist>
EOF
}

select_services() { if [ $# -gt 0 ]; then echo "$@"; else echo "${SERVICES[@]}"; fi; }

start() { for s in $(select_services "$@"); do launchctl bootstrap "gui/$(id -u)" "$(plist "$s")" 2>/dev/null || launchctl kickstart "gui/$(id -u)/$(label "$s")"; done; }
stop()  { for s in $(select_services "$@"); do launchctl bootout "gui/$(id -u)/$(label "$s")" 2>/dev/null || true; done; }

case "${1:-status}" in
  install)
    mkdir -p "$AGENTS" "$LOGS" "$RUNTIME/mongo-data"
    for s in "${SERVICES[@]}"; do write_plist "$s"; done
    stop; start
    ;;
  write)
    mkdir -p "$AGENTS" "$LOGS" "$RUNTIME/mongo-data"
    for s in "${SERVICES[@]}"; do write_plist "$s"; done
    ;;
  start) shift; start "$@" ;;
  stop) shift; stop "$@" ;;
  restart) shift; stop "$@"; sleep 2; start "$@" ;;
  status)
    for s in "${SERVICES[@]}"; do
      pid=$(launchctl list | awk -v l="$(label "$s")" '$3==l {print $1}')
      printf "%-6s %s\n" "$s" "${pid:-not loaded}"
    done
    printf "web    %s\n" "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:5173/ || true)"
    printf "api    %s\n" "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/models || true)"
    printf "llm    %s\n" "$(curl -s http://127.0.0.1:8081/health || echo down)"
    ;;
  logs) shift; tail -n 50 -f "$LOGS/${1:-api}.log" ;;
  uninstall) stop; for s in "${SERVICES[@]}"; do rm -f "$(plist "$s")"; done ;;
  *) sed -n 2,14p "$0"; exit 2 ;;
esac
