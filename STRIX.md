# Strix · Minisforum MS-S1 MAX

Strix and the Hostinger VPS share **Fedora CoreOS Stable**, the host
management tools and the same Fedora Dev workflow. Each uses its own
signed OS image. Strix starts from a personal USB installer. The
[Cloud disk installer](COREOS.md) is exclusively for a disposable VPS.

> **Candidate status** · Installation requires a signed `main` release.
> Test archives cannot pass the workstation's release checks. Never write
> the public master or a lab artifact to a real drive. Back up both NVMe
> drives separately before installation.

**Choose how to handle the second SSD before creating the USB.** The
default leaves the 4 TB disk offline. To retain an existing four-volume
Strix installation, review [disks and recovery](STRIX-STORAGE.md) and
add `--reuse-data`. A three-volume or blank drive needs a separate decision.

The [two-drive rehearsal](host-image/VALIDATION.md#strix-recovery-on-two-drives)
covers booting from USB, installation, restart on NVMe and recovery of
Linux guests and Podman volumes. Physical Strix hardware remains unverified.

## One command on the Mac

Once the signed release exists, use the trusted Bootstrap checkout for
that release. You need Python 3.9 or later, OpenSSH, curl, GitHub CLI
(`gh`) and Sigstore Cosign 3. Sign into GitHub CLI on the Mac with read
access to the release artifacts and the private inventory. No Podman,
Distrobox, virtualization or root shell is needed to generate the ISO.

Substitute your private inventory's `OWNER/REPOSITORY`. Insert one
expendable 4–128 GB removable USB stick and disconnect other external
drives. The program asks before writing anything to a device.

```sh
python3 -B coreos/strix_usb.py --inventory OWNER/REPOSITORY --flash
```

1. Select a public key matching the fingerprint in your SSH client.
   Supplying `--public-key ~/.ssh/id_ed25519.pub` skips this choice if it
   appears in both trusted lists. No SSH private key is read.
2. Check the displayed **external USB** model, capacity and identifier.
   The exact confirmation erases the stick. Mac administrator authorization
   may be required. The writer checks the device again, writes the full
   image, reads it back, compares SHA-256 and ejects it.
3. Use Strix's **one-time UEFI boot menu** to start that stick. Use wired
   DHCP. On the console, check the system serial and public key, then type
   `ERASE` followed by a space and the **system NVMe serial**. The installer
   writes the 2 TB drive and reboots. Remove the stick during restart.
4. Sign in to the installed host over SSH. The first interactive login
   guides the Tailscale and Codex approvals below.

### Options

- **Inventory check** · Replace `--flash` with `--check` to validate the
  disk records and count matching public SSH keys. Add `--lacp` to check
  the two recorded ports. This works before a signed release exists. It
  reads no devices, prints no serials or keys, and creates no ISO.
  The check confirms what the inventory says. Only the live installer
  can check the actual NVMe device.
- **Trusted reuse** · `--reuse-data` requires the exact four-partition
  Strix XFS layout. It checks identity, partitions and filesystems again
  at boot, then uses the existing home, container storage, VM state and
  logs. Programs from that drive may start. Back up and review it first.
- **ISO only** · Omit `--flash` to generate `~/Downloads/strix.iso` and
  `strix.iso.sha256` on macOS or Linux. Use `--output /path/to/new.iso`
  to choose a new location on a private filesystem. Existing files are
  preserved. Verify with `cd ~/Downloads && shasum -a 256 -c strix.iso.sha256`.
  Write the ISO in raw disk-image mode with a trusted USB writer.
  Copying it as a file will not produce bootable media.
- **Bonded switch** · Only if both wired switch ports already form an
  802.3ad group and the recorded interface names still match, add `--lacp`.
  Three NetworkManager profiles set up the recorded ports and `bond0`,
  with DHCP and layer 3+4 hashing, on the live and installed systems.
  A stale inventory or unconfigured switch can break connectivity. Plain
  Ethernet DHCP is the default.
- **Headless installation** · A normal interactive SSH login on the live
  system also presents the erase prompt. Verify the live SSH fingerprint
  before trusting it. Use `ssh -o HostKeyAlias=strix-installer core@LIVE_IP`
  to keep the temporary host key separate from the installed one. Use
  the local console if you cannot independently verify the key.
- **Recovery with a saved release** · Use `--release /path/to/extracted`
  with the three signed USB release files from the same build. For a
  local, trusted hardware record use `--record /path/to/strix.md` and
  `--public-key /path/to/operator.pub` instead of `--inventory`. In this
  mode the operator is responsible for the inventory and public key.
  Signature verification still applies. Keep signed media for recovery
  before GitHub's artifact retention period ends.

## What happens automatically

The [build](host-image/ci/usb-media) starts with the Fedora-verified live
ISO. It embeds a compressed copy of the custom system disk, retains the
hybrid boot layout and records the blank Ignition area. The workflow
tests a personal copy in a UEFI VM and signs the release metadata only
after the matching OS manifest is published. The blank master contains
no operator, private configuration or test key.

The [workstation command](coreos/strix_usb.py) downloads the newest
`strix-coreos-usb` artifact from a successful Strix release job on `main`.
The VPS job has an independent outcome. The client verifies the completed
Strix job, GitHub archive digest, Sigstore identity, source revision, OS
profile, image checksum and Bootstrap payload. It reads the hardware
record `environments/strix.md` and public key list `identity/OWNER.keys`
at one private revision without cloning the repository. The
authorized key must still be present on GitHub. Keep the inventory
accurate. The parser requires separate system and data entries.

```text
- storage: system 2 TB WD_BLACK SN850X, serial `SYSTEM_EXAMPLE` (system); data 4 TB WD_BLACK SN850X, serial `DATA_EXAMPLE` (data)
```

The command writes the new live Ignition into the reserved area. It
contains a separate **installed** Ignition, the selected public key,
one-way drive identifiers, the verified disk digest, and optional wired
profiles. The USB contains no raw drive serial, local password, Wi-Fi
passphrase, GitHub credential, Tailscale key or Codex credential.
Treat the personalized ISO as private and protect the stick from changes.
The local checksum detects accidental changes. Rebuild if control of
the media is lost. A modified live ISO is outside Fedora's signature
on the original download.

The [live installer](coreos/strix-install) can install with no Internet
connection. It copies the embedded RAW into private memory-backed live
storage, checks the disk and Ignition hashes, rejects the registered
data drive and requires exactly one matching whole NVMe namespace.
The target must be idle and writable, 1.9–2.1 TB, with 512-byte logical
sectors and no nested block-device users. Both confirmation paths
recheck the device under one lock. No unattended destructive retry is
possible. A wrong confirmation stops before any write.

**Every partition on the approved system disk is erased.** The installer
never partitions or formats the data SSD. Only `--reuse-data` instructs
the installed OS to mount the data SSD read/write. The initial disk has
a single deployment. A rollback cannot recover erased data. Keep the
stick and verified backups.

## After installation

| Layer | Contents |
|---|---|
| Fedora CoreOS Stable | Podman, NetworkManager, SSH, enforcing SELinux and signed kernel modules for AMD GPU, XDNA, RTL8127A, MT7925, KVM, NVMe and USB4 |
| Strix hardware | Matching Fedora MediaTek firmware, NetworkManager Wi-Fi, wireless-regdb, wpa_supplicant and BlueZ. [Base and firmware comparison](host-image/docs/STRIX-BASE.md) |
| Strix VMs | Cockpit Virtual Machines, QEMU/KVM, system libvirt, guest networking and storage, virsh, virt-install, UEFI and software TPM |
| Both custom images | Native Tailscale and loopback Cockpit with System, Files, Podman, Networking, SELinux and OSTree |
| Installed Ignition | `core`, one SSH public key, `strix` hostname, native services and rootless Bootstrap setup |
| Applications | Host `codex-box` in rootless Distrobox on Podman. Fedora Dev runs a separate nested `codex-box`. Compute runtimes stay in workloads |

The [recorded hardware](https://github.com/oso-gato/strix-ms-s1-bootc/blob/24831158ae369bcf06456dffa63a6a715415a573/HARDWARE.md)
identifies the target. The [image check](host-image/strix/rootfs/usr/bin/strix-check)
checks firmware and module support. Wi-Fi credentials can be entered
on the installed host with `sudo nmcli --ask device wifi connect "SSID"`.
Keep a wired connection for initial sign-in. Internet access is required
to build the agent and complete the account approvals.

## Sign in once

Find the wired DHCP address and verify the SSH host fingerprint at
Strix's console. Connect with `ssh core@STRIX_LAN_IP`. On a normal
interactive login, press Enter for the Tailscale browser link or paste a
one-time auth key at the hidden prompt. Type `skip` to defer. The native
daemon is already in this image. The next prompt offers Codex device
authorization. Approve the code in your browser. If needed, enable device
code authorization in ChatGPT security settings.

The host creates or restores `main` for operations and `reviews` for
validation. A disconnected login resumes on the next normal connection or
with `host-setup`. Confirm private SSH over Tailscale before relying on it.
For [Cockpit](COREOS.md#when-to-use-the-cockpit-image), set a local password
with `sudo passwd core` and forward the loopback port over SSH. Do not
expose 9090 on the LAN or internet.

```sh
sudo bootc status
getenforce
strix-check
codex-box sessions
```

`strix-check` is read-only. Run it on the actual machine to check driver
bindings, device nodes, Bluetooth, virtualization and services. A VM can
only pass `strix-check --image`. Check the UEFI settings for SVM, IOMMU
and integrated devices if a physical check fails. Test both network links
and run representative GPU and NPU workloads before accepting the hardware.

### Switch Ethernet modes without reinstalling

The [previous image](https://github.com/oso-gato/strix-ms-s1-bootc/blob/24831158ae369bcf06456dffa63a6a715415a573/sysroot/etc/NetworkManager/system-connections/bond0.nmconnection)
autoconnected a bond. The [older CoreOS recipe](https://github.com/oso-gato/noir-strix-halo-fcos/blob/19e29e93003407ea5bbb31b9eff212791e89f292/noir.bu#L277-L338)
did too. The [previous on/off control](https://github.com/oso-gato/strix-ms-s1-bootc/blob/24831158ae369bcf06456dffa63a6a715415a573/REQUIREMENTS.md#r2--wiredwireless-networking)
was `strix-wifi`. Turning off Wi-Fi left the Ethernet bond running.
In this candidate omitting `--lacp` leaves the live and installed
systems on normal Ethernet DHCP. Adding it installs `bond0` and one
profile for each recorded 10 GbE port. LACP negotiates with a switch.
It can distribute separate flows across links. A single flow normally
uses one link.

On **Strix installed by this version of Bootstrap**, check the actual ports
with `sudo /usr/local/bin/strix-network status`. Older installs lack this
helper. From a local or out-of-band console choose **one** command,
substituting the same two interface names in the same order.

| Desired next boot | Command |
|---|---|
| Two links in a configured switch LACP group | `sudo /usr/local/bin/strix-network lacp PORT1 PORT2` |
| Ordinary DHCP on PORT1, PORT2 idle | `sudo /usr/local/bin/strix-network dhcp PORT1 PORT2` |

The [helper](coreos/strix-network) stages root-only NetworkManager files.
It checks that profiles it replaces still match Bootstrap's templates.
There is no live reload or automatic reboot. Stop workloads cleanly,
match the switch ports to the selected mode, then reboot from the
console. Do not do this through your only remote network path.
Recheck `sudo /usr/local/bin/strix-network status`. For LACP look for the
same aggregator on both ports with two active links. The DHCP setting
leaves Bootstrap's second port profile inactive. If you added other
profiles they can still activate. Check `nmcli connection show`.
Editing an ISO has no effect on a running installation.

### Routing and virtual machines

The [previous design](https://github.com/oso-gato/strix-ms-s1-bootc/blob/24831158ae369bcf06456dffa63a6a715415a573/REQUIREMENTS.md#r3--tailscale-subnet-router)
advertised the home subnet to approved Tailscale clients. It enabled
IPv4 and IPv6 forwarding, tuned UDP forwarding and preferred an active
Wi-Fi uplink for ordinary internet traffic (metric 50 vs 100 for the
bond). A rule at priority 5200 sent packets marked by Tailscale
(`0x80000/0xff0000`) through routing table 100 on the wired bond.
A [gateway timer](https://github.com/oso-gato/strix-ms-s1-bootc/blob/24831158ae369bcf06456dffa63a6a715415a573/sysroot/usr/bin/strix-table100)
updated the wired gateway after DHCP or IPv6 router changes. This kept
remote management on Ethernet while testing Wi-Fi. Exit-node service
was explicitly dropped.

Current Bootstrap joins the host as a normal tailnet device with
OpenSSH. It does not advertise a LAN, enable a Tailscale exit node or
pin Tailscale's transport to a specific link. Keep the subnet-router
role separate unless other tailnet devices need access to home LAN
devices. Enabling a bond does not make it a router. Libvirt's default
private NAT network serves guests and can enable kernel forwarding
independently. Confirm its subnet does not overlap your LAN or VPN.
If Strix is your only subnet router, a reset with this image will remove
remote access to LAN-only devices. Arrange another router or independent
access before resetting it.

Enable SVM in UEFI and retain IOMMU for the hardware that needs it.
Use the **Virtual Machines** page in Cockpit with administrative access
or use the system connection from a shell.

```sh
sudo virsh -c qemu:///system version --daemon
sudo virsh -c qemu:///system list --all
sudo virsh -c qemu:///system net-list --all
sudo virsh -c qemu:///system pool-list --all
```

Use `/var/lib/libvirt/images` for persistent system VM disks with
`--reuse-data`. Verify the [mounts](STRIX-STORAGE.md#verify-before-resuming-workloads)
before creating a VM. The older [Strix package list](https://github.com/oso-gato/strix-ms-s1-bootc/blob/24831158ae369bcf06456dffa63a6a715415a573/Containerfile)
included host USB attachment, USB redirection and VirGL for accelerated
guest graphics. They are outside the current server VM profile. The GPU
stays available to the host. Guest networking uses private NAT by default.
The VM storage driver manages file-backed guest disks without the separate
Cockpit Storage plugin, which manages host disks.

**Guests with a virtual TPM** · Keep the original state under
`/var/lib/libvirt/swtpm`, the matching domain UUID, UEFI variables and
any keys used to encrypt the TPM state. Back up the guest's recovery
keys separately. In the [nested lab](host-image/VALIDATION.md#strix-recovery-on-two-drives),
UEFI Linux booted under KVM without a TPM and under software emulation
with TPM 2.0. Both tested TPM interfaces stalled in firmware when
combined with nested KVM. Test that combination on Strix before
depending on it. Removing or replacing a TPM can lock out encrypted data.

## Use the same Dev workflow on either machine

In the host SSH shell use Git from `codex-box`. Clone once only.

```sh
codex-box run git clone --branch main https://github.com/oso-gato/fedora-dev.git "$HOME/fedora-dev" &&
  cd "$HOME/fedora-dev" &&
  ./run.sh smoke &&
  ./run.sh login --device-auth &&
  ./run.sh
```

Dev signs in separately. Its own Distrobox runs inside the Dev Podman
container. Only the [validation mailbox](CHECKS.md) crosses into host
automation. Each host answers requests for its local Dev container.
The shared design does not synchronize credentials, conversations, work
trees or job queues between the two computers.

## Updates and rollback

CI checks Fedora Stable and signed package inputs daily. The immutable
profile selects `ghcr.io/oso-gato/fedora-host-images/strix:stable`.
`fedora-strix-image.timer` checks and stages verified updates. The operator
chooses when to reboot. The agent refresh is separate and restores
[registered sessions](SESSIONS.md). A routine OS switch does not replay
Ignition or rewrite an existing home.

```sh
sudo /usr/libexec/fedora-strix-image check
sudo journalctl -u fedora-strix-image.service -n 30 --no-pager
sudo bootc status
```

Use `sudo /usr/libexec/fedora-strix-image update` for manual staging.
To pause future staging create `/var/lib/fedora-strix-image.hold` as root.
Review any pending deployment separately. When a known-good previous
deployment exists, `sudo bootc rollback` and an intentional reboot
select it. For a failed boot use the previous boot menu entry. Neither
operation rolls back personal data under `/var`.
