"""Drive a real SSH login shell on the throwaway KVM guest, without a remote command."""
import os
import re
import select
import subprocess
import sys
import time

mode, port, *extra = sys.argv[1:]
assert port.isdigit() and 0 < int(port) < 65536
live = mode in ("cancel", "install")
if live:
    alias, part = extra
    assert alias in ("live-first", "live-second") and re.fullmatch("[0-9a-f-]{10,36}", part)
    options = ["-i", "operator", "-o", "UserKnownHostsFile=known", "-o", f"HostKeyAlias={alias}"]
else:
    assert mode in ("defer", "join", "existing", "quiet") and not extra
    options = ["-i", "key", "-o", "UserKnownHostsFile=known_hosts"]
ssh = ["ssh", "-F", "/dev/null", "-tt", "-p", port, "-o", "IdentitiesOnly=yes",
       "-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
       *options, "core@127.0.0.1"]
proc = subprocess.Popen(ssh, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        env={**os.environ, "TERM": "dumb"})
log = bytearray()
prompt = b"Tailscale setup (input hidden): "


def wait(text, seconds=45):
    deadline = time.monotonic() + seconds
    while text not in log:
        timeout = deadline - time.monotonic()
        if timeout <= 0 or not select.select([proc.stdout], [], [], timeout)[0]:
            raise TimeoutError(f"Timed out waiting for {text!r}")
        data = os.read(proc.stdout.fileno(), 8192)
        if not data:
            raise RuntimeError(f"SSH ended before {text!r}")
        log.extend(data)


def send(line):
    proc.stdin.write(line.encode() + b"\n")
    proc.stdin.flush()


try:
    if live:
        wait(f"Type 'ERASE /dev/vda {part}' to install Fedora CoreOS: ".encode())
        assert b"A successful install will reboot automatically" in log
        send("" if mode == "cancel" else f"ERASE /dev/vda {part}")
        if mode == "cancel":
            wait(b"Cancelled before writing")
        else:
            wait(b"Installation complete. Reboot scheduled.", 600)
            assert proc.wait(timeout=75) in (0, 255)
    elif mode in ("defer", "join"):
        wait(prompt)
        send("skip" if mode == "defer" else "")
        wait(b"Deferred." if mode == "defer" else b"ssh core@100.", 95)
    elif mode == "existing":
        wait(b"ssh core@100.")
    if mode != "install":
        # The login helper can still own the tty after its final message.
        # Wait for the unprivileged Bash prompt before sending shell input.
        wait(b"$ ")
        # Never accept the command's terminal echo as a successful shell.
        send("printf 'SHELL-%s\\n' READY; exit")
        wait(b"SHELL-READY")
        assert proc.wait(timeout=12) == 0
    assert log.count(prompt) == (1 if mode in ("defer", "join") else 0)
    if not live:
        assert b"to install Fedora CoreOS" not in log
    if mode == "quiet":
        assert b"Starting Tailscale" not in log
    print(f"PASS ordinary SSH login, {mode}")
except Exception:
    # Never log login URLs, even in a throwaway test.
    tail = log.decode(errors="replace")[-1350:]
    print(re.sub(r"https?://\S+", "<url>", tail), file=sys.stderr)
    raise
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
