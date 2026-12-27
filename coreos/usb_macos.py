"""Optional guided write of the just-verified Strix ISO to a removable Mac USB stick."""
import hashlib
import os
import plistlib
import re
import stat
import subprocess
import sys

from plan import require

DISKUTIL = "/usr/sbin/diskutil"
SUDO = "/usr/bin/sudo"
DD = "/bin/dd"


def disk_info(*args):
    data = subprocess.check_output([DISKUTIL, *args], stdin=subprocess.DEVNULL, timeout=30)
    return plistlib.loads(data)


def identity(info, device, minimum):
    """Exclude internal drives, partitions, virtual media and USB hard disks."""
    size = info.get("TotalSize")
    if not (re.fullmatch(r"disk[1-9][0-9]*", device) and info.get("DeviceIdentifier") == device
            and info.get("DeviceNode") == "/dev/" + device and info.get("WholeDisk") is True
            and info.get("Internal") is False and info.get("BusProtocol") == "USB"
            and info.get("Ejectable") is True and info.get("RemovableMedia", info.get("Removable")) is True
            and info.get("WritableMedia", info.get("Writable")) is True
            and info.get("DeviceBlockSize") == 512 and type(size) is int
            and minimum <= size <= 128 * 2**30 and info.get("DeviceTreePath") and info.get("MediaName")):
        return None
    return device, size, info["DeviceTreePath"], info["MediaName"]


def stick(minimum):
    listing = disk_info("list", "-plist", "external", "physical")
    candidates = []
    for dev in listing["WholeDisks"]:
        if not re.fullmatch(r"disk[1-9][0-9]*",dev):
            continue
        candidate = identity(disk_info("info", "-plist", "/dev/" + dev), dev, minimum)
        if candidate:
            candidates.append(candidate)
    require(len(candidates)==1, "Connect exactly one expendable removable USB stick, up to 128 GiB.")
    return candidates[0]


def readback(raw, size):
    block = 4 * 2**20
    while size % block:
        block //= 2
    require(block >= 512, "Unaligned USB image.")
    checksum = hashlib.sha256()
    count = 0
    cmd = [SUDO, "-n", DD, "if=" + raw, f"bs={block}", f"count={size // block}"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL) as proc:
        for chunk in iter(lambda: proc.stdout.read(2**20), b""):
            count += len(chunk)
            checksum.update(chunk)
        require(proc.wait() == 0 and count == size, "Incomplete readback. Do not boot this USB.")
    return checksum.hexdigest()


def write(image, expected):
    require(sys.platform == "darwin" and os.geteuid() != 0, "Use --flash as a regular user on macOS.")
    with os.fdopen(os.open(image, os.O_RDONLY | os.O_NOFOLLOW), "rb") as src:
        info = os.fstat(src.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_size > 0 and info.st_size % 2048 == 0,
                "Expected a complete USB ISO.")
        size = info.st_size
        verified = hashlib.sha256()
        for block in iter(lambda: src.read(2**20), b""):
            verified.update(block)
        require(verified.hexdigest() == expected, "ISO changed. No USB written.")
        src.seek(0)
        chosen = stick(size)
        device, capacity, _, model = chosen
        raw = "/dev/r" + device
        print(f"Erase the entire external USB stick {device}, {ascii(model)}, {capacity:,} bytes.")
        print("All partitions on that stick will be lost. Disconnect other external drives first.")
        answer = input(f"Type ERASE USB {device} to write the stick, or Enter to keep the ISO only: ")
        if not answer:
            print("No USB written.")
            return
        require(answer == "ERASE USB " + device, "Cancelled before writing.")
        subprocess.run([SUDO, "-v"], check=True)
        require(stick(size) == chosen, "USB changed before unmount.")
        subprocess.run([DISKUTIL, "unmountDisk", "/dev/" + device], check=True)
        require(stick(size) == chosen and stat.S_ISCHR(os.stat(raw, follow_symlinks=False).st_mode),
                "USB changed after unmount.")
        # Hash the same stream sent to dd. Never offer a disk path override or invoke a shell.
        checksum = hashlib.sha256()
        with subprocess.Popen([SUDO, "-n", DD, "of=" + raw, "bs=4m"], stdin=subprocess.PIPE) as proc:
            remaining = size
            while remaining:
                data = src.read(min(remaining, 2**20))
                require(data, "Image shortened during write. Do not boot the stick.")
                proc.stdin.write(data)
                checksum.update(data)
                remaining -= len(data)
            proc.stdin.close()
            require(proc.wait() == 0 and checksum.hexdigest() == expected,
                    "Image changed or USB write failed. Do not boot it.")
        os.sync()
        subprocess.run([DISKUTIL, "unmountDisk", "/dev/" + device], check=True)
        require(stick(size) == chosen and readback(raw, size) == expected,
                "The USB readback differs from the verified image. Do not boot it.")
        subprocess.run([DISKUTIL, "eject", "/dev/" + device], check=True)
        print("USB written, read back, verified and ejected.")
