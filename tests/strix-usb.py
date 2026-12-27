"""No network or device access. Exercise the Mac/Linux personalization CLI and hostile inputs."""
from base64 import b64decode
from contextlib import redirect_stdout
import hashlib
import io
import json
import lzma
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from zipfile import ZipFile

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "coreos"))
import strix_usb as usb

QUOTE = chr(96)
RECORD = ("# strix — bare metal\n- unrelated: value to discard\n"
          "- storage: system 2 TB WD_BLACK SN850X, serial ~USB_TEST_SYSTEM~ (boot); "
          "data 4 TB WD_BLACK SN850X, serial ~USB_TEST_DATA~ (home / virtual machines)\n").replace("~", QUOTE)
REV = "7" * 40


def files(cfg):
    return {row["path"]:b64decode(row["contents"]["source"].split(",")[1],validate=True)
            for row in cfg["storage"]["files"]}


def extract(data):
    # Check compression, CPIO record boundaries and names independently of the encoder.
    dec = lzma.LZMADecompressor()
    block = dec.decompress(data)
    assert dec.eof and not any(dec.unused_data) and dec.check == lzma.CHECK_CRC32
    assert len(block) % 512 == 0
    result = {}
    offset = 0
    while True:
        header = block[offset:offset+110]
        assert header[:6] == b"070701"
        fields = [int(header[i:i+8],16) for i in range(6,110,8)]
        name = block[offset+110:offset+110+fields[11]]
        offset = (offset+110+fields[11]+3) & ~3
        if name == b"TRAILER!!!\0":
            assert fields[6] == 0 and not any(block[offset:])
            break
        assert name == b"config.ign\0" and fields[1] == 0o100600 and name not in result
        result[name] = block[offset:offset+fields[6]]
        offset = (offset+fields[6]+3) & ~3
    return result[b"config.ign\0"]


