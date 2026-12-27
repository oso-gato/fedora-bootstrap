#!/usr/bin/env python3
"""Prepare one personal Strix USB image on macOS or Linux. The optional --flash prompt is for Mac USB sticks only."""
import argparse
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from zipfile import ZipFile, BadZipFile

import ignition
import strix
import strix_data
from plan import github_key, key_details, public_key, require

HERE = Path(__file__).resolve().parent
REPO = "oso-gato/fedora-bootstrap"
WORKFLOW = f"https://github.com/{REPO}/.github/workflows/images.yml@refs/heads/main"
ARTIFACT = "strix-coreos-usb"
FILES = {"USB.json": 4096, "USB.sigstore.json": 2**20, "strix-usb.iso": 6 * 2**30}
HEX = r"[0-9a-f]{64}"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(2**20), b""):
            result.update(block)
    return result.hexdigest()


def drive_id(serial):
    return sha(b"strix-nvme-v1\0" + serial.encode("ascii"))


def drives(text):
    """Read only the documented system and protected drive roles. Never guess by enumeration."""
    records = [l for l in text.splitlines() if l.lower().startswith("- storage:")]
    require(len(records) == 1, "Expected one Strix storage record.")
    line = records[0]
    # Failure to parse a changed inventory is safer than selecting the first drive.
    pattern = (r"- storage: system 2 TB WD_BLACK SN850X, serial `([A-Za-z0-9_.-]{6,20})`"
               r"(?: \([^()\n]*\))?; data 4 TB WD_BLACK SN850X, serial `([A-Za-z0-9_.-]{6,20})`"
               r"(?: \([^()\n]*\))?")
    pair = re.fullmatch(pattern, line.strip())
    require(pair is not None and pair[1] != pair[2], "Review the Strix system and data disk inventory.")
    return {"system": drive_id(pair[1]), "data": drive_id(pair[2])}


def inventory(text, bonded):
    """Allow only the two interface names from a recorded, opt-in LACP setup."""
    disks = drives(text)
    if not bonded:
        return disks, ()
    lines = [l for l in text.splitlines() if l.lower().startswith("- network (wired):")]
    require(len(lines) == 1 and "802.3ad LACP" in lines[0] and "layer3+4" in lines[0],
            "Expected an explicit 802.3ad LACP record for Strix.")
    name = r"(enp[0-9]{1,4}s[0-9]{1,3}(?:f[0-9])?)"
    pair = re.search(r"interfaces \x60" + name + r"\x60/\x60" + name + r"\x60, bonded as \x60bond0\x60", lines[0])
    require(pair and pair[1] != pair[2], "Expected two distinct physical ports on bond0.")
    return disks, pair.groups()


def provision_bond(cfg, ports):
    if not ports:
        return
    root = "/etc/NetworkManager/system-connections/"
    settings = ("[connection]\nid=strix-bond\ntype=bond\ninterface-name=bond0\nautoconnect=true\n"
                "autoconnect-ports=1\n[bond]\nmode=802.3ad\nmiimon=100\nlacp_rate=fast\n"
                "xmit_hash_policy=layer3+4\n[ipv4]\nmethod=auto\n[ipv6]\nmethod=auto\n")
    ignition.add(cfg, root + "strix-bond.nmconnection", settings.encode(), 0o600)
    for name in ports:
        port = (f"[connection]\nid=strix-{name}\ntype=ethernet\ninterface-name={name}\n"
                "controller=bond0\nport-type=bond\nautoconnect=true\nautoconnect-priority=100\n")
        ignition.add(cfg, root + f"strix-{name}.nmconnection", port.encode(), 0o600)


def api(path, raw=False, dest=None):
    cmd = ["gh", "api", "--hostname", "github.com", "repos/" + path]
    if raw:
        cmd += ["-H", "Accept: application/vnd.github.raw+json"]
    env = {k: v for k, v in os.environ.items() if k != "GH_DEBUG"}
    p = subprocess.run(cmd, stdout=dest or subprocess.PIPE, env=env, check=True,
                       timeout=1800 if dest else 60, stdin=subprocess.DEVNULL)
    if dest:
        return
    require(len(p.stdout) <= 2**21, "Unexpected repository response size.")
    return p.stdout.decode() if raw else json.loads(p.stdout)


