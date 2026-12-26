#!/usr/bin/env python3
"""Real Codex CLI and PTYs with only a local, deterministic model responder."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import pty
import runpy
import select
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import uuid
from http.server import ThreadingHTTPServer
from local_model import LocalModel

helper = Path(__file__).resolve().parents[1] / "sessions.py"
requests = []
commands = []
release = threading.Event()
release.set()


class Responder(LocalModel):
    def reply(self, packet):
        requests.append(packet)
        release.wait(30)
        return commands.pop() if commands else None


def until(test, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if test():
            return
        time.sleep(.1)
    raise AssertionError("Timed out")


def command(*args):
    return [sys.executable, test_helper, role, slot, *args]


def call(*args, success=True):
    proc = subprocess.run(command(*args), env=env, cwd=cwd, capture_output=True, timeout=45, text=True)
    assert (proc.returncode == 0) == success, (args, proc.stdout, proc.stderr)
    return proc.stdout.strip()


@contextlib.contextmanager
def serve(cold=False, complete=True):
    p = subprocess.Popen(command("serve"), env=env, cwd=cwd)
    try:
        call("sessions" if cold else "restore", success=complete)
        assert p.poll() is None
        call("serve")  # An extra start must not replace the first process.
        yield
    finally:
        release.set()
        p.terminate()
        p.wait(timeout=15)


@contextlib.contextmanager
def terminal(*args):
    master, child = pty.openpty()

    def own():
        os.setsid()
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)

    def size(cols, lines):
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", lines, cols, 0, 0))

    size(120, 36)
    proc = subprocess.Popen(command("session", *args), env=env, cwd=cwd, preexec_fn=own,
                            stdin=child, stdout=child, stderr=child)
    os.close(child)

    def redraw(cols, lines, expected=b"BoxAnswer42"):
        size(cols, lines)
        output = bytearray()

        def received():
            assert proc.poll() is None, bytes(output)[-400:]
            if select.select([master], [], [], .1)[0]:
                data = os.read(master, 65536)
                output.extend(data)
                if b"\x1b[6n" in data:
                    os.write(master, b"\x1b[1;1R")
                if b"\x1b[c" in data:
                    os.write(master, b"\x1b[?62;c")
            return expected in output

        try:
            until(received, 6)
        except AssertionError:
            print("Missing redraw", cols, lines, len(output), output[-1100:])
            raise

    try:
        redraw(120, 36, b"OpenAI Codex")
        yield redraw
    finally:
        os.close(master)  # an SSH departure, including the abrupt-disconnect case
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGHUP)
            proc.wait(timeout=5)


def record(name):
    return json.loads((state / "sessions" / (name + ".json")).read_bytes())["id"]


def exercise_command():
    # Run via Codex's own execution sandbox. Shell-only tests can miss
    # restrictions on D-Bus or loopback setup inside a nested sandbox.
    check = uuid.uuid4().hex
    subprocess.run(["git", "init", "-q", cwd / "proj"], env=env, check=True)
    tool = shlex.quote(str(helper.parent / "build-tree"))
    if role == "host":
        for child in ("claimed", "out"):
            (state / child).mkdir(mode=0o700)
        shutil.copy(helper.parent / "checks.py", state / "host-review")
        request = dict(v=2, id=check, job="", attempt=0, commit="", artifact="",
                       target="fedora-vps", check="review", reason="Check the kernel",
                       acceptance="", reference="", next="")
        (state / "claimed" / check).write_text(json.dumps(request))
        commands.append(f'test ! -w "$HOME/.codex-box/out" && '
                        f'~/.codex-box/host-review inbox {check} && '
                        f'{tool} run verify "$HOME/.codex-box/host/proj" -- touch /build/verified && '
                        f'uname -r | ~/.codex-box/host-review reply {check} pass')
    else:
        commands.append(f'{tool} run proj "$HOME/work/proj" -- touch /build/verified && '
                        f'{tool} run proj "$HOME/work/proj" -- test -f /build/verified && '
                        'echo "$CODEX_THREAD_ID"')
    count = len(requests)
    call(route[0], check, *route[2:])
    until(lambda: len(requests) >= count + 2, 35)
    result = requests[count + 1]
    assert result["type"] == "function_call_output", result
    assert "exited with code 0" in result["output"], result
    if role == "dev":
        assert tid in result["output"]
    else:
        assert check in result["output"]
        assert (state / "review-replies" / check).read_text().endswith("pass\n" + os.uname().release + "\n")
    until(lambda: "active" not in call("sessions"))


def orphan_test(home):
    # The app-server can leave a Git helper alive briefly after a sudden exit.
    # Hold stdin open in such a child until a second startup has succeeded.
    (home / ".codex-box").mkdir(mode=0o700)
    stub = home / "codex"
    stub.write_text("""#!/bin/sh
