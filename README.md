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

Use `codex-box session ops` to start or reconnect to a named conversation.
Use `codex-box sessions` to list them. Codex runs in the box and each
SSH connection draws its own UI. Ghostty on the Mac and Prompt 3 on iOS
or macOS need only SSH. For a persistent ordinary shell use
`codex-box terminal ops`. See [device switching and recovery](SESSIONS.md).

Host Codex uses `distrobox-host-exec` for VPS operations. The companion
service handles SELinux, Tailscale IPv4, rootless Podman and
[Fedora Desktop](https://github.com/oso-gato/fedora-desktop) health.
Open `codex-box session reviews` once for automatic custom review
notifications. Use `codex-box inbox` to inspect open requests and
`codex-box checks` for recent receipts. Each Dev job result goes back
to its original conversation after checking the active attempt and Git
revision. Reviews and job continuations can consume Codex usage. See
[checks and recovery](CHECKS.md).

## Keep the host stable

The CLI lives only inside Distrobox. Both agent roles use the installed
[image recipe](Containerfile) and the same [package policy](PACKAGE-SOURCES.md).
Use the [disposable build runner](build-tree.md) for validation in either
role. Fedora Dev runs its own nested Distrobox and engine. The desktop is a
separate rootless workload.

An hourly user timer attempts one successful refresh per UTC day in each
running environment. Launch also checks freshness. `codex-box refresh`
requests an update now. Attached terminals and busy agents defer replacement.
The inactive image passes smoke tests first. The launcher restores every
registered UUID in the new server before committing the switch. On failure
the previous image stays selected. Sign-in and saved conversations survive
in the user's private home. Register an older chat with
`codex-box adopt NAME UUID`. Inspect the current image with `codex-box
image`. Back up any previous unmanaged container and its home before
migration. Setup will refuse to replace an unlabelled slot.

## Local checks

See [integration results and limitations](VALIDATION.md). Run
`bash tests/setup.sh` for the offline boot sequence,
`bash tests/codex-box.sh` for the mocked lifecycle,
`python3 tests/trees.py` for live Bubblewrap isolation and cleanup, and
`python3 tests/exchange.py ../fedora-dev/host-check` for the exchange with
stand-in services. [Live tests](SESSIONS.md#reproduce-the-tests) exercise the
official CLI with an offline responder and real terminal resizing. Use a
disposable Fedora machine for SELinux, nesting and startup validation.
Test Tailscale enrollment separately with the intended account.
