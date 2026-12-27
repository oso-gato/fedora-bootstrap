#!/usr/bin/env python3
"""VPS user service. Only the catalog below can invoke operations on the host."""
from contextlib import contextmanager
from pathlib import Path
import fcntl
import hashlib
import ipaddress
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
import time

base = Path.home() / ".codex-box"
incoming, claimed, answers = (base / name for name in ("in", "claimed", "out"))
replies = base / "review-replies"
agent = Path(sys.argv[0]).name == "host-review"
expected = {
    "selinux": "Enforcing",
    "tailscale": "a Tailscale IPv4 address",
    "podman": "true",
    "desktop": "running CPU desktop passes its installed desktop-check",
    "review": "operator review",
}
identifier = re.compile("[0-9a-f]{32}")
thread_id = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")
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


def regular(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError
    return raw


def request(path):
    raw = regular(path, 8192)
    q = json.loads(raw)
    fields = {"v", "id", "job", "attempt", "commit", "artifact", "check", "reason", "target"}
    if isinstance(q, dict) and q.get("v") == 2:
        fields.update(("acceptance", "next", "reference"))
    if not (isinstance(q, dict) and set(q) == fields and all(isinstance(v, str) for k, v in q.items() if k not in ("v", "attempt"))
            and type(q["v"]) is int and q["v"] in (1, 2) and q["id"] == path.name
            and type(q["attempt"]) is int and q["target"] == "fedora-vps"
            and q["check"] in expected and len(q["reason"]) <= 2048
            and all(len(q.get(k, "")) <= 1024 for k in ("acceptance", "next", "reference"))
            and (q["check"] != "review" or q["reason"].strip())):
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
        inspect = ("podman", "container", "inspect", "--format",
                   "{{.ID}} {{.Image}}", "fedora-desktop")
        identity = command(*inspect)
        container, image = identity.split()
        observed = digest.fullmatch(image)
        if not re.fullmatch("[0-9a-f]{64}", container) or not observed:
            raise ValueError
        if q["artifact"] and observed[1] != digest.fullmatch(q["artifact"])[1]:
            return "blocked", "Deployed desktop image differs: " + image
        detail = command("podman", "exec", container, "/usr/local/bin/desktop-check", timeout=90)
        if command(*inspect) != identity:
            return "blocked", "Desktop was replaced during validation: " + identity
        return ("pass" if detail else "fail"), identity + " " + detail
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
                  expected=(q.get("acceptance") or "operator review") if q["check"] == "review"
                  else expected[q["check"]], observed=detail, started=started,
                  finished=int(time.time()))
    save(answers / path.name, json.dumps(result).encode())
    if not q["job"]:
        stage(path, "answered")
        path.unlink(missing_ok=True)


def stage(path, phase, **data):
    # A read-only receipt for Dev. It never authorizes an action.
    location = answers / (path.name + ".state")
    if location.exists() and json.loads(location.read_bytes())["phase"] == phase:
        return
    save(location, json.dumps(dict(phase=phase, updated=int(time.time()), **data)).encode())


def claim():
    changed = False
    for path in incoming.iterdir():
        if not identifier.fullmatch(path.name):
            continue
        try:
            dest = claimed / path.name
            if not dest.exists() and not (answers / path.name).exists():
                _, raw = request(path)
                save(dest, raw)
                changed = True
                stage(dest, "received")
            path.unlink()
        except (OSError, ValueError, RecursionError):
            continue
    return changed


@contextmanager
def review_lock():
    # Staging, publishing from the operator shell and supersession must
    # agree on the first reply, including while the service is stopped.
    folder = os.open(replies, os.O_DIRECTORY)
    try:
        fcntl.flock(folder, fcntl.LOCK_EX)
        yield
    finally:
        os.close(folder)


def publish_review(path, status=None, detail=None):
    with review_lock():
        if not path.exists() or (answers / path.name).exists():
            raise ValueError("Review already answered or absent")
        q, raw = request(path)
        pending = replies / path.name
        if status is None:
            original, status, detail = regular(pending, 4169).decode().split("\n", 2)
            if hashlib.sha256(raw).hexdigest() != original:
                raise ValueError("Review no longer matches the original request")
        elif pending.exists():
            raise ValueError("Review already submitted")
        if q["check"] != "review" or status not in ("pass", "fail", "blocked"):
            raise ValueError("Need a pending review and a valid outcome")
        if not detail.strip() or len(detail.encode()) > 4096:
            raise ValueError("Need nonempty observations of at most 4096 bytes")
        answer(path, q, raw, status, detail, int(path.stat().st_mtime))
        pending.unlink(missing_ok=True)


