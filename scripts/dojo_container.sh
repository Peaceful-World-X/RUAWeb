#!/usr/bin/env bash
# Own only the SDK container. console.sh manages the HTTP process inside it.
set -euo pipefail
cd -P "$(dirname "$0")/.."
source setup/docker/container.sh
root=$PWD
port=${PORT:-8621}
validate_port "$port"
name="ruaweb-dojo-$port"
image=${DOJO_IMAGE:-ruaweb/robodojo:fbfbbcb}
action=${1:-start}

case $action in
    start|stop)
        id=$(managed_container "$name" "$root")
        if [[ $action == stop ]]; then
            if [[ -n $id ]]; then docker stop -t 10 "$id" >/dev/null; fi
            exit 0
        fi
        if [[ -n $id ]]; then
            [[ $(docker inspect -f '{{.State.Running}}' "$id") == true ]]
            exit
        fi
        ;;
    check) ;;
    *) echo "Usage: bash scripts/dojo_container.sh start|stop|check" >&2; exit 2 ;;
esac

native=$root/benchmarks/RoboDojo
if [[ ! -f $native/XPolicyLab/client_server/ws/model_client.py ]]; then
    echo 'Initialize benchmarks/RoboDojo and its submodules first.' >&2
    exit 1
fi
if [[ ! -d $native/Assets/Eval_Layout/RoboDojo/arx_x5/0 || ! -d $native/Assets/Robots/x5 ]]; then
    echo 'Missing RoboDojo assets. Run python3 setup/link_assets.py RoboDojo /path/to/Assets.' >&2
    exit 1
fi
assets=$(realpath -e "$native/Assets")
args=(
    --rm "--pull=never" --init --user "$(id -u):$(id -g)" --shm-size 12g
    --tmpfs "/tmp:rw,exec,size=4g"
    --mount "type=bind,src=$root,dst=$root,readonly" -w "$root"
    -e "USER=ruaweb" -e "HOME=/tmp/rdw/home" -e "RD_RUN=/tmp/rdw/$port" -e "RD_CACHE=/tmp/rdw/$port/cache"
    -e "NVIDIA_DRIVER_CAPABILITIES=all" -e "ACCEPT_EULA=Y" -e "OMNI_KIT_ACCEPT_EULA=YES"
    --entrypoint /bin/bash
)
# Resolve the final target on the host, including the assets/RoboDojo link.
if [[ $assets != "$root/"* || $assets == "$root/runtime/"* ]]; then
    args+=(--mount "type=bind,src=$assets,dst=$assets,readonly")
fi
if [[ -n ${DOJO_PYTHON:-${RUA_PYTHON:-}} ]]; then
    args+=(-e "DOJO_PYTHON=${DOJO_PYTHON:-$RUA_PYTHON}")
fi
# Some binary Isaac images restrict /isaac-sim to their own group. Keep the
# host UID for shared application sockets, logs and writable runtime files.
image_env=$(docker image inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$image")
if grep -Fxq 'ISAACSIM_ROOT_PATH=/isaac-sim' <<<"$image_env"; then
    args+=(--group-add "${DOJO_SDK_GROUP:-isaac-sim}"
        --tmpfs "/isaac-sim/kit/logs:rw,size=128m" --tmpfs "/isaac-sim/kit/data:rw,size=512m")
fi

if [[ $action == check ]]; then
    exec docker run "${args[@]}" --read-only --network none -e "NVIDIA_VISIBLE_DEVICES=void" \
        "$image" scripts/run.sh setup/docker/check.py dojo
fi

mkdir -p runtime
docker run "${args[@]}" -d --name "$name" --label "org.ruaweb.checkout=$root" \
    --network host --gpus "device=${DOJO_GPU:-0}" \
    --mount "type=bind,src=$root/runtime,dst=$root/runtime" \
    "$image" -c 'exec sleep infinity' >/dev/null
