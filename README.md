# Fedora VPS bootstrap

One rootless Distrobox named **codex-box** runs OpenAI Codex CLI for host
administration and validation. [Fedora Dev](https://github.com/oso-gato/fedora-dev)
is a separate Podman container. The previous deployment scripts are on
[superseded](https://github.com/oso-gato/fedora-bootstrap/tree/superseded).

## Start on a fresh Fedora 44 VPS

Keep provider console access and a snapshot before changing SELinux. Run
from a trusted clone as root. The default operating account is `core`.
Setup creates it in wheel if absent, without a password. To use an existing
non-root account set `BOOTSTRAP_USER` first. Check its sudo grants since
Distrobox shares that account’s home and host access.

```sh
./setup.sh --reboot
```

Enter a Tailscale auth key at the hidden prompt, or leave it blank for
browser authentication. For unattended setup supply `TS_AUTHKEY` through
a secret manager. The join reads a temporary file in /run. Setup enables
Tailscale SSH. Your tailnet policy must permit access as the operator.
Existing provider SSH access is left in place.

If SELinux is disabled, setup schedules a full relabel in permissive mode.
`--reboot` starts the reboot sequence immediately in that case. Omit it
to reboot manually. Fedora may restart a second time after the relabel.
A one-shot service switches to enforcing and sets up the box. On an already
labelled, enabled system this happens inline. If a resumed setup fails,
inspect `journalctl -u codex-box-setup.service` and rerun `./setup.sh` as
root after correcting the issue. This is for a fresh VPS. It does not
uninstall services left by older deployments.

## Use the host box

Log in as the operator over Tailscale, then run

```sh
getenforce                         # Enforcing
tailscale ip -4
systemctl --user is-active codex-box-checks.service
codex-box login --device-auth       # first login only
codex-box
```

Host Codex uses `distrobox-host-exec` for VPS operations. The user service
answers four fixed requests from Dev without an active AI session. They
check enforcing mode, Tailscale IPv4, rootless Podman and the desktop
compositor. Only these commands run automatically.

For custom validation, launch `codex-box "Check the inbox and validate pending requests"`.
The agent reads `codex-box inbox` on the host, reviews the request, performs
the necessary checks and returns selected output. To reply directly from
the host, use `codex-box reply ID 0 < sanitized.log` for success or status
`1` for a failure or refusal. The shared directories are under
`~/.codex-box/{in,out}`. Replies remain until the operator deletes them.
