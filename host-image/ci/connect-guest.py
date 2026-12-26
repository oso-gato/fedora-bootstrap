"""Run the operator helper against KVM and its private peer with real OpenSSH."""
import os
from pathlib import Path
import pty
import re
import select
import signal
import subprocess
import sys
import time

lab = Path.cwd()
port, peer, address = sys.argv[1:]
assert os.environ["VPS_CI_ENVIRONMENT"] == "github-hosted"
assert port.isdigit() and 0 < int(port) < 65536
assert re.fullmatch("[0-9a-f]{64}", peer) and re.fullmatch(r"100([.]\d{1,3}){3}", address)
helper = Path(__file__).resolve().parents[2] / "connect-vps"
client = lab / "client"
client.mkdir(mode=0o700)
# Use the VM key authenticated before joining the isolated tailnet, just
# as after checking the console fingerprint. Only alter the lab route.
alias = "127.0.0.1-coreos-installed"
keys = [line.split() for line in (lab / "known_hosts").read_text().splitlines()
        if line.startswith(f"[127.0.0.1]:{port} ")]
assert keys
(client / "known").write_text("".join(f"{alias} {algo} {key}\n" for _, algo, key in keys))
(client / "config").write_text(f"""Host 127.0.0.1
    Port {port}
Host {address}
    ProxyCommand sudo -n podman exec -i {peer} /usr/bin/tailscale --socket=/run/peer.sock nc %h %p
Host *
    IdentitiesOnly yes
    IdentityFile {lab}/key
    UserKnownHostsFile {client}/known
    GlobalKnownHostsFile /dev/null
    BatchMode yes
""")
(client / "ssh").write_text('#!/bin/sh\nexec /usr/bin/ssh -F "$PWD/client/config" "$@"\n')
(client / "ssh").chmod(0o700)
env = dict(os.environ, PATH=str(client) + ":" + os.environ["PATH"], TERM="dumb")
tty, slave = pty.openpty()
proc = subprocess.Popen(["bash", helper, "127.0.0.1"], env=env, start_new_session=True,
                        stdin=slave, stdout=slave, stderr=slave)
os.close(slave)
seen = bytearray()


def expect(text, seconds):
    limit = time.monotonic() + seconds
    while text not in seen:
        if proc.poll() is not None or time.monotonic() > limit:
            raise RuntimeError(f"Helper exited or timed out waiting for {text!r}")
        if select.select([tty], [], [], 1)[0]:
            seen.extend(os.read(tty, 8192))
        if b"REMOTE HOST IDENTIFICATION HAS CHANGED" in seen:
            raise RuntimeError("Installed SSH identity changed")


try:
    expect(f"Confirming private access as core@{address}".encode(), 50)
    expect(b"Verified private SSH", 60)
    expect(b"Verified the staged image. Reboot scheduled.", 480)
    expect(b"Waiting for the installed image.", 20)
    (client / "switch-ok").touch()
    expect(b"Approve the Codex device code in your browser.", 420)
    print("PASS client retained the SSH key across the Tailscale route, "
          "reboot and automatic reconnection to the Codex device prompt", flush=True)
except Exception:
    print(re.sub(r"https?://\S+", "<url>", seen.decode(errors="replace")[-950:]), file=sys.stderr)
    raise
finally:
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGTERM)
    os.close(tty)
    proc.wait(timeout=10)
