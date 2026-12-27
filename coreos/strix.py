#!/usr/bin/env python3
"""Prepare Strix Ignition and optional installation files without selecting any disk."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from ignition import installed, encode, add
from plan import github_key, public_key


def config(key):
    host = installed(key, None, "strix", native=True, strix=True)
    here = Path(__file__).resolve().parent
    for name in ("strix-bond.nm", "strix-port.nm", "strix-dhcp.nm"):
        add(host, "/var/usrlocal/share/strix/" + name, (here / name).read_bytes())
    add(host, "/var/usrlocal/bin/strix-network", (here / "strix-network").read_bytes(), 0o755)
    return host


def check_download(folder):
    """Screen an extracted release. The live installer verifies the signing identity."""
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Select the extracted strix-coreos-metal folder")
    if any(os.path.lexists(folder / name) for name in ("strix.ign", "coreos")):
        raise ValueError("Use a fresh extraction without an existing strix.ign or coreos folder")
    image = folder / "strix.raw.zst"
    sums = folder / "SHA256SUMS"
    bundle = folder / "SHA256SUMS.sigstore.json"
    for path, limit in ((bundle, 1024**2), (sums, 256), (image, 4 * 1024**3)):
        if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit:
            raise ValueError(f"Expected a release file named {path.name}. Use a signed main release.")
    proof = json.loads(bundle.read_bytes())
    if not isinstance(proof, dict) or not proof:
        raise ValueError("Missing signature data")
    digest = hashlib.sha256()
    with image.open("rb") as src:
        for chunk in iter(lambda: src.read(1024**2), b""):
            digest.update(chunk)
    if sums.read_bytes() != f"{digest.hexdigest()}  strix.raw.zst\n".encode():
        raise ValueError("Strix disk checksum mismatch")
    print("Disk checksum matches. The live installer will verify the release signature.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--github", metavar="USER")
    group.add_argument("--public-key", type=Path, metavar="operator.pub")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--output", type=Path, help="Ignition only, defaults to strix.ign")
    target.add_argument("--prepare", type=Path, metavar="DIRECTORY",
                        help="Add Ignition and the installer to an extracted Strix release")
    args = parser.parse_args()
    os.umask(0o077)
    output = args.output or Path("strix.ign")
    if args.prepare:
        check_download(args.prepare)
        output = args.prepare / "strix.ign"
    if args.github is not None:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}", args.github) or args.github.endswith("-") or "--" in args.github:
            parser.error("Invalid GitHub username")
        print(f"Select one administrator key from https://github.com/{args.github}.keys")
        keys = subprocess.check_output(["curl", "--disable", "-fsS", "--proto", "=https",
                                        "--connect-timeout", "10", "--max-time", "30", "--max-filesize", "65536",
                                        "--write-out", "\n%{http_code}", f"https://github.com/{args.github}.keys"],
                                       text=True)
        text, status = keys.rsplit("\n", 1)
        if status != "200":
            parser.error("Cannot retrieve SSH public keys")
        key = github_key(text)
    else:
        if not args.public_key.is_file() or args.public_key.stat().st_size > 8192:
            parser.error("Expected a small public key file")
        key = public_key(args.public_key.read_text())
    data = encode(config(key))
    if args.prepare:
        installer = args.prepare / "coreos" / "strix-install"
        script = Path(__file__).resolve().with_name("strix-install").read_bytes()
        installer.parent.mkdir(mode=0o700)
        with installer.open("xb") as dest:
            dest.write(script)
        installer.chmod(0o700)
    with output.open("xb") as dest:
        dest.write(data)
    print(f"Wrote {output}. No installation target was selected or written.")
    if args.prepare:
        print(f"Keep the entire {args.prepare} folder together for the live USB.")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Cannot prepare Strix. {exc}")
