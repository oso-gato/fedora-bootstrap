#!/usr/bin/env python3
"""VPS user service. Only the catalog below can invoke operations on the host."""
from pathlib import Path
import fcntl
import hashlib
import ipaddress
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import threading
import time

base = Path.home() / ".codex-box"
incoming, claimed, answers = (base / name for name in ("in", "claimed", "out"))
expected = {
    "selinux": "Enforcing",
    "tailscale": "a Tailscale IPv4 address",
    "podman": "true",
    "desktop": "running CPU desktop passes its installed desktop-check",
    "review": "operator review",
}
identifier = re.compile("[0-9a-f]{32}")
digest = re.compile("(?:sha256:)?([0-9a-f]{64})")


def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def request(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError
        raw = stream.read(8193)
    if len(raw) > 8192:
        raise ValueError
    q = json.loads(raw)
    if not (isinstance(q, dict) and set(q) == {
        "v", "id", "job", "attempt", "commit", "artifact", "check", "reason", "target"
    } and all(isinstance(v, str) for k, v in q.items() if k not in ("v", "attempt"))
            and type(q["v"]) is int and q["v"] == 1 and q["id"] == path.name
            and type(q["attempt"]) is int and q["target"] == "fedora-vps"
            and q["check"] in expected and len(q["reason"]) <= 2048):
        raise ValueError
    if q["job"]:
        if not (re.fullmatch("[A-Za-z0-9][A-Za-z0-9._-]{0,63}", q["job"])
                and 1 <= q["attempt"] <= 999999 and q["reason"].strip()
                and re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", q["commit"])
                and (digest.fullmatch(q["artifact"]) if q["check"] == "desktop"
                     else q["artifact"] == "")):
            raise ValueError
    elif q["attempt"] or q["commit"] or q["artifact"]:
        raise ValueError
    return q, raw


def command(*args, timeout=15):
    # Stop oversized output at the pipe, including output from the desktop.
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as proc:
        try:
            data = subprocess.check_output(["head", "-c", "4097"], stdin=proc.stdout, timeout=timeout)
            if len(data) > 4096:
                raise ValueError("Observation exceeds 4096 bytes")
            if proc.wait(timeout=5):
                raise subprocess.CalledProcessError(proc.returncode, args, data)
            return data.decode(errors="replace").strip()
        finally:
            if proc.poll() is None:
                proc.kill()


def probe(q):
    name = q["check"]
    if name == "desktop":
        # Pin the container instance as well as the tested image across replacements.
        identity = command("podman", "container", "inspect", "--format",
                           "{{.ID}} {{.Image}}", "fedora-desktop")
        container, image = identity.split()
        observed = digest.fullmatch(image)
        if not re.fullmatch("[0-9a-f]{64}", container) or not observed:
            raise ValueError
        if q["artifact"] and observed[1] != digest.fullmatch(q["artifact"])[1]:
            return "blocked", "Deployed desktop image differs: " + image
        detail = command("podman", "exec", container, "/usr/local/bin/desktop-check", timeout=90)
        return ("pass" if detail else "fail"), image + " " + detail
    if name == "tailscale":
        detail = command("tailscale", "ip", "-4")
        ok = ipaddress.IPv4Address(detail) in ipaddress.IPv4Network("100.64.0.0/10")
    else:
        detail = (command("getenforce") if name == "selinux" else
                  command("podman", "info", "--format", "{{.Host.Security.Rootless}}"))
        ok = detail == expected[name]
    return ("pass" if ok else "fail"), detail


def answer(path, q, raw, status, detail, started):
    result = dict(request=q, sha256=hashlib.sha256(raw).hexdigest(), status=status,
                  expected=expected[q["check"]], observed=detail, started=started,
                  finished=int(time.time()))
    save(answers / path.name, json.dumps(result).encode())
    if not q["job"]:
        path.unlink(missing_ok=True)


def process():
    for path in incoming.iterdir():
        if not identifier.fullmatch(path.name):
            continue
        try:
            dest = claimed / path.name
            if not dest.exists() and not (answers / path.name).exists():
                _, raw = request(path)
                save(dest, raw)
            path.unlink()
        except (OSError, ValueError, RecursionError):
            continue
    for path in claimed.iterdir():
        if not identifier.fullmatch(path.name) or (answers / path.name).exists():
            continue
        q, raw = request(path)
        if q["check"] == "review":
            continue
        started = int(time.time())
        try:
            status, detail = probe(q)
        except subprocess.CalledProcessError as exc:
            status = "blocked" if exc.returncode in (125, 126, 127) else "fail"
            detail = f"{exc.cmd[0]} exited {exc.returncode}: " + exc.stdout[:4096].decode(errors="replace")
        except subprocess.TimeoutExpired:
            status, detail = "blocked", q["check"] + " timed out"
        except (OSError, ValueError) as exc:
            status, detail = "blocked", str(exc)
        answer(path, q, raw, status, detail, started)


def deliver():
    # Keep scanning for checks while Dev works, including follow-up requests.
    while True:
        for path in claimed.iterdir():
            if not identifier.fullmatch(path.name) or not (answers / path.name).exists():
                continue
            try:
                q, _ = request(path)
                if q["job"]:
                    target = command("podman", "container", "inspect", "--format",
                                     '{{.State.Running}} {{ index .Config.Labels "io.codex-box.dev" }}',
                                     "fedora-dev")
                    if target != "true nested-v1":
                        continue
                    command("podman", "exec", "--user=dev", "-e", "CODEX_BOX_ROLE=dev",
                            "--workdir=/home/dev/work", "fedora-dev", "/usr/local/bin/host-check",
                            "continue", path.name, timeout=1900)
                path.unlink(missing_ok=True)
            except (OSError, ValueError, subprocess.SubprocessError):
                continue  # Dev unavailable. The claim survives service and container restarts.
        time.sleep(5)


def main(args):
    claimed.mkdir(mode=0o700, exist_ok=True)
    if args == ["watch"]:
        with (base / "watch.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            worker = threading.Thread(target=deliver, daemon=True)
            worker.start()
            while worker.is_alive():
                process()
                time.sleep(2)
            sys.exit("Delivery worker stopped")
    elif args == ["inbox"]:
        for path in claimed.iterdir():
            if identifier.fullmatch(path.name) and not (answers / path.name).exists():
                q, _ = request(path)
                if q["check"] == "review":
                    print(path.name, json.dumps(q))
    elif len(args) == 3 and args[0] == "reply" and identifier.fullmatch(args[1]) and args[2] in ("0", "1"):
        path = claimed / args[1]
        detail = sys.stdin.buffer.read(4096).decode(errors="replace")
        with (base / "reply.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not path.exists() or (answers / path.name).exists() or not detail.strip():
                sys.exit("Need a pending review and nonempty observations")
            q, raw = request(path)
            if q["check"] != "review":
                sys.exit("Not an operator review")
            answer(path, q, raw, ("pass", "fail")[int(args[2])], detail, int(time.time()))
    else:
        sys.exit("Usage: codex-box inbox | codex-box reply ID 0|1 < output.txt")


if __name__ == "__main__":
    main(sys.argv[1:])