def retire_superseded():
    # Only open claims matter. A new Dev attempt retires outstanding
    # reviews for that job without disturbing another project's inbox.
    latest, reviews = {}, {}
    for path in claimed.iterdir():
        if not identifier.fullmatch(path.name):
            continue
        try:
            q, raw = request(path)
        except (OSError, ValueError, RecursionError):
            continue
        if q["job"]:
            latest[q["job"]] = max(latest.get(q["job"], 0), q["attempt"])
            if q["check"] == "review":
                reviews[path] = (q, raw)
    for path, (q, raw) in reviews.items():
        attempt = latest[q["job"]]
        if attempt <= q["attempt"]:
            continue
        with review_lock():
            if not path.exists() or (answers / path.name).exists() or (replies / path.name).exists():
                continue
            answer(path, q, raw, "blocked", f"Superseded by attempt {attempt}", int(path.stat().st_mtime))
            stage(path, "superseded")
            path.unlink()


def review(path):
    # The review session can write a candidate answer and build scratch.
    # Only this host service publishes staged evidence to Dev.
    pending = replies / path.name
    if pending.exists():
        publish_review(path)
        return
    # Only a fixed ID reaches Codex. Request prose never becomes a command.
    registry = base / "sessions/reviews.json"
    if not registry.exists():
        stage(path, "inbox")
        return
    saved = json.loads(registry.read_bytes())
    tid = saved.get("id") if isinstance(saved, dict) else None
    if not isinstance(tid, str) or not thread_id.fullmatch(tid):
        raise ValueError("Invalid host review conversation")
    # A normal reconnect restores the same UUID. A replacement reviewer
    # needs the outstanding work. Keep the host's UUID out of Dev's files.
    reviewer = hashlib.sha256((path.name + tid).encode()).hexdigest()
    state = answers / (path.name + ".state")
    last = json.loads(state.read_bytes()) if state.exists() else {}
    if last.get("phase") == "review-notified" and last.get("reviewer") == reviewer:
        return
    stage(path, "notifying-reviewer")
    receipt = command("codex-box", "review-notice", path.name, timeout=120)
    if receipt.splitlines()[-1:] != [f"queued {tid} review-{path.name}"]:
        raise ValueError("Missing review queue receipt")
    if not (answers / path.name).exists():
        stage(path, "review-notified", reviewer=reviewer)


