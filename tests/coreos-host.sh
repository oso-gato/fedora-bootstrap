#!/usr/bin/env bash
# Inspect an installed host as core. No package, image, unit or access changes.
set -euo pipefail
fail() { echo "FAIL $*" >&2; exit 1; }
[[ $(id -un) == core && -f /run/ostree-booted && ! -e /run/ostree-live ]] ||
    fail 'Use the installed CoreOS operator account.'
# shellcheck disable=SC1091
. /etc/os-release
[[ $ID == fedora && $VARIANT_ID == coreos && $(getenforce) == Enforcing ]] ||
    fail 'Expected Fedora CoreOS with SELinux enforcing.'
rpm-ostree status --json | jq -e '
    [.deployments[] | select(.booted)] |
    length == 1 and (.[0] | .unlocked == "none" and (.packages == []) and
      all(to_entries[] | select(.key | test("(packages|removals|replacements)$")); (.value|length) == 0))
' >/dev/null || fail 'Review the booted deployment for layering, overrides or an unlock.'
origin=$(sudo -n bootc status --json </dev/null | jq -er '.status.booted.image.image.image')
case $origin in
    quay.io/fedora/fedora-coreos:stable|quay.io/fedora/fedora-coreos@sha256:*)
        systemctl is-active --quiet zincati || fail 'Zincati is offline.'
        systemctl is-active --quiet vps-tailscale.service || fail 'Check vps-tailscale.service.'
        if systemctl is-active --quiet tailscaled.service; then fail 'Two VPN services are active.'; fi
        sudo -n podman inspect --type container vps-tailscale | jq -e '
            .[0] | .State.Running and .HostConfig.ReadonlyRootfs and (.HostConfig.Privileged|not)
            and .HostConfig.NetworkMode == "host" and
            any(.Mounts[]; .Type == "volume" and .Name == "vps-tailscale-state"
                and .Destination == "/var/lib/tailscale")
        ' >/dev/null || fail 'Check the VPN container and its state volume.'
        cli=/usr/local/bin/tailscale
        login='sudo tailscale join'
        echo "PASS $PRETTY_NAME, Enforcing, stock deployment, Zincati" ;;
    ghcr.io/oso-gato/fedora-host-images/vps@sha256:*|ghcr.io/oso-gato/fedora-host-images/strix@sha256:*)
        profile=${origin%@*}
        profile=${profile##*/}
        if [[ $profile == strix ]]; then strix-check --image; fi
        [[ $origin =~ @sha256:[a-f0-9]{64}$ && -s /usr/share/fedora-$profile/sequence ]] ||
            fail 'Missing host release identity.'
        [[ $(systemctl is-enabled zincati.service) == masked &&
            $(systemctl is-enabled bootc-fetch-apply-updates.timer) == masked ]] ||
            fail 'Check conflicting OS update services.'
        for unit in cockpit.socket "fedora-$profile-image.timer" tailscaled.service; do
            systemctl is-active --quiet "$unit" || fail "Check $unit."
        done
        if systemctl is-active --quiet vps-tailscale.service; then fail 'Two VPN services are active.'; fi
        rpm -q cockpit-bridge cockpit-system cockpit-ws cockpit-ws-selinux cockpit-files \
            cockpit-podman cockpit-networkmanager cockpit-selinux cockpit-ostree >/dev/null ||
            fail 'Missing a required Cockpit component.'
        if rpm -q cockpit-storaged >/dev/null; then fail 'Unexpected Storage plugin in the host image.'; fi
        rpm -qf /usr/bin/tailscale >/dev/null || fail 'Missing native Tailscale RPM.'
        cli=/usr/bin/tailscale
        login='host-setup'
        [[ $(ss -H -lnt 'sport = :9090' | awk '{print $4}') == 127.0.0.1:9090 ]] ||
            fail 'Cockpit must listen only on loopback.'
        policy=$(sudo -n /usr/sbin/sshd -T </dev/null)
        for option in passwordauthentication kbdinteractiveauthentication permitrootlogin; do
            grep -iqx "$option no" <<< "$policy" || fail "Review sshd $option."
        done
        curl --noproxy '*' -fsS --max-time 20 http://127.0.0.1:9090/ping |
            jq -e '.service == "cockpit"' >/dev/null || fail 'Cockpit health check failed.'
        echo "PASS $PRETTY_NAME, Enforcing, $profile image, no local RPM layers, private Cockpit" ;;
    *) fail 'Unexpected image origin. Review sudo bootc status.' ;;
esac

ip link show tailscale0 >/dev/null || fail 'VPN tunnel missing.'
vpn=$(sudo -n "$cli" status --json </dev/null | jq -er .BackendState)
case $vpn in
    Running) "$cli" ip -4 >/dev/null || fail 'No tailnet IPv4 address.' ;;
    NeedsLogin) echo "PENDING Run $login. Keep recovery access open." ;;
    *) fail "VPN reports $vpn." ;;
esac
echo "PASS Tailscale tunnel via $cli, login state $vpn"

[[ -e /var/lib/codex-coreos/ready ]] || fail 'Wait for codex-firstboot.service or check its journal.'
[[ $(podman info --format '{{.Host.Security.Rootless}}') == true ]] || fail 'Podman must be rootless.'
for unit in codex-box-checks.service codex-box-refresh.timer; do
    systemctl --user is-active --quiet "$unit" || fail "Check $unit."
done
read -r box _ < "$HOME/.codex-box/current"
[[ $box == codex-box || $box == codex-box-next ]] || fail 'Unknown agent slot.'
[[ $(podman container inspect --format '{{ index .Config.Labels "io.codex-box.role" }}' "$box") == host ]] ||
    fail 'Expected a managed host agent.'
echo "PASS rootless $box, host checks and refresh timer"
