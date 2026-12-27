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
    # reports the network online. Retry only read-only release downloads.
    # Each writes to a private file. Never fall back on a failed verification.
    fetch=(curl --disable --proto '=https' --proto-redir '=https' -fsSL
           --connect-timeout 15 --retry 4 --retry-all-errors --retry-max-time 90 --max-time 300)
    # The API and official release page use different hosts. If the API
    # cannot be reached or rate limits anonymous clients, verify the same
    # release via github.com. TLS failures and bad responses are fatal.
    if status=$("${fetch[@]}" -w '%{response_code}' --max-filesize 4194304 \
            https://api.github.com/repos/openai/codex/releases/latest -o "$tmp/release.json"); then
        pin=$(jq -er --arg asset "$archive" '
            select(.draft == false and .prerelease == false)
            | if any(.assets[]; .name | ascii_downcase | endswith(".rpm")) then error("Check the official RPM before using an executable") else . end
            | .tag_name as $tag | .assets[] | select(.name == $asset and .state == "uploaded") | [$tag,.digest] | @tsv
        ' "$tmp/release.json")
    else
        rc=$?
        case "$rc:$status" in
            6:000|7:000|22:403|22:429) ;; # DNS, connection or anonymous API limits only
            *) echo "Codex metadata failed (curl $rc, HTTP $status)" >&2; exit 1 ;;
        esac
        echo "GitHub release API unavailable (curl $rc, HTTP $status). Checking the official release page." >&2
        releases=https://github.com/openai/codex/releases
        location=$("${fetch[@]}" --no-location -w '%{redirect_url}' "$releases/latest" -o /dev/null)
        tag=${location#"$releases/tag/"}
        [[ $location == "$releases/tag/$tag" && $tag =~ ^rust-v[0-9]+\.[0-9]+\.[0-9]+$ ]] ||
            { echo 'Cannot verify the current stable release.' >&2; exit 1; }
        "${fetch[@]}" --max-filesize 4194304 "$releases/expanded_assets/$tag" -o "$tmp/assets"
        pin=$(python3 -IB - "$tmp/assets" "$tag" "$archive" <<'PY'
from html import unescape
from pathlib import Path
import re
import sys
from urllib.parse import unquote

path, tag, archive = sys.argv[1:]
page = unquote(unescape(Path(path).read_text(encoding="utf-8")))
# Refuse incomplete pages, vendor RPMs and a changed digest layout.
if page.count("<ul ") != 1 or page.count("</ul>") != 1 or ".rpm" in page.lower():
    sys.exit("Check the official release and any RPM before using an executable.")
rows = re.findall(r"<li\b[^>]*>(.*?)</li>", page, re.S)
prefix = f'href="/openai/codex/releases/download/{tag}/'
matches = [row for row in rows if f'{prefix}{archive}"' in row]
sources = f'href="/openai/codex/archive/refs/tags/{tag}'
if (len(rows) != page.count("<li ") or page.count(prefix) != len(rows) - 2
        or not all(f'{sources}.{ext}"' in page for ext in ("tar.gz", "zip"))
        or len(matches) != 1 or matches[0].count(prefix) != 1):
    sys.exit("Incomplete or ambiguous GitHub asset listing.")
digests = re.findall(r">\s*(sha256:[a-f0-9]{64})\s*<", matches[0])
if len(digests) != 1 or f'value="{digests[0]}"' not in matches[0]:
    sys.exit("Cannot match the official archive to one checksum.")
print(tag, digests[0], sep="\t")
PY
)
    fi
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
