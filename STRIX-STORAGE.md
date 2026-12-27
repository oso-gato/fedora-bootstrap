# Strix disks and recovery

Keep Fedora CoreOS, its boot files and machine identity on the **2 TB
system SSD**. Retain the working data on the **4 TB SSD**. The MS-S1 MAX
has unequal NVMe slots. The hardware record assigns the faster PCIe x4
slot to data. The installer selects by registered identity and capacity.
Enumeration order, slot number and filesystem labels alone cannot select
the system disk.

## What is on each disk

These are installer specifications. The physical machine still needs a
read-only inventory check. On the current host or the live USB, inspect
locally and keep identifiers private.

```sh
sudo lsblk -b -o NAME,MODEL,SERIAL,SIZE,TYPE,PTTYPE,PARTLABEL,FSTYPE,LABEL,UUID,MOUNTPOINTS
sudo virsh -c qemu:///system list --all
sudo virsh -c qemu:///system pool-list --all
podman info --format '{{.Store.GraphRoot}}'
sudo podman info --format '{{.Store.GraphRoot}}'
```

The [older bootc installer](https://github.com/oso-gato/strix-ms-s1-bootc/blob/24831158ae369bcf06456dffa63a6a715415a573/installer/kickstart.ks.tpl)
asked Anaconda for the platform boot partitions and an expanding XFS
root. The [current USB image](host-image/ci/guest-raw) uses the CoreOS
x86-64 GPT layout below. A full install **replaces the entire system
disk**, including its previous deployments.

| System SSD | Size | Purpose |
|---|---:|---|
| 1 · BIOS-BOOT | 1 MiB | Boot area. Strix itself boots with UEFI |
| 2 · EFI-SYSTEM | 127 MiB | FAT, `/boot/efi` |
| 3 · boot | 384 MiB | ext4, `/boot` |
| 4 · root | 8 GiB in the disk image | XFS, expands into the remaining space on first boot |

The [later Strix data specification](https://github.com/oso-gato/strix-ms-s1-bootc/blob/24831158ae369bcf06456dffa63a6a715415a573/REQUIREMENTS.md#r9--storage-layout)
has four XFS partitions. Amendment A12 raised both 750 GiB allocations
in the initial decision D7 to 825 GiB. The [actual installer](https://github.com/oso-gato/strix-ms-s1-bootc/blob/24831158ae369bcf06456dffa63a6a715415a573/installer/kickstart.ks.tpl)
uses the revised sizes. Keep these sizes on a matching drive. Moving
space between existing XFS partitions would require a migration.

| 4 TB partition and GPT name | XFS label | Size | Mounted by `--reuse-data` |
|---|---|---:|---|
| 1 · `strix-home` | `strix-home` | 2,000 GiB | `/var/home` including `core`, rootless Podman and Codex state |
| 2 · `strix-containers` | `strix-ctr` | 825 GiB | `/var/lib/containers` for system Podman storage |
| 3 · `strix-vm` | `strix-vm` | 825 GiB | `/var/lib/libvirt` including images, UEFI variables and virtual TPM state |
| 4 · `strix-log` | `strix-log` | remainder, about 75 GiB | `/var/log` |

**Where data actually goes** · With these mounts, the host's rootless
`codex-box` and the normal rootless Fedora Dev container use the home
partition. Only system Podman uses the 825 GiB container partition by
default. Keep the VM allocation for system guests. Keep logs for
troubleshooting across reinstalls. If space becomes tight, measure
actual usage before migrating data between volumes.

The [earlier CoreOS specification](https://github.com/oso-gato/noir-strix-halo-fcos/blob/19e29e93003407ea5bbb31b9eff212791e89f292/noir.bu#L139-L207)
has three XFS volumes. They are `noir-home` at 2,500 GiB,
`noir-containers` (filesystem label `noir-ctr`) at 1,000 GiB and
`noir-log` taking the remaining approximately 225 GiB. It lacks the VM
partition. Bootstrap does not shrink, format, convert or silently mount
this layout. If this is the disk in the machine, preserve it and plan a
separate verified copy and restore. The same stop applies to a blank
or unfamiliar drive when requesting reuse. An earlier 750 GiB layout
also fails the size check, even if its labels and UUIDs match.

## Choose a reset

The earlier [installation design](https://github.com/oso-gato/strix-ms-s1-bootc/blob/24831158ae369bcf06456dffa63a6a715415a573/REQUIREMENTS.md#r10--install-artifacts)
generated separate preserve and wipe ISOs with Anaconda Kickstart.
Its first-boot setup could restore saved credentials, fetch private
configuration or ask interactively. It used `nofail` for missing data
mounts so SSH could still come up during a disk failure.

Bootstrap personalizes a single CoreOS live USB with Ignition on the
workstation. There is no wipe option for the data drive. The registered
system drive still requires confirmation. In reuse mode a missing or
wrong data drive stops normal startup. Keep the live USB available for
recovery. Bootstrap does not import an old password hash, Wi-Fi keys or
VPN identity. If Strix is the only router into the home network, arrange
another way in before rebooting. The [new network defaults](STRIX.md#routing-and-virtual-machines)
will not restore that route.

**Routine update or rollback** keeps the installation and state. Use
[bootc management](STRIX.md#updates-and-rollback). Stop or migrate
active guests before rebooting. Rolling back an OS image cannot roll
back a guest filesystem, a container database or personal files.
An OS rollback cannot undo erasing the system SSD with the live USB.

**System-only reset** defaults to leaving the 4 TB disk completely
offline. This is the conservative mode for unknown storage. It creates
a new home on the system SSD. New data written in that mode belongs to
the system SSD and will be lost on the next full reinstall.

**Reset and reattach trusted data** requires the exact four-partition
layout above and a trusted `core` home owned by UID 1000. Use a verified
backup stored elsewhere. Shut down guests and container workloads cleanly.
Record any external guest disks, backing files, encrypted volume keys,
custom networks, subuid/subgid mappings and files outside these mounts.
Back up any such dependencies separately. A disk surviving a reset
provides no protection against failure of that disk.

On a previous Strix installation check `sudo findmnt /etc/libvirt`.
The [old mount](https://github.com/oso-gato/strix-ms-s1-bootc/blob/24831158ae369bcf06456dffa63a6a715415a573/sysroot/usr/lib/systemd/system/etc-libvirt.mount)
should have kept all of `/etc/libvirt` on the VM drive. If definitions
only exist on the system SSD, a full reinstall will erase them. Export
those definitions before continuing. Record the output of
`sudo virsh -c qemu:///system domblklist NAME --details` per guest.
Check for host USB devices, virtual GPU acceleration and custom firmware
paths. Those guests may need changes before they can start on this image.

After a signed release is available, follow [the USB steps](STRIX.md).
Add `--lacp` only with matching switch configuration.

```sh
python3 -B coreos/strix_usb.py --inventory OWNER/REPOSITORY --reuse-data --flash
```

1. The same [read-only check](coreos/strix-data) validates the private
   disk identifier, capacity, sector size, GPT, partition count, offsets,
   sizes, XFS labels and UUIDs. It rejects mounted volumes, unexpected
   children and duplicate filesystem identities. This runs before the
   erase prompt, again under the writer lock, and on the installed OS
   before the data mounts. Only in reuse mode, the live installer also
   inspects directory ownership in a private, read-only mount namespace
   with XFS journal replay disabled. It reads no private file contents.
2. The [generated systemd units](coreos/strix_data.py) make all four
   volumes required for normal boot. If verification fails after the
   reset, inspect the disk from verified live media. Do not start a
   second set of workloads in empty directories on the system drive.
3. On installed boots the mounts are **read/write**. SSH reads the selected
   key from `/etc/ssh/authorized_keys.d/core`. Adding a key under a retained
   home does not grant access. An old home can contain executable startup
   files, credentials and services. VM definitions can start code as
   well. Use reuse mode only with trusted, reviewed data. The serial and
   filesystem checks detect mistakes and cannot establish that trust.
4. The VM volume supplies `etc-libvirt/qemu` and `etc-libvirt/storage` at
   `/etc/libvirt/qemu` and `/etc/libvirt/storage`. This retains system
   domains, networks and storage pools. Absent directories are seeded once.
   The rest of `/etc/libvirt`, including daemon policy and hooks, comes
   from the new OS. Review custom secrets, filters, hooks and outside
   paths before starting affected guests. Session libvirt and nonstandard
   storage paths require separate checks.
5. The system SSD holds SSH host keys, native Tailscale identity, local
   password, Wi-Fi connections and most of `/etc`. Expect new host keys
   and new Tailscale enrollment after a full reset. Verify the new SSH
   fingerprint at the console. Login rechecks Codex and uses an existing
   valid session when possible. An old setup marker cannot skip enrollment.

## Verify before resuming workloads

```sh
sudo /usr/local/libexec/strix-data status
sudo findmnt -o SOURCE,TARGET,FSTYPE,OPTIONS --real
sudo virsh -c qemu:///system list --all
sudo virsh -c qemu:///system net-list --all
sudo virsh -c qemu:///system pool-list --all
podman ps --all
codex-box sessions
```

On each important guest, check `sudo virsh -c qemu:///system domblklist NAME --details`
and confirm every referenced file exists on the expected volume before
starting it. Keep an independent backup until applications, VM networking
and data access have been checked.
