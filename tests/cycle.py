#!/usr/bin/env python3
"""One failed host validation, a corrected build, then acceptance by the same threads."""
from http.server import ThreadingHTTPServer
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading

import websockets
from local_model import LocalModel

host = Path("/home/host")
dev = Path("/home/dev")
project = dev / "work/proj"
outbox = host / ".codex-box/out"
requests, replies, errors = [], [], []
finished = threading.Event()


def checked(packet, code=0):
    assert packet["type"] == "function_call_output", packet
    output = packet["output"]
    assert f"exited with code {code}" in output, output
    return output


def reviewer():
    for _ in range(2):
        notification = yield
        uid = re.search(r"Host review ([a-f0-9]{32}) is pending", json.dumps(notification))[1]
        requests.append(uid)
        inbox = checked((yield f"~/.codex-box/host-review inbox {uid}"))
        assert uid in inbox
        target = re.search(r'"acceptance": "(aarch64|x86_64)"', inbox)[1]
        machine = checked((yield "uname -m")).splitlines()[-1]
        assert machine == "x86_64"
        verdict = "pass" if target == machine else "fail"
        checked((yield f"echo 'Observed {machine} via uname -m' | ~/.codex-box/host-review reply {uid} {verdict}"))
        # Finish this turn. The next notification must come from the host worker.


def developer():
    initial = yield
    assert "Build a candidate" in json.dumps(initial)
    thread = json.loads((dev / ".codex-box/sessions/engineer.json").read_text())["id"]
    for n, target in enumerate(("aarch64", "x86_64"), 1):
        reuse = "test -f /build/reused && " if n == 2 else ""
        command = f"""set -eu
echo "$CODEX_THREAD_ID"
digest=$(build-tree run proj "$HOME/work/proj" -- bash -c \
    '{reuse}bash /src/build.sh {target} && touch /build/reused && sha256sum /build/candidate' | cut -d ' ' -f1)
test ${{#digest}} = 64
host-check submit proj {n} review 'Manifest built. Compare the target with the host CPU.' \
    --reference "manifest SHA-256 $digest" --expect {target} \
    --next 'On mismatch rebuild and verify again. On pass finish.'"""
        assert thread in checked((yield command))
        # End the current turn. No polling, TUI or operator triggers the next one.
        notification = yield
        uid = re.search(r"host-check result ([a-f0-9]{32})", json.dumps(notification))[1]
        replies.append(uid)
        result = checked((yield f'echo "$CODEX_THREAD_ID"; host-check status proj && host-check result {uid}'),
                         1 if n == 1 else 0)
        assert uid in result and thread in result and '"current": true' in result
        assert "Observed x86_64 via uname -m" in result
        answer = json.loads((outbox / uid).read_bytes())
        expected = "fail" if n == 1 else "pass"
        assert answer["status"] == expected
        request = answer["request"]
        assert request["attempt"] == n and request["commit"] == git("rev-parse", "HEAD")
        digest = hashlib.sha256(f"target={target}\n".encode()).hexdigest()
        assert request["reference"] == "manifest SHA-256 " + digest
        print(f"Attempt {n} {uid} {target} {expected} received in {thread}", flush=True)

    result = checked((yield """set -e
build-tree run proj "$HOME/work/proj" -- grep -Fx target=x86_64 /build/candidate
build-tree finish proj"""))
    assert "retired proj" in result
    finished.set()


class Model(LocalModel):
    def reply(self, packet):
        try:
            return self.server.steps.send(packet)
        except StopIteration:
            return None
        except Exception as error:
            errors.append(error)
            finished.set()


def env(home):
    return dict(os.environ, HOME=str(home), XDG_RUNTIME_DIR=str(home),
                CODEX_HOME=str(home / ".codex"), TERM="xterm-256color", SHELL="/bin/bash")


def git(*args):
    return subprocess.check_output(["git", *args], env=env(dev), cwd=project, text=True).strip()


