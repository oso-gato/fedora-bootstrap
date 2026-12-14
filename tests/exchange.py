"""Local round trip. No Podman, live model, root or VPS required."""
from pathlib import Path
import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid

bootstrap = Path(__file__).resolve().parents[1]
client = Path(sys.argv[1]) if len(sys.argv) > 1 else bootstrap.parent / "fedora-dev/host-check"


def run(*args, code=0, home=None, thread=""):
    env = dict(os.environ, HOME=str(home or root), PATH=f"{tools}:/usr/bin:/bin", CODEX_THREAD_ID=thread)
    p = subprocess.run(args, capture_output=True, text=True, env=env, timeout=20)
    assert p.returncode == code, (args, p.stdout, p.stderr)
    return p.stdout.strip()


def wait(test):
    for _ in range(150):
        if test():
            return
        time.sleep(.1)
    raise AssertionError("timeout")


def dev(*args, **kwargs):
    return run(tools / "host-check", *args, home=root / "dev", **kwargs)


def host(*args):
    return run(bootstrap / "checks.py", *args)


def submit(n, check="podman", *args):
    return dev("submit", "proj", str(n), check, "$(touch BAD)", *args)


def script(name, text):
    path = tools / name
    path.write_text(text)
    path.chmod(0o700)


with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    tools = root / "bin"
    base = root / ".codex-box"
    inbox, out = base / "in", base / "out"
    proj = root / "dev/work/proj"
    job = root / "dev/.codex-box/jobs/proj"
    for path in (tools, inbox, out, proj):
        path.mkdir(parents=True)
    script("host-check", client.read_text().replace("/checks/", f"{base}/"))
    script("getenforce", "#!/bin/sh\necho Permissive\n")
    script("tailscale", """#!/bin/sh
touch "$HOME/started"
while test -f "$HOME/slow"; do sleep .1; done
echo 100.80.20.12
""")
    script("codex-box", """#!/bin/bash
set -eu
if [[ $1 == review-notice ]]; then
    echo "$2" >> "$HOME/notices"
    echo "queued 00000000-0000-0000-0000-000000000001 review-$2"
    exit 0
fi
[[ $1 == deliver-result && $* != *'$(touch BAD)'* && $# == 4 ]]
[[ ! -e $HOME/fail ]] || exit 1
echo "$4" >> "$HOME/turns"
sleep .2
echo "queued 00000000-0000-0000-0000-000000000002 result-$2"
""")
    script("podman", """#!/bin/bash
set -eu
case "$1" in
    info) echo true ;;
    container)
        if [[ ${!#} == fedora-dev ]]; then printf '%064d true nested-v2\n' 5; exit; fi
        printf '%064d %064d\n' 1 2 ;;
    exec)
        if [[ $2 == --user=dev ]]; then
            test ! -e "$HOME/down" || exit 125
            [[ $6 == "$(printf '%064d' 5)" ]] || exit 12
            export HOME="$HOME/dev"
            exec host-check "${@: -2}"
        fi
        [[ $2 == "$(printf '%064d' 1)" && $3 == /usr/local/bin/desktop-check ]]
        echo "llvmpipe"
        ;;
    *) exit 1 ;;
esac
""")
    run("git", "init", "-q", proj)
    run("git", "-C", proj, "-c", "user.name=test", "-c", "user.email=test@example.com",
        "commit", "--allow-empty", "-qm", "candidate")
    one = submit(1)
    saved = (inbox / one).read_bytes()
    (inbox / one).unlink()
    assert "Republished" in dev("retry", one)
    assert (inbox / one).read_bytes() == saved
    bad = inbox / uuid.uuid4().hex
    bad.symlink_to(proj)
    malformed = inbox / uuid.uuid4().hex
    malformed.write_text("null")
    rogue = inbox / uuid.uuid4().hex
    rogue.write_text(json.dumps(dict(json.loads(saved), id=rogue.name, check="uname -a")))
    dev("result", one, code=75)
    dev("wait", one, "0", code=75)
    assert json.loads(dev("status", "proj"))["phase"] == "submitted"
    dev("submit", "proj", "1", "selinux", "old", code=1)
    (root / "down").touch()
    env = dict(os.environ, HOME=str(root), PATH=f"{tools}:/usr/bin:/bin")

    def start():
        return subprocess.Popen([bootstrap / "checks.py", "watch"], env=env)

    worker = start()
    try:
        wait(lambda: (out / one).exists())
        assert not any((out / f.name).exists() for f in (bad, malformed, rogue))
        assert json.loads(dev("result", one))["status"] == "pass"
        worker.terminate()
        worker.wait(timeout=5)
        (root / "down").unlink()
        worker = start()
        wait(lambda: (job / (one + ".turn")).exists())
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda _: dev("continue", one), range(8)))
        assert (root / "dev/turns").read_text() == "-\n"
        assert (job / (one + ".turn")).read_text().startswith("queued ")
        (inbox / one).write_bytes(saved.replace(b"podman", b"selinux"))
        (root / "down").touch()
        two = submit(2, "selinux")
        wait(lambda: (out / two).exists())
        three = submit(3, "desktop", "a" * 64)
        four = submit(4, "desktop", "sha256:" + f"{2:064d}")
        wait(lambda: all((out / x).exists() for x in (two, three, four)))
        assert json.loads(dev("result", one, code=3))["request"]["check"] == "podman"
        assert json.loads(dev("wait", one, "0", code=3))["current"] is False
        assert json.loads(dev("result", two, code=3))["observed"] == "Permissive"
        assert json.loads(dev("result", three, code=3))["status"] == "blocked"
        assert "llvmpipe" in dev("result", four)
        dev("continue", two)
        assert not (job / (two + ".turn")).exists()
        original = (out / four).read_bytes()
        (out / four).write_bytes(original.replace(b"proj", b"PROJ"))
        assert dev("continue", four) == "no-checkpoint"
        assert not (job / (four + ".turn")).exists()
        (out / four).write_bytes(original)
        (proj / "dirty").touch()
        dev("continue", four)
        assert (job / (four + ".turn")).read_text() == "changed-checkout"
        assert json.loads(dev("result", four, code=3))["current"] is False
        (proj / "dirty").unlink()
        (root / "dev/fail").touch()
        dev("retry", four, code=75)
        assert (job / (four + ".turn")).read_text() == "retry-delivery"
        (root / "dev/fail").unlink()
        dev("retry", four)
        assert (job / (four + ".turn")).read_text().startswith("queued ")
        times = json.loads(dev("status", "proj"))
        assert 0 < times["submitted"] <= times["finished"] <= times["queued"]
        (root / "slow").touch()
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            slow = pool.submit(dev, "tailscale")
            wait(lambda: (root / "started").exists())
            try:
                assert dev("podman") == "true"
                assert not slow.done()
            finally:
                (root / "slow").unlink()
            assert slow.result() == "100.80.20.12"
        five = submit(5, "review")
        wait(lambda: five in host("inbox"))
        p = subprocess.run([bootstrap / "checks.py", "reply", five, "1"], env=env, text=True,
                           input="Review failed", timeout=5)
        assert p.returncode == 0
        assert "Review failed" in dev("result", five, code=1)
        assert not host("inbox")
        (root / "down").unlink()
        sessions = base / "sessions"
        sessions.mkdir()
        (sessions / "reviews.json").write_text("{}")
        source = job.parent.parent / "sessions"
        source.mkdir()
        tid = "00000000-0000-0000-0000-000000000003"
        (source / "main.json").write_text(json.dumps(dict(id=tid, job="proj")))
        six = dev("submit", "proj", "6", "review", "No shell commands", "--expect",
                  "one terminal", "--reference", "pinned build", "--next", "record evidence", thread=tid)
        wait(lambda: (root / "notices").exists() and six in (root / "notices").read_text())
        assert tid not in host("inbox", six)
        assert "record evidence" in host("inbox", six)
        assert six in host("checks")
        assert json.loads(dev("status", "proj"))["phase"] == "review-notified"
        # A detached reviewer can only stage a candidate reply. Check
        # validation and recovery when the host worker was stopped.
        worker.terminate()
        worker.wait(timeout=5)
        agent = base / "host-review"
        agent.symlink_to(bootstrap / "checks.py")
        directory = base / "review-replies"
        directory.mkdir()
        assert six in run(agent, "inbox", six)
        run(agent, "watch", code=1)
        subprocess.run([agent, "reply", six, "blocked"], env=env,
                       input=b"Need a dedicated test instance", check=True, timeout=5)
        pending = directory / six
        original = pending.read_bytes()
        duplicate = subprocess.run([agent, "reply", six, "pass"], env=env,
                                   input=b"Replace prior evidence", capture_output=True, timeout=5)
        assert duplicate.returncode != 0 and b"already submitted" in duplicate.stderr
        assert pending.read_bytes() == original
        pending.write_bytes(b"0" * 64 + original[64:])
        assert not (out / six).exists()
        worker = start()
        wait(lambda: json.loads(dev("status", "proj"))["phase"] == "retry-review")
        assert not (out / six).exists()
        pending.write_bytes(original)
        assert json.loads(dev("wait", six, "10", code=2))["expected"] == "one terminal"
        assert not pending.exists()
        wait(lambda: json.loads(dev("status", "proj"))["phase"] == "queued")
        assert (root / "dev/turns").read_text().splitlines()[-1] == tid
        assert (root / "notices").read_text().splitlines() == [six]
        assert json.loads(dev("result", four, code=3))["current"] is False
        dev("retry", four, code=1)
        assert not (root / "BAD").exists()
        assert worker.poll() is None
        print("Exchange tests passed")
    finally:
        worker.terminate()
        worker.wait(timeout=5)
