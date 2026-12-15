#!/usr/bin/env python3
"""Use real tmux clients on independent PTYs. No changes to the operator's server."""
import fcntl
import os
import pty
from pathlib import Path
import select
import shutil
import struct
import subprocess
import tempfile
import termios
import time

source = Path(__file__).resolve().parents[1]


def attach(role, cols, rows):
    master, slave = pty.openpty()
    resize(master, cols, rows)

    def terminal():
        os.setsid()
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)

    command = [root / "codex-box", role, "trial"]
    child = subprocess.Popen(command, cwd=root, env=env, stdin=slave, stdout=slave,
                             stderr=slave, preexec_fn=terminal)
    os.close(slave)
    return master, child


def resize(fd, cols, rows):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def keytest(client, marker):
    fd, child = client
    deadline = time.monotonic() + 6
    output = bytearray()
    os.write(fd, f"echo ready-$(({marker - 1}+1))\r".encode())
    while time.monotonic() < deadline:
        if select.select([fd], [], [], .1)[0]:
            output.extend(os.read(fd, 65536))
        if f"ready-{marker}".encode() in output:
            return
        assert child.poll() is None
    raise AssertionError(output[-350:])


def detached(client):
    fd, proc = client
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and proc.poll() is None:
        if select.select([fd], [], [], .05)[0]:
            try:
                os.read(fd, 65536)
            except OSError:
                break
    if proc.poll() is None:
        subprocess.run(["tmux", "-L", "codex-box", "list-clients"], env=env)
    proc.wait(timeout=2)
    os.close(fd)


def check(client, role, cols, rows):
    fd, child = client
    deadline = time.monotonic() + 5
    output = bytearray()
    while time.monotonic() < deadline:
        if select.select([fd], [], [], .05)[0]:
            try:
                output.extend(os.read(fd, 65536))
            except OSError:
                pass
        assert child.poll() is None, bytes(output)
        result = subprocess.run(["tmux", "-L", "codex-box", "display-message", "-p", "-t",
                                 role + "-trial", "#{pane_width} #{pane_height} #{pane_pid}"],
                                env=env, capture_output=True, text=True)
        if result.returncode == 0 and result.stdout.startswith(f"{cols} {rows} "):
            return result.stdout.split()[2]
    raise AssertionError((cols, rows, result.stdout, result.stderr, output[-120:]))


assert shutil.which("tmux")
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    env = dict(os.environ, TERM="xterm-ghostty", HOME=tmp, TMUX_TMPDIR=tmp, HISTFILE=os.devnull,
               PATH=f"{tmp}:" + os.environ["PATH"])
    env.pop("TMUX", None)
    scripts = {
        "codex-box": (source / "codex-box").read_text().replace("/usr/local/share/codex-box/", tmp + "/"),
        "systemd-run": '#!/bin/sh\nshift 3\nexec "$@"\n',
        "podman": '#!/bin/sh\nexec /bin/bash --norc\n',
    }
    shutil.copy(source / "terminal.conf", root)
    for name, text in scripts.items():
        (root / name).write_text(text)
        (root / name).chmod(0o700)
    try:
        for role in ("terminal", "dev-terminal"):
            client = attach(role, 160, 54)
            pid = check(client, role, 160, 54)
            for width, height in ((42, 19), (95, 30), (115, 46), (158, 43), (205, 60)):
                resize(client[0], width, height)
                assert check(client, role, width, height) == pid
            phone = attach(role, 45, 21)
            assert check(phone, role, 45, 21) == pid
            detached(client)
            os.close(phone[0])
            phone[1].wait(timeout=5)
            tablet = attach(role, 128, 39)
            assert check(tablet, role, 128, 39) == pid
            keytest(tablet, 42)
            os.write(tablet[0], b"\x02r")
            keytest(tablet, 74)
            os.write(tablet[0], b"\x02d")
            detached(tablet)
            # A disconnected Dev shell must still prevent outer replacement.
            with (root / ".codex-box/dev-launch.lock").open("a") as lease:
                try:
                    fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    assert role == "terminal"
                except BlockingIOError:
                    assert role == "dev-terminal"
            print(role, "passed size changes, client takeover, reconnect and redraw")
    finally:
        subprocess.run(["tmux", "-L", "codex-box", "kill-server"], env=env, check=False)