def operator(args, *, check=False):
    if args.record:
        require(args.public_key is not None, "A local inventory needs --public-key.")
        record, ports = inventory(args.record.read_text(), args.lacp)
        if check:
            key_details(args.public_key.read_text())
            print("Local inventory and public key parsed. GitHub was not checked.")
            return record, None, ports
        return record, public_key(args.public_key.read_text()), ports
    repo = args.inventory
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}", repo),
            "Use OWNER/REPOSITORY for the private inventory.")
    user = repo.split("/")[0]
    meta = api(repo)
    require(meta.get("private") is True and meta.get("full_name") == repo,
            "Expected the exact private inventory repository.")
    revision = api(repo + "/git/ref/heads/" + meta["default_branch"])["object"]["sha"]
    require(re.fullmatch("[0-9a-f]{40}", revision), "Invalid inventory revision.")
    def read(path):
        return api(f"{repo}/contents/{path}?ref={revision}", raw=True)
    record, ports = inventory(read("environments/strix.md"), args.lacp)
    # Only public declarations. Never read the credential vault, clone it, or pass a token to the ISO.
    saved = {key_details(l)[0] for l in read(f"identity/{user}.keys").splitlines()
             if l.strip() and not l.lstrip().startswith("#")}
    current = subprocess.check_output(
        ["curl", "--disable", "-fsS", "--proto", "=https", "--connect-timeout", "10", "--max-time", "30",
         "--max-filesize", "65536", f"https://github.com/{user}.keys"], text=True)
    valid = sorted(saved.intersection(key_details(l)[0] for l in current.splitlines() if l.strip()))
    require(valid, "No current GitHub key matches the private public-key record.")
    if check:
        if args.public_key:
            require(key_details(args.public_key.read_text())[0] in valid,
                    "The operator key must be registered in both sources.")
            print("The supplied public key is registered in both sources.")
        print(f"Eligible public keys in both the private record and GitHub: {len(valid)}")
        return record, None, ports
    if args.public_key:
        selected = public_key(args.public_key.read_text())
        require(selected in valid, "The operator key must be registered in both sources.")
    else:
        selected = github_key("\n".join(valid))
    return record, selected, ports


def live_config(key, disks, raw_hash, ports=(), *, reuse_data=False):
    """Use the same wired network on the live USB and installed host."""
    host = strix.config(key)
    provision_bond(host, ports)
    if reuse_data:
        strix_data.reuse(host, disks["data"], key)
    dest = ignition.encode(host)
    live = ignition.config(key)
    provision_bond(live, ports)
    if reuse_data:
        strix_data.guard(live, disks["data"])
    ignition.add(live, "/etc/hostname", b"strix-installer\n")
    ignition.add(live, "/etc/strix-usb/strix.ign", dest, 0o600)
    ignition.add(live, "/etc/strix-usb/plan.json",
                 ignition.encode({**disks, "raw": raw_hash, "ignition": sha(dest)}), 0o600)
    ignition.add(live, "/var/usrlocal/bin/strix-install", (HERE / "strix-install").read_bytes(), 0o755)
    ignition.add(live, "/etc/profile.d/91-strix-installer.sh", (HERE / "strix-live.sh").read_bytes())
    live["systemd"]["units"] += [
        # Reserve only the live installer's tty1. Fedora 45 introduced
        # kmsconvt, which would otherwise hang up the pending confirmation.
        {"name": "getty@tty1.service", "mask": True},
        {"name": "kmsconvt@tty1.service", "mask": True},
        {"name": "autovt@tty1.service", "mask": True},
        {"name": "strix-installer.service", "enabled": True,
         "contents": (HERE / "strix-installer.service").read_text()}]
    return ignition.encode(live)


def setup_hash():
    # Bind the workstation's generator, installer and the nested host payload to the tested release.
    return sha(b"".join(live_config("public-key-placeholder", {"system": "a"*64, "data": "b"*64},
                                   "raw-placeholder", ports, reuse_data=reuse)
                        for ports in ((), ("enp1s0", "enp2s0")) for reuse in (False, True)))


def cpio(data):
    """CoreOS Installer's documented ISO embed format. No mount or privileged writer."""
    result = bytearray()
    for n, (name, body) in enumerate(((b"config.ign\0", data), (b"TRAILER!!!\0", b"")), 1):
        header = (n, 0o100600 if n == 1 else 0, 0, 0, 1, 0, len(body), 0, 0, 0, 0, len(name), 0)
        result.extend(("070701" + "".join(f"{x:08x}" for x in header)).encode())
        result.extend(name)
        result.extend(b"\0" * (-len(result) % 4))
        result.extend(body)
        result.extend(b"\0" * (-len(result) % 4))
    result.extend(b"\0" * (-len(result) % 512))
    return lzma.compress(bytes(result), format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC32, preset=6)


