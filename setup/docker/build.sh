#!/usr/bin/env bash
# Build from a pinned submodule without copying the checkout, assets or runtime.
set -euo pipefail
cd "$(dirname "$0")/../.."

require_revision() {
    local path=$1 revision=$2
    if [[ $(git -C "$path" rev-parse HEAD 2>/dev/null) != "$revision" ]]; then
        echo "Expected $path at $revision. Initialize the pinned submodules first." >&2
        exit 1
    fi
}

case ${1:-} in
    dojo)
        shift
        repo=benchmarks/RoboDojo
        require_revision "$repo" fbfbbcb3801397fa00dcffaef3ca64d97c3fe76f
        for child in third_party/IsaacLab third_party/curobo XPolicyLab; do
            require_revision "$repo/$child" "$(git -C "$repo" rev-parse "HEAD:$child")"
        done

        # Keep the upstream SDK recipe and its .dockerignore. Install Conda under
        # /opt for arbitrary runtime UIDs. The build context has no usable Git
        # history for cuRobo's editable, non-isolated setuptools-scm build.
        sed -e 's|/root/miniconda3|/opt/conda|g' \
            -e '/^RUN cd third_party\/curobo /i RUN python -m pip install setuptools-scm==8.3.1 wheel==0.45.1\nENV SETUPTOOLS_SCM_PRETEND_VERSION_FOR_NVIDIA_CUROBO=0.0.0+gd17b54c' \
            "$repo/Dockerfile" |
            docker build "$@" -t ruaweb/robodojo-sdk:fbfbbcb -f - "$repo"
        docker build "$@" -t ruaweb/robodojo:fbfbbcb -f setup/docker/robodojo.Dockerfile setup/docker
        ;;
    twin)
        shift
        require_revision benchmarks/RoboTwin bf44be51cf5717a5595ce59447f2cf5263d2aa95
        docker build "$@" -t ruaweb/robotwin:bf44be5 -f setup/docker/robotwin.Dockerfile setup/docker
        ;;
    *)
        echo "Usage: bash setup/docker/build.sh dojo|twin [docker build options]" >&2
        exit 2
        ;;
esac
