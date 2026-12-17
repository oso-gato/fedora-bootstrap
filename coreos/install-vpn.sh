#!/usr/bin/env bash
# Only invoked while building the VPN container, never on the host.
set -euo pipefail
fedora=(dnf -y --repo=fedora --repo=updates --setopt=install_weak_deps=False --setopt='*.gpgcheck=True' --setopt='*.skip_if_unavailable=False')
"${fedora[@]}" install iproute iptables-nft ca-certificates
provider=$("${fedora[@]}" -q repoquery --available --whatprovides=/usr/bin/tailscale --queryformat='%{name}\n')
if [[ -n $provider ]]; then
    "${fedora[@]}" install /usr/bin/tailscale
else
    command -v curl >/dev/null || "${fedora[@]}" install curl-minimal
    key=/etc/pki/rpm-gpg/tailscale.asc
    curl --proto '=https' --proto-redir '=https' -fsSL --max-time 60 --retry 3 \
        https://pkgs.tailscale.com/stable/fedora/repo.gpg -o "$key"
    printf '53c6f7dfbd774839d9f37e6c5022ba952108aba9a0e556a56f292a9eb605d7cf  %s\n' "$key" | sha256sum --check
    cat >/etc/yum.repos.d/tailscale.repo <<'REPO'
[tailscale-stable]
name=Tailscale stable
baseurl=https://pkgs.tailscale.com/stable/fedora/$basearch
includepkgs=tailscale
enabled=1
repo_gpgcheck=1
gpgcheck=1
gpgkey=file:///etc/pki/rpm-gpg/tailscale.asc
REPO
    "${fedora[@]}" --repo=tailscale-stable install tailscale
fi
[[ -x /usr/bin/tailscaled ]] || ln -s /usr/sbin/tailscaled /usr/bin/tailscaled
/usr/bin/tailscale version
/usr/bin/tailscaled --version
dnf clean all