def get_release(tmp):
    artifacts = api(f"{REPO}/actions/artifacts?name={ARTIFACT}&per_page=100")["artifacts"]
    choices = [a for a in artifacts if a["name"] == ARTIFACT and not a["expired"]
               and (a.get("workflow_run") or {}).get("head_branch") == "main"]
    require(choices, "No signed Strix USB release on main. A test image cannot be used.")
    item = max(choices, key=lambda a: a["id"])
    run_id = item["workflow_run"]["id"]
    require(type(run_id) is int and run_id > 0, "Expected a release run ID.")
    run = api(f"{REPO}/actions/runs/{run_id}")
    require(run["id"] == run_id and run["head_branch"] == "main" and run["path"] == ".github/workflows/images.yml"
            and run["status"] == "completed" and run["conclusion"] in ("success", "failure")
            and run["event"] in ("push", "workflow_dispatch", "schedule")
            and run["head_repository"]["full_name"] == REPO and run["head_sha"] == item["workflow_run"]["head_sha"],
            "Wait for the main release workflow to finish.")
    # The profiles publish independently. A failed VPS rehearsal must not
    # strand a verified Strix release. A failed Strix job is always fatal.
    jobs = api(f"{REPO}/actions/runs/{run_id}/jobs?filter=latest&per_page=100")["jobs"]
    published = [job for job in jobs if job["name"] == "release (strix)"]
    require(len(published) == 1 and published[0]["run_id"] == run_id
            and published[0]["head_sha"] == run["head_sha"] and published[0]["status"] == "completed"
            and published[0]["conclusion"] == "success", "Expected a successful Strix release job.")
    require(0 < item["size_in_bytes"] < 7 * 2**30 and re.fullmatch("sha256:" + HEX, item.get("digest") or ""),
            "Expected a checksummed USB archive.")
    archive = tmp / "download.zip"
    print("Downloading the signed Strix media for", run["head_sha"][:12], flush=True)
    with archive.open("xb") as out:
        api(f"{REPO}/actions/artifacts/{item['id']}/zip", dest=out)
    require(item["digest"] == "sha256:" + digest(archive), "USB archive checksum mismatch.")
    with ZipFile(archive) as z:
        require(sorted(z.namelist()) == sorted(FILES), "Unexpected USB archive entries.")
        for entry in z.infolist():
            require(0 < entry.file_size <= FILES[entry.filename], "Invalid USB member size.")
            with z.open(entry) as src, (tmp / entry.filename).open("xb") as out:
                shutil.copyfileobj(src, out, 2**20)
    archive.unlink()
    return run["head_sha"]


def verified(folder, revision=None):
    require(folder.is_dir() and not folder.is_symlink(), "Use the extracted Strix USB release.")
    for name, limit in FILES.items():
        p = folder / name
        require(not p.is_symlink() and p.is_file() and 0 < p.stat().st_size <= limit,
                "Missing or invalid signed release file " + name)
    proof = folder / "USB.json"
    subprocess.run(["cosign", "verify-blob", "--bundle", str(folder / "USB.sigstore.json"),
                    "--certificate-identity", WORKFLOW,
                    "--certificate-oidc-issuer", "https://token.actions.githubusercontent.com",
                    str(proof)], timeout=120, check=True, stdin=subprocess.DEVNULL)
    manifest = json.loads(proof.read_bytes())
    require(manifest.get("format") == "strix-usb-v1" and manifest.get("profile") == "strix"
            and re.fullmatch("[0-9a-f]{40}", manifest["revision"])
            and (revision is None or revision == manifest["revision"])
            and re.fullmatch("sha256:" + HEX, manifest["image"])
            and all(re.fullmatch(HEX, manifest[k]) for k in ("raw", "iso", "setup")),
            "Invalid Strix USB release identity.")
    require(manifest["setup"] == setup_hash(),
            "Use the matching Bootstrap checkout at " + manifest["revision"])
    return manifest


