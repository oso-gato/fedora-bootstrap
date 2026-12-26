#!/usr/bin/env python3
"""Render per-machine Ignition only. No installer, disk selection or embedded login secret."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

from ignition import installed, encode
from plan import github_key, public_key


def config(key):
    return installed(key, None, "noir", native=True, noir=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--github", metavar="USER")
    group.add_argument("--public-key", type=Path, metavar="operator.pub")
    parser.add_argument("--output", type=Path, default=Path("noir.ign"))
    args = parser.parse_args()
    os.umask(0o077)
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
    with args.output.open("xb") as target:
        target.write(data)
    print(f"Wrote {args.output}. No disk was selected or changed.")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Cannot prepare Noir. {exc}")
