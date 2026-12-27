# Fedora Bootstrap

Start from a fresh **Fedora Cloud 44** template with root access. For the
Hostinger VPS use CoreOS. The stock installation is the recovery system.
The [VPS image](host-image/README.md) adds native Tailscale and private
Cockpit to Fedora CoreOS Stable. No RPM installation runs on CoreOS.

> **Release status** · The root block downloads `main`. The image steps
> require this revision on `main` and a signed, publicly readable VPS
> release. An Actions test archive cannot satisfy the release check.
> Confirm release availability before replacing a VPS disk. This branch
> does not publish the image or change a live machine.
> [Review the candidate and test results](host-image/VALIDATION.md).

The [boot and download checks](host-image/VALIDATION.md#verified-candidates-27-december-2026)
identify the tested images and the installation paths. The [handoff
record](VALIDATION.md#guided-setup-on-the-vps) covers first login,
host validation, Dev corrections and recovery.

| Host you want | Start here | What happens to the Cloud installation |
|---|---|---|
| **Fedora CoreOS Stable** | [Boot the installer in memory](#install-fedora-coreos) | A separate, confirmed whole-disk install replaces it |
| Mutable Fedora Cloud | [Keep Fedora Cloud](#keep-fedora-cloud) | Setup installs host packages and repairs SELinux in place |

This repository is for the Hostinger VPS only. Both root blocks require a
Fedora Cloud KVM virtual machine before package installation or checkout.
The CoreOS installation path also requires one eligible installation disk.
Keep physical machines on their own installation path.

Both provide a host **codex-box** in rootless Distrobox, the Dev validation
service, resumable conversations and daily agent refresh. After Bootstrap,
[Fedora Dev](https://github.com/oso-gato/fedora-dev#start) and
[Fedora Desktop](https://github.com/oso-gato/fedora-desktop#try-it-privately)
are independent optional Podman workloads.

## Install Fedora CoreOS

**On a Mac use two pastes.** Use the root block in the Hostinger web
terminal. When installed CoreOS reaches its login prompt, run the
[Mac shortcut](#optional-mac-shortcut-for-steps-2-to-4). It handles the
SSH connections and the image reboot. You still choose the key, authorize
the disk, verify the host fingerprint and sign in to Tailscale and Codex.

**In Prompt 3, or with plain SSH**, use the same root block, then make
three interactive connections without a startup command. Each login
continues the setup. A reboot closes the SSH session.

| Where | Your input | What Bootstrap does |
|---|---|---|
| Cloud root console | Paste the block, select a GitHub SSH key and confirm the exact disk | Verify the public release and Fedora downloads, boot recovery in RAM, recheck the disk, install stock CoreOS and reboot |
| Installed CoreOS, public SSH | Approve Tailscale in a browser or enter a one-time auth key | Build the rootless agent, join the tailnet and print the private address |
| Private SSH | Connect to the printed address | Verify private access, pin stock recovery, verify the signed VPS image, stage it and reboot once |
| Private SSH after reboot | Approve the Codex device code | Restore the VPN identity, initialize `main` and `reviews` and leave a normal shell |

Use a **fresh, disposable x86-64 KVM VPS**. This is a self-managed route.
[Read the provider limitations, recovery steps and test scope](COREOS.md)
before using it. A real Hostinger installation remains unverified.

**The final install erases every partition on the VPS disk.** Have a verified
backup outside Hostinger, working recovery access, a way to check SSH host
fingerprints independently, and your SSH key pair. Restrict SSH port 22 to
your trusted client IP in the provider firewall. Keep console and fallback
access through the final image reboot and a successful private login.
If any prerequisite is missing, stop at the plan.

### 1. Start from the Cloud root shell

Paste this block in Bash as root. It prepares only the disposable Cloud
template, prints the detected disk and network, verifies Fedora's boot
artifacts and asks before switching kernels.

**The sample uses the GitHub account `oso-gato`.** If that is not your
account, change the username in the last command before running the
block. Select a key only when its SHA256 fingerprint matches the key
in your SSH client. On a Mac you can check the fingerprint with
`ssh-keygen -lf ~/.ssh/id_ed25519.pub -E sha256` using the path to
your own public key. Keep your private key on your device.

The script fetches the public list once over HTTPS. No GitHub token is
needed. Only the key you select gets administrator access as `core`.
Press Enter on an empty selection to cancel. Key numbers can change,
so compare the fingerprint each time. Later GitHub changes do not
change access on an installed VPS.

Guided mode checks public access to a signed VPS release before the RAM
boot. An unpublished or unverified channel leaves the Cloud disk in place.

```bash
(
  set -euo pipefail
  [[ $EUID == 0 && -r /etc/os-release && ! -e /run/ostree-booted && ! -e /run/ostree-live ]] ||
    { echo 'Use a fresh Fedora Cloud VPS as root.' >&2; exit 1; }
  unset TS_AUTHKEY TS_AUTH_KEY
  . /etc/os-release
  [[ $ID == fedora && ${VARIANT_ID:-} == cloud && $(uname -m) == x86_64 &&
     $(systemd-detect-virt --vm) == kvm ]] ||
    { echo 'Expected x86-64 Fedora Cloud on a KVM VPS.' >&2; exit 1; }
  dnf -y --repo=fedora --repo=updates --setopt='*.gpgcheck=True' \
    --setopt='*.skip_if_unavailable=False' install git-core python3 openssh-clients \
    kexec-tools podman NetworkManager iproute util-linux /usr/bin/curl
  git clone --depth 1 --branch main https://github.com/oso-gato/fedora-bootstrap.git /root/fedora-bootstrap
  cd /root/fedora-bootstrap
  git rev-parse HEAD
  [[ -x coreos/check-release && -x coreos/vps-image && -x host-image/vps/rootfs/usr/libexec/fedora-vps-image ]] ||
    { echo 'This main checkout lacks the VPS image verifier. Stay on Cloud.' >&2; exit 1; }
  ./coreos.sh guided --github oso-gato
)
```

For a **plan only**, change the last command to
`./coreos.sh plan --github oso-gato`. It validates the disk, SSH key,
network and both Ignition files without loading a kernel or rebooting.
To continue from that checkout, or to try again after cancelling the key
selection, use `cd /root/fedora-bootstrap && ./coreos.sh guided --github oso-gato`.

If GitHub is unavailable or the right key is missing, omit `--github oso-gato`
to enter one public key manually, or replace it with an existing `.pub`
file path. The script never needs a private key.

Cloud can start with SELinux **disabled**. Leave it that way. This path
uses a fresh kernel command line. The live system and the installed system
must both report `Enforcing`. No Cloud relabel or Cloud upgrade is needed.
All DNF commands above run on the disposable Cloud OS.

**Only type the displayed `ERASE` phrase if the disk and backup are correct.**
This authorizes the whole installation, including the one reboot into the
signed custom image. In RAM the installer matches the approved plan against
the live disk, root partition UUID, network, SELinux and operator access. A
mismatch stops the install. For a write error, stay in RAM and use
[recovery](COREOS.md#recovery). Do not power cycle during a write.

For a separate recovery inspection, use `live` instead of `guided`. That
path still asks for `BOOT LIVE` and a separate disk approval on live SSH,
then leaves custom image adoption manual.

### Optional Mac shortcut for steps 2 to 4

When the **installed** CoreOS login appears on the provider console,
use this block in Ghostty on a Mac already on your tailnet. Replace the
example address with the public IPv4 address. Your key must be available
to OpenSSH. Load it into the agent first if it has a passphrase.

```sh
(
  set -eu
  address=192.0.2.13
  folder=$(mktemp -d)
  trap 'rm -f "$folder/connect-vps" && rmdir "$folder"' EXIT
  curl --disable -fsS --proto '=https' --connect-timeout 10 --max-time 60 \
    https://raw.githubusercontent.com/oso-gato/fedora-bootstrap/main/connect-vps -o "$folder/connect-vps"
  expected=577826977a0b97fb087817b351b45ca574bca5c5ae81efc5a23d70cc3b603273
  [ "$(shasum -a 256 "$folder/connect-vps" | awk '{print $1}')" = "$expected" ] ||
    { echo 'Unexpected helper version. Check the matching README before continuing.' >&2; exit 1; }
  bash "$folder/connect-vps" "$address"
)
```

This downloads only [the SSH helper](connect-vps) and checks the version
before running it. If you already have the trusted checkout, use
`bash connect-vps 192.0.2.13` in that directory instead. The read-only
connection checks cannot prompt while the host reboots.

Verify the installed host fingerprint against the console. Approve Tailscale
and Codex when prompted. The helper reads the assigned private IPv4 address,
checks the same SSH host key there, waits for the signed switch and reconnects
automatically. It leaves you in a private SSH shell. Use the following
individual connections in Prompt or if the shortcut stops.

### 2. Authenticate Tailscale

After installation, verify the installed SSH fingerprint on the provider
console. Replace `VPS_IP` with the public address. Use the same unique
host alias for all three logins to check the same SSH host key.

```sh
ssh -o HostKeyAlias=VPS_IP-coreos-installed core@VPS_IP
```

At the hidden Tailscale prompt, **press Enter for the browser link**, paste
an auth key, or type `skip` to resume later. The key travels on standard
input. Keep the public session open while connecting privately. No Tailscale
key goes in Git, the image, Ignition or command history.

### 3. Connect privately to finish the image switch

Use the address printed by Tailscale. Use the same host alias as in step 2.

```sh
ssh -o HostKeyAlias=VPS_IP-coreos-installed core@100.x.y.z
```

This login proves private access. Bootstrap checks the live SSH connection,
route and saved VPN identity. A systemd job finishes the agent build,
verifies the profile, signature, digest and release sequence, pins stock
for recovery and stages the image. Only a confirmed stage schedules a reboot.
The job survives an SSH disconnect. If it stops, check
`sudo journalctl -t codex-stage-vps` and `sudo bootc status`. A pending
deployment or rollback requires inspection. A rollback to stock never
triggers automatic adoption again.

### 4. Authorize Codex and optionally open Cockpit

Reconnect privately. The forward in this example also opens a local route
to Cockpit. Leave it out if you only need the shell.

```sh
ssh -o HostKeyAlias=VPS_IP-coreos-installed -o ExitOnForwardFailure=yes -L 127.0.0.1:9090:127.0.0.1:9090 core@100.x.y.z
```

Approve the Codex device code in your browser. If needed, enable device
code authorization in your ChatGPT security settings. A confirmed login
creates or reopens `main` and `reviews` without submitting a model turn.
If interrupted, reconnect or run `host-setup`. After completion, later
SSH logins go straight to a shell. Run `codex-box` to attach to management
or `codex-box session reviews` to see host validation.

The new image copies the VPN identity once, keeps the original volume
for recovery and starts native Tailscale. In that shell check the booted
digest, `Enforcing`, three active services and the same identity.

```sh
sudo bootc status
getenforce
systemctl is-active tailscaled.service cockpit.socket fedora-vps-image.timer
sudo /usr/bin/tailscale status --json | jq -er 'select(.BackendState=="Running") | [.Self.ID, (.TailscaleIPs | join(","))] | @tsv'
```

If you have a trusted checkout, you can also repeat the independent
[host check](tests/coreos-host.sh) over the private connection. After
a successful new private login, close public SSH in the provider firewall.
Keep independent recovery access.

For Cockpit only, set the local password for `core` with `sudo passwd core` in the private
shell. Use it to sign in to Cockpit. SSH remains key-only.

Keep this SSH window open and visit [Cockpit](http://127.0.0.1:9090/) as
`core`. Leave public port 9090 closed. Files manages directories. Storage
is excluded. Podman shows the signed-in user's containers.

To see OS deployments, select **Limited access** at the top, switch to
**Administrative access**, then open **Software updates**. The OSTree
view needs this permission even to display the deployment. Return to
limited access when finished. Use the signed updater for OS changes.
See the [image guide](COREOS.md#when-to-use-the-cockpit-image) for OS updates,
[recovery](COREOS.md#recovery) and [VPN state](host-image/docs/VPN.md).

`host-setup` has already signed in to Codex. Continue with
[host sessions](SESSIONS.md) or [Fedora Dev](https://github.com/oso-gato/fedora-dev#start).
**Skip the Cloud-only instructions below.**

## Keep Fedora Cloud

Use this alternative only to stay on the mutable Cloud template.
Run [setup.sh](setup.sh) for this path. Never run it in either CoreOS boot.

### 1. Run the bootstrap on the VPS


Take a snapshot and keep the provider console available. **Setup can reboot
the VPS and disconnect SSH.** Connect using your provider's SSH details or
console. If you signed in as the Cloud image's `fedora` user or another
sudo user, run `sudo -i` first.

**Copy this entire block into Bash as root on the VPS.** It installs Git
if needed, downloads the public `main` branch and runs [setup.sh](setup.sh).
Have a Tailscale auth key or a browser ready. Wait for the hidden prompt
before entering a key. No GitHub login or preinstalled Podman is required.
[Inspect the full script below](#bootstrap-script).

```bash
(
  set -e
  if (( EUID != 0 )) || [[ ! -f /etc/fedora-release ]]; then
    echo 'Run this in a root Bash shell on Fedora Cloud.' >&2
    exit 1
  fi
  declare +x bootstrap_key=${TS_AUTHKEY:-}
  unset TS_AUTHKEY TS_AUTH_KEY
  [[ ! -e /run/ostree-booted && ! -e /run/ostree-live && -r /etc/os-release ]] ||
    { echo 'Use only the mutable Fedora Cloud template.' >&2; exit 1; }
  . /etc/os-release
  [[ ${ID:-} == fedora && ${VARIANT_ID:-} == cloud && $(systemd-detect-virt --vm) == kvm ]] ||
    { echo 'Expected Fedora Cloud on a KVM VPS.' >&2; exit 1; }
  if ! command -v git >/dev/null; then
    dnf -y --repo=fedora --repo=updates --setopt='*.gpgcheck=True' install git
  fi
  git clone --depth 1 --branch main \
    https://github.com/oso-gato/fedora-bootstrap.git /root/fedora-bootstrap
  cd /root/fedora-bootstrap
  TS_AUTHKEY=$bootstrap_key ./setup.sh --reboot
)
```

- **Returning after a disconnect?** [Check progress](#check-setup-progress)
  before trying again. The block stops if the checkout already exists.
  Use the recovery command below to reuse it.
- **Operator account.** Setup creates `core` in `wheel` if it is missing.
  It does not set a password or grant passwordless sudo. Keep your initial
  administrator account available. To use an existing non-root account, run
  `export BOOTSTRAP_USER=alice` before the block and substitute that username
  for `core` below. Review its sudo grants. Distrobox shares that user's home.
- **Manual reboot.** Omit `--reboot` if you want to run `systemctl reboot`
  yourself when setup reports that a reboot is required.
- **Already have the source?** In a trusted, complete checkout or extracted
  product bundle, enter the `fedora-bootstrap` directory as root and run
  `./setup.sh --reboot` directly.

### 2. Join Tailscale and let setup finish

At the hidden prompt, paste a [Tailscale auth key](https://login.tailscale.com/admin/settings/keys)
or press **Enter** and open the printed login URL in your browser within
five minutes. A VPS already connected to Tailscale skips this prompt.
For unattended setup, have a secret manager supply `TS_AUTHKEY` only to
`./setup.sh --reboot` after cloning. Keep the key out of commands and shell
history. Setup passes it to Tailscale through a temporary file in `/run`.

Setup waits up to a minute for the Tailscale interface and checks the
VPS's tailnet IPv4 address before scheduling a reboot. Save the printed
`ssh` command for step 3. If your tailnet requires device approval,
approve the VPS in [Machines](https://login.tailscale.com/admin/machines).

If SELinux is disabled or a relabel is pending, Fedora boots in permissive
mode, relabels the filesystem and may reboot again. Let it finish.
`codex-box-setup.service` resumes automatically, enables enforcing mode and
builds the host box. Otherwise setup finishes in the original terminal.
Look for `Ready. Log in as core` in the terminal or the
[resume log](#check-setup-progress) after a reboot.

### 3. Connect as the operator and verify

On your Mac, iPad or phone, connect Tailscale to the same tailnet. Find
the VPS's Tailscale IPv4 address in the setup output or [Machines](https://login.tailscale.com/admin/machines).
Your tailnet policy must allow Tailscale SSH as `core`. Keep provider
access available until this works.

From your local terminal, replace `100.x.y.z` with that address. In Prompt 3
use the same address and username.

```sh
ssh core@100.x.y.z
```

In that SSH session, run the following as **`core`**, without sudo.

```sh
getenforce
tailscale ip -4
podman info --format '{{.Host.Security.Rootless}}'
systemctl --user is-active codex-box-checks.service codex-box-refresh.timer
codex-box image
```

Expect `Enforcing`, the VPS's Tailscale address, `true`, two `active` lines and
an image ID. SSH may return while the image is still building.
If the image is missing, [check setup progress](#check-setup-progress).

## How the two Codex containers run

**Podman runs both boxes.** [The launcher](codex-box) uses Distrobox
to create and enter each one. The custom CoreOS image includes Podman,
native Tailscale and Cockpit. It contains neither Distrobox nor Codex.

On the host, [first boot](coreos/firstboot) runs the following steps
as `core`, before the switch to the custom image.

1. Rootless Podman builds [a Fedora tools image](coreos/Tools.Containerfile).
   Fedora's Distrobox RPM installs inside that image.
2. [A temporary container](coreos/tools) copies the Distrobox scripts
   to `~/.local/share/codex-tools/bin` and exits. Only the launcher adds
   this directory to its search path. No host DNF or RPM layering is involved.
3. Those scripts call the host's rootless Podman to create a separate
   `codex-box` container. The box and its saved sessions survive the OS switch.

[Fedora Dev](https://github.com/oso-gato/fedora-dev#start) starts separately.
Its outer Podman container has Distrobox and a private Podman engine.
Inside it, the `dev` user runs a second, nested `codex-box`.

Only the [agent images](Containerfile) install the Codex CLI. The
[installer](install-codex.sh) checks Fedora first. The verified build used
OpenAI's release archive and checked its SHA-256. Inside either box,
`cat /usr/local/share/codex-source` shows the source used for that build.

Each box has its own OpenAI login and session state. Dev has no access to the
host Podman socket or the host agent's home. The host login command
is below. For Dev, use `./run.sh login --device-auth` from the Fedora Dev
checkout after its smoke test passes.

## Sign in and start codex-box

Guided CoreOS setup handles the first login. For mutable Cloud or a manual
login, run this as the operator and follow the device instructions.

```sh
codex-box login --device-auth
```

Start or reconnect to the main conversation with

```sh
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
Guided setup registers the review conversation. For manual setup, open it
once to enable notifications for custom host checks.

```sh
codex-box session reviews
```

You can disconnect after the session opens. Use `codex-box inbox` to
inspect open requests and `codex-box checks` for recent receipts. Dev
checks the active attempt and Git revision before routing each result
back to its original conversation. Reviews and continuations can consume
Codex usage. See
[checks and recovery](CHECKS.md).

## Run a command through Distrobox

From the operator's SSH shell, use `codex-box run COMMAND [ARG ...]`.
It enters the active box and runs the program directly. No model call or
OpenAI login is needed for ordinary shell commands. `codex-box exec` still
calls Codex's own `exec` command.

```sh
cd "$HOME"
codex-box run git --version
printf '%s\n' 'two words' | codex-box run cat
codex-box run distrobox-host-exec getenforce
```

Git and `cat` run inside the box. The last command goes through the box
and back to CoreOS to read its SELinux mode. Use a shared directory under
`$HOME` for relative paths. The program receives the arguments and standard
input from your shell and returns its output and exit status.

For a shell **inside the host box**, run `codex-box run bash`. There,
`distrobox-host-exec podman ps` lists the operator's host containers.
Host commands run as the operator. Dev has its own nested box. From
a Fedora Dev shell, `codex-box run host-check selinux` requests a VPS
check through the [validation service](CHECKS.md).

**Inside a Codex conversation**, the sandbox can block access to the
operator's session bus. The host agent can request one-time approval
for the exact command. Check the command before approving it. In the
[VM test](host-image/VALIDATION.md#distrobox-commands), the first host
read returned 127 with empty output. The same read returned the CoreOS
release after one approval.

For a bare `codex` command in the current Bash session, use

```bash
codex() { codex-box run codex "$@"; }
codex --version
```

The function starts the regular CLI in your current shared directory
and follows the active container after a refresh. You can keep the
function in your own `~/.bashrc` across SSH logins. Bootstrap leaves your
shell startup files alone. Use `codex-box session ops` for a conversation
that reconnects across devices.

[Distrobox's native export](host-image/ci/check-commands) also works.
It creates an executable for one specific box. After a refresh that
name can point to the old box. Use the function above for daily use.

## Check setup progress

These logs and commands apply to the mutable Cloud path. See [CoreOS recovery](COREOS.md#recovery) for the immutable host.

After an automatic reboot, use the provider console or your original
administrator connection. As root, read the resume log for this boot.

```sh
journalctl -b -u codex-box-setup.service --no-pager
```

An inline install writes to the terminal and may have no resume log.
Setup checks Tailscale again after relabeling. If the VPN is unavailable,
run `tailscale status` from the provider console as root. Check the device
approval and network connection. If a user service fails, sign in as
the operator and run `systemctl --user status codex-box-checks.service codex-box-refresh.timer`.
Setup reports success only after both are active.

If setup failed, fix the reported issue. Once relabeling has finished,
reuse the existing checkout as root with the same `BOOTSTRAP_USER` setting.

```sh
cd /root/fedora-bootstrap && ./setup.sh --reboot
```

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

After a reboot, the operator's user services reopen registered host
conversations and, once installed, Fedora Dev. They use the last verified
agent without waiting for a download. See [recovery and limits](SESSIONS.md#what-survives)
for a moved checkout, interrupted command or missing conversation.

## Local checks

See [integration results and limitations](VALIDATION.md). The
[VPS image tests](host-image/VALIDATION.md) include reproducible policy,
VPN and disposable guest checks. For the Bootstrap path run
`python3 -B tests/coreos.py` for the CoreOS plans and bundled assets,
`bash tests/coreos.sh` for the isolated Cloud and live command tests,
`bash tests/setup.sh` for the Cloud-only paste block, offline boot sequence and
README consistency (requires Bubblewrap, Git and util-linux `script`),
`bash tests/packages.sh` for package selection and release verification
with offline fixtures (requires Bubblewrap, jq, tar and gzip),
`bash tests/codex-box.sh` for the mocked lifecycle,
`python3 tests/trees.py` for live Bubblewrap isolation and cleanup, and
`python3 tests/exchange.py ../fedora-dev/host-check` for the exchange with
stand-in services. [Live tests](SESSIONS.md#reproduce-the-tests) exercise the
official CLI with an offline responder and real terminal resizing. Use a
disposable Fedora machine for SELinux, nesting and startup validation.
Test Tailscale enrollment separately with the intended account.

## Bootstrap script

<details>
<summary>Read the complete setup.sh used by the launcher</summary>

This copy is for mutable Cloud. Use the [Cloud-only block](#1-run-the-bootstrap-on-the-vps)
to install from a new VPS. The full script needs the other repository
files alongside it.

```bash
#!/usr/bin/env bash
# Fresh Fedora VPS. Only the initial invocation needs a terminal or auth key.
set -euo pipefail
[[ $EUID == 0 && -f /etc/fedora-release ]] || { echo "Run as root on Fedora." >&2; exit 1; }
[[ ! -e /run/ostree-booted && ! -e /run/ostree-live ]] || {
    echo 'This installer is for mutable Fedora Cloud only. On CoreOS use codex-firstboot.service.' >&2
    exit 1
}
# Keep even the first path and package helpers out of the secret's scope.
declare +x key=${TS_AUTHKEY:-}
unset TS_AUTHKEY TS_AUTH_KEY
# shellcheck disable=SC1091
. /etc/os-release
[[ ${ID:-} == fedora && ${VARIANT_ID:-} == cloud && $(systemd-detect-virt --vm) == kvm ]] || {
    echo 'Expected Fedora Cloud on a KVM VPS.' >&2
    exit 1
}
cd "$(dirname "$(realpath "$0")")"
account=${BOOTSTRAP_USER:-core}
[[ $account =~ ^[a-z_][a-z0-9_-]{0,30}$ && $account != root ]] || {
    echo "Set BOOTSTRAP_USER to a non-root account name." >&2; exit 2;
}
unit=codex-box-setup.service
config=/etc/selinux/config
set_mode() {
    if grep -q '^SELINUX=' "$config"; then
        sed -i "s/^SELINUX=.*/SELINUX=$1/" "$config"
    else
        printf 'SELINUX=%s\n' "$1" >> "$config"
    fi
}

check_tailnet() {
    local addr
    # 'status' can succeed during startup, before the VPN is usable.
    if ! tailscale wait --timeout=1m || ! addr=$(tailscale ip -4) || [[ -z $addr ]]; then
        echo "Tailscale is not ready. Check tailscale status and device approval, then rerun setup." >&2
        return 1
    fi
    printf 'After setup, connect from the same tailnet with ssh %s@%s\n' "$account" "$addr"
}

case "$*" in
    ''|--reboot)
        for input in codex-box codex-box-build Containerfile install-codex.sh sessions.py terminal.conf build-tree setup.sh checks.py HOST.md; do
            [[ -s $input ]] || { echo "Missing $input. Run setup.sh from a complete fedora-bootstrap checkout." >&2; exit 1; }
        done
        fedora=(dnf -y --repo=fedora --repo=updates --setopt='*.gpgcheck=True' --setopt='*.skip_if_unavailable=False')
        command -v curl >/dev/null || "${fedora[@]}" install curl-minimal
        "${fedora[@]}" install podman distrobox flatpak-session-helper python3 util-linux shadow-utils tmux ncurses \
            git diffutils grubby policycoreutils selinux-policy-targeted
        provider=$("${fedora[@]}" -q repoquery --available --whatprovides=/usr/bin/tailscale --queryformat='%{name}\n')
        if [[ -n $provider ]]; then
            "${fedora[@]}" install /usr/bin/tailscale
        else
            # Pin the vendor key and restrict the vendor repo to Tailscale.
            vendor_key=$(mktemp /run/tailscale-key.XXXXXX)
            trap 'rm -f "$vendor_key"' EXIT
            curl --proto '=https' --proto-redir '=https' --retry 3 --max-time 60 -fsSL https://pkgs.tailscale.com/stable/fedora/repo.gpg -o "$vendor_key"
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
            trap - EXIT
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
                trap - EXIT
            else
                tailscale up --ssh --timeout=5m
            fi
        fi
        unset key
        tailscale set --ssh
        check_tailnet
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
if [[ ${1:-} == --resume ]]; then check_tailnet; fi
uid=$(id -u "$account")
systemctl start "user@$uid.service"
cd /
operator=(runuser -u "$account" -- env -u SUDO_USER XDG_RUNTIME_DIR="/run/user/$uid"
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" CODEX_BOX_ROLE=host)
# Keep the agent in the operator's user manager when the boot task exits.
"${operator[@]}" /usr/bin/systemd-run --user --scope --quiet /usr/local/bin/codex-box setup
for service in codex-box-checks.service codex-box-refresh.timer; do
    "${operator[@]}" systemctl --user is-active "$service" >/dev/null || {
        echo "Check $service with systemctl --user status as $account, then rerun setup." >&2
        exit 1
    }
done
if [[ -f /etc/systemd/system/$unit ]]; then systemctl disable "$unit"; fi
echo "Ready. Log in as $account and run: codex-box login --device-auth"
```

</details>