def render(source, target, manifest, ignition_bytes):
    # Hash the private copy, then modify only the signed, blank Ignition extent.
    with source.open("rb") as src, target.open("xb") as dst:
        shutil.copyfileobj(src, dst, 2**20)
    require(digest(target) == manifest["iso"], "USB image checksum mismatch.")
    start, size = manifest["offset"], manifest["length"]
    blob = cpio(ignition_bytes)
    require(type(start) is int and type(size) is int and start >= 32768 and start % 2048 == 0 and
            len(blob) <= size <= 2**20 and start + size <= target.stat().st_size,
            "Invalid or insufficient embedded Ignition area.")
    with target.open("r+b") as img:
        img.seek(start)
        require(img.read(size) == bytes(size), "The USB image was already customized.")
        img.seek(start)
        img.write(blob)
        img.flush()
        os.fsync(img.fileno())
        img.seek(start)
        require(img.read(size) == blob.ljust(size, b"\0"), "Ignition readback failed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--inventory", metavar="OWNER/PRIVATE_REPOSITORY", help="Read only the Strix record and the public SSH list")
    src.add_argument("--record", type=Path, help="Trusted local Strix inventory record, requires --public-key")
    parser.add_argument("--public-key", type=Path, help="Use this OpenSSH public key instead of selecting by fingerprint")
    parser.add_argument("--lacp", action="store_true", help="Use the two recorded wired ports with an already configured LACP switch")
    parser.add_argument("--reuse-data", action="store_true",
                        help="Trust and remount the previous four Strix XFS volumes after checking their identities. Never format them.")
    parser.add_argument("--release", type=Path, help="Use this extracted signed USB release instead of downloading")
    parser.add_argument("--output", type=Path, help="New ISO path, defaults to ~/Downloads/strix.iso")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="Check inventory and public keys only, without downloading media or accessing devices")
    action.add_argument("--flash", action="store_true", help="macOS only, offer to write and verify one removable stick")
    args = parser.parse_args()
    if args.flash and sys.platform != "darwin":
        parser.error("--flash requires macOS. Omit it to create a USB image on Linux.")
    if args.check and (args.output or args.release):
        parser.error("--check only reads inventory and public keys. Omit --release and --output.")
    os.umask(0o077)
    if args.public_key:
        require(args.public_key.is_file() and args.public_key.stat().st_size <= 8192,
                "Use one small OpenSSH public key file.")
    if args.record:
        require(args.record.is_file() and args.record.stat().st_size <= 65536, "Expected a small inventory record.")
    if args.check:
        _, _, ports = operator(args, check=True)
        print("Distinct 2 TB system and 4 TB data records found.")
        print("Wired setup:", "two recorded LACP ports" if ports else "DHCP")
        if args.reuse_data:
            print("Reuse requested. The live USB must verify all four existing Strix partitions before installation.")
        print("Inventory only. No hardware inspected, image downloaded or media written.")
        return
    target = (args.output or Path.home() / "Downloads/strix.iso").absolute()
    sums = target.with_suffix(".iso.sha256")
    require(target.suffix == ".iso" and re.fullmatch(r"[A-Za-z0-9_.-]+\.iso", target.name)
            and target.parent.is_dir() and not os.path.lexists(target) and not os.path.lexists(sums),
            "Use a new .iso filename in an existing directory.")
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".strix-") as work:
        tmp = Path(work)
        revision = None if args.release else get_release(tmp)
        folder = args.release.absolute() if args.release else tmp
        manifest = verified(folder, revision)
        disks, key, ports = operator(args)
        if args.reuse_data:
            print("Reuse selected. Trust the previous home, containers and VM definitions, including any automatic startup.")
        data = live_config(key, disks, manifest["raw"], ports, reuse_data=args.reuse_data)
        image = tmp / "personal.iso"
        render(folder / "strix-usb.iso", image, manifest, data)
        require(stat.S_IMODE(image.stat().st_mode) == 0o600, "Use a private filesystem for the ISO.")
        checksum = digest(image)
        (tmp / "sum").write_text(f"{checksum}  {target.name}\n")
        os.link(image, target)
        try:
            os.link(tmp / "sum", sums)
        except OSError:
            target.unlink()
            raise
    print("Verified Strix", manifest["image"])
    print("Personal USB image:", target)
    print("SHA256:", checksum)
    if args.flash:
        import usb_macos
        usb_macos.write(target, checksum)
    else:
        print("Write as a raw disk image. Boot the USB once. Verify the system drive serial at the erase prompt.")


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, EOFError, KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"Cannot prepare Strix USB. {exc}")
