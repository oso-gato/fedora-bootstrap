"""Exercise the real read-only drive guard against synthetic lsblk output."""
import copy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

base = Path(__file__).resolve().parents[2] / "coreos"
sys.path.insert(0, str(base))
import strix_usb as usb

serial = "SYNTHETIC_DATA"
plan = usb.strix_data.plan(usb.drive_id(serial))
parts = json.loads(plan)["parts"]
disk = dict(path="/dev/nvme3n1", serial=serial, type="disk", rm=False, ro=False, pttype="gpt",
            size=4000000000000, mountpoints=[None], children=[], **{"log-sec":512})
for p in parts:
    disk["children"].append(dict(path=disk["path"] + "p" + str(p["n"]), partn=p["n"], start=p["start"],
        label=p["label"], partlabel=p["partlabel"], uuid=p["uuid"], fstype="xfs", type="part", ro=False,
        size=p["size"] or (disk["size"]-p["start"]*512-2**20),mountpoints=[None]))
assert [p["size"] for p in disk["children"][:3]] == [n*2**30 for n in (2000,825,825)]
assert [p["start"]//2048 for p in parts] == [1,2048001,2892801,3737601]
with TemporaryDirectory() as directory:
    lab = Path(directory)
    (lab/"plan").write_bytes(plan)
    (lab/"uuids").mkdir()
    for part in disk["children"]:
        target = lab / Path(part["path"]).name
        target.touch()
        (lab/"uuids"/part["uuid"]).symlink_to(target)
    body=(base/"strix-data").read_text().replace("$EUID == 0","1 == 1")
    body=body.replace("plan=/etc/strix/data.json",'plan="$LAB/plan"')
    body=body.replace("udevadm settle --timeout=35",":")
    body=body.replace("topology=$(lsblk ", 'topology=$(fixture ')
    body=body.replace("/dev/disk/by-uuid/", "$LAB/uuids/").replace('== "$path"','== "$LAB/${path##*/}"')
    body='fixture() { cat "$LAB/devices"; }\n'+body
    def check(name, candidate, expected=False):
        (lab/"devices").write_text(json.dumps(dict(blockdevices=candidate)))
        result = subprocess.run(["bash","-c",body,"--","verify"],capture_output=True,text=True,
                                timeout=6,env={"LAB":directory})
        assert (result.returncode == 0) == expected,(name,result)
        assert serial not in result.stdout+result.stderr
        print("PASS data guard",name)

    check("complete", [disk], True)
    check("missing", [])
    check("duplicate serial", [disk,dict(disk,path="/dev/nvme4n1")])
    check("blank", [dict(disk,children=[])])
    check("three partitions", [dict(disk,children=disk["children"][:3])])
    # The earlier D7 sizes used exactly the same names and UUIDs as A12.
    # A name/UUID-only installer might silently adopt the wrong layout.
    legacy=copy.deepcopy(disk)
    volumes=legacy["children"]
    for index in (1,2):
        volumes[index]["size"]=750*2**30
        for later in volumes[index+1:]:
            later["start"]-=75*2**21
    volumes[-1]["size"]+=150*2**30
    assert volumes[-1]["start"]*512+volumes[-1]["size"]==legacy["size"]-2**20
    check("unamended 750 GiB layout",[legacy])
    check("foreign UUID clone", [disk,dict(type="disk", path="/dev/sda", uuid=parts[0]["uuid"])])
    for field,bad in (("serial","OTHER_DRIVE"),("size",2000000000000),("pttype","dos"),("ro",True),
                      ("rm",True),("log-sec",4096),("path","/dev/sda")):
        check(field,[{**disk,field:bad}])
    for field,bad in (("mountpoints",["/old"]),("children",[{}]),("size",123),("start",0),
                      ("partlabel","other"),("partn",1),("uuid","foreign"),("label","other"),
                      ("ro",True),("fstype","ext4"),("path","/dev/nvme0n1p2")):
        altered=copy.deepcopy(disk)
        altered["children"][1][field]=bad
        check("partition "+field,[altered])
    tiny=copy.deepcopy(disk)
    tiny["children"][-1]["size"] //= 2
    check("unexpected free space",[tiny])
    (lab/"uuids"/parts[0]["uuid"]).unlink()
    check("missing by-UUID link",[disk])
