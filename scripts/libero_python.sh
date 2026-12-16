#!/usr/bin/env bash
# Install one link per SDK. Both packages import as libero.libero.
set -euo pipefail
dir=$(cd "$(dirname "$0")" && pwd -P)
root=$(cd "$dir/../.." && pwd -P)
build="$root/runtime/libero-build"
case "${dir##*/}" in
    libero) sdk="$root/benchmarks/LIBERO" ;;
    liberopro) sdk="$build/pro/LIBERO-Pro-evaluation/simulator-source" ;;
    *) echo 'Use runtime/{libero,liberopro}/python' >&2; exit 2 ;;
esac
unset PYTHONHOME
export LIBERO_CONFIG_PATH="$dir" LIBERO_SDK="$sdk"
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$root:$root/app:$sdk"
if [[ -f "$build/egl/usr/lib/x86_64-linux-gnu/libEGL.so.1" ]]; then
    export LD_LIBRARY_PATH="$build/egl/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
export MUJOCO_GL=egl PYOPENGL_PLATFORM=egl MUJOCO_EGL_DEVICE_ID="${LIBERO_GPU:-0}"
export NUMBA_DISABLE_JIT=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export MPLCONFIGDIR="$dir/mpl" NUMBA_CACHE_DIR="$dir/numba" XDG_CACHE_HOME="$dir/cache"
export __GL_SHADER_DISK_CACHE_PATH="$dir/cache" TMPDIR="$dir/tmp"
exec "$build/env311/bin/python" "$@"
