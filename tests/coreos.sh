#!/usr/bin/env bash
# Run the real entry points with synthetic Cloud and live hardware in a private root.
# There is no block device, network, system bus, or access to the real kexec interface.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
ssh-keygen -q -t ed25519 -N '' -C throwaway -f "$tmp/key"
ssh-keygen -q -t ed25519 -N '' -C other-device -f "$tmp/other"
awk '/^```bash$/ {copy=1; next}
     copy && /^```$/ {exit}
     copy' README.md > "$tmp/first-run"
bash -n "$tmp/first-run"
# Use the same isolated command directory for the root VPN helper.
sed 's|^export PATH=.*|export PATH=/usr/sbin:/usr/bin|' coreos/tailscale > "$tmp/vpn"
sed 's|^export PATH=.*|export PATH=/usr/sbin:/usr/bin|' coreos/vps-join > "$tmp/join"
sed 's|/usr/bin/id|/usr/sbin/id|g; s|/usr/bin/sudo|/usr/sbin/sudo|g' coreos/login.sh > "$tmp/profile"
chmod +x "$tmp/vpn" "$tmp/join"
mkdir "$tmp/bin"
cat > "$tmp/bin/mock" <<'MOCK'
#!/usr/bin/bash
set -eu
cmd=${0##*/}
echo "$cmd $*" >> /run/calls
case $cmd in
    id) [[ $1 == -un ]]; echo "${TEST_LOGIN:-core}" ;;
    sudo) [[ $1 == -n ]]; shift; exec "$@" ;;
    dnf)
        [[ $* == *'--repo=fedora --repo=updates --setopt=*.gpgcheck=True'* &&
           $* == *'kexec-tools podman NetworkManager iproute util-linux'* ]] ;;
    curl)
        [[ $1 == --disable && ${!#} == https://github.com/oso-gato.keys &&
           $* == *"--proto =https"* && $* == *"--max-filesize 65536"* &&
           $* != *"--location"* && $* != *"--insecure"* && -z ${TS_AUTHKEY+x} ]]
        until [[ $1 == --output ]]; do shift; done
        [[ $2 == /var/tmp/fedora-coreos.*/github.keys ]]
        case $(cat /run/response) in
            offline) exit 7 ;;
            empty) : >"$2" ;;
            redirect) cat /operator.pub >"$2"; echo 301; exit ;;
            invalid) echo '<html>wrong response</html>' >"$2" ;;
            valid) cat /other.pub /operator.pub >"$2" ;;
            *) exit 2 ;;
        esac
        echo 200 ;;
    git)
        case $1 in
            clone)
                [[ $* == 'clone --depth 1 --branch main https://github.com/oso-gato/fedora-bootstrap.git /root/fedora-bootstrap' ]]
                if [[ -d /run/old-main ]]; then
                    ln -s /run/old-main /root/fedora-bootstrap
                else
                    ln -s /repo /root/fedora-bootstrap
                fi ;;
            rev-parse) echo test-checkout ;;
            *) exit 1 ;;
        esac ;;
    systemd-detect-virt) if [[ -e /run/physical ]]; then echo none; exit 1; fi; echo kvm ;;
    swapon) ;;
    df) echo 'vda 10000000 0 10000000 0% /' ;;
    findmnt) echo /dev/vda4 ;;
    lsblk)
        if [[ $1 != --json ]]; then echo 'vda 200G'; exit; fi
        cat /run/blocks
        if [[ -e /run/change-disk ]]; then
            sed -i 's/12345678-04/00000000-04/g' /run/blocks
        fi ;;
    ip)
        case "$*" in
            *'route show default') echo '[{"dev":"ens3","gateway":"192.0.2.1","dst":"default"}]' ;;
            *'address show'*) cat /run/addresses ;;
            *) exit 1 ;;
        esac ;;
    nmcli)
        case "$4" in
            GENERAL.TYPE) echo ethernet ;;
            GENERAL.CON-UUID) echo '63987382-2927-43db-8e91-f271cdf4876f' ;;
            ipv4.method|ipv6.method) echo auto ;;
            IP4.DNS) echo 192.0.2.2 ;;
            IP6.DNS) ;;
            *) exit 1 ;;
        esac ;;
    podman)
        [[ ! -e github.keys && ! -e operator.pub ]]
        [[ -z ${TS_AUTHKEY+x} && -z ${TS_AUTH_KEY+x} && -z ${key+x} &&
           $* != *'--insecure'* && $* != *'tskey-auth-test-vpn-key'* ]]
        case "$*" in
            'exec vps-tailscale /usr/bin/tailscale wait '*) test -e /run/enrolled ;;
            'exec -i vps-tailscale /usr/bin/tailscale up --accept-dns=false --timeout=5m --auth-key=file:/dev/stdin')
                [[ $(cat) == tskey-auth-test-vpn-key && ! -e /run/reject ]]
                touch /run/enrolled ;;
            'exec vps-tailscale /usr/bin/tailscale up --accept-dns=false --timeout=5m')
                touch /run/enrolled ;;
            'exec vps-tailscale /usr/bin/test -s /var/lib/tailscale/tailscaled.state') test ! -e /run/missing-state ;;
            'exec vps-tailscale /usr/bin/tailscale status --json')
                if [[ -e /run/no-node ]]; then echo '{"BackendState":"NeedsLogin"}'
                else echo '{"BackendState":"Running","Self":{"ID":"node"},"TailscaleIPs":["100.100.1.2"]}'; fi ;;
            *'ghcr.io/sigstore/cosign/cosign@sha256:'*' --annotations profile=vps ghcr.io/oso-gato/fedora-host-images/vps:stable')
                [[ $* == *'--certificate-identity https://github.com/oso-gato/fedora-bootstrap/.github/workflows/images.yml@refs/heads/main'* &&
                   $* == *'--certificate-oidc-issuer https://token.actions.githubusercontent.com'* && ! -e /run/no-release ]] ;;
            *ignition-validate*) jq -e '.ignition.version=="3.5.0"' "$(basename "${!#}")" >/dev/null ;;
            *'pxe network wrap'*) cp vps.nmconnection net.img ;;
            *'pxe ignition wrap'*) cp live.ign site.img; cp host.ign live.ign /run/ ;;
            *'download --stream stable'*)
                [[ ! -e /run/bad-signature ]]
                echo kernel > fedora-coreos-test-live-kernel.x86_64
                echo initramfs > fedora-coreos-test-live-initramfs.x86_64.img
                [[ -e /run/no-rootfs ]] || echo rootfs > fedora-coreos-test-live-rootfs.x86_64.img ;;
            *) exit 1 ;;
        esac ;;
    kexec)
        if [[ $2 == --unload ]]; then echo 0 > /sys/kernel/kexec_loaded; exit; fi
        [[ $* != *'selinux=0'* && $* != *'enforcing=0'* && $* != *'reuse-cmdline'* && $* != *'root='* ]]
        [[ $* == *'ignition.firstboot ignition.platform.id=metal enforcing=1'* ]]
        cat fedora-coreos-test-live-{initramfs,rootfs}.x86_64.img net.img site.img | cmp - live.img
        echo 1 > /sys/kernel/kexec_loaded ;;
    systemctl)
        if [[ $* == 'show --property=ActiveState --value vps-write-coreos.service' ]]; then
            if [[ -e /run/in-progress ]]; then echo activating; else echo inactive; fi
        else
            [[ $* == 'start vps-tailscale.service' || ( $* == kexec && ! -e /run/reboot-fail ) ]]
        fi ;;
    journalctl) echo 'installer journal' ;;
    getenforce) cat /run/mode ;;
    ss) [[ -e /run/connected ]] && echo '0 0 192.0.2.44:22 198.51.100.5:12345' ;;
    systemd-run)
        [[ $* == *'/usr/bin/coreos-installer install --offline --ignition-file /etc/vps/host.ign'* && ${!#} == /dev/vda ]]
        [[ $* == *'--append-karg console=tty0 --append-karg console=ttyS0,115200n8'* && $* != *'--console '* ]]
        touch /run/wrote
        [[ ! -e /run/write-failed ]]
        [[ $* == *'ExecStartPost='*'/usr/bin/touch /run/vps-coreos-installed'* ]]
        if [[ $* == *'systemctl reboot'* ]]; then
            [[ $* == *'/usr/bin/touch /run/vps-coreos-installed && /usr/bin/systemd-run --quiet --unit=vps-boot-installed --on-active=5s /usr/bin/systemctl reboot'* ]]
            touch /run/scheduled
        fi
        if [[ ! -e /run/no-receipt ]]; then touch /run/vps-coreos-installed; fi ;;
    *) exit 1 ;;
esac
MOCK
chmod +x "$tmp/bin/mock"
for name in sudo id dnf git curl systemd-detect-virt swapon df findmnt lsblk ip nmcli podman kexec systemctl getenforce ss systemd-run journalctl; do
    ln -s mock "$tmp/bin/$name"
done
bwrap --unshare-all --uid 0 --gid 0 --cap-drop ALL --clearenv \
    --ro-bind /usr/bin /usr/bin --ro-bind /usr/lib /usr/lib --ro-bind /usr/lib64 /usr/lib64 \
    --ro-bind /usr/share /usr/share --symlink usr/bin bin --symlink usr/lib lib --symlink usr/lib64 lib64 \
    --ro-bind "$(realpath "$(command -v awk)")" /etc/alternatives/awk \
    --ro-bind "$tmp/bin" /usr/sbin --ro-bind "$PWD" /repo --ro-bind "$tmp/key.pub" /operator.pub --ro-bind "$tmp/other.pub" /other.pub \
    --ro-bind "$tmp/join" /usr/local/bin/vps-join --ro-bind "$tmp/profile" /profile \
    --ro-bind "$PWD/coreos/install-coreos" /usr/local/bin/install-coreos \
    --ro-bind "$tmp/first-run" /first-run --ro-bind "$tmp/vpn" /vpn \
    --dev /dev --tmpfs /run --tmpfs /tmp --tmpfs /sys --tmpfs /proc --tmpfs /var \
    --setenv PATH /usr/sbin:/usr/bin --setenv HOME /root --setenv SHELL /usr/bin/bash \
    --chdir /repo -- /usr/bin/bash -eu <<'SANDBOX' | tee "$tmp/commands.log"
trap 'echo "Failed on shell line $LINENO" >&2' ERR
mkdir -p /var/tmp /var/lib /root /etc /sys/class/net/ens3/device /sys/kernel /proc/sys/kernel
echo 'root:x:0:0:root:/root:/bin/bash' > /etc/passwd
printf 'ID=fedora\nVARIANT_ID=cloud\nVERSION_ID=44\n' > /etc/os-release
echo 'MemAvailable: 14900000 kB' > /proc/meminfo
echo 'root=/dev/vda4 selinux=0 enforcing=0' > /proc/cmdline
echo 0 > /proc/sys/kernel/kexec_load_disabled
echo 0 > /sys/kernel/kexec_loaded
echo '[{"address":"52:54:00:12:ab:10","mtu":1500,"addr_info":[{"family":"inet","local":"192.0.2.44","prefixlen":24,"scope":"global"}]}]' > /run/addresses
echo '{"blockdevices":[{"name":"zram0","type":"disk","mountpoints":["[SWAP]"]},{"name":"vda","type":"disk","size":214748364800,"ro":false,"rm":false,"log-sec":512,"mountpoints":[null],"children":[{"name":"vda4","partuuid":"12345678-04","type":"part","mountpoints":["/"]}]}]}' > /run/blocks
export TS_AUTHKEY=test-never-embedded TS_AUTH_KEY=no-secret
touch /run/ostree-booted
if bash /first-run >/dev/null 2>&1 || [[ -f /run/calls ]]; then exit 1; fi
rm /run/ostree-booted
touch /run/physical
if bash /first-run >/run/physical-check 2>&1; then exit 1; fi
grep -Fq 'KVM VPS' /run/physical-check
if grep -Eq '^(dnf|git|kexec|systemctl) ' /run/calls; then exit 1; fi
rm /run/physical
echo 'PASS CoreOS root paste refuses physical hosts before package installation or checkout'
# A copied candidate README may still fetch an earlier release of main.
mkdir /run/old-main
if bash /first-run >/run/stale 2>&1; then exit 1; fi
grep -q 'lacks the VPS image verifier' /run/stale
! grep -q '^kexec ' /run/calls || exit 1
test -L /root/fedora-bootstrap
rm /root/fedora-bootstrap
rmdir /run/old-main
for name in '' '..' 'oso-gato?query' 'test/account' '-test' 'test--key' "test-"; do
    if ./coreos.sh plan --github "$name" </dev/null >/dev/null 2>&1; then exit 1; fi
done
! grep -q '^curl ' /run/calls || exit 1
for response in offline empty redirect invalid; do
    echo "$response" > /run/response
    if echo 1 | ./coreos.sh plan --github oso-gato >/dev/null 2>&1; then exit 1; fi
done
echo valid >/run/response
for choice in '' 0 3 -1 '1 2' all; do
    if echo "$choice" | ./coreos.sh plan --github oso-gato >/dev/null 2>&1; then exit 1; fi
done
! grep -Eq '^(kexec|podman) ' /run/calls || exit 1
test -z "$(ls -A /var/tmp)"
echo 1 | ./coreos.sh plan --github oso-gato > /run/choice
! grep -Eq 'other-device|throwaway|ssh-ed25519 AAAA' /run/choice || exit 1
check_key() {
    local chosen
    chosen=$(cut -d' ' -f1,2 "$1")
    for config in /run/host.ign /run/live.ign; do
        jq -e --arg key "$chosen" '.passwd.users == [{"name":"core","sshAuthorizedKeys":[$key]}]' "$config" >/dev/null
    done
}
check_key /other.pub
echo 'GitHub key selection, cancellation, invalid input and download failures passed.'
touch /run/physical
if ./coreos.sh plan /operator.pub >/run/result 2>&1; then exit 1; fi
grep -Fq 'Expected a KVM virtual machine' /run/result
rm /run/physical
./coreos.sh plan /operator.pub > /run/plan
grep -q 'Cloud SELinux: Disabled' /run/plan
! grep -Eq '(^kexec |^systemctl |:rw,Z|:ro,Z)' /run/calls || exit 1
test ! -e /run/wrote
echo 1 > /proc/sys/kernel/kexec_load_disabled
if ./coreos.sh plan /operator.pub >/dev/null 2>&1; then exit 1; fi
echo 0 > /proc/sys/kernel/kexec_load_disabled
mkdir -p /sys/fs/selinux
echo 1 > /sys/fs/selinux/enforce
./coreos.sh plan /operator.pub >/dev/null
grep -q '/data:rw,Z' /run/calls
rm /sys/fs/selinux/enforce
run_live() { printf '%s\n' "$1" | script -qec './coreos.sh live /operator.pub' /dev/null > /run/result; }
for bad in bad-signature no-rootfs; do
    touch /run/"$bad"
    if run_live 'BOOT LIVE'; then exit 1; fi
    rm /run/"$bad"
done
if run_live 'no'; then exit 1; fi
! grep -q '^kexec ' /run/calls || exit 1
touch /run/reboot-fail
if run_live 'BOOT LIVE'; then exit 1; fi
grep -q '^kexec -s --unload' /run/calls
rm /run/reboot-fail
touch /run/no-release
if run_live 'ERASE /dev/vda 12345678-04'; then exit 1; fi
if printf '%s\n' 'ERASE /dev/vda 12345678-04' | script -qec './coreos.sh guided /operator.pub' /dev/null >/run/result; then exit 1; fi
grep -Fq 'signed public VPS channel is unavailable' /run/result
rm /run/no-release
if printf '%s\n' 'ERASE /dev/vda 00000000-04' | script -qec './coreos.sh guided /operator.pub' /dev/null >/run/result; then exit 1; fi
grep -q 'Cancelled before loading' /run/result
test "$(cat /sys/kernel/kexec_loaded)" = 0
printf '2\nERASE /dev/vda 12345678-04\n' | script -qec 'bash /first-run' /dev/null > /run/result ||
    { cat /run/result; exit 1; }
check_key /operator.pub
grep -Fq 'https://github.com/oso-gato.keys' /run/result
grep -q '^dnf ' /run/calls
grep -q '^git clone' /run/calls
test ! -e /run/wrote
test "$(cat /sys/kernel/kexec_loaded)" = 1
test -z "$(ls -A /var/tmp)"
echo 'Cloud preflight, SELinux modes, failed downloads, cancellation and RAM handover passed.'
mkdir -p /etc/vps /run/coreos-installer/osmet
touch /run/coreos-installer/osmet/test.osmet
cp /run/host.ign /etc/vps/
jq -r '.storage.files[]|select(.path=="/etc/vps/identity.json")|.contents.source|split(",")[1]' /run/live.ign | base64 -d >/etc/vps/identity.json
test "$(jq -r .root_partuuid /etc/vps/identity.json)" = 12345678-04
approval=$(sha256sum /etc/vps/identity.json | cut -d' ' -f1)
grep -Fq "bootstrap.install=$approval" /run/calls
jq -e 'any(.systemd.units[]; .name=="guided-install.service" and .enabled)' /run/live.ign >/dev/null
jq -e 'any(.storage.files[]; .path=="/etc/codex-host/auto-stage")' /run/host.ign >/dev/null
install_live() { printf '%s\n' "$1" | script -qec './coreos/install-coreos' /dev/null > /run/result; }
phrase='ERASE /dev/vda 12345678-04'
refuse() {
    if install_live "${1:-$phrase}" || [[ -e /run/wrote ]]; then cat /run/result; exit 1; fi
}
refuse
touch /run/ostree-live
echo Disabled > /run/mode
refuse
echo Permissive > /run/mode
refuse
echo Enforcing > /run/mode
refuse
touch /run/connected
refuse
sed -i 's|\["/"\]|[null]|g' /run/blocks
refuse 'yes'
echo changed >> /etc/vps/host.ign
refuse
cp /run/host.ign /etc/vps/
touch /run/change-disk
refuse
rm /run/change-disk
sed -i 's/00000000-04/12345678-04/g' /run/blocks
# No command-line approval, no matching live key or changed disk plan.
if ./coreos/install-coreos --authorized >/run/result 2>&1; then exit 1; fi
grep -Fq 'No matching Cloud approval' /run/result
echo "bootstrap.install=$approval-other" >/proc/cmdline
if ./coreos/install-coreos --authorized >/run/result 2>&1; then exit 1; fi
grep -Fq 'No matching Cloud approval' /run/result
echo "bootstrap.install=$approval" >/proc/cmdline
if ./coreos/install-coreos --authorized >/run/result 2>&1; then exit 1; fi
grep -Fq 'Missing operator key' /run/result
mkdir -p /var/home/core/.ssh/authorized_keys.d
cp /other.pub /var/home/core/.ssh/authorized_keys.d/ignition
if ./coreos/install-coreos --authorized >/run/result 2>&1; then exit 1; fi
grep -Fq 'Live SSH key does not match' /run/result
cp /operator.pub /var/home/core/.ssh/authorized_keys.d/ignition
echo ' ' >>/etc/vps/identity.json
if ./coreos/install-coreos --authorized >/run/result 2>&1; then exit 1; fi
grep -Fq 'No matching Cloud approval' /run/result
sed -i '$d' /etc/vps/identity.json
touch /run/physical
if ./coreos/install-coreos --authorized </dev/null >/run/result 2>&1; then exit 1; fi
grep -Fq 'requires a KVM virtual machine' /run/result
test ! -e /run/wrote && test ! -e /run/scheduled
rm /run/physical
echo 'PASS Cloud and approved live installer refuse bare metal before any write'
./coreos/install-coreos --authorized </dev/null >/run/result
test -f /run/wrote && test -f /run/scheduled && test -f /run/vps-coreos-installed
grep -Fq 'Installation complete. Reboot scheduled.' /run/result
rm /run/wrote /run/scheduled /run/vps-coreos-installed
echo 'PASS guided approval, no second prompt and reboot on success only'
touch /run/in-progress
./coreos/install-coreos status | grep 'Install in progress'
install_live "$phrase"
grep -q 'Install in progress' /run/result
test ! -e /run/wrote
rm /run/in-progress
touch /run/write-failed
if install_live "$phrase"; then exit 1; fi
test -e /run/wrote || { cat /run/result; exit 1; }
grep -q 'Install unconfirmed' /run/result
rm /run/write-failed /run/wrote
touch /run/no-receipt
if install_live "$phrase"; then exit 1; fi
grep -q 'Missing completion record' /run/result
rm /run/no-receipt /run/wrote
install_live "$phrase" || { cat /run/result; exit 1; }
test -e /run/wrote
grep -q 'Installation complete' /run/result
rm /run/wrote
./coreos/install-coreos status | grep 'Installation complete'
install_live "$phrase"
test ! -e /run/wrote
! grep -q '^systemctl reboot' /run/calls || exit 1
test ! -e /run/scheduled
rm /run/vps-coreos-installed
# Recreate a login shell with its own terminal. Exercise the actual profile
# twice in one shell to catch duplicate prompts during shell startup.
profile() { printf '%s\n' "$1" | script -qec "bash --noprofile --norc -ic '. /profile; . /profile' ${2:--bash}" /dev/null >/run/terminal; }
export SSH_CONNECTION='198.51.100.5 12345 192.0.2.44 22' SSH_TTY=/dev/pts/1
mkdir -p /etc/systemd/system
touch /etc/systemd/system/guided-install.service
profile "$phrase"
grep -Fq 'No successful install recorded' /run/terminal
test ! -e /run/wrote && test ! -e /run/scheduled
rm /etc/systemd/system/guided-install.service
profile ''
grep -q 'Cancelled before writing' /run/terminal
test "$(grep -c 'to install Fedora CoreOS:' /run/terminal)" = 1
test ! -e /run/wrote && test ! -e /run/scheduled
touch /run/write-failed
profile "$phrase"
grep -q 'Install unconfirmed' /run/terminal
test -e /run/wrote
test ! -e /run/scheduled
rm /run/write-failed /run/wrote
profile "$phrase"
grep -Fq 'Installation complete. Reboot scheduled.' /run/terminal
test -e /run/scheduled
test -e /run/wrote
test ! -e /var/lib/vps-tailnet-joined
rm /run/ostree-live
touch /run/ostree-booted
echo 'Interactive live login, cancellation, failed write and successful reboot scheduling passed.'
echo 'Live guard, wrong host, mount, SELinux, changed disk, failure and installer arguments passed.'
unset TS_AUTHKEY TS_AUTH_KEY
before=$(grep -c '^sudo ' /run/calls)
profile unused bash
TEST_LOGIN=other profile unused
SSH_TTY='' profile unused
SSH_CONNECTION='' profile unused
script -qec "bash --noprofile --norc -c '. /profile' -bash" /dev/null </dev/null > /run/result
bash --noprofile --norc -ic '. /profile' -bash </dev/null >/run/result 2>&1
test "$(grep -c '^sudo ' /run/calls)" = "$before"
profile skip
grep -q 'Deferred' /run/terminal
test ! -e /var/lib/vps-tailnet-joined
profile 'uname -a'
grep -q 'setup is pending' /run/terminal
! grep -qE 'tailscale up ' /run/calls || exit 1
(
    flock -n 8
    profile ''
    grep -q 'Another terminal' /run/terminal
) 8>/run/vps-join.lock
test ! -e /var/lib/vps-tailnet-joined
echo 'Only interactive core SSH prompts. Skip, invalid input and competing terminals passed.'
join() { printf '%s\n' "$1" | script -qec '/vpn join' /dev/null > /run/result; }
touch /run/reject
if join tskey-auth-test-vpn-key || [[ -e /run/enrolled ]]; then exit 1; fi
rm /run/reject
test ! -e /var/lib/vps-tailnet-joined
profile tskey-auth-test-vpn-key
test -e /run/enrolled
test -e /var/lib/vps-tailnet-joined
grep -q 'ssh core@100.100.1.2' /run/terminal
profile unused
! grep -q 'Tailscale setup' /run/terminal || exit 1
join unused
touch /run/missing-state
if join unused || grep -q 'Connect over the tailnet' /run/result; then exit 1; fi
rm /run/missing-state /var/lib/vps-tailnet-joined
touch /run/no-node
profile unused
test ! -e /var/lib/vps-tailnet-joined
rm /run/no-node /run/enrolled
profile ''
grep -q 'ssh core@100.100.1.2' /run/terminal
test -e /var/lib/vps-tailnet-joined
test -e /run/enrolled
test "$(grep -c 'tailscale up ' /run/calls)" = 3
! grep -qE 'tskey-auth-test-vpn-key|--ssh' /run/calls || exit 1
echo 'VPN key over stdin, rejection, existing enrollment and browser login passed.'
SANDBOX
grep -Fqx 'VPN key over stdin, rejection, existing enrollment and browser login passed.' "$tmp/commands.log"
tests/coreos-image.sh
bash tests/firstboot.sh
