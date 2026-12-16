#!/usr/bin/env bash
# Install the DROID launcher only after the full asset check passes.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
export GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL=

usage() {
    cat <<'EOF'
Usage: bash setup/setup_lab.sh [--verify | --fetch]
  (default)  Check local data, then install the launcher and manifest under runtime/lab.
  --verify   Check sources, LFS payloads and offline overlays only. No downloads or writes.
  --fetch    Build a new assets/RoboLab-offline from linked LFS assets and NVIDIA files,
             then install. An existing offline directory or link is never replaced.
See setup/AI_INSTALL.md for Git LFS, LAB_IMAGE and LAB_GPU.
EOF
}

[[ $# -le 1 ]] || { usage >&2; exit 2; }
case ${1:-} in
    -h|--help) usage; exit 0 ;;
    --verify) exec python3 -IB setup/lab_assets.py ;;
    --fetch|'') ;;
    *) usage >&2; exit 2 ;;
esac
if [[ ${LAB_OFFLINE:-0} == 1 ]]; then
    [[ $# == 0 ]] || { echo 'LAB_OFFLINE=1 conflicts with --fetch' >&2; exit 2; }
    exec python3 -IB scripts/lab_assets.py
fi

export LAB_IMAGE=${LAB_IMAGE:-nvcr.io/nvidia/isaac-lab:2.3.2}
docker image inspect "$LAB_IMAGE" >/dev/null
dest=runtime/lab
mkdir -p "$dest"
exec 9<"$dest"
flock -n 9 || { echo 'RoboLab setup already running' >&2; exit 1; }
stage=$(mktemp -d "$dest/.setup.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
python3 -IB scripts/lab_assets.py --output "$stage" "$@"
install -m 755 scripts/lab_python.sh "$stage/python"
touch "$stage/standard.flag"
for file in python standard.flag tasks.json; do
    mv -fT "$stage/$file" "$dest/$file"
done
