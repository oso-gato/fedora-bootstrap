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
awk '/^## Keep Fedora Cloud$/ {cloud=1}
     cloud && /^```bash$/ {copy=1; next}
     copy && /^```$/ {exit}
     copy' README.md > "$mock/first-run"
bash -n "$mock/first-run"
cat > "$mock/service" <<'MOCK'
#!/usr/bin/env bash
set -euo pipefail
# The auth key must not travel in service arguments or their environment.
[[ -z ${TS_AUTHKEY+x} && -z ${TS_AUTH_KEY+x} && -z ${bootstrap_key+x} && -z ${key+x} && "$*" != *test-only-value* ]]
printf '%s %s\n' "${0##*/}" "$*" >> /run/events
case "${0##*/}:${1-}" in
    systemd-detect-virt:--vm) if [[ -e /run/physical ]]; then echo none; exit 1; fi; echo kvm ;;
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
for name in systemd-detect-virt realpath dnf tailscale id useradd loginctl systemctl grubby fixfiles getenforce setenforce restorecon runuser curl; do
    ln -s service "$mock/$name"
done
bwrap --unshare-all --uid 0 --gid 0 --clearenv --cap-drop ALL \
    --ro-bind /usr /usr --symlink usr/bin bin --symlink usr/lib lib \
    --symlink usr/lib64 lib64 --tmpfs /usr/local --tmpfs /run --dev /dev \
    --proc /proc --dir /etc/selinux --dir /etc/systemd/system --dir /tmp --dir /root \
    --ro-bind "$mock" /mock --ro-bind "$PWD" /src --chdir /src \
    --setenv PATH /mock:/usr/bin --setenv HOME /root -- /bin/bash -eu <<'INNER'
if bash /mock/first-run >/run/output 2>&1; then exit 1; fi
grep -q 'root Bash shell on Fedora Cloud' /run/output
test ! -e /run/events
touch /etc/fedora-release
printf 'ID=fedora\nVARIANT_ID=cloud\nVERSION_ID=44\n' > /etc/os-release
for marker in physical ostree-booted ostree-live; do
    touch "/run/$marker"
    for script in /mock/first-run ./setup.sh; do
        if TS_AUTHKEY=test-only-value TS_AUTH_KEY=secret bash "$script" >/run/output 2>&1; then exit 1; fi
        test ! -e /root/fedora-bootstrap
        if grep -Eq '^(dnf|realpath|useradd|systemctl|grubby) ' /run/events; then exit 1; fi
    done
    rm "/run/$marker"
done
echo 'PASS mutable Cloud launcher and installer refuse a physical or immutable host before changes'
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
# Run the paste block in a terminal with a real offline Git clone.
# Simulate initially missing Git and let setup read the key from the PTY.
git -C /run init -qb main /run/upstream
for file in /src/*; do
    if [[ -f $file ]]; then cp "$file" /run/upstream/; fi
done
git -C /run/upstream add .
git -C /run/upstream -c user.name=Lab -c user.email=lab@example.invalid commit -qm main
git -C /run config --global url.file:///run/upstream.insteadOf https://github.com/oso-gato/fedora-bootstrap.git
printf '%s\n' test-only-value | SHELL=/bin/bash script -q -e -E never -c '
    cd /root || exit 1
    command() { [[ $* != "-v git" ]] && builtin command "$@"; }
    source /mock/first-run
' /dev/null >/run/output
grep -q 'Tailscale auth key' /run/output
if grep -q test-only-value /run/output; then exit 1; fi
grep -q '^dnf .* install git$' /run/events
git -C /root/fedora-bootstrap diff --exit-code HEAD
cmp /src/setup.sh /root/fedora-bootstrap/setup.sh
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
# Re-pasting must never run a previous checkout. With Git installed and
# enforcing mode active, a fresh clone should finish without a reboot.
if bash /mock/first-run >/run/output 2>&1; then exit 1; fi
test "$(grep -c '/usr/local/bin/codex-box setup$' /run/events)" = 3
mv /root/fedora-bootstrap /root/previous
cd /root
bash /mock/first-run </dev/null >/run/output
grep -q '^Ready. Log in as core' /run/output
test "$(grep -c '^dnf .* install git$' /run/events)" = 1
test "$(grep -c '^systemctl reboot' /run/events)" = 1
cd /src
rm /run/connected
touch /run/browser
BOOTSTRAP_USER=operator ./setup.sh </dev/null >/run/output
grep -q 'ssh operator@100.64.1.2' /run/output
grep -q '^Ready. Log in as operator' /run/output
grep -q '^runuser -u operator ' /run/events
echo 'Bootstrap paste, clone, key, browser, readiness, relabel, resume and repeat checks passed'
INNER
