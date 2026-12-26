#!/usr/bin/env bash
# Run the image installer against a simulated DNF and GitHub in an offline namespace.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
mock=$(mktemp -d)
trap 'rm -rf -- "$mock"' EXIT
cat > "$mock/cli" <<'CLI'
#!/usr/bin/env bash
if [[ ${OMIT:-} == "$1" ]]; then echo "unsupported"; exit 0; fi
case "$1" in
    --version)
        [[ -d $CODEX_HOME && -d $TMPDIR && $CODEX_HOME != "$TMPDIR" ]] || exit 1
        if [[ $CASE == wrong-version ]]; then echo 'codex-cli 1.0.0'; else echo 'codex-cli 1.2.3'; fi ;;
    --help) echo '--remote <ADDR>' ;;
    login) echo '--device-auth' ;;
    queue) echo '--thread <THREAD>' ;;
    app-server) echo 'unix://' ;;
    *) exit 1 ;;
esac
CLI
cat > "$mock/helper" <<'MOCK'
#!/usr/bin/env bash
set -eu
echo "${0##*/} $*" >> /tmp/events
case "${0##*/}" in
    dnf)
        if [[ "$*" == 'clean all' ]]; then exit 0; fi
        [[ "$*" == *'--repo=fedora --repo=updates'* && "$*" == *'--setopt=*.gpgcheck=True'* ]]
        case " $* " in
            *' repoquery '*)
                [[ $CASE != query-error ]]
                if [[ $CASE == native ]]; then echo codex; fi ;;
            *' install /usr/bin/codex '*) cp /mock/cli /usr/local/bin/codex ;;
        esac ;;
    rpm) [[ "$*" == '-qf /usr/bin/codex' ]]; echo codex-from-fedora ;;
    curl)
        [[ $* == *"--proto =https --proto-redir =https"* ]]
        [[ $* == *"--connect-timeout 15 --retry 4 --retry-all-errors --retry-max-time 90 --max-time 300"* ]]
        if [[ $* == *'https://api.github.com/repos/openai/codex/releases/latest '* ]]; then
            cp "/tmp/$CASE.json" "${!#}"
        else
            [[ $* == *"https://github.com/openai/codex/releases/download/rust-v1.2.3/$archive "* ]]
            cp "/tmp/$archive" "${!#}"
        fi ;;
esac
MOCK
chmod +x "$mock/cli" "$mock/helper"
for name in dnf rpm curl; do ln -s helper "$mock/$name"; done
for name in host-spawn bwrap unshare pinentry script sudo git python3; do ln -s /usr/bin/true "$mock/$name"; done
bwrap --unshare-all --uid 0 --gid 0 --clearenv --cap-drop ALL \
    --ro-bind /usr /usr --symlink usr/bin bin --symlink usr/lib lib --symlink usr/lib64 lib64 \
    --tmpfs /usr/local --tmpfs /tmp --dev /dev --proc /proc \
    --ro-bind "$mock" /mock --ro-bind "$PWD/install-codex.sh" /install \
    --setenv PATH /usr/local/bin:/mock:/usr/bin --chdir /tmp -- /bin/bash -eu <<'INNER'
mkdir /usr/local/{bin,share}
binary=codex-$(uname -m)-unknown-linux-musl
export archive=$binary.tar.gz
cp /mock/cli "$binary"
tar czf "$archive" "$binary"
sha=$(sha256sum "$archive" | cut -d' ' -f1)
jq -n --arg name "$archive" --arg digest "sha256:$sha" \
    '{draft:false,prerelease:false,tag_name:"rust-v1.2.3",assets:[{$name,$digest,state:"uploaded"}]}' >official.json
jq '.prerelease=true' official.json >preview.json
jq '.assets += [{name:"codex.rpm"}]' official.json >vendor-rpm.json
jq '.assets[0].digest="sha256:"+("0"*64)' official.json >bad-digest.json
jq '.assets[0].state="open"' official.json >unfinished.json
cp official.json wrong-version.json
record=/usr/local/share/codex-source
for mode in query-error vendor-rpm preview unfinished bad-digest; do
    : >events
    if CASE=$mode bash /install >log 2>&1; then echo "Unexpected $mode success"; exit 1; fi
    test ! -e /usr/local/bin/codex
    test ! -e "$record"
    if [[ $mode == query-error ]] && grep -q '^curl ' events; then exit 1; fi
    if [[ $mode == bad-digest ]]; then grep -q FAILED log; fi
done
if CASE=wrong-version bash /install >log 2>&1; then exit 1; fi
grep -q 'Unexpected Codex version' log
test ! -e /.containersetupdone
rm /usr/local/bin/codex "$record"
for feature in --help login queue app-server; do
    if CASE=official OMIT=$feature bash /install >log 2>&1; then
        echo "Accepted CLI without $feature support"
        exit 1
    fi
    test ! -e /.containersetupdone
    rm /usr/local/bin/codex "$record"
done
: >events
CASE=native bash /install
grep -qx codex-from-fedora "$record"
if grep -q '^curl ' events; then exit 1; fi
rm /usr/local/bin/codex "$record"
CASE=official bash /install
grep -Fqx "$sha  https://github.com/openai/codex/releases/download/rust-v1.2.3/$archive" "$record"
test -x /usr/local/bin/codex
if compgen -G '/tmp/tmp.*'; then exit 1; fi
echo 'Package preference, lookup failure, stable release, digest, CLI features, version and scratch cleanup passed'
INNER
