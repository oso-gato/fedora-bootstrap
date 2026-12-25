#!/usr/bin/env bash
# Isolated Bootstrap launcher and host checks, with no real sudo or host sockets.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cat >"$tmp/mock" <<'MOCK'
#!/usr/bin/bash
set -eu
cmd=${0##*/}
if [[ $cmd == podman && $1 == exec ]]; then
    [[ $2 == vps-tailscale && $3 == /usr/bin/tailscale && ! -x /usr/libexec/fedora-vps-vpn ]]
    shift 3
    cmd=tailscale
elif [[ $cmd == tailscale ]]; then
    [[ -x /usr/libexec/fedora-vps-vpn ]]
fi
case $cmd in
    id) echo "${USER_NAME:-core}" ;;
    sudo) [[ $1 == -n ]]; shift; exec "$@" ;;
    fedora-vps-image) echo "$0 $*" >>/run/updater; [[ ! -f /run/unsigned ]] ;;
    ip)
        case "$*" in
            '-j address show dev tailscale0') echo '[{"addr_info":[{"local":"100.64.0.1"}]}]' ;;
            '-j route get 100.64.0.2') echo '[{"dev":"tailscale0"}]' ;;
            'link show tailscale0') ;;
            *) exit 1 ;;
        esac ;;
    ss)
        case "$*" in
            '-Htn state established ( src [100.64.0.1] and sport = :22 and dst [100.64.0.2] and dport = :4321 )')
                [[ ! -e /run/stale ]] && echo '0 0 100.64.0.1:22 100.64.0.2:4321' ;;
            '-H -lnt sport = :9090') echo 'LISTEN 0 128 127.0.0.1:9090 0.0.0.0:*' ;;
            *) exit 1 ;;
        esac ;;
    systemctl)
        if [[ $1 == is-enabled ]]; then echo masked; exit 1; fi
        case ${!#} in
            vps-tailscale.service) [[ ! -x /usr/libexec/fedora-vps-vpn || -f /run/dual ]] ;;
            tailscaled.service) [[ -x /usr/libexec/fedora-vps-vpn || -f /run/dual ]] ;;
            *) [[ $* == *'is-active --quiet '* ]] ;;
        esac ;;
    tailscale)
        case "$*" in
            'status --json') cat /run/status ;;
            'ip -4') echo 100.64.0.1 ;;
            *) exit 1 ;;
        esac ;;
    podman)
        case "$*" in
            'inspect --type container vps-tailscale') cat /run/container ;;
            'volume inspect --format {{.Mountpoint}} vps-tailscale-state') echo /run/volume ;;
            'info --format {{.Host.Security.Rootless}}') echo true ;;
            'container inspect '*) echo host ;;
            *) exit 1 ;;
        esac ;;
    getenforce) echo Enforcing ;;
    rpm-ostree) echo '{"deployments":[{"booted":true,"unlocked":"none","packages":[]}]}' ;;
    bootc)
        origin=quay.io/fedora/fedora-coreos:stable
        if [[ -x /usr/libexec/fedora-vps-image ]]; then
            printf -v origin 'ghcr.io/oso-gato/fedora-host-images/vps@sha256:%064d' 1
        fi
        printf '{"status":{"booted":{"image":{"image":{"image":"%s"}}}}}\n' "$origin" ;;
    rpm)
        if [[ $* == '-q cockpit-storaged' ]]; then [[ -f /run/storage ]]; else [[ ! -f /run/missing-plugin ]]; fi ;;
    sshd) printf '%s no\n' passwordauthentication kbdinteractiveauthentication permitrootlogin ;;
    curl) echo '{"service":"cockpit"}' ;;
    *) exit 1 ;;
