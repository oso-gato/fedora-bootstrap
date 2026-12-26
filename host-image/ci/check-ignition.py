"""Verify what arrived in the live VM against the caller's files and the disk plan."""
import base64
import hashlib
import json
import re
from pathlib import Path
import sys

repo = Path(__file__).resolve().parents[2]
host = Path(sys.argv[1]).read_bytes()
identity = json.loads(Path("identity.json").read_bytes())
digest = hashlib.sha256(host).hexdigest()
assert identity["sha256"] == digest
assert digest + "  host.ign" in Path(sys.argv[3]).read_text(errors="replace")
assert (identity["root_partuuid"], identity["bytes"], identity["device"]) == (sys.argv[2], 200000000000, "/dev/vda")
config = json.loads(host)
assert config["ignition"] == {"version": "3.5.0"}
key = " ".join(Path("operator.pub").read_text().split()[:2])
assert config["passwd"]["users"] == [{"name": "core", "sshAuthorizedKeys": [key]}]
assert any(u["name"] == "codex-firstboot.service" and u["enabled"] for u in config["systemd"]["units"])
files = {}
for record in config["storage"]["files"]:
    path = record["path"]
    assert path.startswith(("/var/usrlocal/", "/etc/")) and path not in files
    source = record["contents"]["source"]
    assert source.startswith("data:;base64,")
    files[path] = base64.b64decode(source.split(",", 1)[1], validate=True)
    assert b"PRIVATE KEY-----" not in files[path] and not re.search(rb"tskey-[a-z]+-[a-zA-Z0-9_]", files[path])
network = files["/etc/NetworkManager/system-connections/vps.nmconnection"].decode()
assert "mac-address=" + identity["mac"] in network
for dest, src in {
    "/etc/profile.d/95-vps-bootstrap.sh": "coreos/login.sh",
    "/var/usrlocal/bin/vps-join": "coreos/vps-join",
    "/var/usrlocal/bin/vps-image": "coreos/vps-image",
    "/var/usrlocal/libexec/fedora-vps-image": "host-image/vps/rootfs/usr/libexec/fedora-vps-image",
    "/etc/containers/systemd/vps-tailscale.container": "coreos/vps-tailscale.container",
    "/var/usrlocal/bin/codex-box": "codex-box",
}.items():
    assert files[dest] == (repo / src).read_bytes()
Path("installed-files.sha256").write_text("".join(
    hashlib.sha256(data).hexdigest() + "  " + path + "\n" for path, data in files.items()))
print(f"PASS validated live installer delivered host.ign {digest}, {len(files)} files, key, disk and network")
