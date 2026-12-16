#!/usr/bin/env bash
# Installed as runtime/robocoliseum/python by setup_robocoliseum.sh.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/../.."
runtime=$PWD/runtime/robocoliseum
assets=$(realpath -e assets/genie_sim)
layouts=$(realpath -e assets/genie_sim-layouts)
image=${ROBOCOLISEUM_IMAGE:-nvcr.io/nvidia/isaac-lab:2.3.2}
gpu=${ROBOCOLISEUM_GPU:-0}
[[ $gpu =~ ^[0-9]+$ ]] || { echo 'Expected an integer ROBOCOLISEUM_GPU' >&2; exit 2; }
mkdir -p "$runtime"/{home,kit}
exec docker run --rm --pull=never -i --init --network none --read-only --shm-size=1g \
    --tmpfs /isaac-sim/kit/data:size=256m --tmpfs /isaac-sim/kit/logs:size=128m --tmpfs /tmp:exec,size=2g \
    --gpus "device=$gpu" -e NVIDIA_DRIVER_CAPABILITIES=all -e ACCEPT_EULA=Y -e OMNI_KIT_ACCEPT_EULA=YES \
    -e OMP_NUM_THREADS=2 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 -e PYTHONDONTWRITEBYTECODE=1 \
    -e RUA_GENIE_LAYOUTS=/layouts \
    -v "$runtime/home:/root" -v "$runtime/kit:/isaac-sim/kit/cache" \
    --mount "type=bind,src=$assets,dst=/geniesim_assets,readonly" \
    --mount "type=bind,src=$layouts,dst=/layouts,readonly" \
    --mount "type=bind,src=$PWD/benchmarks/genie_sim,dst=/genie,readonly" \
    --mount "type=bind,src=$PWD/app,dst=/rua/app,readonly" \
    --mount "type=bind,src=$PWD/adapters,dst=/rua/adapters,readonly" \
    --mount "type=bind,src=$PWD/tests,dst=/rua/tests,readonly" \
    --mount "type=bind,src=$runtime,dst=/rua/runtime/robocoliseum,readonly" \
    -w /rua --entrypoint /bin/bash "$image" -ec '
        export CARB_APP_PATH=/isaac-sim/kit ISAAC_PATH=/isaac-sim EXP_PATH=/isaac-sim/apps
        export GENIESIM_ASSETS_PATH=/geniesim_assets SIM_REPO_ROOT=/genie
        source /isaac-sim/setup_python_env.sh >&2
        export PYTHONPATH=/rua:/rua/app:/genie/source/geniesim_benchmark/src:/genie/source/geniesim_cli/src:/:$PYTHONPATH
        export LD_PRELOAD=/isaac-sim/kit/libcarb.so
        exec /isaac-sim/kit/python/bin/python3 "$@"
    ' bash "$@"
