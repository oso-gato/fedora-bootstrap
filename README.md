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

Host Codex uses `distrobox-host-exec` for VPS operations. The companion
service handles four read-only checks automatically. It measures SELinux,
Tailscale IPv4, rootless Podman and [Fedora Desktop](https://github.com/oso-gato/fedora-desktop)
health. Custom requests enter the host inbox. Run `codex-box inbox` or
ask the host agent to review them. A job answer automatically wakes Dev
and starts a bounded turn on the matching revision when Dev is available.
See [checks and recovery](CHECKS.md).

## Keep the host stable

The CLI lives only inside Distrobox. Both agent roles use the installed
[image recipe](Containerfile) and the same [package policy](PACKAGE-SOURCES.md).
Use the [disposable build runner](build-tree.md) for validation in either
role. Fedora Dev runs its own nested Distrobox and engine. The desktop is a
separate rootless workload.

An hourly user timer attempts one successful refresh per UTC day in each
running environment. Launch also checks freshness. `codex-box refresh`
requests an update now. A running CLI defers replacement. The inactive
slot is built, started and smoke-tested before switching. Failure leaves the
previous pointer and credentials intact. The next bare interactive launch
after a switch resumes the last session in this workspace. Use `codex-box
resume` for the session picker. Inspect the current image with `codex-box
image`. Back up any previous unmanaged container and its home before
migration. Setup will refuse to replace an unlabelled slot.

## Local checks

Run `bash tests/codex-box.sh` for the mocked lifecycle,
`python3 tests/trees.py` for live Bubblewrap isolation and cleanup, and
`python3 tests/exchange.py ../fedora-dev/host-check` for the exchange with
stand-in services. Live SELinux relabeling, enrollment, nested user namespaces
and real model turns require a Fedora VPS.
