# Fedora CoreOS on a template-only VPS

[Start with the root paste block](README.md#install-fedora-coreos) · [Recovery](#recovery) · [Test scope](VALIDATION.md)

## Why a new installation

Use **stock Fedora CoreOS Stable**. The supplied Fedora Cloud 44 template
is a temporary place to download and verify the installer. The Stable OCI
index checked on 17 December 2026 identified x86-64 Fedora CoreOS
`45.20261118.3.1`. At install time `coreos-installer` resolves the current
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
prefers containers. A custom bootable OCI image would make the operator
responsible for maintaining and distributing the modified OS.
[bootc install to-existing-root](https://github.com/bootc-dev/bootc/blob/afa4b484b3ec5696856a15b202aed3ed56675fc9/docs/src/man/bootc-install-to-existing-root.8.md)
changes the boot filesystem and can leave the original root contents
behind. A dedicated live environment lets you confirm access before
replacement and leaves Fedora responsible for the disk layout, first
boot, bootloader and OS updates.

## What the script does

1. [Cloud preparation](coreos.sh) checks for x86-64 Fedora Cloud on
   KVM with kexec available, 6 GiB available RAM and 6 GiB free under
   `/var/tmp`. These conservative staging limits allow for all three
   artifacts, their combined image and the kernel handover. Disk-backed
   swap must be off. No Cloud kernel arguments are carried forward.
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
   The host config includes the same network keyfile. Neither config
   includes a private key, Tailscale token, copied home, checkout or
   cloud-init data. The live config embeds the host config and its hash.
   Both are checked with Fedora's Ignition validator.
5. Fedora's [PXE procedure](https://github.com/coreos/fedora-coreos-docs/blob/68923087a18ea33a225f6faa945ef3a180d8db71/modules/ROOT/pages/live-reference.adoc)
   allows the kernel, initramfs and rootfs to be loaded locally. The
   root script uses the [official installer](https://github.com/coreos/coreos-installer)
   with signature checking on, then appends local network and Ignition
   archives. The installer and validator containers are digest-pinned.
   Only `BOOT LIVE` schedules the RAM boot. The file-based kexec syscall
   respects kernel lockdown. There is no insecure fallback.
6. The [live installer](coreos/install-coreos) has no automatic trigger.
   It checks the live marker, enforcing SELinux, local offline image,
   SSH connection, IPv4, MAC, config hash, disk name, size, sector size,
   partition count, original root PARTUUID and mount state. It repeats
   the checks immediately after the exact erase phrase. Fedora's offline
   installer writes the entire disk and provisions the installed host
   using the embedded Ignition file. An independent systemd service owns
   that write. The live system stays running until you reboot it. The
   installer adds the kernel consoles `tty0` and `ttyS0,115200n8` for
   login and fingerprint display. GRUB keeps Fedora's configuration.
   The journal may suggest `--console`, which would also rewrite GRUB.

## What runs on CoreOS

| Component | Location and responsibility |
|---|---|
| Fedora CoreOS | Stock kernel, enforcing SELinux, OpenSSH, NetworkManager, Podman, flatpak-session-helper and Zincati. No RPM overlays, custom image update server or changes to `/usr`. |
| Ignition | Deploys host settings under `/etc` and local launchers under `/var/usrlocal`, the writable target of CoreOS's `/usr/local` link. |
| [Tailscale Quadlet](coreos/vps-tailscale.container) | A rootful, read-only container uses host networking, `/dev/net/tun`, `NET_ADMIN` and `NET_RAW`. Its identity lives in the private Podman volume `vps-tailscale-state`. The service builds its own Fedora image with the [package hierarchy](PACKAGE-SOURCES.md). No VPN token is saved in a unit, image, argument or environment. |
| [First boot](coreos/firstboot) | Checks host policy and ID maps, enables linger for `core` and provisions the agent and its user services. The success marker is `/var/lib/codex-coreos/ready`. The VPN can be enrolled independently of agent-image builds. |
| [Host tools](coreos/tools) | A separate rootless Fedora image provides Python and tmux. The launcher extracts only the Fedora Distrobox front end to a private user directory. The host runs Podman directly. No system Python wrapper replaces `/usr/bin/python3`. |
| Host `codex-box` | Daily replacement and conversation resumption use the same code as on Cloud. This trusted box and the management helpers can invoke the operator's host commands. On stock CoreOS `core` normally has passwordless sudo. Treat access to this box as administrator access. |
| Fedora Dev | Its own rootless Podman container runs an independent inner engine and Distrobox. Only the validation mailbox crosses the boundary. Never share the operator bus, container socket or VPN state with Dev. |
| Fedora Desktop | A separate rootless pod exposes the same CPU-rendered desktop through loopback. Use SSH forwarding or `sudo tailscale serve` on the host for private access. |

Use ordinary OpenSSH over the private address. Tailscale SSH inside
the VPN container would terminate there. The [join command](coreos/tailscale)
sends the key to the CLI over stdin or offers a browser login. It leaves
host DNS alone. The host remains reachable on its public address until
you restrict it at the provider firewall. Test a second private SSH
session before doing so.

### When to use the Cockpit image

Keep stock CoreOS while the workload can run as a service container,
in an agent box or through a small launcher in writable storage. Fedora
ships and updates the kernel, network stack, SSH server and container
engine. DNF is used only on the disposable Cloud system and inside
image builds. There is no host package install or `rpm-ostree install`
step on CoreOS.

- Fedora lists VPNs as *possible* exceptions. Here the
  [Tailscale daemon supports a kernel tunnel in a container](https://github.com/tailscale/tailscale/blob/ae1087cf61604eb266c60bb522fa688a9b90e78e/cmd/containerboot/main.go#L46-L50).
  Host networking and `NET_ADMIN` let it change host routes and firewall
  rules. Treat it as trusted network infrastructure. The
  [lab test](VALIDATION.md#coreos-transition) reached host OpenSSH
  across that tunnel before and after replacing the running container.
- The [terminal](SESSIONS.md#ordinary-shells) and management helpers
  run as the operator. The helpers that call host commands use the
  operator session bus with per-container SELinux labeling disabled.
  This does not turn off host enforcement. Do not grant that bus to Dev.
- Cockpit needs host packages under its [documented CoreOS setup](https://cockpit-project.org/running.html#coreos).
  A web container alone leaves those missing. Stock Bootstrap keeps
  key-only SSH and port 9090 closed. The separate `fedora-host-images`
  VPS profile builds the web service, bridge, system, Podman, network
  and file management pages into a CoreOS-derived bootable image in CI.
  No local RPM transaction occurs. No Strix firmware or VM stack is needed.

Begin with the stock install. Only switch after a tested, signed VPS
release is available and the independent host check passes. Use the
profile's `check` and `switch` commands, review `sudo bootc status`
and reboot in a maintenance window. The initial deployment is the rollback
target. After the switch, `fedora-vps-image.timer` verifies and stages
new releases. Zincati and the generic bootc timer must remain masked in
that profile. Stock installations retain Zincati. Fedora explains the
[difference between its release stream and maintaining a bootable image](https://github.com/coreos/fedora-coreos-docs/blob/68923087a18ea33a225f6faa945ef3a180d8db71/modules/ROOT/pages/faq.adoc#L26-L46).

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
| Live SSH or network fails **before** the disk write | Use the provider's full power cycle to boot the original disk. The temporary RAM environment is lost. A failed login is never a reason to approve erasure. |
| SSH drops **during** the write | Reconnect to the live boot and run `sudo install-coreos status`. Inspect `sudo journalctl -b -u vps-write-coreos`. Leave the machine powered on. Wait for confirmed completion. |
| Write fails or installed boot is unreachable | Preserve the live session if available. A partial install may already have destroyed Cloud. Use out-of-band recovery and the independent backup. Hostinger's [recovery API](https://github.com/hostinger/api-cli/blob/b8e3d86055c9afff4389356eb8cba0029043ea8a/client/client.gen.go#L42220-L42277) describes the original disk mounted under `/mnt` and warns that provider reinstallation deletes snapshots. Do not write a mounted disk. |
| A host fingerprint changes unexpectedly | Stop. Compare the exact SHA-256 fingerprint with the trusted console. Never use `StrictHostKeyChecking=no`. The expected changes occur only at the two fresh boots. |
| The VPN or box fails on installed CoreOS | Use the diagnostics below. Resolve network, signature, storage or build errors, then restart only the affected service. Do not rerun the migration. |

```sh
sudo journalctl -b -u vps-tailscale -u codex-firstboot --no-pager -n 100
sudo systemctl status vps-tailscale.service codex-firstboot.service --no-pager
systemctl --user status codex-box-checks.service codex-box-refresh.timer --no-pager
rpm-ostree status
```

`codex-firstboot.service` is a oneshot. After success, an inactive or
skipped state is normal. For a failed initial build, use
`sudo systemctl restart codex-firstboot.service`. For VPN startup use
`sudo systemctl restart vps-tailscale.service` and `sudo tailscale join`.

## Updates and access

On stock CoreOS,
[Zincati](https://github.com/coreos/fedora-coreos-docs/blob/68923087a18ea33a225f6faa945ef3a180d8db71/modules/ROOT/pages/auto-updates.adoc)
retains Fedora's default update and reboot policy. On the Cockpit image,
the separate signed update channel stages releases and waits for a planned
reboot. A reboot ends running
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
sudo podman build --pull=always --no-cache --layers=false -t localhost/vps-tailscale:1 -f Tailscale.Containerfile . &&
  sudo systemctl restart vps-tailscale.service
```

These commands use the installed recipe versions. Review later Bootstrap
source changes separately. Do not delete `vps-tailscale-state`, the
operator's home or unrelated Podman data to upgrade an image.
