# shellcheck shell=bash
# The USB's interactive SSH login has the same confirmation as its local console.
case $- in
    *i*) if [ "$0" = -bash ] && [ -n "${SSH_CONNECTION:-}" ] && [ -n "${SSH_TTY:-}" ] &&
           [ -t 0 ] && [ -t 1 ] && [ -e /run/ostree-live ] && [ -e /etc/strix-usb/plan.json ] &&
           [ "$(/usr/bin/id -un)" = core ] && [ -z "${_strix_seen:-}" ]; then
            _strix_seen=1
            /usr/bin/sudo -n /usr/local/bin/strix-install --usb ||
                echo 'Installation stopped. Verify the disk and media. Reconnect to try again.'
        fi ;;
esac
