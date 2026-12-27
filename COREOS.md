# Fedora CoreOS on a template-only VPS

[Start with the root paste block](README.md#install-fedora-coreos) · [Recovery](#recovery) · [Test scope](VALIDATION.md)

## Why a new installation

Install **stock Fedora CoreOS Stable** first. The supplied Fedora Cloud 44 template
is a temporary place to download and verify the installer. The Stable OCI
index checked on 25 December 2026 identified x86-64 Fedora CoreOS
`45.20261201.3.2`. At install time `coreos-installer` resolves the current
Stable **metal** PXE release. The version of the starting template does
not select the installed release.

Hostinger's public [VPS API](https://github.com/hostinger/api-cli/blob/b8e3d86055c9afff4389356eb8cba0029043ea8a/client/client.gen.go#L25098-L25131)
takes a template ID for reinstall. The
[template list](https://github.com/hostinger/api-cli/blob/b8e3d86055c9afff4389356eb8cba0029043ea8a/client/client.gen.go#L41712-L41723)
requires account access. The reported Cloud 44 offering is the starting
assumption for this VPS. There is no dependency on a custom ISO slot,
an attached second disk, provider API access or a rescue disk as installer.
Confirm that custom guest OS installations, KVM kernel handover and
out-of-band recovery work on your plan. Hostinger support for this
self-managed route has not been established.

Fedora's [CoreOS software guidance](https://github.com/coreos/fedora-coreos-docs/blob/68923087a18ea33a225f6faa945ef3a180d8db71/modules/ROOT/pages/os-extensions.adoc)
prefers containers. The [VPS build](host-image/README.md) takes responsibility for updating
and signing the complete OS once you switch to the custom image.
[bootc install to-existing-root](https://github.com/bootc-dev/bootc/blob/afa4b484b3ec5696856a15b202aed3ed56675fc9/docs/src/man/bootc-install-to-existing-root.8.md)
changes the boot filesystem and can leave the original root contents
behind. A dedicated live environment lets you confirm access before
replacement and leaves Fedora responsible for the disk layout, first
boot and bootloader. The working, unmodified system provides the
recovery deployment when you later select the signed VPS image.

## What the script does

1. [Cloud preparation](coreos.sh) checks for x86-64 Fedora Cloud on
   KVM with kexec available, 6 GiB available RAM and 6 GiB free under
   `/var/tmp`. These conservative staging limits allow for all three
   artifacts, their combined image and the kernel handover. Disk-backed
   swap must be off. Only unpartitioned `zram` devices used as RAM swap
   or left unmounted are ignored in the disk count. Extra storage disks
   stop installation. No Cloud kernel arguments are carried forward.
   Cloud may have SELinux disabled. No attempt is made to relabel it.
2. [Preflight](coreos/plan.py) needs one fixed, writable, 512-byte logical
   sector disk of at least 20 GiB, a plain root partition with PARTUUID,
   one Ethernet adapter managed by NetworkManager, one IPv4 address and
   one IPv4 default route. Review **all** partitions and the generated
   addressing before proceeding. LVM, encrypted or multi-disk roots,
   VLANs, policy routing, extra static routes, custom DHCP options,
   IPv6-only networking and provider-specific agents need a separate
   installation plan.
3. A MAC-bound NetworkManager keyfile retains DHCP or basic static
   addressing, MTU, manual DNS, a gateway, and simple IPv6. Off-subnet
   IPv4 gateways use an on-link route. A DHCP lease must return the
   expected IPv4 address before installation can continue.
4. [Ignition generation](coreos/ignition.py) embeds the operator's single
   verified public key and a fixed list of files from the checkout.
   The README uses `--github oso-gato`. The script fetches the account's
   public SSH keys once from GitHub over HTTPS, validates them locally
   with OpenSSH and asks for one matching fingerprint by number. A blank
   choice or failed lookup stops preparation. Both boots use the same
   selected key. GitHub does not control future SSH access to the host.
   The manual single-key and local public key file options remain available.
   The host config includes the same network keyfile. Neither config
   includes a private key, Tailscale token, copied home, checkout or
   cloud-init data. The live config embeds the host config and its hash.
   Both are checked with Fedora's Ignition validator.
5. Fedora's [PXE procedure](https://github.com/coreos/fedora-coreos-docs/blob/68923087a18ea33a225f6faa945ef3a180d8db71/modules/ROOT/pages/live-reference.adoc)
   allows the kernel, initramfs and rootfs to be loaded locally. The
   root script uses the [official installer](https://github.com/coreos/coreos-installer)
   with signature checking on, then appends local network and Ignition
   archives. The installer and validator containers are digest-pinned.
   The file-based kexec syscall respects kernel lockdown. There is no
   insecure fallback.
6. **Guided installation.** [The preflight](coreos/check-release) first
   requires a publicly readable signed VPS release. Compare the selected
   SSH key, disk and backup before typing `ERASE` with the exact device
   name and root partition UUID. That approval covers installation and the
   later switch to the signed VPS channel. The RAM boot receives the hash
   of this plan including the digest of the installed Ignition file.
   The [guided unit](coreos/guided-install.service) requires this exact
   approval. The [installer](coreos/install-coreos) checks the live marker,
   enforcing SELinux, offline image, SSH listener, selected public key,
   IPv4, route, MAC, configuration digest, disk name and size, sector size,
   partition count, original root PARTUUID and mount state. It checks again
   immediately before starting the write. Fedora's offline installer runs
   under a separate systemd unit, preserves the stock bootloader settings
   and adds `tty0` and `ttyS0,115200n8` for console access. Only success
   triggers the scheduled reboot.
7. **Installed stock CoreOS.** The first interactive SSH login as `core`
   [offers Tailscale](coreos/vps-join). Press Enter for a browser URL,
   paste a single-use auth key at the hidden prompt or type `skip` to
   defer. The agent build runs independently. Connect privately to prove
   access. The [launcher](coreos/vps-image) verifies this exact SSH socket
   and route, Tailscale node and saved state. The [switch](coreos/activate-vps)
   waits for the box, pins stock, verifies and stages the signed release,
   then validates the staged digest and Tailscale connectivity. A receipt
   under `/var/lib/codex-coreos` prevents an automatic repeat on rollback.
8. **Installed custom CoreOS.** On the next interactive login
   [host-setup](coreos/host-setup) verifies the agent and services, offers
   Codex device authorization and opens or restores the `main` and `reviews`
   conversations. It records completion only after the server confirms the
   account and both thread IDs. Reconnect after a pause. No SSH startup
   command, file transfer or noninteractive login launches this prompt.

For a manual inspection of recovery, use `live` in place of `guided`
in the [root block](README.md#1-start-from-the-cloud-root-shell).
`BOOT LIVE` enters RAM. Interactive SSH asks separately for the disk
approval. A confirmed write reboots on success. Running `sudo install-coreos`
by hand leaves reboot to you. On installed stock this path offers Tailscale
and requires a manual `vps-image switch` from private SSH and a reboot.

## Which Ignition file provisions the VPS

The [root block](README.md#install-fedora-coreos) generates two private
Ignition 3.5.0 files every time it prepares a boot. It reads the current
network, disk and operator key. A plan name such as KVM 4 cannot supply
these values. A reset can change them, so generate the files again.

- `live.ign` configures the RAM installer with a public key, disk and network
  identity, the installation command and a copy of `host.ign` with its
  SHA-256 checksum. Only guided mode adds the automatic installation
  unit. It requires the matching authorization on the live kernel command line.
- `host.ign` provisions the stock recovery system on the first installed
  boot. It supplies the network profile, local launchers, first-boot agent
  service, stock VPN and the verifier for the signed custom image. Those
  files persist across the OS switch and rollback. The custom image starts
  native Tailscale and suppresses the stock VPN container.

Ignition places a small, root-owned login hook in
`/etc/profile.d/95-vps-bootstrap.sh`. The executables and recipes it uses
are under `/var/usrlocal`. Both locations are writable CoreOS configuration
or data. Distrobox scripts stay in `~/.local/share/codex-tools/bin` for
`core`. The booted OS deployment stays locked. See the
[checks on stock, custom and recovered stock](host-image/VALIDATION.md#guided-ssh-setup).

Ignition does not run again when bootc changes deployments. The temporary
Cloud directory is removed after kernel staging or a plan-only check.
No reusable personal Ignition file ships in the public OS image.
For a separate blank-disk test, the same generator can create `native.ign`
for the custom image directly. It provisions the same host agent and
network. It omits the stock VPN container, its build files, its wrapper
and the stock copy of the image verifier. An empty host has no previous
VPN identity to import. This lab profile is never an extra operator step.
The Hostinger procedure keeps stock CoreOS as the recovery deployment.

## What runs on CoreOS

| Component | Location and responsibility |
|---|---|
| CoreOS Stable | Fedora supplies the kernel, enforcing SELinux, OpenSSH, NetworkManager and Podman. The stock installation uses Zincati. |
| [VPS image](host-image/README.md) | The same Fedora base with native Tailscale, Cockpit and a signed image updater. No local RPM overlays. |
| Ignition | Deploys host settings under `/etc` and local launchers under `/var/usrlocal`, the writable target of CoreOS's `/usr/local` link. |
| Stock [Tailscale Quadlet](coreos/vps-tailscale.container) | A rootful, read-only container uses host networking, `/dev/net/tun`, `NET_ADMIN` and `NET_RAW`. Its identity lives in the private Podman volume `vps-tailscale-state`. The service builds its own Fedora image with the [package hierarchy](PACKAGE-SOURCES.md). No VPN token is saved in a unit, image, argument or environment. |
| [First boot](coreos/firstboot) | Checks host policy and ID maps, enables linger for `core` and provisions the agent and its user services. The success marker is `/var/lib/codex-coreos/ready`. The VPN can be enrolled independently of agent-image builds. |
| [Host tools](coreos/tools) | A separate rootless Fedora image provides Python and tmux. The launcher extracts only the Fedora Distrobox front end to a private user directory. The host runs Podman directly. No system Python wrapper replaces `/usr/bin/python3`. |
| Host `codex-box` | Daily replacement and conversation resumption use the same code as on Cloud. This trusted box and the management helpers can invoke the operator's host commands. On stock CoreOS `core` normally has passwordless sudo. Treat access to this box as administrator access. |
| Fedora Dev | Its own rootless Podman container runs an independent inner engine and Distrobox. Only the validation mailbox crosses the boundary. Never share the operator bus, container socket or VPN state with Dev. |
| Fedora Desktop | A separate rootless pod exposes the same CPU-rendered desktop through loopback. Use SSH forwarding or `sudo tailscale serve` on the host for private access. |

Use ordinary OpenSSH over the private address. Tailscale SSH inside
the VPN container would terminate there. [Enrollment](coreos/vps-join)
leaves host DNS alone. It writes an empty `/var/lib/vps-tailnet-joined`
flag only after the daemon is running, the node has an ID and private
IPv4 address, and the state file exists and is nonempty. The flag stops
login prompts after the switch and on rollback. It holds no credentials.
Use `sudo vps-join` to run the same check again, including on a fresh
native disk. The original `sudo tailscale join` still works on stock.
The host remains reachable on its public address until
you restrict it at the provider firewall. Test a second private SSH
session before doing so.

### When to use the Cockpit image

The intended VPS setup uses the [signed custom image](host-image/README.md)
after the stock installation passes the [host checks](tests/coreos-host.sh).
Until a release is published, stock CoreOS continues receiving its normal
updates from Fedora. The custom image stays on CoreOS Stable. DNF runs only
on the disposable Cloud template and inside isolated image builds.

- [Cockpit needs host packages](https://cockpit-project.org/running.html#coreos).
  We build in the web service, bridge, System, Files, Podman, NetworkManager,
  SELinux and OSTree. In Cockpit, enable **Administrative access** to
  inspect deployments on the Software updates page. Use the signed image
  updater to select a release. The VPS omits Storage, session recording,
  VM management and the Strix wireless packages. [Strix](STRIX.md)
  includes Virtual Machines and wireless support. Both images keep
  the standard Fedora kernel and modules.
- [Tailscale supports a kernel tunnel in a container](https://github.com/tailscale/tailscale/blob/ae1087cf61604eb266c60bb522fa688a9b90e78e/cmd/containerboot/main.go#L46-L50).
  The stock Quadlet needs host networking and permission to change routes.
  Native Tailscale on the VPS image removes the dependency on Podman for
  ongoing recovery access. [Migration](host-image/docs/VPN.md) copies its
  identity once, without changing the old volume. The original Quadlet
  stays stopped on the custom image.
- The [terminal](SESSIONS.md#ordinary-shells), Distrobox, both agents, Dev
  and Desktop keep independent container lifecycles. Only trusted host
  helpers can use the operator's session bus. Keep that bus out of Dev.

[The private SSH login](README.md#3-connect-privately-to-finish-the-image-switch)
triggers adoption in guided mode. To inspect a release manually, use
`vps-image check`. The manual `vps-image switch` path verifies the current
session and release, pins stock and stages the new digest. Run both as `core`
without a sudo prefix. No key, password or Tailscale identity is embedded
in the image. A test build lacks the release signature. Never bypass
verification to install it.

The console binds only to `127.0.0.1:9090`. On the Cockpit image,
set a local password for `core` from your existing SSH session with
`sudo passwd core`. Keep SSH password authentication disabled. From
your client, replace `100.x.y.z` with the VPS tailnet address and run

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:9090:127.0.0.1:9090 core@100.x.y.z
```

Open `http://127.0.0.1:9090/` on that client. SSH encrypts the entire
network hop. Do not expose port 9090 at the provider firewall. The local
password grants administrative access. Keep it out of images and Git.

## Recovery

| Situation | Action |
|---|---|
| The plan or download fails | Stay on Cloud. Check available memory, space, addressing, repository access and signatures. Fix the cause and reuse the checkout. Never disable signature checking or lockdown to force a boot. |
| kexec fails | Check `cat /sys/kernel/kexec_loaded` and `journalctl -b`. If the transition is unsupported, keep Cloud or obtain provider-supported external boot media. |
| Recovery appears stalled | Leave the machine powered on. Check `sudo journalctl -b -u guided-install -u vps-write-coreos` and `sudo install-coreos status`. Guided mode can be writing without an SSH login. Only return to Cloud by rebooting if you know no write started and no installation unit can start one. |
| SSH drops during the write | Keep the VPS powered on. The guided installer reboots after success. If it is still in RAM, inspect the journal and status as above. |
| A prompt does not appear | Use an interactive SSH login as `core` without a startup command. On installed CoreOS run `host-setup`. For a paused manual RAM install, inspect the status first, then use `sudo install-coreos --reboot` if no write has started. |
| The private image switch stops | Check `sudo journalctl -t codex-stage-vps` and `sudo bootc status`. If nothing is staged and the cause is fixed, reconnect privately. If a deployment is pending, inspect it before any reboot. An automatic switch will not repeat after a rollback. |
| Write fails or installed boot is unreachable | Preserve the live session if available. A partial install may already have destroyed Cloud. Use out-of-band recovery and the independent backup. Hostinger's [recovery API](https://github.com/hostinger/api-cli/blob/b8e3d86055c9afff4389356eb8cba0029043ea8a/client/client.gen.go#L42220-L42277) describes the original disk mounted under `/mnt` and warns that provider reinstallation deletes snapshots. Do not write a mounted disk. |
| A host fingerprint changes unexpectedly | Stop. Compare the exact SHA-256 fingerprint with the trusted console. Never use `StrictHostKeyChecking=no`. The expected changes occur only at the two fresh boots. |
| Image verification fails before switching | Keep using stock CoreOS. Check the signed release, the private SSH session, the current deployment and `systemctl is-active zincati`. |
| The new image will not boot or private access fails | Use the provider console to choose the pinned stock deployment. Check Zincati, the stock Quadlet and your original private login. The retained VPN state may need reauthorization after a key rotation. |
| The VPN or box fails on installed CoreOS | Use the diagnostics below. Resolve network, signature, storage or build errors, then restart only the affected service. Do not rerun the migration. |

```sh
sudo journalctl -b -u vps-tailscale -u fedora-vps-vpn -u tailscaled -u codex-firstboot --no-pager -n 100
sudo systemctl status vps-tailscale.service codex-firstboot.service --no-pager
systemctl --user status codex-box-checks.service codex-box-refresh.timer --no-pager
rpm-ostree status
```

`codex-firstboot.service` runs until initial provisioning succeeds or
the attempt limit is reached. It retries the failed tools or agent
step after 30 seconds and again after 90 seconds. This never reruns
the disk installer or skips the package checks. After success, an inactive or
skipped state is normal. Check for `/var/lib/codex-coreos/ready` and
run `codex-box image` as `core`. If the system service only reports a
nonzero exit, the build runs in a separate user scope. Check recent
user messages locally with `journalctl --user -b --no-pager -n 80`.
Keep logs and node data private. After resolving a failed first build,
run `sudo systemctl restart codex-firstboot.service` and check the
agent again. This retries setup on the installed disk. On stock CoreOS use
`sudo systemctl restart vps-tailscale.service` and `sudo tailscale join`.
On the VPS image inspect the [importer and native daemon](host-image/docs/VPN.md#recovery).
Do not start both daemons.

### Roll back a booted image

Use the console or a working admin shell. First review `sudo bootc status`.
For the first switch, the previous deployment should be stock. After more
updates it can be a previous custom build. For an older pinned deployment
use the boot menu. To boot the previous deployment run

```sh
sudo touch /var/lib/fedora-vps-image.hold
sudo bootc rollback
sudo bootc status
```

Verify the next boot selection, then run `sudo systemctl reboot`. Recheck
the digest and verify private SSH from a second terminal. Rollback retains
application data in `/var`. Stock uses its original VPN volume. The hold
only stops custom image staging. After resolving the problem on a known
good custom build, remove it with `sudo rm /var/lib/fedora-vps-image.hold`.

## Updates and access

On stock CoreOS,
[Zincati](https://github.com/coreos/fedora-coreos-docs/blob/68923087a18ea33a225f6faa945ef3a180d8db71/modules/ROOT/pages/auto-updates.adoc)
retains Fedora's default update and reboot policy. On the Cockpit image,
`fedora-vps-image.timer` verifies and stages releases and waits for a planned
reboot. Use `vps-image check` or `vps-image update` as `core` for a manual
check or stage. Zincati and the generic bootc update timer stay masked. A reboot ends running
shell processes and desktop applications. Registered agent conversations
reopen by thread ID through the user services. Save unsent edits and plan
a maintenance window if automatic reboots would interrupt work.

Codex refreshes daily when idle. The supporting images have a separate
lifecycle. To pick up security fixes, review the pinned Fedora base and
rebuild in a maintenance window from the installed recipes. Keep independent
console access for a VPN restart. Complete and detach from terminal work
before retiring the optional terminal container.

```sh
cd /usr/local/share/codex-coreos
podman build --pull=always --no-cache --layers=false -t localhost/codex-tools:1 -f Tools.Containerfile . &&
  /usr/local/libexec/codex-tools prepare &&
  systemctl --user restart codex-box-checks.service
# Rebuild the VPN container only on stock CoreOS.
if [ ! -x /usr/libexec/fedora-vps-vpn ]; then
  sudo podman build --pull=always --no-cache --layers=false -t localhost/vps-tailscale:1 -f Tailscale.Containerfile . &&
    sudo systemctl restart vps-tailscale.service
fi
```

These commands use the installed recipe versions. Review later Bootstrap
source changes separately. Do not delete `vps-tailscale-state`, the
operator's home or unrelated Podman data to upgrade an image.