class USB(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bundle = self.root / "Test release"
        self.bundle.mkdir()
        self.iso = self.root / "strix.iso"
        self.sum = self.root / "strix.iso.sha256"
        self.raw = self.bundle / "strix-usb.iso"
        self.metadata = self.bundle / "USB.json"
        self.sign = self.bundle / "USB.sigstore.json"
        self.key = self.root / "operator.pub"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-C", "do-not-include-comment",
                        "-N", "", "-f", str(self.key.with_suffix(""))], check=True)
        self.record = self.root / "record"
        self.record.write_text(RECORD)
        self.start, self.length = 32768, 262144
        self.blank = os.urandom(self.start) + bytes(self.length) + os.urandom(8192)
        self.raw.write_bytes(self.blank)
        self.manifest = dict(format="strix-usb-v1",profile="strix",image="sha256:"+"c"*64,revision=REV,
                             offset=self.start,length=self.length,iso=usb.sha(self.blank),
                             raw="b"*64,setup=usb.setup_hash())
        self.metadata.write_text(json.dumps(self.manifest))
        self.sign.write_text("fixture")
        # This double tests the exact trust arguments. CI additionally uses real Cosign.
        (self.root / "cosign").write_text("""#!/usr/bin/env python3
from pathlib import Path
import sys
assert sys.argv[1:3] == ["verify-blob", "--bundle"]
if Path(sys.argv[3]).read_text()!="fixture":sys.exit(1)
assert sys.argv[4:8]==["--certificate-identity",
  "https://github.com/oso-gato/fedora-bootstrap/.github/workflows/images.yml@refs/heads/main",
  "--certificate-oidc-issuer","https://token.actions.githubusercontent.com"]
assert len(sys.argv)==9 and Path(sys.argv[8]).name=="USB.json"
""")
        (self.root / "cosign").chmod(0o700)

    def run_cli(self, ok=False, options=()):
        result = subprocess.run([sys.executable, "-B", str(BASE/"coreos/strix_usb.py"),
            "--record", str(self.record), "--public-key", str(self.key), "--release", str(self.bundle),
            "--output", str(self.iso), *options], text=True, capture_output=True, timeout=20,
            env={"PATH":str(self.root)+os.pathsep+os.environ["PATH"], "HOME":str(self.root)})
        self.assertEqual(result.returncode==0,ok,result)
        self.assertNotIn("Traceback",result.stderr)
        self.assertNotIn("USB_TEST_",result.stdout + result.stderr)
        self.assertFalse(list(self.root.glob(".strix-*")))
        if not ok:
            self.assertFalse(self.iso.is_file())
            self.assertFalse(self.sum.exists())

    def test_offline_personalization(self):
        self.run_cli(ok=True)
        raw = self.iso.read_bytes()
        self.assertEqual(self.raw.read_bytes(),self.blank)
        self.assertEqual(raw[:self.start],self.blank[:self.start])
        self.assertEqual(raw[self.start+self.length:],self.blank[self.start+self.length:])
        self.assertEqual(self.sum.read_text(),usb.sha(raw)+"  strix.iso\n")
        self.assertEqual(self.iso.stat().st_mode & 0o777,0o600)
        self.assertEqual(self.sum.stat().st_mode & 0o777,0o600)
        live = extract(raw[self.start:self.start+self.length])
        cfg = json.loads(live)
        ls = files(cfg)
        dest = ls["/etc/strix-usb/strix.ign"]
        operator = " ".join(self.key.read_text().split()[:2])
        self.assertEqual(dest,usb.ignition.encode(usb.strix.config(operator)))
        self.assertEqual(cfg["passwd"]["users"][0]["sshAuthorizedKeys"],[operator])
        self.assertEqual(ls["/var/usrlocal/bin/strix-install"], (BASE/"coreos/strix-install").read_bytes())
        self.assertTrue(any(u["name"]=="strix-installer.service" and u["enabled"] for u in cfg["systemd"]["units"]))
        plan = json.loads(ls["/etc/strix-usb/plan.json"])
        self.assertEqual(plan,dict(**usb.drives(RECORD),ignition=usb.sha(dest),raw="b"*64))
        self.assertFalse(any("strix-usb" in p or "strix-install" in p for p in files(json.loads(dest))))
        payload = live + dest + b"".join(ls.values()) + b"".join(files(json.loads(dest)).values())
        for bad in (b"USB_TEST_",b"do-not-include-comment",b"value to discard",b"PRIVATE KEY-----",
                    self.key.with_suffix("").read_bytes(),b"ghp_",b"-----BEGIN OPENSSH"):
            self.assertNotIn(bad,payload)
        self.iso.rename(self.root / "saved")
        self.sum.unlink()
        self.iso.symlink_to(self.root / "not-created")
        self.run_cli()
        self.assertFalse((self.root/"not-created").exists())

    def test_never_replace_any_previous_output(self):
        self.iso.write_bytes(b"existing")
        cmd = [sys.executable, "-B", str(BASE/"coreos/strix_usb.py"), "--output", str(self.iso),
               "--record", str(self.record), "--public-key", str(self.key), "--release", str(self.bundle)]
        result = subprocess.run(cmd, capture_output=True)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(self.iso.read_bytes(),b"existing")
        self.assertIn(b"new .iso",result.stderr)

    def test_rejects_corruption_and_unverified_release(self):
        for fields in ({"offset":0},{"offset":32769},{"offset":True},{"offset":8000000},{"length":256},
                       {"length":-1},{"iso":"0"*64},{"raw":"bad"},{"profile":"vps"},{"setup":"4"*64},
                       {"format":"wrong"},{"image":"other"},{"revision":"short"}):
            with self.subTest(fields=fields):
                self.metadata.write_text(json.dumps({**self.manifest,**fields}))
                self.run_cli()
        self.metadata.write_text(json.dumps(self.manifest))
        self.sign.write_text("wrong")
        self.run_cli()
        self.sign.unlink()
        self.run_cli()
        self.sign.symlink_to(self.metadata)
        self.run_cli()

    def test_refuses_nonempty_embed_area(self):
        data = bytearray(self.blank)
        data[self.start + self.length - 1] = 1
        self.raw.write_bytes(data)
        self.metadata.write_text(json.dumps({**self.manifest,"iso":usb.sha(data)}))
        self.run_cli()

    def test_no_unrecognized_or_ambiguous_drive_inventory(self):
        for value in ("",RECORD+RECORD,RECORD.replace("USB_TEST_DATA","USB_TEST_SYSTEM"),
                      RECORD.replace("2 TB","4 TB"),RECORD.replace("system","data"),
                      RECORD.replace("SN850X","other"),RECORD.replace("USB_TEST_DATA","bad path"),
                      RECORD.replace("USB_TEST_SYSTEM","*"),RECORD.replace("2 TB","2.5 TB")):
            with self.assertRaises(ValueError):
                usb.drives(value)

    def test_check_only_needs_no_media_and_does_not_print_identifiers(self):
        cmd = [sys.executable, "-B", str(BASE/"coreos/strix_usb.py"), "--check",
               "--record", str(self.record), "--public-key", str(self.key)]
        before = sorted(self.root.rglob("*"))
        for extra in ([], ["--flash"], ["--output",str(self.iso)], ["--release",str(self.bundle)], ["--lacp"]):
            result = subprocess.run(cmd + extra, text=True, capture_output=True, timeout=12,
                                    env={"HOME":str(self.root),"PATH":os.environ["PATH"]})
            self.assertEqual(result.returncode==0,not extra,result)
            self.assertEqual(sorted(self.root.rglob("*")),before)
            self.assertNotIn("USB_TEST_",result.stdout+result.stderr)
            self.assertNotIn("SHA256:",result.stdout+result.stderr)
            if not extra:
                self.assertIn("No hardware inspected",result.stdout)
                self.assertIn("GitHub was not checked",result.stdout)

    def test_only_two_inventory_records_and_current_public_key(self):
        args=SimpleNamespace(inventory="user/private-input",public_key=self.key,record=None,lacp=False)
        def api(path,raw=False):
            if path==args.inventory:return dict(private=True,full_name=path,default_branch="main")
            if path==args.inventory+"/git/ref/heads/main":return {"object":{"sha":REV}}
            self.assertTrue(raw)
            entries={"identity/user.keys":self.key.read_text(),"environments/strix.md":RECORD}
            return {args.inventory+"/contents/"+name+"?ref="+REV:text for name,text in entries.items()}[path]
        with patch.object(usb,"api",side_effect=api), patch.object(usb.subprocess,"check_output",return_value=self.key.read_text()):
            self.assertEqual(usb.operator(args)[0],usb.drives(RECORD))
            with redirect_stdout(io.StringIO()) as out, patch.object(usb,"github_key",side_effect=AssertionError):
                self.assertIsNone(usb.operator(args,check=True)[1])
                self.assertIn("supplied public key",out.getvalue())
                args.public_key=None
                self.assertIsNone(usb.operator(args,check=True)[1])
                self.assertIn("GitHub: 1",out.getvalue())
                for secret in ("SHA256:", "USB_TEST_", self.key.read_text().split()[1]):
                    self.assertNotIn(secret,out.getvalue())
        with patch.object(usb,"api",side_effect=api), patch.object(usb.subprocess,"check_output",return_value=""):
            with self.assertRaises(ValueError):usb.operator(args)
            with self.assertRaises(ValueError):usb.operator(args,check=True)
        with patch.object(usb,"api",return_value={"private":False}):
            with self.assertRaises(ValueError):usb.operator(args)

    def test_optional_lacp(self):
        line = "- network (wired): interfaces ~enp1s0~/~enp2s0~, bonded as ~bond0~ — 802.3ad LACP, layer3+4 hash; LAN gateway 192.0.2.1"
        text = RECORD + line.replace("~", QUOTE)
        self.assertEqual(usb.inventory(text,False)[1],())
        disks, ports = usb.inventory(text, True)
        self.assertEqual(ports, ("enp1s0","enp2s0"))
        live = json.loads(usb.live_config("public",disks,"a"*64,ports))
        target = json.loads(files(live)["/etc/strix-usb/strix.ign"])
        for config in (live,target):
            keys = [row for row in config["storage"]["files"] if row["path"].endswith(".nmconnection")]
            self.assertEqual(len(keys),3)
            self.assertEqual([row["mode"] for row in keys],[0o600]*3)
            profiles = b"".join(files(config)[key["path"]] for key in keys)
            self.assertNotIn(b"192.0.2.1",profiles)
            self.assertIn(b"mode=802.3ad",profiles)
            self.assertEqual(profiles.count(b"controller=bond0"),2)
        for invalid in (RECORD, text.replace("enp2s0","enp1s0"), text.replace("enp1s0","../../bad"),
                        text.replace("802.3ad","other"),text.replace("bond0","bridge")):
            with self.assertRaises(ValueError):usb.inventory(invalid,True)

    def test_existing_data_is_opt_in_and_only_the_installed_machine_mounts_it(self):
        line = "- network (wired): interfaces ~enp1s0~/~enp2s0~, bonded as ~bond0~ — 802.3ad LACP, layer3+4 hash"
        self.record.write_text(RECORD + line.replace("~", QUOTE))
        self.run_cli(ok=True, options=("--reuse-data", "--lacp"))
        live = json.loads(extract(self.iso.read_bytes()[self.start:self.start+self.length]))
        embedded = files(live)
        host = json.loads(embedded["/etc/strix-usb/strix.ign"])
        data = embedded["/etc/strix/data.json"]
        watcher = files(host)["/etc/systemd/user/codex-box-checks.service.d/coreos.conf"]
        self.assertIn(b"ExecStartPost=/usr/local/libexec/codex-tools wait-checks",watcher)
        self.assertIn(b"RestartSec=5s",watcher)
        self.assertEqual(data, files(host)["/etc/strix/data.json"])
        self.assertEqual(json.loads(data)["disk"], usb.drives(RECORD)["data"])
        self.assertNotIn(b"USB_TEST_", data)
        self.assertFalse(any(unit["name"].endswith(".mount") for unit in live["systemd"]["units"]))
        mounts = {unit["name"]:unit["contents"] for unit in host["systemd"]["units"] if unit["name"].endswith(".mount")}
        self.assertEqual(set(mounts),{"var-home.mount", "var-lib-containers.mount", "var-lib-libvirt.mount",
                                     "var-log.mount", "etc-libvirt-qemu.mount", "etc-libvirt-storage.mount"})
        self.assertTrue(all("RequiredBy=local-fs.target" in t and "nofail" not in t for t in mounts.values()))
        self.assertTrue(all("Requires=strix-data-check.service" in t for n,t in mounts.items() if n.startswith("var-")))
        self.assertEqual(files(host)["/etc/ssh/authorized_keys.d/core"].decode().strip(),
                         host["passwd"]["users"][0]["sshAuthorizedKeys"][0])
        for cfg in (live,host):
            self.assertEqual(set(cfg["storage"]),{"files"})
            self.assertEqual(len([p for p in files(cfg) if p.endswith(".nmconnection")]),3)
        for key in ("mkfs", "wipefs", "sgdisk", "parted", "xfs_repair"):
            self.assertNotIn(key.encode(),embedded[usb.strix_data.PROGRAM])
        self.assertIn(b"mount -t xfs -o ro,norecovery,noexec,nosuid,nodev",embedded[usb.strix_data.PROGRAM])

    def test_attached_download_is_the_tested_main_run(self):
        payload=io.BytesIO()
        with ZipFile(payload,"w") as z:
            for name in usb.FILES:z.write(self.bundle/name,name)
        archive=payload.getvalue()
        wf={"id":42,"head_branch":"main","head_sha":REV}
        item=dict(id=12,workflow_run=wf,expired=False,name=usb.ARTIFACT,size_in_bytes=len(archive),
                  digest="sha256:"+hashlib.sha256(archive).hexdigest())
        run=dict(**wf,head_repository={"full_name":usb.REPO},status="completed",conclusion="success",
                 path=".github/workflows/images.yml",event="push")
        job=dict(name="release (strix)",run_id=42,head_sha=REV,status="completed",conclusion="success")
        jobs=[job,dict(job,name="release (vps)")]
        def api(path,dest=None):
            if path.endswith("runs/42"):return run
            if path.endswith("runs/42/jobs?filter=latest&per_page=100"):return {"jobs":jobs}
            if path.endswith("artifacts/12/zip"):
                dest.write(archive)
                return
            return {"artifacts":[item]}
        with patch.object(usb,"api",side_effect=api):
            for key,value,obj in (("head_branch","trial",wf),("expired",True,item),("conclusion","cancelled",run),
                                  ("id",22,run),("status","in_progress",run),("run_id",21,job),("head_sha","2"*40,job),
                                  ("status","in_progress",job),("conclusion","failure",job),("conclusion","skipped",job),
                                  ("name","release (vps)",job),
                                  ("path","other",run),("event","pull_request",run),("head_sha","1"*40,run),
                                  ("head_repository",{"full_name":"other/fork"},run),("digest","sha256:"+"0"*64,item)):
                with patch.dict(obj,{key:value}),tempfile.TemporaryDirectory() as tmp:
                    with self.assertRaises(ValueError):usb.get_release(Path(tmp))
            with patch.dict(run,conclusion="failure"),patch.dict(jobs[1],conclusion="failure"),tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(usb.get_release(Path(tmp)),REV)
            with patch.dict(jobs[1],name="release (strix)"),tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(ValueError):usb.get_release(Path(tmp))
            with tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(usb.get_release(Path(tmp)),REV)
                for name in usb.FILES:
                    self.assertEqual((Path(tmp)/name).read_bytes(),(self.bundle/name).read_bytes())


if __name__=="__main__":
    unittest.main(verbosity=2)
