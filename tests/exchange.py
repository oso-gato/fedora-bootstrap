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


def run(*args, code=0, home=None):
    env = dict(os.environ, HOME=str(home or root), PATH=f"{tools}:/usr/bin:/bin")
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
    script("tailscale", "#!/bin/sh\necho 100.80.20.12\n")
    script("codex-box", """#!/bin/bash
set -eu
[[ $1 == exec && $* != *'$(touch BAD)'* && $* == *'--sandbox workspace-write'* ]]
echo turn >> "$HOME/turns"
sleep .2
[[ ! -e $HOME/fail ]]
""")
    script("podman", """#!/bin/bash
set -eu
case "$1" in
    info) echo true ;;
    container)
        if [[ ${!#} == fedora-dev ]]; then echo 'true nested-v1'; exit; fi
        printf '%064d %064d\n' 1 2 ;;
    exec)
        if [[ $2 == --user=dev ]]; then
            test ! -e "$HOME/down" || exit 125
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
    bad = inbox / uuid.uuid4().hex
    bad.symlink_to(proj)
    malformed = inbox / uuid.uuid4().hex
    malformed.write_text("null")
    rogue = inbox / uuid.uuid4().hex
    rogue.write_text(json.dumps(dict(json.loads(saved), id=rogue.name, check="uname -a")))
    dev("result", one, code=75)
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
        assert (root / "dev/turns").read_text() == "turn\n"
        assert (job / (one + ".turn")).read_text() == "done"
        (inbox / one).write_bytes(saved.replace(b"podman", b"selinux"))
        (root / "down").touch()
        two = submit(2, "selinux")
        wait(lambda: (out / two).exists())
        three = submit(3, "desktop", "a" * 64)
        four = submit(4, "desktop", "sha256:" + f"{2:064d}")
        wait(lambda: all((out / x).exists() for x in (two, three, four)))
        assert json.loads(dev("result", one))["request"]["check"] == "podman"
        assert json.loads(dev("result", two, code=1))["observed"] == "Permissive"
        assert json.loads(dev("result", three, code=2))["status"] == "blocked"
        assert "llvmpipe" in dev("result", four)
        dev("continue", two)
        assert not (job / (two + ".turn")).exists()
        original = (out / four).read_bytes()
        (out / four).write_bytes(original.replace(b"proj", b"PROJ"))
        dev("continue", four)
        assert not (job / (four + ".turn")).exists()
        (out / four).write_bytes(original)
        (proj / "dirty").touch()
        dev("continue", four)
        assert (job / (four + ".turn")).read_text() == "changed checkout"
        (proj / "dirty").unlink()
        (root / "dev/fail").touch()
        dev("retry", four, code=1)
        assert (job / (four + ".turn")).read_text() == "failed"
        (root / "dev/fail").unlink()
        dev("retry", four)
        assert (job / (four + ".turn")).read_text() == "done"
        assert dev("tailscale") == "100.80.20.12"
        five = submit(5, "review")
        wait(lambda: five in host("inbox"))
        p = subprocess.run([bootstrap / "checks.py", "reply", five, "1"], env=env, text=True,
                           input="Review failed", timeout=5)
        assert p.returncode == 0
        assert "Review failed" in dev("result", five, code=1)
        assert not host("inbox")
        assert worker.poll() is None
        print("Exchange tests passed")
    finally:
        worker.terminate()
        worker.wait(timeout=5)
