#!/usr/bin/env bash
# Install fixed-base G2 practice layouts, with no official scoring flag.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
export GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL=

usage() {
    cat <<'EOF'
Usage: bash setup/setup_robocoliseum.sh [--verify | --fetch] [--workers N]
  (default)  Check local data, then install the launcher and manifests under runtime/robocoliseum.
  --verify   Check the pinned configs, llm_task layouts and assets only. No downloads or writes.
  --fetch    Fetch the pinned inventory and missing ModelScope assets, then install.
             Link the pinned llm_task directory first. Linked assets remain read-only.
  --workers  Concurrent downloads and checks (default 6).
See setup/AI_INSTALL.md for layout paths, ROBOCOLISEUM_IMAGE and ROBOCOLISEUM_GPU.
EOF
}

mode=install
workers=6
while (($#)); do
    case "$1" in
        -h|--help) usage; exit 0 ;;
        --verify|--fetch)
            [[ $mode == install ]] || { usage >&2; exit 2; }
            mode=$1 ;;
        --workers)
            [[ ${2:-} =~ ^[1-9][0-9]*$ ]] || { usage >&2; exit 2; }
            workers=$2
            shift ;;
        *) usage >&2; exit 2 ;;
    esac
    shift
done
prepare=(python3 -IB setup/robocoliseum_prepare.py --workers "$workers")
if [[ $mode == --verify ]]; then
    exec "${prepare[@]}"
fi
if [[ $mode == --fetch ]]; then
    prepare+=(--fetch)
fi

docker image inspect "${ROBOCOLISEUM_IMAGE:-nvcr.io/nvidia/isaac-lab:2.3.2}" >/dev/null
dest=runtime/robocoliseum
mkdir -p "$dest"
[[ ! -e "$dest/standard.flag" ]] || { echo 'Unexpected standard.flag for practice-only G2' >&2; exit 1; }
exec 9<"$dest"
flock -n 9 || { echo 'RoboColiseum setup already running' >&2; exit 1; }
stage=$(mktemp -d "$dest/.setup.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
"${prepare[@]}" --output "$stage"
install -m 755 scripts/robocoliseum_python.sh "$stage/python"
for file in python scenes.json tasks.json; do
    mv -fT "$stage/$file" "$dest/$file"
done
