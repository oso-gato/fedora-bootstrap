# Strix · Minisforum MS-S1 MAX

Use **Fedora CoreOS Stable** on both Strix and the VPS. The two images
share the Fedora kernel, package checks, operator tools and update policy.
`bootc` deploys each image as an immutable OS and can roll back to an
earlier deployment. The [VPS installer](COREOS.md) is exclusively for
a single disposable Cloud disk. **Never run it on Strix.**

**Candidate status** · This is an installation guide for a future signed
release. The [test builds](host-image/VALIDATION.md) use disposable VMs.
They do not carry the production signature. Do not write them to a real
drive. Back up both disks separately before any physical installation.

## What belongs where

| Layer | Strix |
|---|---|
| Fedora CoreOS | Podman, NetworkManager, SSH and enforcing SELinux. The tested kernel includes AMD GPU and XDNA NPU, both RTL8127A Ethernet ports, MT7925 wireless, Bluetooth, KVM, NVMe, USB4 and HD audio drivers. |
| Strix image | The [build](host-image/strix/install-hardware) adds matching Fedora MediaTek firmware, NetworkManager Wi-Fi support, the wireless regulatory database, WPA supplicant and BlueZ. It fails if Fedora would replace an existing base RPM. |
| Both custom images | Native Tailscale and loopback Cockpit with System, Files, Podman, Networking, SELinux and OSTree. No Storage, session recording or VM management plugin. No local RPM overlays. |
| First boot | Ignition establishes `core`, the SSH key and the services. Bootstrap prepares Distrobox from a rootless Fedora tools image and runs Codex in its own rootless Podman container. |
| Workloads | [Fedora Dev](https://github.com/oso-gato/fedora-dev#start) has its own nested `codex-box`. Compute runtimes such as ROCm and application dependencies belong in workload containers. No GPU or NPU is handed to Dev by default. |

The hardware target follows the [recorded inventory](https://github.com/oso-gato/strix-ms-s1-bootc/blob/24831158ae369bcf06456dffa63a6a715415a573/HARDWARE.md).
The [image check](host-image/strix/rootfs/usr/bin/strix-check) requires signed in-tree modules,
firmware and the expected PCI aliases. No out-of-tree network driver,
experimental kernel, GPU memory reservation or fixed disk order is assumed.

## 1. Prepare the installer on a trusted computer

1. Use a verified [Fedora CoreOS Stable x86-64 live ISO](https://fedoraproject.org/coreos/download?stream=stable).
   Make bootable USB media. Use wired Ethernet and DHCP for installation.
2. From a successful [main image workflow](https://github.com/oso-gato/fedora-bootstrap/actions/workflows/images.yml)
   select the latest published **strix-coreos-metal** artifact. Extract
   `strix.raw.zst`, `SHA256SUMS` and `SHA256SUMS.sigstore.json`. Check out
   the trusted Bootstrap commit identified by that same release. Keep the
   extracted files together, for example in `~/Downloads/strix-coreos-metal`.
   If the signed artifact is unavailable, stop.
3. From that checkout, run the following block with Python 3, OpenSSH and
   curl. Adjust the folder if needed. Select only a fingerprint matching
   your SSH client. To use a local public key instead, replace
   `--github oso-gato` with `--public-key ~/.ssh/id_ed25519.pub`.

```sh
python3 -B coreos/strix.py --github oso-gato --prepare "$HOME/Downloads/strix-coreos-metal"
```

The command checks the disk checksum and presence of a signature bundle,
then adds `coreos/strix-install` and `strix.ign` to that folder. The
installer verifies the signature on the live system. The configuration
contains one SSH public key for `core`, the hostname `strix` and Bootstrap
files. It carries no private key, account token, drive selection or VPS
addresses. The command refuses to overwrite a previous setup.

Keep the **whole prepared folder** on trusted media accessible from the
live USB. Protect it from modification. To generate just the configuration
for inspection, replace `--prepare "$HOME/Downloads/strix-coreos-metal"`
with `--output strix.ign`.

## 2. Install once on the system NVMe

Boot the USB in x86-64 UEFI mode. Keep SELinux enforcing. For the
first install, disconnect the data NVMe if practical. Do not assume
the system disk appears first. The installer requires a whole, fixed,
unmounted NVMe with a serial number, 512-byte logical sectors and at
least 20 GiB. It needs network access to the pinned verification images.
In the folder prepared above, inspect every drive.

```sh
lsblk -b -o NAME,MODEL,SERIAL,SIZE,LOG-SEC,MOUNTPOINTS
ls -l /dev/disk/by-id/nvme-*
```

Substitute the entire by-ID path of the **system** drive for the
placeholder. Do not select a partition or the separate data disk.

```sh
sudo bash coreos/strix-install /dev/disk/by-id/nvme-REPLACE_WITH_SYSTEM_DRIVE_ID
```

[The installer](coreos/strix-install) takes a private copy, checks the
GitHub workflow signature and the RAW checksum, validates Ignition
and displays the operator fingerprint. Compare it with your client.
**Typing `ERASE` and the displayed serial destroys every partition on
that drive.** Check the serial against the physical hardware. The script
checks the target again immediately before writing. The internal
`coreos-installer --insecure` flag skips Fedora's detached GPG format for
this third-party RAW only after the project's Cosign verification.
Never run that internal command separately.

Wait for successful completion. Remove the installation media and boot
the system drive. The initial direct installation has a single deployment.
Keep the recovery USB and verified backups until you have a second known
working deployment. Rollback cannot recover data erased at installation.

## 3. Sign in once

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

## 4. Use the same Dev workflow on either machine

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
