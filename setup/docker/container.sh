# Shared by the Bash launchers. Inspect by name, stop only the verified ID.
managed_container() {
    local name=$1 root=$2 socket_dir=${3:-} id owner mounts
    id=$(docker container ls -aq --no-trunc --filter "name=^/${name}$") || return 1
    [[ -n $id ]] || return 0
    owner=$(docker inspect -f '{{index .Config.Labels "org.ruaweb.checkout"}}' "$id") || return 1
    # Pre-label Twin sidecars can be identified by both checkout-specific binds.
    if [[ -z $owner && -n $socket_dir ]]; then
        mounts=$(docker inspect -f '{{range .Mounts}}{{println .Destination .Source}}{{end}}' "$id") || return 1
        if grep -Fxq "/rua/app $root/app" <<<"$mounts" &&
            grep -Fxq "/run/rua $socket_dir" <<<"$mounts"; then
            owner=$root
        fi
    fi
    if [[ $owner != "$root" ]]; then
        echo "Refusing to manage $name without this checkout's ownership label." >&2
        return 1
    fi
    printf '%s\n' "$id"
}

validate_port() {
    if [[ ! $1 =~ ^[1-9][0-9]{3,4}$ ]] || (( $1 >= 65536 )); then
        echo 'PORT must be between 1000 and 65535.' >&2
        return 2
    fi
}
