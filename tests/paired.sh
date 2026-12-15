#!/usr/bin/env bash
# Run from an offline, disposable Bootstrap operator account. See VALIDATION.md.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"
[[ $# == 2 && $2 =~ ^pair[a-z0-9]{1,20}$ ]] || { echo 'Usage: paired.sh host|dev|desktop pairNAME' >&2; exit 2; }
if [[ $1 == desktop ]]; then
    image=$(podman container inspect --format '{{.Image}}' fedora-desktop)
    [[ $image =~ ^(sha256:)?[0-9a-f]{64}$ ]]
    set -- dev "$2" "${image#sha256:}"
fi
outer=()
case $1 in
    host) user=$(id -un); account=$HOME; identity="$(id -u):$(id -g)" ;;
    dev) outer=(podman exec -i --user=dev fedora-dev); user=dev; account=/home/dev; identity=1000:1000 ;;
    *) exit 2 ;;
esac
# Use the installed, selected agent and its existing private socket.
read -r slot _ < <("${outer[@]}" cat "$account/.codex-box/current")
[[ $slot == codex-box || $slot == codex-box-next ]]
[[ $("${outer[@]}" podman container inspect --format '{{ index .Config.Labels "io.codex-box.role" }}' "$slot") == "$1" ]]
{
    cat local_model.py
    sed '/^from local_model import LocalModel$/d' paired.py
} | "${outer[@]}" podman exec -i --user "$identity" --workdir "$account" \
        --env HOME="$account" --env USER="$user" --env SHELL=/bin/bash \
        --env "XDG_RUNTIME_DIR=/run/user/${identity%:*}" "$slot" python3 -Bu - "$@"
