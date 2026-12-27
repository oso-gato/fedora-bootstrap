"""Never open a device or run sudo. Model the diskutil and dd interfaces with private files."""
import io
import hashlib
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"coreos"))
import usb_macos as writer

GOOD=dict(DeviceIdentifier="disk9",DeviceNode="/dev/disk9",WholeDisk=True,Internal=False,
          BusProtocol="USB",Ejectable=True,RemovableMedia=True,WritableMedia=True,
          DeviceBlockSize=512,TotalSize=16*10**9,DeviceTreePath="test-path",MediaName="mock stick")
SIZE=1024*1024+2048


class Flash(unittest.TestCase):
    def test_filter_and_ambiguity(self):
        self.assertEqual(writer.identity(GOOD,"disk9",SIZE),("disk9",16*10**9,"test-path","mock stick"))
        for k, v in dict(DeviceIdentifier="disk8",DeviceNode="/dev/disk99",WholeDisk=False,Internal=True,
                         BusProtocol="SATA",Ejectable=False,RemovableMedia=False,WritableMedia=False,
                         DeviceBlockSize=4096,TotalSize=512,DeviceTreePath="",MediaName="").items():
            self.assertIsNone(writer.identity({**GOOD,k:v},"disk9",SIZE))
            self.assertIsNone(writer.identity({key:value for key,value in GOOD.items() if key!=k},"disk9",SIZE))
        self.assertIsNone(writer.identity({**GOOD,"TotalSize":2*10**12},"disk9",SIZE))
        for unsafe in ("disk0","disk9s1","../disk9","disk9 --arg", "/dev/rdisk9", "disk1\n"):
            self.assertIsNone(writer.identity({**GOOD,"DeviceIdentifier":unsafe},"disk9",SIZE))
        with patch.object(writer,"disk_info",side_effect=[{"WholeDisks":["disk9","disk8"]},
                         GOOD,{**GOOD,"DeviceIdentifier":"disk8","DeviceNode":"/dev/disk8"}]):
            with self.assertRaises(ValueError):writer.stick(SIZE)

    def simulate(self,case):
        data=os.urandom(SIZE)
        digest=hashlib.sha256(data).hexdigest()
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"sample.iso"
            path.write_bytes(data if case!="changed-iso" else bytes(SIZE))
            real_stat=os.stat
            calls=[]
            generation=0
            def info(*args):
                nonlocal generation
                if args[0]=="list":
                    self.assertEqual(args,("list","-plist","external","physical"))
                    generation+=1
                    return {"WholeDisks":["disk9"]}
                self.assertEqual(args,("info","-plist","/dev/disk9"))
                other=case=="swapped" and generation>2
                return {**GOOD,"DeviceTreePath":"replacement" if other else "test-path"}

            def stat_info(name,**kwargs):
                if name=="/dev/rdisk9":return SimpleNamespace(st_mode=stat.S_IFCHR)
                return real_stat(name,**kwargs)

            def run(cmd,**kwargs):
                self.assertIn(cmd,([writer.SUDO,"-v"],[writer.DISKUTIL,"unmountDisk","/dev/disk9"],
                                   [writer.DISKUTIL,"eject","/dev/disk9"]))
                calls.append(cmd[1])
            class Pipe(io.BytesIO):
                def close(stream):
                    self.assertEqual(stream.getvalue(),data)
                    super(Pipe,stream).close()
            class Process:
                def __init__(proc,cmd,**kwargs):
                    self.assertEqual(cmd[:3],[writer.SUDO,"-n",writer.DD])
                    calls.append(cmd[3])
                    if cmd[3]=="of=/dev/rdisk9":
                        proc.stdin=Pipe()
                    else:
                        self.assertEqual(cmd[3],"if=/dev/rdisk9")
                        self.assertEqual(int(cmd[4].split("=")[1])*int(cmd[5].split("=")[1]),SIZE)
                        output=data if case=="ok" else (data[:-512] if case=="short" else bytes(SIZE))
                        proc.stdout=io.BytesIO(output)
                def __enter__(proc):return proc
                def __exit__(proc,*exc):pass
                def wait(proc):return 1 if case=="write-fails" else 0

            answer={"abort":"","wrong":"ERASE USB disk8"}.get(case,"ERASE USB disk9")
            with patch.object(writer,"disk_info",side_effect=info),patch.object(sys,"platform","darwin"), \
                 patch("os.geteuid",return_value=1000),patch("builtins.input",return_value=answer), \
                 patch("os.stat",side_effect=stat_info),patch("os.sync"), \
                 patch("subprocess.run",side_effect=run),patch("subprocess.Popen",Process):
                if case in ("ok","abort"):writer.write(path,digest)
                else:
                    with self.assertRaises(ValueError):writer.write(path,digest)
            self.assertEqual("eject" in calls,case=="ok")
            self.assertEqual("of=/dev/rdisk9" in calls,case in ("ok","short","corrupt","write-fails"))
            if case in ("abort","wrong","changed-iso"):self.assertFalse(calls)

    def test_confirmation_recheck_and_readback(self):
        for case in ("ok","wrong","abort","swapped","short","corrupt","changed-iso","write-fails"):
            with self.subTest(case=case):self.simulate(case)


if __name__=="__main__":
    unittest.main(verbosity=2)
