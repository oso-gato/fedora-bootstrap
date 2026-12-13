#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
export HOME=$root/host PATH=$root/bin:$PATH
mkdir -p "$root/bin" "$HOME" "$root/share/codex-box"
cp HOST.md "$root/share/codex-box"
sed -e "s|/usr/local/libexec/|$root/bin/|g" -e "s|/usr/local/share/|$root/share/|g" codex-box > "$root/bin/codex-box"
cat > "$root/bin/mock" <<'MOCK'
#!/usr/bin/env bash
set -eu
if [[ ${0##*/} == distrobox && -e /proc/$$/fd/9 ]]; then
    echo "Leaked a lock into Distrobox" >&2
    exit 99
fi
echo "${0##*/} $* in $PWD" >> "$HOME/log"
case "${0##*/}:$1" in
    podman:container)
      case $2 in
        exists) [[ -f $HOME/$3 ]];;
        inspect) if [[ ${!#} == fedora-dev ]]; then echo "true ${DEV_LABEL:-nested-v1}"; elif [[ "$4" == "{{.Image}}" ]]; then echo abc123; else cat "$HOME/${!#}"; fi ;;
      esac ;;
    podman:rm) rm "$HOME/$3" ;;
    podman:image)
      tag=${!#}
      case "$2" in
        exists) [[ -f $HOME/${tag##*:}.image ]];;
        inspect) cat "$HOME/${tag##*:}.image";;
        rm) rm "$HOME/${tag##*:}.image";;
      esac ;;
    codex-box-build:*) [[ ! -f $HOME/bad-build ]] || exit 43; echo true > "$HOME/${1##*:}.image" ;;
    distrobox:create) echo "${CODEX_BOX_ROLE:-host}" > "$HOME/$5" ;;
    distrobox:enter)
        if [[ $* == *' codex-box-next -- codex --version' && -e $HOME/bad-check ]]; then exit 46; fi
        if [[ $* == *'build-tree run'* && -e $HOME/bad-namespace ]]; then exit 47; fi
        if [[ $* == *' -- codex hold' ]]; then touch "$HOME/hold"; while [[ -e $HOME/hold ]]; do sleep .1; done; fi
        ;;
esac
MOCK
chmod +x "$root/bin/"*
ln -s "$root/bin/mock" "$root/share/codex-box/build-tree"
for cmd in podman distrobox systemctl codex-box-build codex-box-checks; do ln -s mock "$root/bin/$cmd"; done
state=$HOME/.codex-box
codex-box setup
[[ -f "$state/host/AGENTS.md" && -f "$HOME/.config/systemd/user/codex-box-refresh.timer" ]]
codex-box setup
test "$(grep -c '^codex-box-build' "$HOME/log")" = 1
test "$(grep -c '^build-tree gc' "$HOME/log")" = 2
test "$(codex-box image)" = abc123
codex-box inbox
codex-box reply abc 0
grep 'codex-box-checks reply abc 0' "$HOME/log"
codex-box hold &
pid=$!
for _ in {1..100}; do if [[ -f "$HOME/hold" ]]; then break; fi; sleep .05; done
test -f "$HOME/hold"
codex-box refresh
test "$(grep -c '^codex-box-build' "$HOME/log")" = 1
rm "$HOME/hold"
wait "$pid"
mkdir -p "$HOME/.codex/sessions"
touch "$HOME/.codex/sessions/prior"
for mode in bad-build bad-check bad-namespace; do
    touch "$HOME/$mode"
    if codex-box refresh; then exit 46; fi
    test ! -e "$HOME/codex-box-next"
    test ! -e "$HOME/next.image"
    grep '^codex-box ' "$state/current"
    codex-box --version
    rm "$HOME/$mode"
done
codex-box refresh
grep '^codex-box-next ' "$state/current"
test -f "$state/resume"
script -qec 'codex-box login --device-auth' /dev/null
test -f "$state/resume"
script -qec 'codex-box' /dev/null
test ! -f "$state/resume"
grep -F "distrobox enter codex-box-next -- codex --add-dir $state/builds resume --last" "$HOME/log"
script -qec 'codex-box' /dev/null
test "$(grep -c 'resume --last' "$HOME/log")" = 1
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
test "$(grep -c '^podman exec' "$HOME/log")" = 1
export HOME=$root/dev CODEX_BOX_ROLE=dev
mkdir -p "$HOME"
codex-box setup
script -qec 'codex-box' /dev/null
grep -F -- " -- codex --add-dir $HOME/.codex-box/builds --add-dir /checks/in --add-dir $HOME/.codex-box/jobs in $HOME/work" "$HOME/log"
script -qec 'codex-box login --device-auth' /dev/null
grep -F -- ' -- codex login --device-auth' "$HOME/log"
codex-box exec -C /home/dev/work/foo
grep -q '/checks/in:/checks/in --volume /checks/out:/checks/out:ro' "$HOME/log"
grep 'distrobox enter --no-tty codex-box -- codex exec -C /home/dev/work/foo' "$HOME/log"
if grep '^systemctl' "$HOME/log"; then exit 2; fi
test ! -e "$HOME/.config/systemd/user"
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
