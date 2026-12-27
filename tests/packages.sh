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
            case "$CASE" in
                listing-dns) echo 000; exit 6 ;;
                listing-connect) echo 000; exit 7 ;;
                bad-tls) echo 000; exit 60 ;;
                transfer) echo 200; exit 18 ;;
                bad-timeout) echo 000; exit 28 ;;
            esac
            if [[ $CASE == listing-* ]]; then
                if [[ $CASE == listing-429 ]]; then echo 429; else echo 403; fi
                exit 22
            fi
            if [[ $CASE == unavailable ]]; then echo 503; exit 22; fi
            cp "/tmp/$CASE.json" "${!#}"
        elif [[ $* == *'https://github.com/openai/codex/releases/latest '* ]]; then
            [[ $* == *'--no-location '* && $CASE == listing-* ]]
            if [[ $CASE == listing-foreign ]]; then echo 'https://example.invalid/tag/rust-v1.2.3'
            elif [[ $CASE == listing-preview ]]; then echo 'https://github.com/openai/codex/releases/tag/rust-v1.2.3-rc'
            else echo 'https://github.com/openai/codex/releases/tag/rust-v1.2.3'; fi
        elif [[ $* == *'https://github.com/openai/codex/releases/expanded_assets/rust-v1.2.3 '* ]]; then
            cp "/tmp/$CASE.html" "${!#}"
        else
            [[ $* == *"https://github.com/openai/codex/releases/download/rust-v1.2.3/$archive "* ]]
            cp "/tmp/$archive" "${!#}"
        fi ;;
esac
MOCK
chmod +x "$mock/cli" "$mock/helper"
for name in dnf rpm curl; do ln -s helper "$mock/$name"; done
for name in host-spawn bwrap unshare pinentry script sudo git; do ln -s /usr/bin/true "$mock/$name"; done
cat >"$mock/python3" <<'PYTHON'
#!/usr/bin/env bash
if [[ $1 == -c ]]; then exit 0; fi
exec /usr/bin/python3 "$@"
PYTHON
chmod +x "$mock/python3"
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
cat >listing-403.html <<HTML
<ul class="assets">
<li class="row"><a href="/openai/codex/releases/download/rust-v1.2.3/$archive">$archive</a>
<span>sha256:$sha</span><clipboard-copy value="sha256:$sha"></clipboard-copy></li>
<li class="row"><a href="/openai/codex/archive/refs/tags/rust-v1.2.3.zip">zip</a></li>
<li class="row"><a href="/openai/codex/archive/refs/tags/rust-v1.2.3.tar.gz">tar</a></li>
</ul>
HTML
for case_ in 429 dns connect; do cp listing-403.html "listing-$case_.html"; done
sed 's/>zip</>codex.RPM</' listing-403.html >listing-rpm.html
sed "s/$sha/$(printf %064d 0)/g" listing-403.html >listing-corrupt.html
sed 's/value="/value="x/' listing-403.html >listing-sha.html
sed 's|</ul>||' listing-403.html >listing-partial.html
sed '2,3p' listing-403.html >listing-duplicate.html
sed 's/rust-v1.2.3/rust-v1.2.2/g' listing-403.html >listing-stale.html
record=/usr/local/share/codex-source
for mode in query-error vendor-rpm preview unfinished bad-digest unavailable bad-tls transfer bad-timeout listing-rpm listing-corrupt listing-sha \
        listing-foreign listing-preview listing-duplicate listing-stale listing-partial; do
    : >events
    if CASE=$mode bash /install >log 2>&1; then echo "Unexpected $mode success"; exit 1; fi
    test ! -e /usr/local/bin/codex
    test ! -e "$record"
    if [[ $mode == query-error ]] && grep -q '^curl ' events; then exit 1; fi
    if [[ $mode == bad-digest || $mode == listing-corrupt ]]; then grep -q FAILED log; fi
    if [[ $mode != listing-* ]] && grep -q 'expanded_assets' events; then exit 1; fi
    if [[ $mode == listing-* && $mode != listing-corrupt ]] && grep -q '/releases/download/' events; then exit 1; fi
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
for mode in listing-403 listing-429 listing-dns listing-connect; do
    : >events
    CASE=$mode bash /install
    grep -Fq 'expanded_assets/rust-v1.2.3' events
    grep -Fqx "$sha  https://github.com/openai/codex/releases/download/rust-v1.2.3/$archive" "$record"
    test -x /usr/local/bin/codex
    rm -f "$record" /usr/local/bin/codex /.containersetupdone
done
CASE=official bash /install
grep -Fqx "$sha  https://github.com/openai/codex/releases/download/rust-v1.2.3/$archive" "$record"
test -x /usr/local/bin/codex
if compgen -G '/tmp/tmp.*'; then exit 1; fi
echo 'Package preference, lookup failure, API and public asset listing, digest, CLI features, version and scratch cleanup passed'
INNER
