# shellcheck shell=bash
# Sourced by /etc/profile. Only an ordinary interactive SSH login as core
# may offer setup. Leave consoles, subshells, transfers and remote commands alone.
case $- in
    *i*)
        if [ -z "${_vps_login_seen:-}" ] && [ "$0" = -bash ] && [ -n "${SSH_CONNECTION:-}" ] && [ -n "${SSH_TTY:-}" ] &&
           [ -t 0 ] && [ -t 1 ] && [ -t 2 ] && [ "$(/usr/bin/id -un)" = core ]; then
            _vps_login_seen=1
            if [ -e /run/ostree-live ] && [ -x /usr/local/bin/install-coreos ]; then
                if [ -e /etc/systemd/system/guided-install.service ]; then
                    # An early SSH connection must never open a second writer
                    # or turn a failed automatic preflight into a manual one.
                    /usr/bin/sudo -n /usr/local/bin/install-coreos status || :
                else
                    /usr/bin/sudo -n /usr/local/bin/install-coreos --reboot || :
                fi
            elif [ -e /run/ostree-booted ] && [ ! -e /run/ostree-live ] &&
                 [ -x /usr/local/bin/host-setup ]; then
                /usr/local/bin/host-setup --auto ||
                    echo 'Setup is pending. Reconnect or run host-setup to continue.'
            elif [ -e /run/ostree-booted ] && [ ! -e /run/ostree-live ] &&
                 [ ! -e /var/lib/vps-tailnet-joined ] && [ -x /usr/local/bin/vps-join ]; then
                /usr/bin/sudo -n /usr/local/bin/vps-join --auto ||
                    echo 'Tailscale setup is pending. Reconnect or run sudo vps-join to retry.'
            fi
        fi
        ;;
esac
