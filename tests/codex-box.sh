#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
export HOME=$root/host PATH=$root/bin:$PATH
mkdir -p "$root/bin" "$HOME" "$root/share/codex-box"
cp HOST.md "$root/share/codex-box"
sed -e "s|/usr/local/libexec/|$root/bin/|g" -e "s|/usr/local/share/|$root/share/|g" \
    -e "s|/run/ostree-booted|$root/ostree-booted|g" \
    -e "s|/var/lib/codex-coreos/ready|$root/ready|g" codex-box > "$root/bin/codex-box"
cat > "$root/bin/mock" <<'MOCK'
#!/usr/bin/env bash
set -eu
if [[ ${0##*/} == @(podman|distrobox) && ( -e /proc/$$/fd/9 || -e /proc/$$/fd/8 ) ]]; then
    echo "Leaked a lock into ${0##*/}" >&2
    exit 99
fi
echo "${0##*/} $* in $PWD" >> "$HOME/log"
case "${0##*/}:$1" in
    podman:exec)
      if [[ $2 == --detach && " $* " == *' --env HOME='* ]]; then
          echo "The server must share Distrobox's HOME with the session client" >&2
          exit 99
      fi ;;
    podman:container)
      case $2 in
        exists) [[ -f $HOME/$3 ]];;
        cleanup)
          if [[ -e $HOME/reaping ]]; then rm "$HOME/reaping"; exit 125; fi
          [[ -e "$HOME/stopped" ]];;
        inspect)
          if [[ ${!#} == fedora-dev ]]; then echo "true ${DEV_LABEL:-nested-v2}"
          elif [[ $4 == "{{.Image}}" ]]; then echo abc123
          elif [[ $4 == "{{.State.Running}}" ]]; then echo true
          elif [[ $4 == *State.Status* ]]; then
            [[ $4 == '{{.State.Status}} {{.State.Running}} {{.State.Pid}}' && -e $HOME/stopped ]] || exit 1
            echo 'exited false 0'
          else cat "$HOME/${!#}"; fi ;;
      esac ;;
    podman:stop) if [[ -e $HOME/stop-error ]]; then exit 125; fi ;;
    podman:rm) rm "$HOME/$3" ;;
    podman:image)
      tag=${!#}
      case "$2" in
        exists) [[ -f $HOME/${tag##*:}.image ]];;
        inspect) cat "$HOME/${tag##*:}.image";;
        rm) rm "$HOME/${tag##*:}.image";;
      esac ;;
    codex-box-build:*)
        if [[ -e $HOME/consume-input ]]; then cat >/dev/null; fi
        [[ ! -f $HOME/bad-build ]] || exit 43
        echo true > "$HOME/${1##*:}.image" ;;
    distrobox:create) echo "${CODEX_BOX_ROLE:-host}" > "$HOME/$5" ;;
    distrobox:enter)
        if [[ ${2:-} == --no-tty && ${4:-} == -- && ${5:-} == /bin/* ]]; then
            shift 4
            exec "$@"
        fi
        if [[ $* == *' codex-box-next -- codex --version' && -e $HOME/bad-check ]]; then exit 46; fi
        if [[ $* == *'build-tree run'* && -e $HOME/bad-namespace ]]; then exit 47; fi
        if [[ $* == *' codex-box-next restore' && -e $HOME/bad-restore ]]; then exit 48; fi
        if [[ $* == *' codex-box idle' && -e $HOME/active-turn ]]; then exit 75; fi
        if [[ $* == *' -- codex hold' ]]; then touch "$HOME/hold"; while [[ -e $HOME/hold ]]; do sleep .1; done; fi
        ;;
esac
MOCK
chmod +x "$root/bin/"*
ln -s "$root/bin/mock" "$root/share/codex-box/build-tree"
for cmd in podman distrobox systemctl codex-box-build codex-box-checks; do ln -s mock "$root/bin/$cmd"; done
state=$HOME/.codex-box
touch "$root/ostree-booted"
codex-box setup
grep -q '^systemctl --user start codex-box-checks.service ' "$HOME/log"
if grep -q '^systemctl --user restart codex-box-checks.service ' "$HOME/log"; then exit 1; fi
touch "$root/ready"
grep -q 'codex-box-sessions host codex-box probe' "$HOME/log"
codex-box sessions
! grep -q '^podman exec --detach' "$HOME/log" || exit 1
# From this point use the existing-session path in the transport doubles.
mkdir -p "$state/sessions"
touch "$state/sessions/main.json"
[[ -f "$state/host/AGENTS.md" && -f "$HOME/.config/systemd/user/codex-box-refresh.timer" ]]
grep -qx 'ExecStart=/usr/bin/systemd-run --user --scope --quiet /usr/local/bin/codex-box restore' "$HOME/.config/systemd/user/codex-box-restore.service"
grep -qx 'ExecStart=/usr/bin/systemd-run --user --scope --quiet /usr/local/bin/codex-box daily' "$HOME/.config/systemd/user/codex-box-refresh.service"
grep -q '^systemctl --user enable .*codex-box-restore.service' "$HOME/log"
cp "$state/current" "$state/snapshot"
sed -i 's/ .*/ 1999-01-01 2/' "$state/current"
codex-box restore
grep -q '^codex-box 1999-01-01 2$' "$state/current"
mv "$state/snapshot" "$state/current"
echo 'personal operating notes' >> "$state/host/AGENTS.md"
codex-box setup
grep -q '^systemctl --user restart codex-box-checks.service ' "$HOME/log"
grep -qx 'personal operating notes' "$state/host/AGENTS.md"
grep -q '/HOST.md:/run/codex-box-host.md:ro' "$HOME/log"
test "$(grep -c '^codex-box-build' "$HOME/log")" = 1
test "$(grep -c '^build-tree gc' "$HOME/log")" = 2
test "$(codex-box image)" = abc123
# shellcheck disable=SC2016 # Verify shell syntax is passed literally.
# The literal argument vector and the caller's working directory survive.
(
    mkdir -p "$HOME/a directory"
    cd "$HOME/a directory"
    printf '%s\0' 'a b' '' '$(false)' '*' --help $'a\nb' >expected
    codex-box run /bin/printf '%s\0' 'a b' '' '$(false)' '*' --help $'a\nb' >actual
    cmp expected actual
    test "$(codex-box run /bin/pwd)" = "$PWD"
    codex-box run /bin/cat <expected >actual
    cmp expected actual
    if codex-box run /bin/bash -c 'echo one; echo two >&2; exit 37' >out 2>err; then exit 1; else test "$?" = 37; fi
    test "$(cat out)" = one
    test "$(cat err)" = two
    if codex-box run || codex-box run ''; then exit 1; fi
    if codex-box run /bin/bash -c 'flock -xn "$HOME/.codex-box/lock" true'; then exit 1; fi
    script -qec 'codex-box run tty-probe' /dev/null </dev/null
    grep -Fq "distrobox enter codex-box -- tty-probe in $PWD" "$HOME/log"
    script -qec 'codex-box run stderr-probe 2>err' /dev/null </dev/null
    grep -Fq "distrobox enter --no-tty codex-box -- stderr-probe in $PWD" "$HOME/log"
)
echo 'PASS command arguments, cwd, streams, status, shared refresh lock and terminal selection'
pipehome=$root/pipe
mkdir -p "$pipehome/.codex-box"
echo 'codex-box 1999-01-01 2' > "$pipehome/.codex-box/current"
echo host > "$pipehome/codex-box"
touch "$pipehome/consume-input"
printf 'before\0after\n' > "$pipehome/input"
HOME=$pipehome codex-box run /bin/cat < "$pipehome/input" > "$pipehome/output"
grep -q '^codex-box-next ' "$pipehome/.codex-box/current"
cmp "$pipehome/input" "$pipehome/output"
echo 'PASS automatic refresh did not consume the command input'
codex-box inbox
codex-box reply abc 0
grep 'codex-box-checks reply abc 0' "$HOME/log"
codex-box hold &
pid=$!
for _ in {1..100}; do if [[ -f "$HOME/hold" ]]; then break; fi; sleep .05; done
test -f "$HOME/hold"
if codex-box idle; then exit 1; else test "$?" = 75; fi
codex-box refresh
test "$(grep -c '^codex-box-build' "$HOME/log")" = 1
rm "$HOME/hold"
wait "$pid"
codex-box idle
starts=$(grep -c '^podman exec --detach' "$HOME/log")
flock --fcntl -xo "$state/codex-box.server.lock" codex-box idle
test "$starts" = "$(grep -c '^podman exec --detach' "$HOME/log")"
mkdir -p "$HOME/.codex/sessions"
touch "$HOME/.codex/sessions/prior"
for mode in bad-build bad-check bad-namespace bad-restore; do
    touch "$HOME/$mode"
    if codex-box refresh; then exit 46; fi
    test ! -e "$HOME/codex-box-next"
    test ! -e "$HOME/next.image"
    grep '^codex-box ' "$state/current"
    codex-box --version
    rm "$HOME/$mode"
done
test "$(grep -c 'host codex-box restore' "$HOME/log")" -ge 2
touch "$HOME/active-turn"
if codex-box idle; then exit 1; else test "$?" = 75; fi
before=$(grep -c '^codex-box-build' "$HOME/log")
codex-box refresh
test "$before" = "$(grep -c '^codex-box-build' "$HOME/log")"
grep '^codex-box ' "$state/current"
rm "$HOME/active-turn"
touch "$HOME/stop-error"
restores=$(grep -c ' host codex-box restore' "$HOME/log")
if codex-box refresh; then exit 46; fi
grep '^codex-box ' "$state/current"
test ! -f "$HOME/codex-box-next"
test "$(grep -c ' host codex-box restore' "$HOME/log")" = "$((restores+1))"
touch "$HOME/stopped" "$HOME/reaping"
codex-box refresh
test "$(grep -c '^podman container cleanup codex-box ' "$HOME/log")" = 2
rm "$HOME/stopped" "$HOME/stop-error"
grep '^codex-box-next ' "$state/current"
codex-box run /bin/true
grep -Fq 'distrobox enter --no-tty codex-box-next -- /bin/true' "$HOME/log"
script -qec 'codex-box login --device-auth' /dev/null
script -qec 'codex-box' /dev/null
grep -F 'distrobox enter codex-box-next -- /usr/local/bin/codex-box-sessions host codex-box-next session main' "$HOME/log"
script -qec 'codex-box session admin' /dev/null
grep -F 'codex-box-sessions host codex-box-next session admin' "$HOME/log"
grep -F 'codex-box-sessions host codex-box-next restore' "$HOME/log"
grep -Fq 'podman exec --detach --user' "$HOME/log"
codex-box refresh
grep '^codex-box ' "$state/current"
codex-box resume --last
test ! -f "$state/resume"
test -f "$HOME/.codex/sessions/prior"
before=$(grep -c '^build-tree gc' "$HOME/log")
codex-box daily
test "$(grep -c '^build-tree gc' "$HOME/log")" = "$((before+1))"
grep 'podman exec -e CODEX_BOX_ROLE=dev fedora-dev codex-box due' "$HOME/log"
DEV_LABEL=unrelated codex-box daily
flock -x "$state/dev-launch.lock" codex-box daily
test "$(grep -c '^podman exec -e CODEX_BOX_ROLE' "$HOME/log")" = 1
# The pointer alone cannot authorize entry into a name reused by another box.
echo dev > "$HOME/codex-box"
before=$(grep -c '^distrobox enter' "$HOME/log")
if codex-box login --device-auth || codex-box refresh || codex-box image || codex-box run /bin/true; then exit 1; fi
test "$(grep -c '^distrobox enter' "$HOME/log")" = "$before"
echo host > "$HOME/codex-box"
export HOME=$root/dev CODEX_BOX_ROLE=dev
mkdir -p "$HOME"
codex-box setup
grep -q 'codex-box-sessions dev codex-box probe' "$HOME/log"
mkdir -p "$HOME/.codex-box/sessions"
touch "$HOME/.codex-box/sessions/main.json"
script -qec 'codex-box' /dev/null
grep -F -- " -- /usr/local/bin/codex-box-sessions dev codex-box session main in $HOME/work" "$HOME/log"
codex-box deliver-result aabb example -
grep -F -- " -- /usr/local/bin/codex-box-sessions dev codex-box deliver-result aabb example -" "$HOME/log"
script -qec 'codex-box login --device-auth' /dev/null
grep -F -- ' -- codex login --device-auth' "$HOME/log"
codex-box exec -C /home/dev/work/foo
codex-box run /bin/true
grep -Fq 'distrobox enter --no-tty codex-box -- /bin/true' "$HOME/log"
grep -q -- "--unshare-process --unshare-devsys" "$HOME/log"
grep -q '/DEV.md:/run/codex-box-dev.md:ro' "$HOME/log"
grep -q -- 'pre-init-hooks . /run/codex-devpts.sh' "$HOME/log"
grep -q '/checks/in:/checks/in --volume /checks/out:/checks/out:ro' "$HOME/log"
grep 'distrobox enter --no-tty codex-box -- codex exec -C /home/dev/work/foo' "$HOME/log"
if grep '^systemctl' "$HOME/log"; then exit 2; fi
test ! -e "$HOME/.config/systemd/user"
touch "$HOME/active-turn"
if codex-box setup --refresh; then exit 1; else test "$?" = 75; fi
rm "$HOME/active-turn"
if flock -s "$HOME/.codex-box/lock" codex-box setup --refresh; then exit 1; else test "$?" = 75; fi
touch "$HOME/bad-build"
if codex-box setup --refresh; then exit 1; fi
rm "$HOME/bad-build"
grep -q '^codex-box ' "$HOME/.codex-box/current"
codex-box setup --refresh
grep -q '^codex-box-next ' "$HOME/.codex-box/current"
codex-box setup --refresh
grep -q '^codex-box ' "$HOME/.codex-box/current"
sed -i 's/ .*/ 1999-01-01/' "$HOME/.codex-box/current"
codex-box setup
grep '^codex-box-next ' "$HOME/.codex-box/current"
echo someoneelse > "$HOME/codex-box"
if codex-box refresh; then exit 2; fi
grep '^someoneelse' "$HOME/codex-box"
grep '^codex-box-next ' "$HOME/.codex-box/current"
rm "$HOME/codex-box"
echo unmanaged > "$HOME/stable.image"
if codex-box refresh; then exit 2; fi
grep '^unmanaged' "$HOME/stable.image"
export HOME=$root/no-nested
mkdir -p "$HOME"
touch "$HOME/bad-build"
if codex-box login --device-auth; then exit 2; fi
if grep -q 'codex login' "$HOME/log"; then exit 2; fi
echo PASS
