# Strix base and firmware decision

Checked on 27 December 2026 for the Minisforum MS-S1 MAX, Ryzen AI Max+ 395.

## Use CoreOS Stable for both hosts

Keep the source of the operating system separate from the tool that installs
it. Both Fedora CoreOS and the standard Fedora bootc image support
image-based deployments. Both keep mutable state under `/etc` and `/var`.
Use `bootc` for the two custom deployments and rollback in either case.

The [older Strix design](https://github.com/oso-gato/strix-ms-s1-bootc/blob/24831158ae369bcf06456dffa63a6a715415a573/README.md)
includes a VM management stack, router configuration, a second disk layout,
an Anaconda installer and a larger set of native services. Starting with the
standard Fedora bootc image made sense for that scope. For the current two
hosts the common services are Tailscale, Cockpit, SSH and Podman. The
agents and the development environment run in their own containers.
Strix also hosts VMs. The same verified CoreOS release can provide the
kernel, hardware modules, Ignition and installer on both hosts. VM
management and wireless support belong only in the Strix recipe.

| Decision factor | CoreOS Stable | Standard Fedora bootc 45 |
|---|---|---|
| Deployment | bootc, immutable system image | bootc, immutable system image |
| Platform setup | Fedora maintains Ignition, metal and cloud integration and the live recovery media | The image owner chooses the setup and installer design |
| Release | Stable follows Fedora's testing stream | Newer Fedora packages can arrive earlier |
| MT7925 firmware | Add the Fedora subpackage in the Strix image | Included in the inspected base |
| User space for Wi-Fi and Bluetooth | Four additional packages | Same four additional packages |
| Updates for our derivative | We test, sign, stage and decide on reboot | We also own that release process |

The [Fedora 45 build arguments](https://github.com/coreos/fedora-coreos-config/blob/5b87d9573300e7dd564db0d82a75b71aabec0ebd/build-args.conf)
use a bootc builder. The [CoreOS configuration](https://github.com/coreos/fedora-coreos-config/blob/5b87d9573300e7dd564db0d82a75b71aabec0ebd/manifests/coreos-bootc-delta.yaml)
has distinct first-boot and filesystem behavior. For example, `/usr/local`
points into `/var/usrlocal`. Our Ignition files use that layout. See
[Fedora's comparison](https://docs.fedoraproject.org/en-US/fedora-coreos/faq/#_how_does_fedora_coreos_relate_to_fedora_bootc),
[release streams](https://docs.fedoraproject.org/en-US/fedora-coreos/update-streams/)
and [guidance on substantial customization](https://docs.fedoraproject.org/en-US/fedora-coreos/os-extensions/).

**The support boundary matters.** Fedora tests and signs the upstream
base. The [release workflow](../../.github/workflows/images.yml) owns the
resulting OS, its disk and its USB installer. The custom images mask
Zincati and the generic bootc update timer. Each uses its own signed
channel and stages updates for an operator-controlled reboot. A failed
build or disabled workflow means stale hosts. Monitor both release jobs.
Reconsider the standard Fedora bootc base if a different kernel, an
extensive native hypervisor stack, custom partition management or
frequent conflicts with Stable become necessary.

## What was current

| x86-64 source | Kernel | NetworkManager | linux-firmware |
|---|---|---|---|
| [Stable 45.20261201.3.2](https://github.com/coreos/fedora-coreos-config/blob/5b87d9573300e7dd564db0d82a75b71aabec0ebd/manifest-lock.x86_64.json) | 7.3.6-300.fc45 | 1.58.1-3.fc45 | 20261124-1.fc45 |
| [Testing 45.20261216.2.1](https://github.com/coreos/fedora-coreos-config/blob/481a479bdda5cb76e76be227fed7d8f6596ba10a/manifest-lock.x86_64.json) | 7.3.9-300.fc45 | 1.58.1-3.fc45 | 20261124-1.fc45 |
| [Fedora 45 updates](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52044712404/job/160921459007) | 7.3.11-300.fc45 | 1.58.1-4.fc45 | 20261124-1.fc45 |
| [Standard Fedora bootc 45](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52046120833/job/160926032829) | 7.3.11-300.fc45 | 1.58.1-4.fc45 | 20261124-1.fc45 |

The latest released Fedora major version was 45. Upstream published
[Linux 7.4](https://github.com/torvalds/linux/commit/87b69755cfd30f028f8f8822a7f1ea88036f7d88)
on 20 December and the
[7.3.11 stable update](https://github.com/gregkh/linux/commit/5e357b17c0c27529e0b1b9f1cf9abac3050b4d6f)
on 23 December. A mainline kernel release does not change an existing
CoreOS deployment. The
[Stable stream](https://github.com/coreos/fedora-coreos-streams/commit/16f1191fd5316eb09f913f59133179e5ea35f7a4)
rolled out this build on 18 December. The [package probe](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52044712404)
checked the signed image itself, queried Fedora's repositories and read
the actual module firmware declarations. Fedora's [standard bootc image](https://quay.io/repository/fedora/fedora-bootc/manifest/sha256:6c021a651cb357b5869566dee5afe3eb7753b180f6395983294d0f08464eeb4b)
included the MediaTek subpackage and lacked Ignition and Zincati.
The [previous project's 16 December rebuild](https://github.com/oso-gato/strix-ms-s1-bootc/actions/runs/49695817171/job/153080661645)
already reported `mt7xxx-firmware-20261124-1.fc44`. Its last source
change was in July. The build date and the source date answer different questions.

## Why the wireless additions remain

The Linux driver runs on the CPU. The adapter loads its own firmware.
The OS also needs software to authenticate and manage the connection.
[Fedora documents](https://docs.fedoraproject.org/en-US/fedora-coreos/sysconfig-enabling-wifi/)
why CoreOS leaves most Wi-Fi support out by default. It targets wired
servers and avoids shipping firmware for every wireless chipset.
Linux 7.4's [MT7925 PCI driver](https://github.com/torvalds/linux/blob/v7.4/drivers/net/wireless/mediatek/mt76/mt7925/pci.c#L984-L985)
declares the [Wi-Fi code and patch](https://github.com/torvalds/linux/blob/v7.4/drivers/net/wireless/mediatek/mt76/mt792x.h#L51-L59)
as external firmware. Its [Bluetooth driver](https://github.com/torvalds/linux/blob/v7.4/drivers/bluetooth/btmtk.c#L2102)
declares a [third file](https://github.com/torvalds/linux/blob/v7.4/drivers/bluetooth/btmtk.h#L11).
[Realtek Ethernet](https://github.com/torvalds/linux/blob/v7.4/drivers/net/ethernet/realtek/r8169_main.c#L939)
also uses firmware. CoreOS already includes the Realtek file.

| Strix addition | Version selected | Purpose |
|---|---|---|
| `mt7xxx-firmware` | 20261124-1.fc45 | Wi-Fi code, radio patch and Bluetooth firmware matching the base firmware family |
| `NetworkManager-wifi` | 1.58.1-3.fc45 | Wi-Fi plugin matching the installed NetworkManager build |
| `wpa_supplicant` | 2.12.1-1.fc45 | Wireless authentication |
| `wireless-regdb` | 2026.09.03-1.fc45 | Country and channel restrictions |
| `bluez` | 5.88-1.fc45 | Bluetooth daemon and tools |

The [signed-base inspection](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52092115528/job/161073094290)
also looked for alternate providers and files. The only installed
NetworkManager device plugin was for team interfaces. There was no
`iwd`, supplicant, Bluetooth daemon, BlueZ D-Bus service or MT7925
firmware. `CONFIG_EXTRA_FIRMWARE=""`. The `cfg80211` module explicitly
requests `regulatory.db` and its `.p7s` signature. Neither file was present.
The VID/PID matches and signed drivers establish kernel support. The
actual radio still needs a physical association and pairing test.

The [matching image inspection](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52092498531/job/161074338867)
checked the dependencies of the exact plugin. `NetworkManager-wifi`
requires `wireless-regdb` and one of `wpa_supplicant` or `iwd`. The recipe
selects Fedora's default supplicant and lets DNF supply the regulatory
database. It also pulled `iw` and `pkcs11-provider` as dependencies.
The [hardware build](../strix/install-hardware) skips existing packages,
uses only signed Fedora sources, and restricts the archive to a missing
exact match. Forcing plugin release 4 onto NetworkManager release 3
would break the version policy. No package replaces an existing Stable RPM.
The [image check](../strix/rootfs/usr/bin/strix-check) checks the matched
versions, signed modules, PCI aliases and required firmware files.

## Native VMs on Strix

The base includes `kvm_amd` but no `virtqemud`, `virsh` or QEMU system
emulator. The apparent QEMU file in the stock image is shell completion.
The Fedora `cockpit-machines` dependency graph supplies system libvirt,
its QEMU, network, node-device and storage drivers, libvirt-dbus, the
default guest network, `qemu-kvm-core`, `virsh` and `virt-install`. The QEMU
driver pulls `swtpm-tools` and the software TPM. The image also requests
`edk2-ovmf` for UEFI. Only local management sockets are enabled.

The first unconstrained VM transaction would have moved `gnutls` from
3.8.13-3 to 3.8.14-1. The build selects `gnutls-utils` and `gnutls-dane`
matching the installed library and refuses replacement of any existing
package. The signed test composition added 83 packages above the shared
host, seven wireless and 76 VM-related, including dependencies. This
is a meaningful expansion. The reason to keep CoreOS as the base is
reusing its tested platform, provisioning and recovery across two hosts.
Fedora does not certify the resulting virtualization stack.

The host has no extra desktop, graphical VM manager or third-party
kernel driver. USB redirection, accelerated virtual graphics, host GPU
memory tuning, passthrough and LAN routing are separate decisions.

## Firmware changed independently of the kernel

The [comparison of 13 files](firmware-20261227.json) covers the Strix image
and the upstream release tags. The [image inspection](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52047616436/job/160930878546)
read the files from the assembled image without a network or attached
devices. All 13 uncompressed SHA-256 values matched their 24 November
counterparts. Between the November and December tags, all three MT7925
files changed. The seven AMD GPU files, two XDNA files and Realtek file
were identical. The result covers these paths only.

These revision strings come from the upstream `WHENCE` records for the
files requested by the MT7925 drivers. They describe firmware in releases,
not the running firmware of a physical machine.

| Firmware tag | Wi-Fi patch | Wi-Fi code | Bluetooth |
|---|---|---|---|
| [22 June](https://gitlab.com/kernel-firmware/linux-firmware/-/blob/20260622/WHENCE) | 20260605184651a | 20260605184805 | 20260605184935 |
| [16 September](https://gitlab.com/kernel-firmware/linux-firmware/-/blob/20260916/WHENCE) | 20260813113015a | 20260813113118 | 20260813113236 |
| [24 November, Fedora 45](https://gitlab.com/kernel-firmware/linux-firmware/-/blob/20261124/WHENCE) | 20261016232915a | 20261016233029 | 20261016233221 |
| [24 December, upstream](https://gitlab.com/kernel-firmware/linux-firmware/-/blob/20261224/WHENCE) | 20261126112940a | 20261126113102 | 20261126113256 |

The December update includes [Wi-Fi](https://gitlab.com/kernel-firmware/linux-firmware/-/commit/15110556531baf9ce28f4f187a4d29d0c3dfa081)
and [Bluetooth](https://gitlab.com/kernel-firmware/linux-firmware/-/commit/9a4b898c9fc2234445fe8620669aa6c09c4fda54)
changes from 1 December. The production recipe follows the matching
Fedora-signed release as Stable advances. Copying these newer upstream
blobs into the OS would bypass that chain. No external driver is needed.

Realtek `rtl8127a-1.fw` remains at 0.0.5. Fedora's `linux-firmware`
supplies it. The AMD GPU and XDNA firmware files are owned by
`amd-gpu-firmware` in the base. Of seven checked gfx1151 files, five
changed between the June and November tags and all seven matched
between November and December. The XDNA `17f0_10` and `17f0_11`
`npu_7.sbin` links still name 1.1.2.64 and 1.1.2.65 respectively.
The [physical checks](../../STRIX.md) are needed to prove actual device
binding, radio operation, accelerator use and both Ethernet links.
