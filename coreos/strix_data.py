"""Optional, preserve-only adoption of the four-partition Strix XFS layout."""
from pathlib import Path
import re

import ignition

HERE = Path(__file__).resolve().parent
# Public filesystem identifiers from the previous Strix installer. These
# describe a layout, not a drive identity. The private serial is checked too.
LAYOUT = (
    ("strix-home", "strix-home", 2000, "e3b1c7a5-2f4d-4b8e-9c6a-1d5f7e9b3a21", "/var/home"),
    ("strix-containers", "strix-ctr", 825, "f4c2d8b6-3a5e-4c9f-8d7b-2e6a8f0c4b32", "/var/lib/containers"),
    ("strix-vm", "strix-vm", 825, "a5d3e9c7-4b6f-4d0a-9e8c-3f7b9a1d5c43", "/var/lib/libvirt"),
    ("strix-log", "strix-log", None, "b6e4f0d8-5c7a-4e1b-8f9d-4a8c0b2e6d54", "/var/log"),
)
PLAN = "/etc/strix/data.json"
PROGRAM = "/var/usrlocal/libexec/strix-data"


def plan(disk):
    if not re.fullmatch(r"[a-f0-9]{64}", disk):
        raise ValueError("Expected one private data drive identifier.")
    parts = []
    offset = 2**20
    for index, (name, label, gib, uuid, target) in enumerate(LAYOUT, start=1):
        size = gib * 2**30 if gib else None
        parts.append(dict(n=index, partlabel=name, label=label, uuid=uuid,
                          start=offset // 512, size=size, target=target))
        offset += size or 0
    return ignition.encode(dict(disk=disk, parts=parts))


def guard(cfg, disk):
    ignition.add(cfg, PLAN, plan(disk), 0o600)
    ignition.add(cfg, PROGRAM, (HERE / "strix-data").read_bytes(), 0o755)


def reuse(cfg, disk, key):
    """Only the installed system mounts data writable. Ignition never partitions it."""
    guard(cfg, disk)
    # /var/home will cover Ignition's original login key. Do not authorize a
    # previous installation's keys just because the home was retained.
    ignition.add(cfg, "/etc/ssh/authorized_keys.d/core", (key + "\n").encode())
    ignition.add(cfg, "/etc/ssh/sshd_config.d/00-strix-keys.conf",
                 b"AuthorizedKeysFile /etc/ssh/authorized_keys.d/%u\nAuthorizedKeysCommand none\n")
    units = cfg["systemd"]["units"]

    def unit(name, content):
        units.append(dict(name=name, enabled=True, contents=content))

    def mount(source, target, dependency, options):
        unit(target[1:].replace("/", "-") + ".mount", f"""[Unit]
Description=Strix persistent {target}
Requires={dependency}
After={dependency}
Before=local-fs.target

[Mount]
What={source}
Where={target}
{options}

[Install]
RequiredBy=local-fs.target
""")

    unit("strix-data-check.service", f"""[Unit]
Description=Verify the complete Strix data drive before mounting any partition
DefaultDependencies=no
Wants=systemd-udev-trigger.service
After=local-fs-pre.target var.mount systemd-udev-trigger.service
Before=local-fs.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart={PROGRAM} verify
TimeoutStartSec=50
StandardOutput=journal+console
StandardError=journal+console

[Install]
RequiredBy=local-fs.target
""")
    for _, _, _, uuid, target in LAYOUT:
        mount("/dev/disk/by-uuid/" + uuid, target, "strix-data-check.service",
              "Type=xfs\nOptions=noatime,nodev")
    # Keep definition directories, not daemon configuration, policy or
    # executable hooks from an old distribution. Networks live under qemu/.
    unit("strix-data-prepare.service", f"""[Unit]
Description=Check core ownership and prepare persistent VM definitions
DefaultDependencies=no
RequiresMountsFor=/var/home /var/lib/containers /var/lib/libvirt /var/log
After=var-home.mount var-lib-containers.mount var-lib-libvirt.mount var-log.mount
Before=local-fs.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart={PROGRAM} prepare

[Install]
RequiredBy=local-fs.target
""")
    for directory in ("qemu", "storage"):
        mount("/var/lib/libvirt/etc-libvirt/" + directory, "/etc/libvirt/" + directory,
              "strix-data-prepare.service", "Options=bind")
    # These two small trees are configuration in their final locations.
    # Never walk the virtual disks, container storage or the entire home.
    unit("strix-data-labels.service", """[Unit]
Description=Restore labels for the mounted libvirt definitions
DefaultDependencies=no
RequiresMountsFor=/etc/libvirt/qemu /etc/libvirt/storage
After=etc-libvirt-qemu.mount etc-libvirt-storage.mount
Before=local-fs.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/restorecon -Rx /etc/libvirt/qemu /etc/libvirt/storage

[Install]
RequiredBy=local-fs.target
""")
    for service in ("codex-firstboot", "podman", "virtqemud", "virtnetworkd",
                    "virtnodedevd", "virtstoraged", "virtlogd"):
        req = ("[Unit]\nRequiresMountsFor=/var/home /var/lib/containers /var/lib/libvirt "
               "/var/log /etc/libvirt/qemu /etc/libvirt/storage\n")
        ignition.add(cfg, f"/etc/systemd/system/{service}.service.d/20-strix-data.conf", req.encode())
    ignition.add(cfg, "/etc/systemd/system/sshd.service.d/20-strix-data.conf",
                 b"[Unit]\nAfter=var-home.mount\n")
