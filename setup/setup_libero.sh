#!/usr/bin/env bash
# Build the two MuJoCo workers in a shared, project-local Python 3.11 venv.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$(pwd -P)
build="$root/runtime/libero-build"
cache="$build/downloads"
pro="$build/pro"
release="$pro/LIBERO-Pro-evaluation"
mkdir -p "$cache" "$pro" "$build/tmp"
exec 9>"$build/setup.lock"
flock -n 9 || { echo 'Another LIBERO setup is running' >&2; exit 1; }
unset PYTHONPATH PYTHONHOME
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 TMPDIR="$build/tmp"
unset PIP_TARGET PIP_PREFIX PIP_USER
export PIP_CACHE_DIR="$build/pip-cache" PIP_DISABLE_PIP_VERSION_CHECK=1
export PIP_DEFAULT_TIMEOUT="${PIP_DEFAULT_TIMEOUT:-120}" PIP_RETRIES="${PIP_RETRIES:-6}"

classic=8f1084e3132a39270c3a13ebe37270a43ece2a01
if [[ ! -e benchmarks/LIBERO/.git ||
      "$(git -C benchmarks/LIBERO rev-parse HEAD)" != "$classic" ||
      ! -f benchmarks/LIBERO/libero/libero/__init__.py ]]; then
    echo "Expected benchmarks/LIBERO at $classic. Run git submodule update --init benchmarks/LIBERO" >&2
    exit 1
fi

# Use read-only archives when supplied, otherwise keep verified downloads locally.
fetch() {
    local name=$1 digest=$2 url=$3 file="$cache/$1"
    if [[ "$name" == *.zip && -f "$root/assets/LIBERO-Pro/$name" ]]; then
        file="$root/assets/LIBERO-Pro/$name"
    elif [[ ! -s "$file" ]] || ! echo "$digest  $file" | sha256sum -c --status; then
        curl -fLsS --retry 5 --connect-timeout 30 --speed-limit 512 --speed-time 120 \
            "$url" -o "$file.part" || return 1
        echo "$digest  $file.part" | sha256sum -c --status || {
            echo "Checksum mismatch for $name" >&2; return 1
        }
        mv "$file.part" "$file" || return 1
    fi
    echo "$digest  $file" | sha256sum -c - >&2 || return 1
    printf '%s\n' "$file"
}

# Hosts without Python 3.11 can bootstrap a relocatable CPython without root.
base="${LIBERO_PYTHON:-python3.11}"
if [[ -z "${LIBERO_PYTHON:-}" ]] && ! command -v python3.11 >/dev/null; then
    base="$build/cpython/bin/python3.11"
    if [[ ! -x "$base" ]]; then
        archive=$(fetch cpython.tgz 5f30d27b1b62ad31d6a229d8da25a8d331fecde5ee64f8aef0ed53be0dadd0a3 \
            "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.11.18%2B20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz")
        mkdir -p "$build/cpython"
        tar -xzf "$archive" -C "$build/cpython" --strip-components=1 --no-same-owner
    fi
fi
"$base" -I -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 11) else "CPython 3.11 required")'
python="$build/env311/bin/python"
if [[ ! -x "$python" ]]; then
    "$base" -I -m venv "$build/env311"
fi
# bddl and gym ship source releases. Build with the same pinned tools offline.
pip_install=("$python" -m pip install --no-deps --require-hashes --no-compile --find-links "$cache")
"${pip_install[@]}" -r setup/requirements/libero-build.txt
"${pip_install[@]}" --no-build-isolation -r setup/requirements/libero.txt

if ! "$python" -c 'import ctypes; ctypes.CDLL("libEGL.so.1")' 2>/dev/null &&
        [[ ! -f "$build/egl/usr/lib/x86_64-linux-gnu/libEGL.so.1" ]]; then
    # Debian / Ubuntu without administrator privileges. Never modify host packages.
    (
        cd "$cache"
        if ! compgen -G 'libegl1_*_amd64.deb' >/dev/null; then apt-get download libegl1; fi
        dpkg-deb -x libegl1_*_amd64.deb "$build/egl"
    )
fi

revision=d1933228f8be59f5d8fa1d8e2e251b463dfb64bc
hf="${HF_ENDPOINT:-https://huggingface.co}/datasets/zhouxueyang/LIBERO-Pro2.0-Eval/resolve/$revision"
unpack_pro() {
    local name=$1 hash=$2 target=$3 required=$4 stamp="$pro/.$1.sha256" archive
    if [[ -f "$required" && -f "$stamp" && "$(<"$stamp")" == "$hash" ]]; then
        return
    fi
    archive=$(fetch "$name.zip" "$hash" "$hf/$name.zip")
    unzip -oq "$archive" -d "$target"
    [[ -f "$required" ]] || { echo "Incomplete $name.zip" >&2; exit 1; }
    printf '%s\n' "$hash" >"$stamp"
}
unpack_pro evaluation 473def4e586eeee7e413092e93205d602c45551623746a5fc05893812acc1db2 \
    "$pro" "$release/service-source/assets/task_manifest.json"
unpack_pro assets 1d9b1a256708b3e1906cd2730bdf980ff96a38930ae297c3cf950be794a04c08 \
    "$release/simulator-source/libero/libero" "$release/simulator-source/libero/libero/assets/LICENSE_LIBERO"

for key in libero liberopro; do
    mkdir -p "runtime/$key"/{cache,tmp}
    ln -sfn ../../scripts/libero_python.sh "runtime/$key/python"
    "runtime/$key/python" setup/libero_prepare.py
    "runtime/$key/python" - <<'PY'
import os
from pathlib import Path

import aiohttp, cv2, mujoco, numpy, robosuite, websockets
from libero.libero import envs

assert Path(envs.__file__).is_relative_to(os.environ["LIBERO_SDK"])
assert envs.OffScreenRenderEnv and mujoco.__version__ == "3.2.3"
assert robosuite.__version__ == "1.4.0" and numpy.__version__ == "1.26.4"
print("SDK ready:", envs.__file__)
PY
done
