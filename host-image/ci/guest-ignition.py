"""Render Bootstrap's installed system for one network-isolated QEMU guest."""
import sys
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
guest = installed(Path("key.pub").read_text().strip(), profile, "vps-lab")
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
