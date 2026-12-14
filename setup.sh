#!/usr/bin/env bash
# Fresh Fedora VPS. Only the initial invocation needs a terminal or auth key.
set -euo pipefail
[[ $EUID == 0 && -f /etc/fedora-release ]] || { echo "Run as root on Fedora." >&2; exit 1; }
cd "$(dirname "$(realpath "$0")")"
account=${BOOTSTRAP_USER:-core}
[[ $account =~ ^[a-z_][a-z0-9_-]{0,30}$ && $account != root ]] || exit 2
unit=codex-box-setup.service
config=/etc/selinux/config
set_mode() {
    if grep -q '^SELINUX=' "$config"; then
        sed -i "s/^SELINUX=.*/SELINUX=$1/" "$config"
    else
        printf 'SELINUX=%s\n' "$1" >> "$config"
    fi
}

case ${1:-} in
    ''|--reboot)
        key=${TS_AUTHKEY:-}
        unset TS_AUTHKEY
        fedora=(dnf -y --repo=fedora --repo=updates --setopt='*.gpgcheck=True' --setopt='*.skip_if_unavailable=False')
        command -v curl >/dev/null || "${fedora[@]}" install curl-minimal
        "${fedora[@]}" install podman distrobox flatpak-session-helper python3 util-linux-core tmux ncurses \
            git grubby policycoreutils selinux-policy-targeted
        provider=$("${fedora[@]}" -q repoquery --available --whatprovides=/usr/bin/tailscale --queryformat='%{name}\n')
        if [[ -n $provider ]]; then
            "${fedora[@]}" install /usr/bin/tailscale
        else
            # Pin the vendor key and restrict the vendor repo to Tailscale.
            vendor_key=$(mktemp /run/tailscale-key.XXXXXX)
            trap 'rm -f "$vendor_key"' EXIT
            curl --proto '=https' --proto-redir '=https' -fsSL https://pkgs.tailscale.com/stable/fedora/repo.gpg -o "$vendor_key"
            printf '53c6f7dfbd774839d9f37e6c5022ba952108aba9a0e556a56f292a9eb605d7cf  %s\n' "$vendor_key" | sha256sum --check
            install -m644 "$vendor_key" /etc/pki/rpm-gpg/tailscale.asc
            cat > /etc/yum.repos.d/tailscale.repo <<'REPO'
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
            rm -f "$vendor_key"
        fi
        id "$account" &>/dev/null || useradd -m -G wheel "$account"
        [[ $(id -u "$account") -ne 0 ]] || exit 1
        loginctl enable-linger "$account"
        systemctl enable --now tailscaled
        if ! tailscale status >/dev/null 2>&1; then
            if [[ -z $key && -t 0 ]]; then
                read -rs -p 'Tailscale auth key (blank for browser login): ' key
                echo
            fi
            if [[ -n $key ]]; then
                keyfile=$(mktemp /run/codex-box-key.XXXXXX)
                trap 'rm -f "$keyfile"' EXIT
                printf %s "$key" > "$keyfile"
                tailscale up --ssh --timeout=5m --auth-key="file:$keyfile"
                rm -f "$keyfile"
            else
                tailscale up --ssh --timeout=5m
            fi
        fi
        unset key
        tailscale set --ssh
        install -Dm755 codex-box /usr/local/bin/codex-box
        install -Dm755 codex-box-build /usr/local/libexec/codex-box-build
        install -Dm644 -t /usr/local/share/codex-box Containerfile install-codex.sh sessions.py terminal.conf
        install -Dm755 build-tree /usr/local/share/codex-box/build-tree
        install -Dm755 setup.sh /usr/local/libexec/codex-box-setup
        install -Dm755 checks.py /usr/local/libexec/codex-box-checks
        install -Dm644 HOST.md /usr/local/share/codex-box/HOST.md
        grubby --update-kernel=ALL --remove-args="selinux=0 enforcing=0"
        if [[ $(getenforce) == Disabled || -e /.autorelabel ]]; then
            set_mode permissive
            fixfiles -F onboot
            cat > "/etc/systemd/system/$unit" <<UNIT
[Unit]
Description=Finish codex-box after Fedora relabels the filesystem
After=network-online.target tailscaled.service
Wants=network-online.target tailscaled.service
ConditionPathExists=!/.autorelabel

[Service]
Type=oneshot
Environment=BOOTSTRAP_USER=$account
ExecStart=/usr/local/libexec/codex-box-setup --resume
TimeoutStartSec=30min

[Install]
WantedBy=multi-user.target
UNIT
            systemctl daemon-reload
            systemctl enable "$unit"
            echo "Reboot required. Fedora will relabel, reboot again and finish setup."
            if [[ ${1:-} == --reboot ]]; then systemctl reboot; fi
            exit 0
        fi
        ;;
    --resume) ;;
    *) echo "Usage: ./setup.sh [--reboot]" >&2; exit 2 ;;
esac

[[ ! -e /.autorelabel && $(getenforce) != Disabled ]] || { echo "Relabel incomplete" >&2; exit 1; }
if [[ $(getenforce) == Permissive ]]; then setenforce 1; fi
[[ $(getenforce) == Enforcing ]]
set_mode enforcing
restorecon "$config" /usr/local/bin/codex-box /usr/local/libexec/codex-box-* /usr/local/share/codex-box/*
uid=$(id -u "$account")
systemctl start "user@$uid.service"
cd /
runuser -u "$account" -- env -u SUDO_USER XDG_RUNTIME_DIR="/run/user/$uid" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" /usr/local/bin/codex-box setup
if [[ -f /etc/systemd/system/$unit ]]; then systemctl disable "$unit"; fi
echo "Ready. Log in as $account and run: codex-box login --device-auth"
