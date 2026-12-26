#!/usr/bin/env bash
# Run on a disposable Fedora Cloud template. Never writes a raw disk.
set -euo pipefail
umask 077
unset TS_AUTHKEY TS_AUTH_KEY
export LC_ALL=C
stop() { echo "$*" >&2; exit 1; }
action=${1:-plan}
usage='Usage: ./coreos.sh [plan|live|guided] [operator.pub | --github USER]'
[[ $action == @(plan|live|guided) ]] || stop "$usage"
if [[ ${2:-} == --github ]]; then
    [[ $# == 3 && $3 =~ ^[A-Za-z0-9][A-Za-z0-9-]{0,38}$ && $3 != *- && $3 != *--* ]] ||
        stop 'Use --github followed by a GitHub username.'
elif (( $# > 2 )); then
    stop "$usage"
fi
[[ $EUID == 0 && $(uname -m) == x86_64 && -r /etc/os-release && ! -e /run/ostree-booted && ! -e /run/ostree-live ]] ||
    stop 'Use a fresh x86-64 Fedora Cloud template as root.'
# shellcheck disable=SC1091
. /etc/os-release
[[ $ID == fedora && ${VARIANT_ID:-} == cloud ]] || stop 'Expected Fedora Cloud Edition.'
mode=Disabled
if [[ -e /sys/fs/selinux/enforce ]]; then
    if [[ $(cat /sys/fs/selinux/enforce) == 1 ]]; then mode=Enforcing; else mode=Permissive; fi
fi
printf 'Cloud SELinux: %s. Leaving Cloud unchanged. Both CoreOS boots require Enforcing.\n' "$mode"
[[ $(systemd-detect-virt --vm) == kvm ]] || stop 'Expected a KVM virtual machine.'
[[ $(cat /proc/sys/kernel/kexec_load_disabled) == 0 && $(cat /sys/kernel/kexec_loaded) == 0 ]] ||
    stop 'Kernel handover is disabled or another kernel is already staged.'
(( $(awk '/^MemAvailable:/ {print $2}' /proc/meminfo) >= 6*1024*1024 )) ||
    stop 'Free at least 6 GiB RAM for the local live image and kernel handover.'
(( $(df -Pk /var/tmp | awk 'END {print $4}') >= 6*1024*1024 )) || stop 'Need 6 GiB free on /var/tmp.'
[[ -z $(swapon --noheadings --show=NAME,TYPE | awk '$1 !~ /^\/dev\/zram/ {print}') ]] ||
    stop 'Stop disk-backed swap before preparing the in-memory installer.'
if [[ $action != plan ]]; then
    [[ -t 0 && -t 1 ]] || stop 'Use an interactive root console.'
fi
exec 8>/run/fedora-coreos-prep.lock
flock -n 8 || stop 'Another preparation is in progress.'
stage=$(mktemp -d /var/tmp/fedora-coreos.XXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
if [[ ${2:-} == --github ]]; then
    # No token, redirects or user curl configuration. Select from one snapshot.
    printf 'SSH authentication keys published by https://github.com/%s.keys\n' "$3"
    status=$(curl --disable --silent --show-error --fail --proto '=https' --connect-timeout 10 \
        --max-time 30 --max-filesize 65536 --output "$stage/github.keys" --write-out '%{http_code}' \
        "https://github.com/$3.keys") || stop 'Cannot fetch GitHub SSH keys. Check connectivity or use a .pub file.'
    [[ $status == 200 && -s $stage/github.keys ]] ||
        stop 'No GitHub SSH keys received. Check the username or use a .pub file.'
elif [[ $# == 2 ]]; then
    [[ -f $2 && $(stat -Lc %s "$2") -lt 8192 ]] || stop 'Expected a small .pub file.'
    cp -- "$2" "$stage/operator.pub"
else
    read -r -p 'Paste your single OpenSSH PUBLIC key (ssh-ed25519 ...): ' public
    printf '%s\n' "$public" > "$stage/operator.pub"
fi
cd "$(dirname "$(realpath "$0")")"
args=()
if [[ $action == guided ]]; then
    ./coreos/check-release || stop 'The signed public VPS channel is unavailable. No boot or disk change.'
    args=(guided)
fi
python3 -EsB coreos/plan.py "$stage" "${args[@]}"
# The same official, digest-pinned tools validate the dry run and the live boot.
# Pass only the selected key in Ignition. Discard the list before validation.
rm -f -- "$stage/operator.pub" "$stage/github.keys"
installer=quay.io/coreos/coreos-installer@sha256:6f48c735dd84156672d756a9a43434e75ceea5114f128c07d680fdc3e2d6ed79
validator=quay.io/coreos/ignition-validate@sha256:3b21a2271b4cfe295bc5fea25f61ab732d0578654863971013fb47a528ca836a
cd "$stage"
label=''
if [[ $mode != Disabled ]]; then label=,Z; fi
sandbox=(podman run --rm --pull=missing --cap-drop=all --security-opt=no-new-privileges --workdir=/data)
for cfg in live.ign host.ign; do
    "${sandbox[@]}" --network=none -v "$stage:/data:ro$label" "$validator" "/data/$cfg"
done
tool() { "${sandbox[@]}" --network=none -v "$stage:/data:rw$label" "$installer" "$@"; }
tool pxe network wrap -k vps.nmconnection -o net.img
tool pxe ignition wrap -i live.ign -o site.img
sha256sum host.ign live.ign
if [[ $action == plan ]]; then
    echo 'Plan validated. No kernel loaded, reboot or disk replacement.'
    echo 'Use guided for one disk approval or live to inspect recovery before a separate confirmation.'
    exit 0
fi
# coreos-installer checks the Fedora signatures on all three artifacts.
"${sandbox[@]}" -v "$stage:/data:rw$label" "$installer" download --stream stable --platform metal \
    --architecture x86_64 --format pxe --fetch-retries 3
shopt -s nullglob
kernel=(fedora-coreos-*-live-kernel.x86_64)
(( ${#kernel[@]} == 1 )) || stop 'Missing or ambiguous Fedora live kernel.'
prefix=${kernel[0]%-kernel.x86_64}
initrd=$prefix-initramfs.x86_64.img
rootfs=$prefix-rootfs.x86_64.img
for image in "${kernel[0]}" "$initrd" "$rootfs"; do
    [[ -s $image && ! -L $image ]] || stop "Missing live artifact $image"
done
cat "$initrd" "$rootfs" net.img site.img > live.img
printf '\nReady for %s in RAM. SSH will disconnect.\n' "$prefix"
echo 'Verify an external backup, provider console and recovery access, and your SSH private key now.'
cmdline='ignition.firstboot ignition.platform.id=metal enforcing=1 console=tty0 console=ttyS0,115200n8'
if [[ $action == guided ]]; then
    expected=$(python3 -I -c 'import json; d=json.load(open("identity.json")); print("ERASE", d["device"], d["root_partuuid"])')
    echo 'Guided setup will ERASE every partition on the identified disk after it is rechecked in RAM.'
    echo 'It reboots to installed CoreOS. SSH as core for Tailscale. Private SSH will trigger one signed image switch and reboot.'
    read -r -p "Type '$expected' to authorize this installation and its reboots: " answer
    [[ $answer == "$expected" ]] || stop 'Cancelled before loading a kernel.'
    cmdline+=" bootstrap.install=$(sha256sum identity.json | cut -d' ' -f1)"
else
    echo 'SSH as core on port 22. Verify the host fingerprint. The RAM installer will ask before writing.'
    read -r -p 'Type BOOT LIVE to leave Cloud and start the RAM guest: ' answer
    [[ $answer == 'BOOT LIVE' ]] || stop 'Cancelled before loading a kernel.'
fi
# Never reuse Cloud's root=, selinux=0, enforcing=0 or cloud-init arguments.
# FILE_LOAD honors the running kernel security policy. Never disable lockdown.
kexec -s --load "${kernel[0]}" --initrd=live.img \
    --command-line="$cmdline"
[[ $(cat /sys/kernel/kexec_loaded) == 1 ]] || stop 'No kernel staged.'
cd /
rm -rf -- "$stage"
trap - EXIT
if ! systemctl kexec; then
    kexec -s --unload || echo 'Check /sys/kernel/kexec_loaded before rebooting.' >&2
    stop 'Could not schedule the live boot.'
fi
