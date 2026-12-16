#!/bin/bash
# The simulator interpreters are started on demand via local sockets.
set -eu
cd "$(dirname "$0")/.."
port="${PORT:-8621}"
[[ "$port" =~ ^[0-9]+$ ]] || exit 2
dir="runtime/bench-$port"
mkdir -p -m 700 "$dir"

names=$(python3 -c 'from adapters.base import BENCHMARKS; print(" ".join(BENCHMARKS))')
if [[ -n ${2:-} && " $names " != *" $2 "* ]]; then
    echo "Unknown benchmark: $2" >&2
    exit 2
fi
for name in $names; do
    if [[ -n "${2:-}" && "$name" != "$2" ]]; then continue; fi
    pidfile="$dir/$name.pid"
    socket="$dir/$name.sock"
    pid=$(cat "$pidfile" 2>/dev/null || true)
    running() {
        [[ "$pid" =~ ^[0-9]+$ ]] && [[ -r "/proc/$pid/cmdline" ]] &&
          [[ "$(tr '\0' ' ' < "/proc/$pid/cmdline")" == *"app/bench_server.py $name $port " ]]
    }
    case "${1:-start}" in
      start)
        if running; then continue; fi
        if [[ ! -x "runtime/$name/python" || ! -s "runtime/$name/tasks.json" ]]; then
            echo "$name: preview only (no local runtime)"
            continue
        fi
        nohup python3 -u app/bench_server.py "$name" "$port" </dev/null >>"$dir/$name.log" 2>&1 &
        pid=$!
        for _ in {1..50}; do
            if [[ -S "$socket" && "$(cat "$pidfile" 2>/dev/null || true)" == "$pid" ]]; then break; fi
            sleep .1
        done
        if ! running || [[ ! -S "$socket" ]]; then
            tail -10 "$dir/$name.log" >&2
            exit 1
        fi ;;
      stop)
        if running; then
            kill -TERM "$pid"
            for _ in {1..100}; do
                if ! running; then break; fi
                sleep .1
            done
            if running; then echo "Still shutting down $name" >&2; exit 1; fi
        fi ;;
      *) echo "Usage: bash scripts/benchmarks.sh start|stop" >&2; exit 2 ;;
    esac
done
