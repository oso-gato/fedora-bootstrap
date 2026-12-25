"""Exercise one-time state adoption with disposable files and command doubles."""
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1] / 'vps/rootfs'
UNITS = ROOT / 'usr/lib/systemd/system'
HELPER = ROOT / 'usr/libexec/fedora-vps-vpn'
SAMPLE = b'#!/usr/bin/bash\necho "stock $*"\n'


def put(path, data, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(mode)


class VPN(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        self.cli = root / 'usr/bin/tailscale'
        self.helper = root / 'usr/libexec/fedora-vps-vpn'
        self.wrapper = root / 'var/usrlocal/bin/tailscale'
        self.quadlet = root / 'etc/containers/systemd/vps-tailscale.container'
        self.volume = root / 'volume'
        self.native = root / 'var/lib/tailscale'
        self.marker = root / 'var/lib/fedora-vps-vpn.imported'
        self.marker.parent.mkdir(parents=True)
        self.log = root / 'log'
        self.log.touch()
        put(self.cli, b'#!/usr/bin/bash\necho "native $*"\n', 0o755)
        put(root / 'podman', b'''#!/usr/bin/bash
echo podman >>"$LAB/log"
[[ $* == 'volume inspect --format {{.Mountpoint}} vps-tailscale-state' && -d $LAB/volume ]] || exit 1
echo "$LAB/volume"
''', 0o755)
        put(root / 'restorecon', b'''#!/usr/bin/bash
echo "$*" >>"$LAB/log"
[[ ! -f $LAB/deny ]]
''', 0o755)
        # Only the disposable copy uses our unprivileged user and temporary
        # paths. A small model launcher exercises the same checksum guard.
        script = HELPER.read_text().replace('export PATH=', 'export PATH="$LAB":')
        for path in ['/etc/containers/', '/var/', '/usr/libexec/', '/usr/bin/tailscale']:
            script = script.replace(path, f'{root}{path}')
        script = script.replace('$EUID == 0', f'$EUID == {os.geteuid()}')
        script = script.replace('-uid 0', f'-uid {os.geteuid()}')
        script = re.sub(r'old=[0-9a-f]{64}', 'old=' + hashlib.sha256(SAMPLE).hexdigest(), script)
        put(self.helper, script.encode(), 0o755)

    def stock(self):
        put(self.quadlet, b'fixture\n')
        put(self.wrapper, SAMPLE, 0o755)
        put(self.volume / 'tailscaled.state', b'dummy-identity')

    def adopt(self, success=True):
        result = subprocess.run([self.helper], capture_output=True, env=dict(os.environ, LAB=str(self.root)))
        self.assertEqual(result.returncode == 0, success, result.stderr)
        self.assertNotIn(b'dummy-identity', result.stdout + result.stderr)
        self.assertFalse(list(self.marker.parent.glob('.fedora-vps-vpn.*')))

    def test_service_order(self):
        self.assertTrue(os.access(HELPER, os.X_OK))
        old = (UNITS / 'vps-tailscale.service.d/10-native.conf').read_text()
        self.assertIn('ConditionPathExists=!/usr/libexec/fedora-vps-vpn', old)
        unit = (UNITS / 'tailscaled.service.d/10-fedora-vps.conf').read_text()
        self.assertIn('Requires=fedora-vps-vpn.service', unit)
        self.assertIn('After=fedora-vps-vpn.service', unit)
        self.assertIn('ConditionVirtualization=!container', unit)
        once = (UNITS / 'fedora-vps-vpn.service').read_text()
        self.assertIn('ConditionPathExists=!/var/lib/fedora-vps-vpn.imported', once)
        self.assertIn('ExecStart=/usr/libexec/fedora-vps-vpn', once)
        self.assertIn('enable tailscaled.service', (UNITS.parent / 'system-preset/00-fedora-vps.preset').read_text())

    def test_fresh_host_needs_no_podman(self):
        self.adopt()
        self.assertFalse(self.native.exists())
        self.assertFalse(self.log.read_text())

    def test_migration_and_stock_rollback(self):
        self.stock()
        put(self.volume / 'certs/key', b'fake')
        put(self.volume / 'tka-profiles/instance/file', b'fake')
        put(self.volume / 'files/received', b'download')
        self.native.mkdir()
        self.adopt()
        self.assertTrue(self.marker.exists())
        self.assertIn(f'-RF {self.native}', self.log.read_text())
        self.assertEqual(stat.S_IMODE(self.native.stat().st_mode), 0o700)
        for name in ('tailscaled.state', 'certs/key', 'tka-profiles/instance/file'):
            self.assertEqual((self.native / name).read_bytes(), (self.volume / name).read_bytes())
            self.assertEqual(stat.S_IMODE((self.native / name).stat().st_mode), 0o600)
        self.assertFalse((self.native / 'files').exists())
        self.assertEqual(subprocess.check_output([self.wrapper, 'status']), b'native status\n')
        # Switching back to the stock deployment removes the /usr helper.
        self.helper.unlink()
        self.assertEqual(subprocess.check_output([self.wrapper, 'prepare-image']), b'stock prepare-image\n')
        self.assertEqual(self.quadlet.read_bytes(), b'fixture\n')
        self.assertEqual((self.volume / 'tailscaled.state').read_bytes(), b'dummy-identity')

    def test_reboots_leave_newer_state_and_custom_launcher_alone(self):
        self.stock()
        put(self.wrapper, b'# operator edit', 0o755)
        self.adopt()
        self.assertEqual(self.wrapper.read_bytes(), b'# operator edit')
        put(self.native / 'tailscaled.state', b'rotated')
        self.volume.rename(self.root / 'unavailable')
        self.adopt()
        self.assertEqual((self.native / 'tailscaled.state').read_bytes(), b'rotated')
        self.assertEqual(self.log.read_text().count('podman'), 1)

    def test_removed_identity_is_not_reimported(self):
        self.stock()
        self.adopt()
        (self.native / 'tailscaled.state').unlink()
        self.adopt()
        self.assertFalse((self.native / 'tailscaled.state').exists())

    def test_existing_native_is_authoritative(self):
        self.stock()
        put(self.native / 'tailscaled.state', b'existing')
        self.adopt()
        self.assertNotIn('podman', self.log.read_text())
        self.assertEqual((self.native / 'tailscaled.state').read_bytes(), b'existing')

    def test_unavailable_volume_or_missing_state(self):
        put(self.quadlet, b'fixture')
        self.adopt(False)
        self.volume.mkdir()
        self.adopt(False)
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.native.exists())

    def test_symlinks_refused(self):
        self.stock()
        (self.volume / 'certs').symlink_to(self.wrapper)
        self.adopt(False)
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.native.exists())
        self.assertEqual(self.wrapper.read_bytes(), SAMPLE)
        self.native.symlink_to(self.volume, target_is_directory=True)
        self.adopt(False)
        self.assertFalse(self.marker.exists())

    def test_invalid_native_state_blocks_import(self):
        self.stock()
        put(self.native / 'tailscaled.state', b'')
        self.adopt(False)
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.log.read_text())
        self.assertEqual(self.wrapper.read_bytes(), SAMPLE)

    def test_unrelated_data_is_never_overwritten(self):
        self.stock()
        put(self.native / 'unrelated', b'keep')
        self.adopt(False)
        self.assertEqual((self.native / 'unrelated').read_bytes(), b'keep')
        self.assertFalse(self.marker.exists())

    def test_retry_after_label_failure(self):
        self.stock()
        self.wrapper.unlink()
        (self.root / 'deny').touch()
        self.adopt(False)
        self.assertFalse(self.marker.exists())
        (self.root / 'deny').unlink()
        self.adopt()
        self.assertTrue(self.marker.exists())
        self.assertEqual(self.log.read_text().count('podman'), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
