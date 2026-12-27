"""Build self-contained live and installed configurations on the disposable Cloud OS."""
import base64
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
LOCAL = "/var/usrlocal"
SHARE = f"{LOCAL}/share/codex-box"
SUPPORT = f"{LOCAL}/share/codex-coreos"


def config(key):
    return {
        "ignition": {"version": "3.5.0"},
        "passwd": {"users": [{"name": "core", "sshAuthorizedKeys": [key]}]},
        "storage": {"files": []},
        "systemd": {"units": [{"name": "console-login-helper-messages-gensnippet-ssh-keys.service",
                               "enabled": True}]},
    }


def add(cfg, path, data, mode=0o644):
    source = base64.b64encode(data).decode("ascii")
    cfg["storage"]["files"].append({"path": path, "mode": mode,
                                    "contents": {"source": "data:;base64," + source}})


def encode(obj):
    return (json.dumps(obj, separators=(",", ":"), sort_keys=True) + "\n").encode()


def installed(key, keyfile, hostname, *, native=False, strix=False, guided=False):
    """Provision stock recovery by default. A fresh custom disk has no VPN to migrate."""
    host = config(key)
    add(host, "/etc/profile.d/95-vps-bootstrap.sh", (HERE / "login.sh").read_bytes())
    add(host, "/etc/hostname", (hostname + "\n").encode())
    if strix:
        if not native or keyfile is not None or guided:
            raise ValueError("Strix boots its native metal image and uses its own network")
    else:
        add(host, "/etc/NetworkManager/system-connections/vps.nmconnection", keyfile.encode(), 0o600)
    if guided:
        if native:
            raise ValueError("Only stock CoreOS can adopt a VPS image")
        add(host, "/etc/codex-host/auto-stage", b"vps\n")
        add(host, f"{LOCAL}/libexec/activate-vps", (HERE / "activate-vps").read_bytes(), 0o755)
    for source, target in (
        ("codex-box", "bin/codex-box"), ("codex-box-build", "libexec/codex-box-build"),
        ("checks.py", "libexec/codex-box-checks"),
    ):
        add(host, f"{LOCAL}/{target}", (REPO / source).read_bytes(), 0o755)
    if not native:
        verifier = REPO / "host-image/vps/rootfs/usr/libexec/fedora-vps-image"
        add(host, f"{LOCAL}/libexec/fedora-vps-image", verifier.read_bytes(), 0o755)
    for name in ("Containerfile", "install-codex.sh", "build-tree", "sessions.py", "terminal.conf", "HOST.md"):
        add(host, f"{SHARE}/{name}", (REPO / name).read_bytes(), 0o755 if name == "build-tree" else 0o644)
    support = ("Tools.Containerfile",) if native else ("Tools.Containerfile", "Tailscale.Containerfile", "install-vpn.sh")
    for name in support:
        add(host, f"{SUPPORT}/{name}", (HERE / name).read_bytes())
    for filename, target in (
        ("vps-join", "bin/vps-join"), ("host-setup", "bin/host-setup"),
        ("firstboot", "libexec/codex-firstboot"), ("tools", "libexec/codex-tools"),
        ("python3", "libexec/codex-coreos/python3"),
    ):
        add(host, f"{LOCAL}/{target}", (HERE / filename).read_bytes(), 0o755)
    if not native:
        add(host, f"{LOCAL}/bin/tailscale", (HERE / "tailscale").read_bytes(), 0o755)
    if not strix:
        add(host, f"{LOCAL}/bin/vps-image", (HERE / "vps-image").read_bytes(), 0o755)
    if not native:
        # On a custom boot the presence of this Quadlet means a prior stock
        # identity must be recovered. It must be absent on a clean RAW disk.
        add(host, "/etc/containers/systemd/vps-tailscale.container", (HERE / "vps-tailscale.container").read_bytes())
    add(host, "/etc/systemd/user/codex-box-checks.service.d/coreos.conf",
        b"[Service]\nEnvironment=PATH=/usr/local/libexec/codex-coreos:/usr/local/bin:/usr/bin\n"
        b"ExecStartPost=/usr/local/libexec/codex-tools wait-checks\nRestartSec=5s\n")
    host["systemd"]["units"].append({"name": "codex-firstboot.service", "enabled": True,
                                      "contents": (HERE / "codex-firstboot.service").read_text()})
    return host


def render(folder, key, keyfile, identity, hostname="fedora-vps", *, guided=False):
    # No passwords, auth keys, copied SSH host keys, git credentials or remote includes.
    host = encode(installed(key, keyfile, hostname, guided=guided))
    live = config(key)
    add(live, "/etc/profile.d/95-vps-bootstrap.sh", (HERE / "login.sh").read_bytes())
    identity = {**identity, "sha256": hashlib.sha256(host).hexdigest()}
    if guided:
        # Only the explicit disk approval adds the matching kernel argument.
        # No secret or reusable authorization is written to the installed OS.
        (folder / "identity.json").write_bytes(encode(identity))
        live["systemd"]["units"].append({"name": "guided-install.service", "enabled": True,
                                        "contents": (HERE / "guided-install.service").read_text()})
    add(live, "/etc/vps/identity.json", encode(identity), 0o600)
    add(live, "/etc/vps/host.ign", host, 0o600)
    add(live, f"{LOCAL}/bin/install-coreos", (HERE / "install-coreos").read_bytes(), 0o755)
    (folder / "vps.nmconnection").write_text(keyfile)
    (folder / "host.ign").write_bytes(host)
    (folder / "live.ign").write_bytes(encode(live))