def deliver(path):
    # Replacement of the outer Dev engine holds the matching exclusive
    # lease. If busy, leave the durable claim for the next delivery retry.
    with (base / "dev-launch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return deliver_to_dev(path)


def deliver_to_dev(path):
    # Pin Dev by container ID across inspection and exec. A stopped or
    # replaced container leaves the claim available for the next attempt.
    target = command("podman", "container", "inspect", "--format",
                     '{{.ID}} {{.State.Running}} {{ index .Config.Labels "io.codex-box.dev" }}',
                     "fedora-dev")
    match = re.fullmatch("([0-9a-f]{64}) true nested-v2", target)
    if not match:
        raise ValueError("Dev unavailable")
    result = command("podman", "exec", "--user=dev", "-e", "CODEX_BOX_ROLE=dev",
                     "--workdir=/home/dev/work", match[1], "/usr/local/bin/host-check",
                     "continue", path.name, timeout=180)
    if result not in ("queued", "superseded", "changed-checkout", "no-checkpoint",
                      "already-completed", "legacy-review"):
        raise ValueError("Missing Dev acknowledgement")
    stage(path, result)
    path.unlink(missing_ok=True)


def handle(path, deliveries):
    q, raw = request(path)
    if not (answers / path.name).exists():
        if q["check"] == "review":
            review(path)
            return
        stage(path, "testing")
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
    if q["job"]:
        stage(path, "returning")
        return deliveries.submit(deliver, path)
    elif path.exists():
        stage(path, "answered")
        path.unlink(missing_ok=True)


def watch():
    # A slow or stopped Dev must not occupy the host's probe workers.
    # Track one task per path through observation and acknowledgement.
    active, retry = {}, {}
    startup = True
    with ThreadPoolExecutor(max_workers=4) as workers, ThreadPoolExecutor(max_workers=4) as deliveries:
        while True:
            if claim() or startup:
                retire_superseded()
                retry = {p: t for p, t in retry.items() if p.exists()}
                startup = False
            now = time.monotonic()
            for path, task in list(active.items()):
                if not task.done():
                    continue
                del active[path]
                try:
                    delivery = task.result()
                    if delivery is not None:
                        active[path] = delivery
                    else:
                        retry.pop(path, None)
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    if not path.exists():
                        continue
                    delay = min(60, retry.get(path, (0, 1))[1] * 2)
                    retry[path] = now + delay, delay
                    pending = "retry-dev" if (answers / path.name).exists() else "retry-review"
                    stage(path, pending)
                    print(f"{path.name} {pending} in {delay}s ({type(error).__name__})",
                          file=sys.stderr, flush=True)
            for path in claimed.iterdir():
                if (identifier.fullmatch(path.name) and path not in active
                        and retry.get(path, (0,))[0] <= now):
                    active[path] = workers.submit(handle, path, deliveries)
            time.sleep(2)


def show_checks(selection=None):
    # A slow reviewer or a disconnected Dev can outlive the recent history.
    # The service retains a claim until it has a terminal delivery receipt.
    history = sorted(answers.glob("*.state"), key=lambda p: p.stat().st_mtime_ns)
    for index, path in enumerate(history):
        uid = path.stem
        pending = claimed / uid
        if not selection and index < len(history) - 20 and not pending.exists():
            continue
        try:
            entry = json.loads((answers / uid).read_bytes())
        except FileNotFoundError:
            try:
                entry = json.loads(pending.read_bytes())
            except FileNotFoundError:
                # The service may just have published the reply and unlinked the claim.
                if not (answers / uid).exists():
                    continue
                entry = json.loads((answers / uid).read_bytes())
        info = entry.get("request", entry)
        if selection and selection not in (uid, info["job"]):
            continue
        print(uid, info["job"] or "-", info["check"], json.loads(path.read_bytes())["phase"],
              entry.get("status", "-"), info["attempt"] or "-", info["commit"][:12] or "-")


def main(args):
    if agent:
        if not args or args[0] not in ("inbox", "reply"):
            sys.exit("Usage: host-review inbox [ID] | reply ID pass|fail|blocked")
    else:
        claimed.mkdir(mode=0o700, exist_ok=True)
        replies.mkdir(mode=0o700, exist_ok=True)
    if args == ["watch"]:
        # As PID 1 in rootless Podman, the default SIGTERM action can
        # leave the old watcher holding the mailbox lock after a restart.
        # Let the worker pools finish accepted work and release the lock.
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        with (base / "watch.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            watch()
    elif args[:1] == ["checks"] and len(args) <= 2:
        show_checks(*args[1:])
    elif args == ["inbox"] or (len(args) == 2 and args[0] == "inbox" and identifier.fullmatch(args[1])):
        for path in claimed.iterdir():
            if len(args) == 2 and path.name != args[1]:
                continue
            if (identifier.fullmatch(path.name) and not (answers / path.name).exists()
                    and not (replies / path.name).exists()):
                try:
                    q, _ = request(path)
                except FileNotFoundError:
                    continue
                if q["check"] == "review":
                    print(path.name, json.dumps(q))
    elif (len(args) == 3 and args[0] == "reply" and identifier.fullmatch(args[1])
          and args[2] in ("0", "1", "2", "pass", "fail", "blocked")):
        path = claimed / args[1]
        data = sys.stdin.buffer.read(4097)
        if len(data) > 4096:
            sys.exit("Summarize the evidence in at most 4096 bytes")
        detail = data.decode()
        status = {"0": "pass", "1": "fail", "2": "blocked"}.get(args[2], args[2])
        if agent:
            if (answers / path.name).exists() or not detail.strip():
                sys.exit("Need a pending review and nonempty observations")
            q, raw = request(path)
            if q["check"] != "review":
                sys.exit("Not an operator review")
            payload = f"{hashlib.sha256(raw).hexdigest()}\n{status}\n{detail}".encode()
            # Two attempts may race after an SSH disconnect. Keep the
            # first evidence while the service is stopped or catching up.
            with review_lock():
                pending = replies / path.name
                if pending.exists() or (answers / path.name).exists():
                    sys.exit("Review already submitted")
                save(pending, payload)
            print("Submitted to host service", path.name)
        else:
            publish_review(path, status, detail)
    else:
        sys.exit("Usage: codex-box checks [JOB|ID] | inbox [ID] | reply ID pass|fail|blocked < observations.txt")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (ValueError, OSError) as error:
        sys.exit(str(error))
