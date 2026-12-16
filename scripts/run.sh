#!/usr/bin/env bash
# One entry point for the console, worker children and standalone SDK checks.
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
export NATIVE_ROOT="$root/benchmarks/RoboDojo"
il="$NATIVE_ROOT/third_party/IsaacLab/source"
extra=""
for p in "$NATIVE_ROOT/third_party/curobo" \
    "$il/isaaclab" "$il/isaaclab_assets" "$il/isaaclab_tasks" \
    "$il/isaaclab_rl" "$il/isaaclab_mimic" "$il/isaaclab_contrib"; do
    if [[ -d $p ]]; then extra="${extra:+$extra:}$p"; fi
done
export PYTHONPATH="$root:$root/app:$NATIVE_ROOT:$NATIVE_ROOT/XPolicyLab${extra:+:$extra}${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1

# Old controllers used /dev/shm, which is often mounted noexec. Keep generated
# Kit binaries and Warp kernels on an executable filesystem.
RD_RUN=${RD_RUN:-$root/runtime/dojo/live}
RD_CACHE=${RD_CACHE:-$root/runtime/dojo/cache}
if [[ $RD_RUN == /dev/shm/rdw/* ]]; then
    RD_RUN="/tmp/rdw/${RD_RUN#/dev/shm/rdw/}"
fi
if [[ $RD_CACHE == /dev/shm/rdw/* ]]; then
    RD_CACHE="/tmp/rdw/${RD_CACHE#/dev/shm/rdw/}"
fi
mkdir -p "$RD_RUN" "$RD_CACHE"
RD_RUN=$(realpath -e "$RD_RUN")
RD_CACHE=$(realpath -e "$RD_CACHE")
export RD_RUN RD_CACHE
# cuRobo also writes to ~/.cache directly, bypassing XDG_CACHE_HOME.
export HOME="${RD_HOME:-$RD_CACHE/home}" XDG_CACHE_HOME="$RD_CACHE/xdg"
export CUDA_CACHE_PATH="$RD_CACHE/cuda" WARP_CACHE_PATH="$RD_CACHE/warp"
export TORCH_EXTENSIONS_DIR="$RD_CACHE/torch" MPLCONFIGDIR="$RD_CACHE/matplotlib"
export __GL_SHADER_DISK_CACHE_PATH="$RD_CACHE/gl" OPTIX_CACHE_PATH="$RD_CACHE/optix"
mkdir -p "$HOME" "$XDG_CACHE_HOME"

# A supplied SDK wrapper can set its own loader paths. Do not add site-packages
# from the caller's environment to a different Python installation.
python=${DOJO_PYTHON:-${RUA_PYTHON:-}}
if [[ -z $python ]]; then
    for candidate in /opt/conda/envs/RoboDojo/bin/python \
        /root/miniconda3/envs/RoboDojo/bin/python /isaac-sim/python.sh; do
        if [[ -x $candidate ]]; then
            python=$candidate
            break
        fi
    done
fi
exec "${python:-python3}" "$@"
