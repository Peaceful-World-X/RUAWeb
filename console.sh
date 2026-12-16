#!/usr/bin/env bash
# HTTP/WebSocket service launcher and per-port simulator socket manager.
set -euo pipefail
cd -P "$(dirname "$0")"
_host_env=".env.$(hostname -s 2>/dev/null || hostname)"
for _env_file in .env "$_host_env"; do
    if [[ -f $_env_file ]]; then
        set -a
        # shellcheck disable=SC1090
        source "$_env_file"
        set +a
    fi
done
source setup/docker/container.sh
export HOST=${HOST:-0.0.0.0}
follow=0
action=${1:-start}
shift || true
for arg in "$@"; do
    case "$arg" in
        -f|--logs) follow=1 ;;
        *)
            if [[ $arg =~ ^[0-9]+$ ]]; then
                export PORT=$arg
            else
                echo "Unknown argument: $arg" >&2
                exit 2
            fi
            ;;
    esac
done
export PORT=${PORT:-8621}
validate_port "$PORT"
box=${BOX:-ruaweb-dojo-$PORT}
url="http://127.0.0.1:$PORT"
logfile="runtime/$PORT.log"
mkdir -p runtime

health() {
    curl -fs --max-time 2 --noproxy '*' "$url/health"
}

print_urls() {
    echo "Local: http://127.0.0.1:$PORT"
    if [[ $HOST == 0.0.0.0 ]]; then
        local lip
        lip=$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src"){print $(i+1); exit}}' || true)
        if [[ -n $lip ]]; then
            echo "Host:  http://$lip:$PORT"
        fi
    else
        echo "Bind:  http://$HOST:$PORT"
    fi
    echo "Logs:  bash console.sh logs $PORT"
}

logs() {
    if [[ ! -f $logfile ]]; then
        echo "Log file not found: $logfile" >&2
        exit 1
    fi
    exec tail -n 60 -f "$logfile"
}

start_optional() {
    local choice=$1 launcher=$2
    if [[ $choice == 0 ]]; then return; fi
    if ! bash "$launcher" start; then
        echo "Could not start $launcher. Check its runtime and assets." >&2
        [[ $choice == auto ]]
    fi
}

start() {
    if health >/dev/null; then
        echo "Port $PORT is already in use. Leaving it unchanged."
        print_urls
        if (( follow )); then logs; fi
        return
    fi
    if [[ -z ${BOX:-} ]]; then bash scripts/dojo_container.sh start; fi
    start_optional "${ROBOTWIN:-auto}" scripts/twin.sh
    start_optional "${RUA_BENCHMARKS:-auto}" scripts/benchmarks.sh

    local standby=${RD_STANDBY:-auto} free
    if [[ $standby == auto ]]; then
        free=$(docker exec "$box" nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits | sed -n '1p')
        standby=0
        if [[ $free =~ ^[0-9]+$ ]] && (( free >= 26000 )); then standby=1; fi
    fi
    docker exec -d -w "$PWD" -e HOST="$HOST" -e PORT="$PORT" -e RD_STANDBY="$standby" \
        -e RD_FULL_CAPTURE="${RD_FULL_CAPTURE:-0}" -e RD_FULL_PLANNER="${RD_FULL_PLANNER:-0}" \
        -e RD_RUN="/tmp/rdw/$PORT" -e RD_CACHE="/tmp/rdw/$PORT/cache" \
        -e RD_AUDIT="${RD_AUDIT:-0}" "$box" bash -c \
        'exec bash scripts/run.sh -u app/service.py > "runtime/$PORT.log" 2>&1'
    for _ in {1..120}; do
        if health >/dev/null; then
            print_urls
            if (( follow )); then logs; fi
            return
        fi
        sleep .25
    done
    tail -n 12 "$logfile" >&2
    return 1
}

stop() {
    # An explicit BOX belongs to its operator. Never stop the whole container.
    if [[ -z ${BOX:-} ]]; then
        box=$(managed_container "ruaweb-dojo-$PORT" "$PWD")
    fi
    if [[ -n $box ]]; then
        docker exec -w "$PWD" -e PORT="$PORT" "$box" bash -ec '
            file="runtime/$PORT.pid"
            [[ -s $file ]] || exit 0
            pid=$(cat "$file")
            [[ $pid =~ ^[0-9]+$ ]]
            [[ -d /proc/$pid ]] || exit 0
            [[ $(readlink "/proc/$pid/cwd") == "$PWD" ]]
            grep -azFxq app/service.py "/proc/$pid/cmdline"
            grep -azFxq "PORT=$PORT" "/proc/$pid/environ"
            kill -TERM "$pid"
            for _ in {1..100}; do
                if ! kill -0 "$pid" 2>/dev/null; then exit 0; fi
                sleep .2
            done
            echo "Shutdown still in progress" >&2; exit 1'
    fi
    if health >/dev/null; then
        echo "Controller is still active. Check PORT and BOX before stopping." >&2
        return 1
    fi
    bash scripts/benchmarks.sh stop
    bash scripts/twin.sh stop
    if [[ -z ${BOX:-} ]]; then bash scripts/dojo_container.sh stop; fi
}

case "$action" in
    start) start ;;
    stop) stop ;;
    status) health; echo; print_urls ;;
    logs) logs ;;
    *) echo "Usage: bash console.sh start|stop|status|logs [PORT] [-f|--logs]" >&2; exit 2 ;;
esac
