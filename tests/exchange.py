"""Local round trip. No Podman, live model, root or VPS required."""
from pathlib import Path
import concurrent.futures
import fcntl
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
    script("git", """#!/bin/bash
set -eu
if [[ -e $HOME/check-lease ]]; then
    if flock -n "$HOME/.codex-box/jobs/proj/submit.lock" true; then exit 41; fi
    [[ -z ${GIT_DIR+x} ]]
fi
exec /usr/bin/git "$@"
""")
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
    reviewer=00000000-0000-0000-0000-000000000001
    if [[ -e $HOME/replacement ]]; then reviewer=$(cat "$HOME/replacement"); fi
    if [[ -e $HOME/wrong-review ]]; then reviewer=00000000-0000-0000-0000-000000000009; fi
    echo "queued $reviewer review-$2"
    exit 0
fi
[[ $1 == deliver-result && $* != *'$(touch BAD)'* && $# == 4 ]]
[[ ! -e $HOME/fail ]] || exit 1
echo "$4" >> "$HOME/turns"
sleep .2
recipient=$4
if [[ $4 == - ]]; then
    recipient=00000000-0000-0000-0000-000000000002
    mkdir -p "$HOME/.codex-box/sessions"
    printf '{"id":"%s","job":"%s"}\n' "$recipient" "$3" > "$HOME/.codex-box/sessions/job-$3.json"
fi
if [[ -e $HOME/wrong-turn ]]; then recipient=00000000-0000-0000-0000-000000000009; fi
echo "queued $recipient result-$2"
""")
    script("podman", """#!/bin/bash
set -eu
case "$1" in
    info) echo true ;;
    container)
        if [[ ${!#} == fedora-dev ]]; then printf '%064d true nested-v2\n' 5; exit; fi
        if [[ -e $HOME/replaced ]]; then printf '%064d %064d\n' 3 2; else printf '%064d %064d\n' 1 2; fi ;;
    exec)
        if [[ $2 == --user=dev ]]; then
            test ! -e "$HOME/down" || exit 125
            [[ $6 == "$(printf '%064d' 5)" ]] || exit 12
            if [[ -e $HOME/hold ]]; then
                touch "$HOME/busy-${!#}"
                while [[ -e $HOME/hold ]]; do sleep .1; done
            fi
            export HOME="$HOME/dev"
            exec host-check "${@: -2}"
        fi
        [[ $2 == "$(printf '%064d' 1)" && $3 == /usr/local/bin/desktop-check ]]
        if [[ -e $HOME/replace ]]; then touch "$HOME/replaced"; fi
        echo "llvmpipe"
        ;;
    *) exit 1 ;;
esac
""")
    run("git", "init", "-q", proj)
    run("git", "-C", proj, "-c", "user.name=test", "-c", "user.email=test@example.com",
        "commit", "--allow-empty", "-qm", "candidate")
    run("git", "-C", proj, "config", "status.showUntrackedFiles", "no")
    (proj / "untracked").touch()
    dev("submit", "proj", "1", "selinux", "dirty", code=1)
    (proj / "untracked").unlink()
    dev("submit", "proj", "1", "selinux", "unknown thread",
        thread="00000000-0000-0000-0000-000000000999", code=1)
    (root / "dev/check-lease").touch()
    os.environ["GIT_DIR"] = str(root / "another-repo")
    one = submit(1)
    del os.environ["GIT_DIR"]
    (root / "dev/check-lease").unlink()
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
        if os.geteuid():
            run(bootstrap / "coreos/tools", "wait-checks")
        worker.terminate()
        assert worker.wait(timeout=5) == 0
        with (base / "watch.lock").open("r") as stopped:
            fcntl.flock(stopped, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # The file still exists. Only a new running watcher can satisfy
        # the startup check and answer requests.
        if os.geteuid():
            ready = subprocess.Popen([bootstrap / "coreos/tools", "wait-checks"], env=env)
            try:
                ready.wait(timeout=.45)
                raise AssertionError("Stale mailbox lock reported ready")
            except subprocess.TimeoutExpired:
                pass
        (root / "down").unlink()
        worker = start()
        if os.geteuid():
            assert ready.wait(timeout=5) == 0
        print("Passed watcher shutdown, lock release and readiness after restart")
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
        dev("status", "proj", code=1)
        assert dev("continue", four) == "no-checkpoint"
        assert not (job / (four + ".turn")).exists()
        (out / four).write_bytes(original)
        (proj / "dirty").touch()
        assert json.loads(dev("status", "proj"))["current"] is False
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
        assert times["current"] and times["artifact"] == "sha256:" + f"{2:064d}"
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
        (sessions / "reviews.json").write_text(json.dumps(dict(id="00000000-0000-0000-0000-000000000001")))
        source = job.parent.parent / "sessions"
        source.mkdir(exist_ok=True)
        tid = "00000000-0000-0000-0000-000000000003"
        (source / "main.json").write_text(json.dumps(dict(id=tid, job="proj")))
        six = dev("submit", "proj", "6", "review", "No shell commands", "--expect",
                  "one terminal", "--reference", "pinned build", "--next", "record evidence", thread=tid)
        wait(lambda: (root / "notices").exists() and six in (root / "notices").read_text())
        assert tid not in host("inbox", six)
        assert "record evidence" in host("inbox", six)
        receipt = next(line for line in host("checks").splitlines() if line.startswith(six))
        assert receipt.split()[-2:] == ["6", run("git", "-C", proj, "rev-parse", "HEAD")[:12]]
        assert json.loads(dev("status", "proj"))["phase"] == "review-notified"
        # A detached reviewer can only stage a candidate reply. Check
        # validation and recovery when the host worker was stopped.
        worker.terminate()
        worker.wait(timeout=5)
        agent = base / "host-review"
        agent.symlink_to(bootstrap / "checks.py")
        directory = base / "review-replies"
        assert six in run(agent, "inbox", six)
        run(agent, "watch", code=1)
        subprocess.run([agent, "reply", six, "blocked"], env=env,
                       input=b"Need a dedicated test instance", check=True, timeout=5)
        pending = directory / six
        original = pending.read_bytes()
        duplicate = subprocess.run([agent, "reply", six, "pass"], env=env,
                                   input=b"Replace prior evidence", capture_output=True, timeout=5)
        assert duplicate.returncode != 0 and b"already submitted" in duplicate.stderr
        direct = subprocess.run([bootstrap / "checks.py", "reply", six, "pass"], env=env,
                                input=b"Attempt to bypass the staged reply", capture_output=True, timeout=5)
        assert direct.returncode != 0 and b"already submitted" in direct.stderr
        assert not host("inbox", six)
        assert pending.read_bytes() == original
        pending.write_bytes(b"0" * 64 + original[64:])
        assert not (out / six).exists()
        worker = start()
        wait(lambda: json.loads(dev("status", "proj"))["phase"] == "retry-review")
        assert not (out / six).exists()
        (root / "dev/wrong-turn").touch()
        pending.write_bytes(original)
        assert json.loads(dev("wait", six, "10", code=2))["expected"] == "one terminal"
        assert not pending.exists()
        wait(lambda: json.loads(dev("status", "proj"))["continuation"] == "retry-delivery")
        assert json.loads(dev("status", "proj"))["queued"] is None
        (root / "dev/wrong-turn").unlink()
        wait(lambda: json.loads(dev("status", "proj"))["phase"] == "queued")
        assert (root / "dev/turns").read_text().splitlines()[-1] == tid
        assert (root / "notices").read_text().splitlines() == [six]
        assert json.loads(dev("result", four, code=3))["current"] is False
        dev("retry", four, code=1)
        # A queue receipt for a different reviewer must not count. Stop the
        # service after the real notice and supersede twice while offline.
        (root / "wrong-review").touch()
        seven = submit(7, "review")
        wait(lambda: json.loads(dev("status", "proj"))["phase"] == "retry-review")
        (root / "wrong-review").unlink()
        wait(lambda: json.loads(dev("status", "proj"))["phase"] == "review-notified")
        assert seven in host("inbox")
        replacement = "00000000-0000-0000-0000-000000000004"
        (root / "replacement").write_text(replacement)
        before = (root / "notices").read_text().splitlines()
        (sessions / "reviews.json").write_text(json.dumps(dict(id=replacement)))
        wait(lambda: (root / "notices").read_text().splitlines() == before + [seven])
        wait(lambda: json.loads(dev("status", "proj"))["phase"] == "review-notified")
        assert replacement not in dev("status", "proj")
        worker.terminate()
        worker.wait(timeout=5)
        eight = submit(8, "review")
        run("git", "clone", "-q", proj, proj.parent / "independent")
        other = dev("submit", "independent", "1", "review", "Separate project")
        (root / "replace").touch()
        nine = submit(9, "desktop", f"{2:064d}")
        with (base / "dev-launch.lock").open("a") as lease:
            fcntl.flock(lease, fcntl.LOCK_EX)
            worker = start()
            wait(lambda: json.loads(dev("status", "proj"))["phase"] == "retry-dev")
            assert not (job / (nine + ".turn")).exists()
            assert "replaced during validation" in dev("result", nine, code=2)
            for old in (seven, eight):
                assert "Superseded by attempt 9" in dev("result", old, code=3)
                assert not (job / (old + ".turn")).exists()
                assert not host("inbox", old)
            assert other in host("inbox")
            assert eight not in (root / "notices").read_text()
        wait(lambda: json.loads(dev("status", "proj"))["phase"] == "queued")
        assert (root / "notices").read_text().splitlines().count(other) == 1
        print("Passed receipt identity, staged reply, Dev replacement and supersession checks")
        (root / "hold").touch()
        try:
            stalled = [submit(n) for n in range(10, 14)]
            wait(lambda: all((root / ("busy-" + uid)).exists() for uid in stalled))
            assert dev("podman") == "true"
            assert (root / "hold").exists()
        finally:
            (root / "hold").unlink()
        wait(lambda: json.loads(dev("status", "proj"))["phase"] == "queued")
        print("Passed ordinary host check with all four delivery workers busy")
        with concurrent.futures.ThreadPoolExecutor(10) as pool:
            assert list(pool.map(lambda _: dev("podman"), range(20))) == ["true"] * 20
        recent = host("checks").splitlines()
        assert len(recent) == 21 and recent[0].startswith(other + " independent ")
        assert host("checks", other) == host("checks", "independent") == recent[0]
        assert one not in "\n".join(recent)
        project = host("checks", "proj").splitlines()
        assert len(project) == 13 and host("checks", one) in project
        assert all(line.split()[1] == "proj" for line in project)
        assert not host("checks", "missing")
        print("Passed pending review visibility and exact job and request lookup beyond 20 receipts")
        assert not (root / "BAD").exists()
        assert worker.poll() is None
        print("Exchange tests passed")
    finally:
        worker.terminate()
        worker.wait(timeout=5)
