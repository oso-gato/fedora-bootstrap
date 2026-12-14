#!/usr/bin/env bash
# Exercise the actual setup script against stand-ins in a private root.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
# Keep the inspectable copy in the README identical to the executed script.
awk '/^## Bootstrap script$/ {section=1}
     section && /^```bash$/ {copy=1; next}
     copy && /^```$/ {exit}
     copy' README.md | diff -u setup.sh -
mock=$(mktemp -d)
trap 'rm -rf -- "$mock"' EXIT
cat > "$mock/service" <<'MOCK'
#!/usr/bin/env bash
set -euo pipefail
# The auth key must not travel in service arguments or their environment.
[[ -z ${TS_AUTHKEY+x} && "$*" != *test-only-value* ]]
printf '%s %s\n' "${0##*/}" "$*" >> /run/events
case "${0##*/}:${1-}" in
    dnf:*) if [[ " $* " == *' repoquery '* ]]; then echo tailscale; fi ;;
    tailscale:status) test -e /run/connected ;;
    tailscale:up)
        [[ $2 == --ssh && $4 == --auth-key=file:/run/codex-box-key.* ]]
        key=${4#--auth-key=file:}
        test "$(stat -c %a "$key")" = 600
        test "$(cat "$key")" = test-only-value
        touch /run/connected ;;
    id:-u) echo 1000 ;;
    id:*) test -e /run/account ;;
    useradd:*) touch /run/account ;;
    getenforce:*) cat /run/mode ;;
    setenforce:1) echo Enforcing >/run/mode ;;
    fixfiles:-F) touch /.autorelabel ;;
    runuser:*) [[ "$*" == *'/usr/local/bin/codex-box setup' ]]; test "$(cat /run/mode)" = Enforcing ;;
    curl:*) echo 'Unexpected external download' >&2; exit 1 ;;
esac
MOCK
chmod 755 "$mock/service"
for name in dnf tailscale id useradd loginctl systemctl grubby fixfiles getenforce setenforce restorecon runuser curl; do
    ln -s service "$mock/$name"
done
bwrap --unshare-all --uid 0 --gid 0 --clearenv --cap-drop ALL \
    --ro-bind /usr /usr --symlink usr/bin bin --symlink usr/lib lib \
    --symlink usr/lib64 lib64 --tmpfs /usr/local --tmpfs /run --dev /dev \
    --proc /proc --dir /etc/selinux --dir /etc/systemd/system \
    --ro-bind "$mock" /mock --ro-bind "$PWD" /src --chdir /src \
    --setenv PATH /mock:/usr/bin -- /bin/bash -eu <<'INNER'
touch /etc/fedora-release
echo SELINUX=disabled >/etc/selinux/config
echo Disabled >/run/mode
TS_AUTHKEY=test-only-value ./setup.sh --reboot
test -e /.autorelabel
test -x /usr/local/libexec/codex-box-setup
grep -qx SELINUX=permissive /etc/selinux/config
grep -qx 'ConditionPathExists=!/.autorelabel' /etc/systemd/system/codex-box-setup.service
grep -qx 'systemctl reboot' /run/events
if grep -q 'runuser' /run/events; then exit 1; fi
if compgen -G '/run/codex-box-key.*'; then exit 1; fi
if ./setup.sh --resume 2>/dev/null; then exit 1; fi
rm /.autorelabel
echo Permissive >/run/mode
/usr/local/libexec/codex-box-setup --resume
grep -qx 'systemctl disable codex-box-setup.service' /run/events
grep -qx SELINUX=enforcing /etc/selinux/config
test -x /usr/local/bin/codex-box
test -x /usr/local/libexec/codex-box-checks
test -s /usr/local/share/codex-box/sessions.py
./setup.sh
test "$(grep -c 'tailscale up ' /run/events)" = 1
test "$(grep -c 'systemctl reboot' /run/events)" = 1
test "$(grep -c '^runuser ' /run/events)" = 2
test "$(grep -c '^useradd ' /run/events)" = 1
echo 'Bootstrap key, relabel, resume and repeat checks passed'
INNER
