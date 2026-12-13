#!/usr/bin/env python3
"""Run fixed probes as the VPS operator. Free text goes only to the interactive inbox."""
from pathlib import Path
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time

base = Path.home() / ".codex-box"
incoming, answers = base / "in", base / "out"
checks = {
    "selinux": ["getenforce"],
    "tailscale": ["tailscale", "ip", "-4"],
    "podman": ["podman", "info", "--format", "{{.Host.Security.Rootless}}"],
    "desktop": ["podman", "exec", "fedora-desktop", "pgrep", "-ax", "Hyprland"],
}
job_id = re.compile("[0-9a-f]{32}")


def answer(job, code, data):
    with tempfile.NamedTemporaryFile(dir=answers, delete=False) as tmp:
        tmp.write(f"{code}\n".encode() + data)
    os.replace(tmp.name, answers / job)


def process():
    for path in incoming.iterdir():
        job, _, name = path.name.partition(".")
        if not job_id.fullmatch(job) or name not in checks or (answers / job).exists():
            continue
        # Never parse the request body or use any part of it as a command argument.
        try:
            run = subprocess.run(checks[name], timeout=15, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, check=False)
            code = run.returncode
            if name in ("selinux", "podman") and run.stdout.strip() != {
                "selinux": b"Enforcing", "podman": b"true"
            }[name]:
                code = code or 1
            answer(job, code if code >= 0 else 128 - code, run.stdout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            answer(job, 1, str(exc).encode() + b"\n")
        try:
            path.unlink()
        except OSError:
            pass


def inbox():
    for path in incoming.glob("*.review"):
        if not job_id.fullmatch(path.stem) or (answers / path.stem).exists():
            continue
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as f:
                if stat.S_ISREG(os.fstat(fd).st_mode):
                    print(path.stem, json.dumps(f.read(8192).decode(errors="replace")))
        except OSError:
            continue


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["watch"]:
        while True:
            process()
            time.sleep(2)
    elif args == ["inbox"]:
        inbox()
    elif len(args) == 3 and args[0] == "reply" and job_id.fullmatch(args[1]) and args[2] in ("0", "1"):
        request = incoming / (args[1] + ".review")
        if not request.is_file() or request.is_symlink() or (answers / args[1]).exists():
            sys.exit("No pending request with that ID")
        answer(args[1], int(args[2]), sys.stdin.buffer.read())
        request.unlink(missing_ok=True)
    else:
        sys.exit("Usage: codex-box inbox | codex-box reply ID 0|1 < output.txt")
