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
[[ -z ${TS_AUTHKEY+x} && -z ${key+x} && "$*" != *test-only-value* ]]
printf '%s %s\n' "${0##*/}" "$*" >> /run/events
case "${0##*/}:${1-}" in
    realpath:*) exec /usr/bin/realpath "$@" ;;
    dnf:*)
        [[ $* == *'--repo=fedora --repo=updates --setopt=*.gpgcheck=True'* ]]
        if [[ " $* " == *' repoquery '* ]]; then
            [[ ! -f /run/repo-error ]]
            if [[ ! -f /run/no-provider ]]; then echo tailscale; fi
        fi ;;
    tailscale:status) test -e /run/connected ;;
    tailscale:up)
        [[ $2 == --ssh && $3 == --timeout=5m ]]
        if [[ -f /run/browser ]]; then
            test "$#" = 3
        else
            [[ $4 == --auth-key=file:/run/codex-box-key.* ]]
            key=${4#--auth-key=file:}
            test "$(stat -c %a "$key")" = 600
            test "$(cat "$key")" = test-only-value
        fi
        test ! -e /run/reject
        touch /run/connected ;;
    tailscale:wait) [[ $2 == --timeout=1m && -e /run/connected && ! -e /run/starting ]] ;;
    tailscale:ip) [[ $2 == -4 ]]; echo 100.64.1.2 ;;
    id:-u) echo 1000 ;;
    id:*) test -e /run/account ;;
    useradd:*) touch /run/account ;;
    getenforce:*) cat /run/mode ;;
    setenforce:1) echo Enforcing >/run/mode ;;
    fixfiles:-F) touch /.autorelabel ;;
    runuser:*)
        test "$(cat /run/mode)" = Enforcing
        [[ "$*" == *'CODEX_BOX_ROLE=host '* ]]
        case "$*" in
            *'/usr/bin/systemd-run --user --scope --quiet /usr/local/bin/codex-box setup') ;;
            *'systemctl --user is-active '*) test ! -e "/run/${!#}.inactive" ;;
            *) exit 1 ;;
        esac ;;
    curl:*) [[ -f /run/no-provider && "$*" == *'https://pkgs.tailscale.com/stable/fedora/repo.gpg '* ]]
        echo 'wrong signing key' > "${!#}" ;;
esac
MOCK
chmod 755 "$mock/service"
for name in realpath dnf tailscale id useradd loginctl systemctl grubby fixfiles getenforce setenforce restorecon runuser curl; do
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
cp setup.sh /run/setup.sh
if /run/setup.sh >/dev/null 2>&1 || ./setup.sh --reboot stray >/dev/null 2>&1; then exit 1; fi
if grep -q '^dnf ' /run/events; then exit 1; fi
touch /run/repo-error
if ./setup.sh; then exit 1; fi
if grep -q '^curl ' /run/events; then exit 1; fi
rm /run/repo-error
touch /run/no-provider
if ./setup.sh >/dev/null 2>&1; then exit 1; fi
grep -q '^curl ' /run/events
if compgen -G '/run/tailscale-key.*' || grep -q 'install tailscale$' /run/events; then exit 1; fi
rm /run/no-provider
touch /run/reject
if TS_AUTHKEY=test-only-value ./setup.sh --reboot; then exit 1; fi
if compgen -G '/run/codex-box-key.*' || grep -q '^grubby ' /run/events; then exit 1; fi
rm /run/reject
TS_AUTHKEY=test-only-value ./setup.sh --reboot >/run/output
grep -q 'ssh core@100.64.1.2' /run/output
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
touch /run/starting
if /usr/local/libexec/codex-box-setup --resume >/run/output 2>&1; then exit 1; fi
grep -q 'Tailscale is not ready' /run/output
test "$(cat /run/mode)" = Enforcing
rm /run/starting
touch /run/codex-box-refresh.timer.inactive
if /usr/local/libexec/codex-box-setup --resume >/run/output 2>&1; then exit 1; fi
grep -q 'Check codex-box-refresh.timer' /run/output
if grep -q '^Ready' /run/output || grep -q '^systemctl disable ' /run/events; then exit 1; fi
rm /run/codex-box-refresh.timer.inactive
/usr/local/libexec/codex-box-setup --resume
grep -qx 'systemctl disable codex-box-setup.service' /run/events
grep -qx SELINUX=enforcing /etc/selinux/config
test -x /usr/local/bin/codex-box
test -x /usr/local/libexec/codex-box-checks
test -s /usr/local/share/codex-box/sessions.py
./setup.sh
test "$(grep -c 'tailscale up ' /run/events)" = 2
test "$(grep -c 'systemctl reboot' /run/events)" = 1
test "$(grep -c '/usr/local/bin/codex-box setup$' /run/events)" = 3
test "$(grep -c '^useradd ' /run/events)" = 1
rm /run/connected
touch /run/browser
BOOTSTRAP_USER=operator ./setup.sh </dev/null >/run/output
grep -q 'ssh operator@100.64.1.2' /run/output
grep -q '^Ready. Log in as operator' /run/output
grep -q '^runuser -u operator ' /run/events
echo 'Bootstrap source, key, browser, readiness, relabel, resume and repeat checks passed'
INNER
