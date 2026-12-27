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
elif mode in ("stage", "device", "finish"):
    peer, address = extra
    assert re.fullmatch("[0-9a-f]{64}", peer) and re.fullmatch(r"100(?:[.]\d{1,3}){3}", address)
    options = ["-i", "key", "-o", "UserKnownHostsFile=known_hosts", "-o", f"HostKeyAlias=[127.0.0.1]:{port}",
               "-o", f"ProxyCommand=sudo -n podman exec -i {peer} /usr/bin/tailscale --socket=/run/peer.sock nc %h 22"]
else:
    assert mode in ("defer", "join", "existing", "quiet", "strix-cancel") and not extra
    options = ["-i", "key", "-o", "UserKnownHostsFile=known_hosts"]
ssh = ["ssh", "-F", "/dev/null", "-tt", "-p", port, "-o", "IdentitiesOnly=yes",
       "-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
       *options, "core@" + (address if mode in ("stage", "device", "finish") else "127.0.0.1")]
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
        if mode == "stage" and b"Setup is pending." in log:
            raise RuntimeError("The guided image switch stopped")
        if mode == "existing" and b"Setup is pending." in log:
            raise RuntimeError("The host did not finish initializing its conversations")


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
    elif mode == "strix-cancel":
        wait(b"Type 'ERASE STRIX_SYSTEM' to install Strix on /dev/nvme", 90)
        send("ERASE STRIX_DATA")
        wait(b"Cancelled before writing.")
    elif mode in ("defer", "join"):
        wait(prompt)
        send("skip" if mode == "defer" else "")
        wait(b"Deferred." if mode == "defer" else b"ssh core@100.", 95)
    elif mode == "existing":
        wait(b"ssh core@100.")
        wait(b"Ready. Run codex-box for host management", 75)
    elif mode == "stage":
        wait(b"Private login detected.")
        wait(b"Verified private SSH")
        if os.getenv("VPS_TEST_DROP") == "1":
            # Check the actual staging process via a separate connection.
            # Kill our private client before bootc can finish the switch.
            probe = ["ssh", "-F", "/dev/null", "-T", "-i", "key", "-p", port, "-o", "BatchMode=yes",
                     "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes",
                     "-o", "UserKnownHostsFile=known_hosts", "core@127.0.0.1",
                     'test "$(cat /sys/block/vda/serial)" = FCOS_CI_ONLY || exit 1; '
                     'for i in {1..300}; do if systemctl is-active --quiet codex-stage-vps.scope && '
                     'sudo -n pgrep -f "^/usr/bin/bash /usr/local/libexec/activate-vps$" >/dev/null; '
                     'then exit 0; fi; sleep .1; done; exit 1']
            subprocess.run(probe, check=True, timeout=60)
            print("PASS disconnected private client during the running image switch")
        else:
            wait(b"Verified the staged image. Reboot scheduled.", 360)
        # A reboot can leave a stale private SSH proxy. The caller independently
        # proves the boot ID changed and the target digest is running.
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
    elif mode == "device":
        wait(b"Approve the Codex device code in your browser.")
        # No account or external routing. Disconnect before approval.
        proc.terminate()
        proc.wait(timeout=10)
    elif mode == "finish":
        wait(b"Ready. Run codex-box for host management", 75)
    if mode not in ("install", "stage", "device"):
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
        assert b"Approve the Codex" not in log and b"Private login detected." not in log
        assert b"Setup is pending." not in log and b"Ready. Run codex-box" not in log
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
