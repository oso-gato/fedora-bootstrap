"""Render Bootstrap for a single disposable QEMU guest."""
import base64
import hashlib
import sys
import subprocess
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "coreos"))
from ignition import installed, encode

# QEMU provides DHCP on this single, private virtual link.
profile = """[connection]
id=vps
uuid=07ad6cf9-5a59-4dcf-9ee0-583ed74f8aed
type=ethernet
autoconnect=true

[ethernet]
mac-address=52:54:00:12:34:56
mtu=1500

[ipv4]
method=auto

[ipv6]
method=auto
"""
key = Path("key.pub").read_text().strip()
if sys.argv[1:] in (["native"], ["strix"]):
    if sys.argv[1] == "strix":
        script = Path(__file__).resolve().parents[2] / "coreos/strix.py"
        subprocess.run([sys.executable, "-B", script, "--public-key", "key.pub", "--output", "native.ign"], check=True)
        data = Path("native.ign").read_bytes()
        guest = json.loads(data)
        assert guest["passwd"]["users"] == [{"name": "core", "sshAuthorizedKeys": [" ".join(key.split()[:2])]}]
        assert set(guest["storage"]) == {"files"}
    else:
        guest = installed(key, profile, "raw-vps", native=True)
        data = encode(guest)
    checks = []
    for item in guest["storage"]["files"]:
        content = base64.b64decode(item["contents"]["source"].split(",", 1)[1], validate=True)
        checks.append(f'{hashlib.sha256(content).hexdigest()}  {item["path"]}\n')
    Path("native-files.sha256").write_text("".join(checks))
    Path("native.ign").write_bytes(data)
    print(f'Generated native.ign {hashlib.sha256(data).hexdigest()}, {len(checks)} files')
    sys.exit(0)
if sys.argv[1:]:
    sys.exit("Only the native mode or the default stock mode is supported")
guest = installed(key, profile, "vps-lab")
# The guest has no Internet. Keep the agent build offline and provide the
# exact VPN image from the disposable worker before starting the Quadlet.
for unit in guest["systemd"]["units"]:
    if unit["name"] == "codex-firstboot.service":
        unit["enabled"] = False
guest["systemd"]["units"].append({
    "name": "vps-tailscale.service",
    "dropins": [{"name": "90-offline-lab.conf",
                 "contents": "[Unit]\nConditionPathExists=/var/tmp/vps-lab/ready\n"}],
})
Path("ignition.json").write_bytes(encode(guest))