if test -e second; then echo restarted; exit 0; fi
touch second
exec 8<&0
cat <&8 >/dev/null &
echo ready
exec sleep 60
""")
    stub.chmod(0o700)
    cmd = [sys.executable, helper, "host", "codex-box", "serve"]
    env = dict(HOME=str(home), PATH=str(home) + ":" + os.environ["PATH"],
               PYTHONPATH=os.getenv("PYTHONPATH", ""))
    proc = subprocess.Popen(cmd, env=env, cwd=home, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert select.select([proc.stdout], [], [], 5)[0] and proc.stdout.readline() == b"ready\n"
        proc.kill()
        proc.wait(timeout=5)
        assert subprocess.check_output(cmd, env=env, cwd=home, timeout=5) == b"restarted\n"
    finally:
        proc.stdin.close()
        proc.stdout.close()
        proc.kill()
        proc.wait(timeout=5)


assert shutil.which("codex"), "Install the same Codex CLI as the agent image on the test PATH"
with tempfile.TemporaryDirectory(dir=Path.home()) as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Responder) as http:
    orphan_test(Path(tmp))
    # The real launcher bind-mounts these files in the box's /run.
    test_helper = Path(tmp) / "sessions.py"
    test_helper.write_text(helper.read_text().replace('role_dir = Path("/run")',
                                                      'role_dir = Path(__file__).parent'))
    shutil.copy(helper.parent / "HOST.md", Path(tmp) / "codex-box-host.md")
    (Path(tmp) / "codex-box-dev.md").write_text("Use the isolated build tree in this project.")
    threading.Thread(target=http.serve_forever, daemon=True).start()
    for role in ("dev", "host"):
        home = Path(tmp) / role
        state = home / ".codex-box"
        cwd = home / "work" if role == "dev" else state / "host"
        for directory in (home / ".codex", state / "builds", state / "jobs", cwd / "proj"):
            directory.mkdir(mode=0o700, parents=True)
        if role == "host":
            (state / "review-replies").mkdir(mode=0o700)
            (state / "host/AGENTS.md").write_text((helper.parent / "HOST.md").read_text())
        env = dict(PATH=os.environ["PATH"], HOME=str(home), USER="test", SHELL="/bin/bash",
                   CODEX_HOME=str(home / ".codex"), TERM="xterm-256color", LANG="C.UTF-8",
                   XDG_RUNTIME_DIR=str(home), PYTHONPATH=os.getenv("PYTHONPATH", ""))
        (home / ".codex/config.toml").write_text(f"""
model="local-test"
model_provider="test"
check_for_update_on_startup=false
[model_providers.test]
name="Lab"
requires_openai_auth={str(role == "host").lower()}
base_url="http://127.0.0.1:{http.server_port}/v1"
wire_api="responses"
[projects."{cwd}"]
trust_level="trusted"
""")
        slot = "codex-box"
        name = "reviews" if role == "host" else "editor"
        uid = uuid.uuid4().hex
        call("probe")
        assert not list(state.glob("check-*")) and not list(state.glob("*.sock"))
        if role == "host":
            with serve():
                call("init-host", success=False)
                assert not list((state / "sessions").glob("*.json"))
            subprocess.run(["codex", "login", "--with-api-key"], env=env, cwd=cwd,
                           input=b"local-fixture-only", check=True, capture_output=True)
        with serve():
            call("session", "../bad", success=False)
            if role == "host":
                # Interrupt after creating main and before registering reviews.
                # No model call or input turn is needed to initialize either.
                before = len(requests)
                reviews = state / "review-replies"
                reviews.rmdir()
                call("init-host", success=False)
                first = record("main")
                reviews.mkdir(mode=0o700)
                both = call("init-host")
                assert both == call("init-host")
                assert record("main") == first and record("reviews") != first
                assert len(requests) == before and call("sessions").count(" idle -") == 2
                print("Host initialization resumed after interruption with the same UUIDs and no turns")
            else:
                call("init-host", success=False)
            with terminal("main"):
                pass
            with terminal(name, *(["proj"] if role == "dev" else [])):
                tid = record(name)
                assert record("main") != tid
                route = ["review-notice", uid] if role == "host" else ["deliver-result", uid, "proj", tid]
                count = len(requests)
                release.clear()
                assert tid in call(*route)
                until(lambda: len(requests) > count)
            # The live turn survives the last TUI going away.
            call("idle", success=False)
            assert tid in call(*route)
            release.set()
            until(lambda: "active" not in call("sessions"))
            call("idle")
            assert len(requests) == count + 1
            original = [record(n) for n in ("main", name)]
        slot = "codex-box-next"
        with serve():
            listing = call("sessions")
            assert all(f"{i} idle" in listing for i in original), listing
            assert tid in call(*route)
            with terminal(name) as redraw:
                for dims in [(48, 20), (76, 27), (112, 42), (155, 48), (60, 21), (146, 34)]:
                    redraw(*dims)
            assert len(requests) == count + 1, "Reconnection or redelivery started a duplicate turn"
            call("retire-session", "main")
            assert original[0] not in call("sessions")
            call("adopt", "main", original[0])
            assert record("main") == original[0]
        if role == "dev":
            # "editor" sorts before "main". A missing checkout must fail
            # the switch, yet give the other conversation a chance to load.
            (cwd / "proj").rename(cwd / "moved")
            with serve(complete=False):
                server = runpy.run_path(str(test_helper))["Server"](state / (slot + ".sock"))
                try:
                    assert set(server.pages("thread/loaded/list")) == {original[0]}
                    (cwd / "moved").rename(cwd / "proj")
                    call("restore")
                    assert set(server.pages("thread/loaded/list")) == set(original)
                finally:
                    server.ws.close()
                assert len(requests) == count + 1
                print("Dev reopened other conversations while one project was moved")
        with serve(cold=True):
            listing = call("sessions")
            assert all(f"{i} idle" in listing for i in original), listing
            assert len(requests) == count + 1
            exercise_command()
            print(f"{role} passed disconnect, queue replay, refresh, cold restart, live resizing and tool use")
    http.shutdown()
