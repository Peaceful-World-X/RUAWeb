#!/usr/bin/env bash
# Run both LIBERO workers on a loopback port without starting Isaac Sim.
set -euo pipefail
cd "$(dirname "$0")/.."
export HOST="${HOST:-0.0.0.0}"
export PORT="${PORT:-8638}"
if [[ ! "$PORT" =~ ^[1-9][0-9]{3,4}$ ]] || (( PORT < 1024 || PORT > 65535 || PORT == 8621 )); then
    echo 'Choose a free port from 1024 to 65535, excluding the main console port 8621' >&2
    exit 2
fi
unset PYTHONHOME PYTHONPATH
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
export PATH="$PWD/runtime/libero-build/env311/bin:$PATH"
pidfile="runtime/$PORT.pid"
log="runtime/$PORT.log"
url="http://127.0.0.1:$PORT"

running() {
    [[ -f "$pidfile" ]] || return 1
    pid=$(cat "$pidfile" 2>/dev/null) || return 1
    [[ "$pid" =~ ^[0-9]+$ && -r "/proc/$pid/cmdline" ]] &&
        [[ "$(readlink "/proc/$pid/cwd")" == "$PWD" ]] &&
        grep -azFxq "app/service.py" "/proc/$pid/cmdline" &&
        grep -azFxq "PORT=$PORT" "/proc/$pid/environ" &&
        grep -azFxq 'RUA_BENCH_ONLY=1' "/proc/$pid/environ"
}

reachable() {
    curl --noproxy '*' --silent --max-time 2 "$@" "$url/health" >/dev/null
}

case "${1:-start}" in
    start)
        if running && reachable --fail; then echo "$url"; exit 0; fi
        if running || reachable; then echo "Port $PORT is in use" >&2; exit 1; fi
        for name in libero liberopro; do
            if [[ ! -x runtime/libero-build/env311/bin/python || ! -x runtime/$name/python ||
                  ! -s runtime/$name/tasks.json || ! -s runtime/$name/scenes.json ]]; then
                echo "Run bash setup/setup_libero.sh first" >&2
                exit 1
            fi
        done
        for name in libero liberopro; do bash scripts/benchmarks.sh start "$name"; done
        nohup env HOST="$HOST" RUA_BENCH_ONLY=1 runtime/libero/python -u app/service.py </dev/null >>"$log" 2>&1 &
        child=$!
        for _ in {1..60}; do
            if ! kill -0 "$child" 2>/dev/null; then break; fi
            if running && [[ "$pid" == "$child" ]] && reachable --fail; then
                echo "$url"
                exit 0
            fi
            sleep .25
        done
        tail -12 "$log" >&2
        exit 1
        ;;
    stop)
        if running; then
            kill -TERM "$pid"
            for _ in {1..60}; do
                if ! running; then break; fi
                sleep .25
            done
            if running; then echo 'Service still running' >&2; exit 1; fi
        elif reachable; then
            echo 'This server belongs to another launcher' >&2
            exit 1
        fi
        for name in libero liberopro; do bash scripts/benchmarks.sh stop "$name"; done
        ;;
    *)
        echo "Usage: bash scripts/libero_web.sh start|stop" >&2
        exit 2
        ;;
esac
