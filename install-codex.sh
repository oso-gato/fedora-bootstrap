#!/usr/bin/env bash
# Runs only while constructing the shared agent image.
set -euo pipefail
fedora=(dnf -y --repo=fedora --repo=updates --setopt=install_weak_deps=False --setopt='*.gpgcheck=True' --setopt='*.skip_if_unavailable=False')
"${fedora[@]}" install git host-spawn python3 python3-websockets util-linux-core libseccomp bubblewrap ripgrep jq tar gzip pinentry /usr/bin/script
# A failed query is a build failure. Only a successful empty result permits fallback.
provider=$("${fedora[@]}" -q repoquery --available --whatprovides=/usr/bin/codex --queryformat='%{name}\n')
record=/usr/local/share/codex-source
expected=''
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
if [[ -n $provider ]]; then
    "${fedora[@]}" install /usr/bin/codex
    rpm -qf /usr/bin/codex > "$record"
else
    # OpenAI publishes Linux executables on GitHub. Stop to adopt the vendor
    # package if the official release begins shipping Linux RPMs.
    arch=$(uname -m)
    case $arch in x86_64|aarch64) ;; *) echo "Unsupported CPU: $arch" >&2; exit 1 ;; esac
    binary=codex-$arch-unknown-linux-musl
    archive=$binary.tar.gz
    # On a fresh boot, DNS or a connection may fail even after the OS
    # reports the network online. Retry only these two read-only downloads.
    # Each writes to a private file. Never fall back on a failed verification.
    fetch=(curl --disable --proto '=https' --proto-redir '=https' -fsSL
           --connect-timeout 15 --retry 4 --retry-all-errors --retry-max-time 90 --max-time 300)
    "${fetch[@]}" https://api.github.com/repos/openai/codex/releases/latest -o "$tmp/release.json"
    pin=$(jq -er --arg asset "$archive" '
        select(.draft == false and .prerelease == false)
        | if any(.assets[]; .name | endswith(".rpm")) then error("Check the official RPM before using an executable") else . end
        | .tag_name as $tag | .assets[] | select(.name == $asset and .state == "uploaded") | [$tag,.digest] | @tsv
    ' "$tmp/release.json")
    [[ $pin =~ ^(rust-v[0-9]+\.[0-9]+\.[0-9]+)[[:blank:]]sha256:([0-9a-f]{64})$ ]] || { echo 'Invalid release pin' >&2; exit 1; }
    tag=${BASH_REMATCH[1]}
    digest=${BASH_REMATCH[2]}
    expected="codex-cli ${tag#rust-v}"
    url=https://github.com/openai/codex/releases/download/$tag/$archive
    "${fetch[@]}" "$url" -o "$tmp/$archive"
    printf '%s  %s\n' "$digest" "$tmp/$archive" | sha256sum --check
    tar -xzf "$tmp/$archive" -C "$tmp" --no-same-owner -- "$binary"
    [[ -f $tmp/$binary && ! -L $tmp/$binary ]]
    install -m755 "$tmp/$binary" /usr/local/bin/codex
    printf '%s  %s\n' "$digest" "$url" > "$record"
fi
cat "$record"
# Even --help creates helper aliases. Do not bake a root profile into the image.
export TMPDIR="$tmp/tmp" CODEX_HOME="$tmp/home"
mkdir -m700 "$TMPDIR" "$CODEX_HOME"
version=$(codex --version)
[[ $version == 'codex-cli '* && ( -z $expected || $version == "$expected" ) ]] || {
    echo "Unexpected Codex version: $version" >&2
    exit 1
}
echo "$version"
codex --help | grep -- '--remote ' >/dev/null
codex login --help | grep -- '--device-auth' >/dev/null
codex queue --help | grep -- '--thread' >/dev/null
codex app-server --help | grep -- 'unix://' >/dev/null
python3 -c 'from websockets.sync.client import unix_connect'
dnf clean all
# Fedora Toolbox provides the remaining Distrobox dependencies. Keep the first
# start offline instead of re-running a generic package bootstrap in each slot.
for cmd in host-spawn bwrap unshare pinentry script sudo curl git; do command -v "$cmd" >/dev/null; done
touch /.containersetupdone