esac
MOCK
chmod +x "$tmp/mock"
for name in sudo id ip ss systemctl tailscale podman getenforce rpm rpm-ostree bootc curl; do ln -s mock "$tmp/$name"; done
for name in bash env jq test grep awk cat mkdir ln rm touch; do ln -s "/commands/$name" "$tmp/$name"; done
bwrap --unshare-all --uid 0 --gid 0 --cap-drop ALL --clearenv \
    --ro-bind /usr/bin /commands --ro-bind "$tmp" /usr/bin --symlink usr/bin bin \
    --ro-bind /usr/lib /usr/lib --ro-bind /usr/lib64 /usr/lib64 --symlink usr/lib lib --symlink usr/lib64 lib64 \
    --ro-bind "$(realpath "$(command -v awk)")" /etc/alternatives/awk --symlink /usr/bin/mock /usr/sbin/sshd \
    --ro-bind "$PWD/coreos/vps-image" /usr/local/bin/vps-image --ro-bind "$PWD/coreos/tailscale" /usr/local/bin/tailscale \
    --ro-bind "$PWD/tests/coreos-host.sh" /host-check --dev /dev --tmpfs /run --tmpfs /var \
    --setenv PATH /usr/local/bin:/usr/bin:/usr/sbin --setenv HOME /run/home -- /usr/bin/bash -eu <<'SANDBOX'
refuse() { if "$@" >/dev/null 2>&1; then echo "Unexpected success: $*"; exit 1; fi; }
mkdir -p /etc/containers/systemd /run/volume /usr/local/libexec /usr/libexec /usr/share/fedora-vps /var/lib/codex-coreos "$HOME/.codex-box"
ln -s /usr/bin/mock /usr/local/libexec/fedora-vps-image
printf 'ID=fedora\nVARIANT_ID=coreos\nPRETTY_NAME=CoreOS\n' >/etc/os-release
touch /run/ostree-booted /var/lib/codex-coreos/ready
echo codex-box >"$HOME/.codex-box/current"
echo 7 >/usr/share/fedora-vps/sequence
echo '[{"State":{"Running":true},"HostConfig":{"ReadonlyRootfs":true,"Privileged":false,"NetworkMode":"host"},"Mounts":[{"Type":"volume","Name":"vps-tailscale-state","Destination":"/var/lib/tailscale"}]}]' >/run/container
echo '{"BackendState":"Running","Self":{"ID":"node-1"},"TailscaleIPs":["100.64.0.1"]}' >/run/status
vps-image check
grep -Fxq '/usr/local/libexec/fedora-vps-image check' /run/updater
rm /run/updater
refuse vps-image update
refuse vps-image switch
refuse env SSH_CONNECTION='100.64.0.2 4321 192.0.2.1 22' vps-image switch
refuse env SSH_CONNECTION='192.0.2.2 4321 100.64.0.1 22' vps-image switch
export SSH_CONNECTION='100.64.0.2 4321 100.64.0.1 22'
refuse vps-image switch
touch /etc/containers/systemd/vps-tailscale.container
refuse vps-image switch
ln -s /run/status /run/volume/tailscaled.state
refuse vps-image switch
rm /run/volume/tailscaled.state
echo fixture >/run/volume/tailscaled.state
refuse env USER_NAME=root vps-image switch
touch /run/stale
refuse vps-image switch
rm /run/stale
echo '{"BackendState":"NeedsLogin"}' >/run/status
refuse vps-image switch
echo '{"BackendState":"Running","Self":{"ID":"node-1"},"TailscaleIPs":["100.64.0.1"]}' >/run/status
test ! -e /run/updater
/host-check
vps-image switch
grep -Fxq '/usr/local/libexec/fedora-vps-image switch' /run/updater
touch /run/unsigned
refuse vps-image switch
rm /run/unsigned /run/updater
ln -s /usr/bin/mock /usr/libexec/fedora-vps-image
ln -s /usr/bin/mock /usr/libexec/fedora-vps-vpn
refuse vps-image switch
vps-image check
vps-image update
grep -Fxq '/usr/libexec/fedora-vps-image check' /run/updater
grep -Fxq '/usr/libexec/fedora-vps-image update' /run/updater
tailscale status --json | jq -e '.Self.ID=="node-1"' >/dev/null
/host-check
touch /run/dual
refuse /host-check
rm /run/dual
touch /run/storage
refuse /host-check
rm /run/storage
touch /run/missing-plugin
refuse /host-check
rm /usr/libexec/fedora-vps-image /usr/libexec/fedora-vps-vpn
/host-check
echo 'Private SSH, VPN identity, stock and native image command selection and rollback checks passed.'
SANDBOX
