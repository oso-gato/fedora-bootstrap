#!/usr/bin/env python3
"""Pure preflight, Ignition and deployment contract tests. No privileges or network."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "coreos"))
import plan
import ignition
import strix


class PlanTests(unittest.TestCase):
    def test_strix_prepare_extracted_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            stage = d / "Strix media"
            stage.mkdir()
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(d / "key")], check=True)
            cmd = [sys.executable, "-B", str(ROOT / "coreos/strix.py"), "--public-key", "key.pub",
                   "--prepare", str(stage)]
            ign = stage / "strix.ign"
            script = stage / "coreos" / "strix-install"
            data = b"candidate" * 140000
            raw = stage / "strix.raw.zst"
            bundle = stage / "SHA256SUMS.sigstore.json"
            raw.write_bytes(data)
            (stage / "SHA256SUMS").write_text(f"{hashlib.sha256(data).hexdigest()}  strix.raw.zst\n")

            def refused():
                self.assertNotEqual(subprocess.run(cmd, cwd=d, capture_output=True).returncode, 0)
                self.assertFalse(ign.exists())
                self.assertFalse(script.exists())

            refused()  # Trial ZIP with no signature bundle.
            bundle.write_text("{}")
            refused()
            bundle.write_text('{"testOnly":true}')  # Only the live installer verifies signatures.
            raw.write_bytes(b"changed")
            refused()
            raw.write_bytes(data)
            (stage / "coreos").symlink_to(d, target_is_directory=True)
            refused()
            (stage / "coreos").unlink()
            subprocess.run(cmd, cwd=d, check=True, capture_output=True)
            self.assertEqual(raw.read_bytes(), data)
            self.assertEqual(script.read_bytes(), (ROOT / "coreos/strix-install").read_bytes())
            self.assertEqual(0o700, script.stat().st_mode & 0o777)
            self.assertEqual(0o600, ign.stat().st_mode & 0o777)
            key = plan.public_key((d / "key.pub").read_text())
            self.assertEqual(ign.read_bytes(), ignition.encode(strix.config(key)))
            self.assertNotEqual(subprocess.run(cmd, cwd=d, capture_output=True).returncode, 0)
            self.assertEqual(ign.read_bytes(), ignition.encode(strix.config(key)))
            self.assertEqual(script.read_bytes(), (ROOT / "coreos/strix-install").read_bytes())

    def test_strix_keep_local_disks_and_network_out_of_ignition(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "test-comment",
                            "-f", str(d / "operator")], check=True)
            key = plan.public_key((d / "operator.pub").read_text())
            cmd = [sys.executable, "-B", str(ROOT / "coreos/strix.py"), "--public-key", "operator.pub"]
            out = d / "strix.ign"
            subprocess.run(cmd, cwd=d, check=True, capture_output=True)
            content = out.read_bytes()
            self.assertEqual(0o600, out.stat().st_mode & 0o777)
            self.assertNotEqual(subprocess.run(cmd, cwd=d, capture_output=True).returncode, 0)
            self.assertEqual(content, out.read_bytes())
            cfg = json.loads(content)
            self.assertEqual(cfg, strix.config(key))
            self.assertEqual(cfg["passwd"], {"users": [{"name": "core", "sshAuthorizedKeys": [key]}]})
            self.assertEqual(set(cfg["ignition"]), {"version"})
            self.assertEqual(set(cfg["storage"]), {"files"})
            files = {f["path"]: base64.b64decode(f["contents"]["source"].split(",", 1)[1], validate=True)
                     for f in cfg["storage"]["files"]}
            self.assertEqual(len(files), len(cfg["storage"]["files"]))
            self.assertEqual(files["/etc/hostname"], b"strix\n")
            self.assertEqual(files["/var/usrlocal/bin/host-setup"], (ROOT / "coreos/host-setup").read_bytes())
            self.assertEqual(files["/var/usrlocal/bin/codex-box"], (ROOT / "codex-box").read_bytes())
            self.assertTrue(any(u["name"] == "codex-firstboot.service" and u["enabled"]
                                for u in cfg["systemd"]["units"]))
            self.assertTrue(all(p.startswith(("/etc/", "/var/usrlocal/")) for p in files))
            self.assertFalse(any("NetworkManager" in p or "tailscale" in p or "vps-image" in p or
                                 "auto-stage" in p or "activate-vps" in p for p in files))
            for kwargs in (dict(native=False), dict(native=True, guided=True)):
                with self.assertRaises(ValueError):
                    ignition.installed(key, None, "strix", strix=True, **kwargs)
            with self.assertRaises(ValueError):
                ignition.installed(key, "vps network", "strix", native=True, strix=True)

    def setUp(self):
        self.root = {"name": "vda4", "type": "part", "mountpoints": ["/"],
                     "partuuid": "4565c816-fd2c-455c-b45f-ed9480db6578"}
        self.disk = {"name": "vda", "type": "disk", "size": 200 * 1024**3,
                     "ro": False, "rm": False, "log-sec": 512, "children": [self.root]}

    def test_binds_whole_disk_to_its_root_partition(self):
        decision = plan.disk_plan([self.disk, {"type": "rom"}], "/dev/vda4")
        self.assertEqual(decision, {"device": "/dev/vda", "bytes": self.disk["size"],
                                    "root_partuuid": self.root["partuuid"], "parts": 1})

    def test_ram_swap_is_never_an_install_target(self):
        ram = {"type": "disk", "name": "zram0", "mountpoints": ["[SWAP]"]}
        self.assertEqual(plan.disk_plan([ram, self.disk], "/dev/vda4")["device"], "/dev/vda")
        for extra in ({"name": "vdb"}, {"name": "zram0-test"}, {"mountpoints": ["/srv"]},
                      {"children": [self.root]}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                plan.disk_plan([self.disk, {**ram, **extra}], "/dev/vda4")
        with self.assertRaises(ValueError):
            plan.disk_plan([ram], "/dev/zram0")

    def test_rejects_uncertain_or_busy_storage(self):
        for changes in [{"size": 1}, {"name": "../vda"}, {"rm": True}, {"ro": True},
                        {"log-sec": 4096}, {"type": "raid"}, {"children": []},
                        *[{"children": [{**self.root, **p}]} for p in
                          ({"partuuid": ""}, {"type": "lvm"}, {"children": [{"type": "crypt"}]},
                           {"mountpoints": ["/srv/database"]})]]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                plan.disk_plan([{**self.disk, **changes}], "/dev/vda4")
        with self.assertRaises(ValueError):
            plan.disk_plan([self.disk, self.disk], "/dev/vda4")
        with self.assertRaises(ValueError):
            plan.disk_plan([self.disk], "/dev/sda3")

    def test_dhcp_is_not_a_lease_copy(self):
        self.assertEqual(plan.family(4, "auto", ["192.0.2.44/24"], ["192.0.2.1"], []),
                         "[ipv4]\nmethod=auto\n")

    def test_manual(self):
        fixed = plan.family(4, "manual", ["192.0.2.44/24"], ["192.0.2.1"], ["192.0.2.2"])
        self.assertIn("gateway=192.0.2.1\n", fixed)
        self.assertIn("dns=192.0.2.2;\n", fixed)
        narrow = plan.family(4, "manual", ["192.0.2.44/32"], ["198.51.100.1"], ["198.51.100.2"])
        self.assertIn("route1=0.0.0.0/0,198.51.100.1\nroute1_options=onlink=true", narrow)
        self.assertIn("gateway=fe80::1", plan.family(6, "manual", ["2001:db8::4/64"], ["fe80::1"], []))

    def test_refuses_incomplete_or_injected_network(self):
        for mode, addresses, gateways, servers in (
                ("shared", [], [], []), ("manual", ["192.0.2.44/24"], [], ["192.0.2.2"]),
                ("manual", ["192.0.2.44/24"], ["192.0.2.1"], ["127.0.0.53"]),
                ("manual", ["192.0.2.44/24"], ["192.0.2.1"], []),
                ("manual", ["192.0.2.44/24"], ["192.0.2.1\n[proxy]"], ["192.0.2.2"])):
            with self.assertRaises(ValueError):
                plan.family(4, mode, addresses, gateways, servers)

    def test_key_and_configs(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-C", "drop-this-comment",
                            "-q", "-f", str(folder / "test")], check=True)
            public = (folder / "test.pub").read_text()
            key = plan.public_key(public)
            self.assertNotIn("drop-this-comment", key)
            for bad in [public * 2, (folder / "test").read_text(), "command=bad " + public,
                        "ssh-rsa bad", ""]:
                with self.assertRaises(ValueError):
                    plan.public_key(bad)
            network = "[ipv4]\nmethod=auto\n"
            ignition.render(folder, key, network, plan.disk_plan([self.disk], "/dev/vda4"))
            hostdata, livedata = ((folder / (role + ".ign")).read_bytes() for role in ("host", "live"))
            host, live = map(json.loads, (hostdata, livedata))
            for cfg in (host, live):
                self.assertEqual(cfg["passwd"]["users"], [{"name": "core", "sshAuthorizedKeys": [key]}])
                self.assertEqual(set(cfg["ignition"]), {"version"})
                self.assertEqual(set(cfg["storage"]), {"files"})
                names = [entry["path"] for entry in cfg["storage"]["files"]]
                self.assertEqual(len(names), len(set(names)))
                self.assertTrue(all(p.startswith(("/etc/", "/var/usrlocal/")) for p in names))
            def files(cfg):
                return {f["path"]: base64.b64decode(f["contents"]["source"].split(",", 1)[1],
                                                    validate=True) for f in cfg["storage"]["files"]}
            dest, ram = files(host), files(live)
            self.assertEqual(ram["/etc/vps/host.ign"], hostdata)
            self.assertEqual(json.loads(ram["/etc/vps/identity.json"])["sha256"],
                             hashlib.sha256(hostdata).hexdigest())
            self.assertEqual(dest["/var/usrlocal/bin/codex-box"], (ROOT / "codex-box").read_bytes())
            hook = "/etc/profile.d/95-vps-bootstrap.sh"
            self.assertEqual(ram[hook], (ROOT / "coreos/login.sh").read_bytes())
            self.assertEqual(dest[hook], ram[hook])
            for cfg in (host, live):
                self.assertEqual([f["mode"] for f in cfg["storage"]["files"] if f["path"] == hook], [0o644])
            self.assertNotIn(b"tskey-auth-test-vpn-key", b"".join([*ram.values(), *dest.values()]))
            modes = {f["path"]: f["mode"] for f in host["storage"]["files"]}
            for target, source in (
                ("/var/usrlocal/bin/vps-join", ROOT / "coreos/vps-join"),
                ("/var/usrlocal/bin/vps-image", ROOT / "coreos/vps-image"),
                ("/var/usrlocal/libexec/fedora-vps-image",
                 ROOT / "host-image/vps/rootfs/usr/libexec/fedora-vps-image"),
            ):
                self.assertEqual(dest[target], source.read_bytes())
                self.assertEqual(modes[target], 0o755)
                self.assertNotIn(target, ram)
            self.assertIn(b"ConditionPathExists=!/usr/libexec/fedora-vps-vpn",
                          dest["/etc/containers/systemd/vps-tailscale.container"])
            self.assertEqual(dest["/etc/NetworkManager/system-connections/vps.nmconnection"], network.encode())
            self.assertNotIn("/var/usrlocal/bin/install-coreos", dest)
            self.assertNotIn("install-coreos", json.dumps(live["systemd"]))
            self.assertNotIn(b"PRIVATE KEY", b"".join([*ram.values(), *dest.values()]))
            self.assertNotIn(b"rpm-ostree install", b"".join(dest.values()))
            self.assertNotIn(b"dnf ", dest["/var/usrlocal/libexec/codex-firstboot"])
            self.assertNotIn(b"/var/run/docker.sock", b"".join(dest.values()))
            self.assertNotIn(b"podman.sock", b"".join(dest.values()))
            self.assertNotIn(b"--privileged", b"".join(dest.values()))
            # Direct RAW first boot shares the agent and network, but the
            # image itself already supplies the updater and native Tailscale.
            direct = ignition.installed(key, network, "fedora-vps", native=True)
            self.assertEqual(direct["systemd"], host["systemd"])
            self.assertEqual(direct["passwd"], host["passwd"])
            omitted = {
                "/var/usrlocal/libexec/fedora-vps-image",
                "/var/usrlocal/share/codex-coreos/Tailscale.Containerfile",
                "/var/usrlocal/share/codex-coreos/install-vpn.sh",
                "/var/usrlocal/bin/tailscale",
                "/etc/containers/systemd/vps-tailscale.container",
            }
            self.assertEqual(set(dest) - files(direct).keys(), omitted)
            self.assertEqual(files(direct), {k: v for k, v in dest.items() if k not in omitted})


if __name__ == "__main__":
    unittest.main()