def exercise():
    # This function runs only inside the network-isolated test filesystem.
    git("init", "-q")
    (project / "build.sh").write_text('echo "target=$1" > /build/candidate\ngrep -Fxq "target=$1" /build/candidate\n')
    git("add", "build.sh")
    git("-c", "user.name=Lab", "-c", "user.email=lab@example.org", "commit", "-qm", "Target manifest")
    workers = []
    try:
        for home, steps in [(host, reviewer()), (dev, developer())]:
            server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
            server.steps = steps
            next(steps)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            (home / ".codex/config.toml").write_text(f"""
model="local-test"
model_provider="test"
check_for_update_on_startup=false
[model_providers.test]
name="LocalTest"
base_url="http://127.0.0.1:{server.server_port}/v1"
wire_api="responses"
[projects."{home}"]
trust_level="trusted"
""")
            workers.append(subprocess.Popen(["codex-box", "serve"], env=env(home), cwd=home))
            subprocess.run(["codex-box", "restore"], env=env(home), cwd=home, check=True)
            if home == dev:
                workers.append(subprocess.Popen(["/bootstrap/checks.py", "watch"], env=env(host), cwd=host))
            subprocess.run(["python3", "-c", """
from sessions import *
s = Server(base / 'codex-box.sock')
if Path.home().name == 'host':
    conversation(s, 'host', 'reviews')
else:
    tid = conversation(s, 'dev', 'engineer', 'proj')
    s.deliver(tid, 'candidate-1', 'Build a candidate and verify its target architecture on the host.')
s.ws.close()
"""], env=env(home), cwd=home, check=True)
        assert finished.wait(100), "Timed out waiting for the second response"
        if errors:
            raise errors[0]
        assert requests == replies and len(set(requests)) == 2
        assert not git("status", "--porcelain")
        print("PASS corrected manifest, reused and retired the build tree, clean source")
    finally:
        for process in reversed(workers):
            process.terminate()
            process.wait(timeout=15)


def launch(root):
    bootstrap = Path(__file__).resolve().parents[1]
    client = bootstrap.parent / "fedora-dev/host-check"
    codex = shutil.which("codex")
    assert client.exists() and codex, "Need adjacent fedora-dev and the same Codex binary as the box"
    for name in ("host", "dev"):
        for directory in (".codex", ".codex-box/builds", ".codex-box/sessions", ".codex-box/jobs"):
            (root / name / directory).mkdir(parents=True)
    (root / "dev/work/proj").mkdir(parents=True)
    state = root / "host/.codex-box"
    for directory in ("host", "review-replies", "in", "out"):
        (state / directory).mkdir()
    shutil.copy(bootstrap / "HOST.md", state / "host/AGENTS.md")
    shutil.copy(bootstrap / "checks.py", state / "host-review")
    tools = root / "tools"
    tools.mkdir()
    # Substitute only the transitions between the OS, Podman and Distrobox.
    (tools / "codex-box").write_text('''#!/bin/sh
exec python3 /bootstrap/sessions.py "${HOME##*/}" codex-box "$@"
''')
    (tools / "podman").write_text('''#!/bin/bash
set -eu
case "$1" in
 container) printf '%064d true nested-v2\\n' 123 ;;
 exec)
  [[ $2 == --user=dev && $6 == "$(printf '%064d' 123)" ]] || exit 2
  export HOME=/home/dev XDG_RUNTIME_DIR=/home/dev CODEX_HOME=/home/dev/.codex
  cd /home/dev/work
  exec host-check "${@: -2}" ;;
 *) exit 3 ;;
esac
''')
    for tool in tools.iterdir():
        tool.chmod(0o700)
    subprocess.run([
        "bwrap", "--unshare-net", "--unshare-pid", "--unshare-ipc", "--die-with-parent",
        "--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc", "--proc", "/proc", "--dev", "/dev",
        "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin",
        "--tmpfs", "/tmp", "--ro-bind", tools, "/tools", "--ro-bind", Path(codex).resolve(), "/test/codex",
        "--ro-bind", bootstrap, "/bootstrap", "--ro-bind", client, "/test/host-check",
        "--ro-bind", Path(websockets.__file__).resolve().parent, "/test/websockets",
        "--bind", root / "host", host, "--bind", root / "dev", dev,
        "--bind", state / "in", "/checks/in", "--ro-bind", state / "out", "/checks/out",
        "--clearenv", "--setenv", "HOME", host, "--setenv", "LANG", "C.UTF-8",
        "--setenv", "PATH", "/tools:/test:/bootstrap:/usr/bin:/bin",
        "--setenv", "PYTHONPATH", "/test:/bootstrap:/bootstrap/tests", "--chdir", host,
        "python3", "-B", "-c", "from cycle import exercise; exercise()"
    ], check=True, timeout=175)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=Path.home()) as tmp:
        launch(Path(tmp))
