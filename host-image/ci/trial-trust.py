"""Use test-only copies for the local registry. No production script has a test switch."""
from pathlib import Path

root = Path(__file__).resolve().parents[2]
for relative in ("coreos/check-release", "host-image/vps/rootfs/usr/libexec/fedora-vps-image", "coreos/activate-vps"):
    original = root / relative
    data = original.read_text()
    assert "ghcr.io/oso-gato/fedora-host-images/" in data
    data = data.replace("ghcr.io/oso-gato/fedora-host-images/", "127.0.0.1:5127/trial/")
    if original.name != "activate-vps":
        options = 'verify --certificate-identity "$workflow" --certificate-oidc-issuer https://token.actions.githubusercontent.com'
        assert data.count(options) == 1 and data.count(' --env HOME=/tmp ') == 1
        data = data.replace(" --env HOME=/tmp ", " --network=host -v /run/certificates:/trial:ro,z --env HOME=/tmp ")
        data = data.replace(options, "verify --key /trial/cosign.pub --registry-cacert /trial/ca.crt --insecure-ignore-tlog")
    data = data.replace("set -euo pipefail", """set -euo pipefail
[[ $(cat /sys/block/vda/serial) == FCOS_CI_ONLY && $(systemd-detect-virt --vm) == kvm ]]""")
    Path(original.name).write_text(data)
