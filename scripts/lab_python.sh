#!/usr/bin/env bash
# Installed as runtime/lab/python by setup_lab.sh.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/../.."
runtime=$PWD/runtime/lab
image=${LAB_IMAGE:-nvcr.io/nvidia/isaac-lab:2.3.2}
data=$(realpath -e assets/RoboLab)
offline=$(realpath -e assets/RoboLab-offline)
gpu=${LAB_GPU:-0}
[[ $gpu =~ ^[0-9]+$ ]] || { echo 'Expected an integer LAB_GPU' >&2; exit 2; }
mkdir -p "$runtime/cache"
# Never attach to an existing simulator. Bind only code/data needed by this worker.
mounts=(--mount "type=bind,src=$offline,dst=/lab/offline,readonly")
for file in robots/franka_robotiq_2f_85_flattened.usd fixtures/{grey_bin,table_oak,table_maple}.usd \
            scenes/{bananas_5_in_crate,bottles_crate}.usda; do
    mounts+=(--mount "type=bind,src=$offline/${file##*/},dst=/lab/RoboLab/assets/$file,readonly")
done
exec docker run --rm --pull=never -i --init --network none --gpus "device=$gpu" --shm-size=2g \
  --log-driver none --tmpfs /tmp:rw,exec,size=1024m,mode=1777 \
  --tmpfs /isaac-sim/kit/logs:rw,size=128m --tmpfs /isaac-sim/kit/cache:rw,size=2g \
  --tmpfs /root/.cache:rw,exec,size=3g --tmpfs /root/.local/share/ov:rw,size=512m \
  -e NVIDIA_DRIVER_CAPABILITIES=compute,utility,graphics,display \
  -e ACCEPT_EULA=Y -e OMNI_KIT_ACCEPT_EULA=YES -e PYTHONDONTWRITEBYTECODE=1 \
  -e OMP_NUM_THREADS=2 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
  --mount "type=bind,src=$PWD/app,dst=/rua/app,readonly" \
  --mount "type=bind,src=$PWD/adapters,dst=/rua/adapters,readonly" \
  --mount "type=bind,src=$PWD/tests,dst=/rua/tests,readonly" \
  --mount "type=bind,src=$runtime,dst=/rua/runtime/lab,readonly" \
  --mount "type=bind,src=$PWD/benchmarks/RoboLab,dst=/lab/RoboLab,readonly" \
  --mount "type=bind,src=$data,dst=/lab/RoboLab/assets,readonly" \
  -v "$runtime/cache:/lab/cache" \
  "${mounts[@]}" -w /rua --entrypoint /bin/bash "$image" -ec '
    export CARB_APP_PATH=/isaac-sim/kit ISAAC_PATH=/isaac-sim EXP_PATH=/isaac-sim/apps
    source /isaac-sim/setup_python_env.sh >&2
    export PYTHONPATH=/rua:/rua/app:/lab/RoboLab:$PYTHONPATH
    export LD_PRELOAD=/isaac-sim/kit/libcarb.so
    export CUDA_CACHE_PATH=/lab/cache/cuda WARP_CACHE_PATH=/lab/cache/warp
    export __GL_SHADER_DISK_CACHE_PATH=/lab/cache/gl OPTIX_CACHE_PATH=/lab/cache/optix
    exec /isaac-sim/kit/python/bin/python3 "$@"
  ' bash "$@"
