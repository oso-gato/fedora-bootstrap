#!/usr/bin/env bash
# Exercise the installed provisioning job with no network, disks or real services.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
mock=$(mktemp -d)
trap 'rm -rf -- "$mock"' EXIT
cat >"$mock/cli" <<'MOCK'
#!/usr/bin/env bash
set -eu
case ${0##*/} in
    id) [[ $* == '-u core' ]]; echo 1000 ;;
    getenforce) echo Enforcing ;;
    sleep) echo "$1" >>/run/delays ;;
    loginctl) [[ $* == 'enable-linger core' ]] ;;
    systemctl) [[ $* == 'start user@1000.service' ]] ;;
    runuser)
        [[ $* == '-u core -- env -u SUDO_USER XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus CODEX_BOX_ROLE=host '* ]]
        case $* in
            *'systemd-run --user --scope --quiet /usr/local/libexec/codex-tools prepare') op=tools ;;
            *'systemd-run --user --scope --quiet /usr/local/bin/codex-box setup') op=agent ;;
            *'systemctl --user is-active codex-box-checks.service'|*'systemctl --user is-active codex-box-refresh.timer')
                [[ $CASE != inactive ]]; exit ;;
            *) exit 2 ;;
        esac
        echo "$op" >>/run/builds
        if [[ $CASE == permanent && $op == tools ]]; then exit 7; fi
        if [[ $CASE == temporary && $op == agent && $(grep -c agent /run/builds) -lt 3 ]]; then exit 7; fi ;;
    *) exit 1 ;;
esac
MOCK
chmod +x "$mock/cli"
for name in id getenforce sleep loginctl systemctl runuser; do ln -s cli "$mock/$name"; done
bwrap --unshare-all --uid 0 --gid 0 --clearenv --cap-drop ALL \
    --ro-bind /usr /usr --symlink usr/bin bin --symlink usr/lib lib --symlink usr/lib64 lib64 \
    --ro-bind "$(realpath "$(command -v awk)")" /etc/alternatives/awk \
    --tmpfs /run --tmpfs /var --dev /dev --proc /proc \
    --ro-bind "$mock" /mock --ro-bind "$PWD/coreos/firstboot" /firstboot \
    --setenv PATH /mock:/usr/bin -- /bin/bash -eu <<'GUEST'
mkdir -p /var/lib/codex-coreos
touch /run/ostree-booted
for db in /etc/subuid /etc/subgid; do echo core:100000:65536 >"$db"; done
ready=/var/lib/codex-coreos/ready
for mode in clean temporary permanent inactive; do
    : >/run/builds
    : >/run/delays
    if CASE=$mode /firstboot; then
        [[ ( $mode == clean || $mode == temporary ) && -f $ready ]]
        rm "$ready"
    else
        [[ ( $mode == permanent || $mode == inactive ) && ! -e $ready ]]
    fi
    case $mode in
        clean|inactive) [[ ! -s /run/delays && $(cat /run/builds) == $'tools\nagent' ]] ;;
        temporary) [[ $(cat /run/delays) == $'30\n90' && $(cat /run/builds) == $'tools\nagent\nagent\nagent' ]] ;;
        permanent) [[ $(cat /run/delays) == $'30\n90' && $(cat /run/builds) == $'tools\ntools\ntools' ]] ;;
    esac
    echo "PASS first boot $mode"
done
echo core:100000:200 >/etc/subgid
: >/run/builds
if CASE=clean /firstboot; then exit 1; fi
[[ ! -s /run/builds && ! -e $ready ]]
echo 'PASS invalid ID mappings stop before provisioning'
GUEST
