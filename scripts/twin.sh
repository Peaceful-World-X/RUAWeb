#!/usr/bin/env bash
# A SAPIEN worker uses a private Unix socket. No TCP listener or Docker socket.
set -euo pipefail
cd -P "$(dirname "$0")/.."
source setup/docker/container.sh
root=$PWD
port=${PORT:-8621}
validate_port "$port"
name="ruaweb-twin-$port"
run="$root/runtime/twin-$port"
image=${ROBOTWIN_IMAGE:-ruaweb/robotwin:bf44be5}
action=${1:-start}

case $action in
    start|stop)
        id=$(managed_container "$name" "$root" "$run")
        if [[ $action == stop ]]; then
            if [[ -n $id ]]; then
                docker stop -t 5 "$id" >/dev/null
                if [[ -S $run/worker.sock ]]; then unlink "$run/worker.sock"; fi
            fi
            exit 0
        fi
        if [[ -n $id ]]; then
            [[ $(docker inspect -f '{{.State.Running}}' "$id") == true && -S $run/worker.sock ]]
            exit
        fi
        ;;
    python|check) ;;
    *) echo "Usage: bash scripts/twin.sh start|stop|check|python [python args...]" >&2; exit 2 ;;
esac

repo=$root/benchmarks/RoboTwin
assets=$root/assets/RoboTwin
# Legacy ROBOTWIN_ROOT selects data only. Always load the pinned environment.
if [[ -n ${ROBOTWIN_ROOT:-} ]]; then assets=$ROBOTWIN_ROOT/assets; fi
if [[ ! -d $assets && -z ${ROBOTWIN_ROOT:-} ]]; then assets=$repo/assets; fi
assets=${ROBOTWIN_ASSETS:-$assets}
if [[ ! -f $repo/envs/_base_task.py || ! -f $repo/task_config/demo_clean.yml ||
      ! -f $assets/embodiments/aloha-agilex/config.yml || ! -d $assets/objects ]]; then
    echo 'Initialize benchmarks/RoboTwin and link the extracted RoboTwin assets first.' >&2
    exit 1
fi
assets=$(realpath -e "$assets")

if [[ $action == python ]]; then
    # Upstream uses relative paths. Give a host interpreter its own working
    # directory without adding files or links to the pinned submodule.
    shift
    python=$(command -v "${ROBOTWIN_PYTHON:-python3}")
    if [[ $python != /* ]]; then python="$root/$python"; fi
    native=$run/native
    umask 077
    mkdir -p "$native" "$run/cache"
    for item in envs task_config description script assets; do
        path=$repo/$item
        if [[ $item == assets ]]; then path=$assets; fi
        link=$native/$item
        if [[ ! -L $link ]]; then
            ln -sT "$path" "$link"
        elif [[ $(readlink "$link") != "$path" ]]; then
            ln -sfnT "$path" "$link"
        fi
    done
    cd "$native"
    export PYTHONPATH="$root:$native:$root/app" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
    export XDG_CACHE_HOME="$run/cache" MPLCONFIGDIR="$run/cache/matplotlib"
    export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
    exec "$python" "$@"
fi

args=(
    --rm "--pull=never" --init --network none --read-only --user "$(id -u):$(id -g)"
    --tmpfs "/tmp:rw,exec,size=4g" --shm-size 2g
    --mount "type=bind,src=$repo,dst=/twin,readonly"
    --mount "type=bind,src=$assets,dst=/twin/assets,readonly"
    --mount "type=bind,src=$root/adapters,dst=/rua/adapters,readonly"
    --mount "type=bind,src=$root/app,dst=/rua/app,readonly"
    --mount "type=bind,src=$root/RoboSim,dst=/rua/RoboSim,readonly"
    --mount "type=bind,src=$root/tests,dst=/rua/tests,readonly"
    -w /twin -e "HOME=/tmp" -e "USER=ruaweb" -e "XDG_CACHE_HOME=/tmp/cache"
    -e "PYTHONDONTWRITEBYTECODE=1" -e "PYTHONNOUSERSITE=1" -e "PYTHONPATH=/rua:/twin:/rua/app"
    -e "NVIDIA_DRIVER_CAPABILITIES=compute,utility,graphics"
    -e "VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json"
    -e "OMP_NUM_THREADS=1" -e "OPENBLAS_NUM_THREADS=1"
    --entrypoint "${ROBOTWIN_PYTHON:-python}"
)
if [[ $action == check ]]; then
    exec docker run "${args[@]}" -e "NVIDIA_VISIBLE_DEVICES=void" \
        --mount "type=bind,src=$root/setup/docker/check.py,dst=/rua/check.py,readonly" \
        "$image" /rua/check.py twin
fi

mkdir -p "$run"
chmod 700 "$run"
if [[ -S $run/worker.sock ]]; then
    echo "Refusing to replace an existing socket at $run/worker.sock" >&2
    exit 1
fi
id=$(docker run "${args[@]}" -d --name "$name" --label "org.ruaweb.checkout=$root" \
    --log-opt max-size=10m --log-opt max-file=2 --gpus "device=${ROBOTWIN_GPU:-0}" \
    --mount "type=bind,src=$run,dst=/run/rua" \
    "$image" -u /rua/app/twin_server.py)
for _ in {1..80}; do
    if [[ -S $run/worker.sock ]]; then exit 0; fi
    sleep .15
done
echo "Timed out waiting for $run/worker.sock" >&2
docker logs --tail 12 "$id" >&2 || true
docker stop -t 5 "$id" >/dev/null || true
exit 1
