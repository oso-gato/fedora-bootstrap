"""Check the Strix image read-only and without a host network or a connected disk."""
from base64 import b64decode
import hashlib
import io
import json
import lzma
from pathlib import Path
import subprocess
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"coreos"))
import strix_usb as usb

image = "localhost/oso-gato/strix:test"
run = ["sudo","podman","run","--rm","--pull=never","--network=none","--read-only","--cap-drop=all",
       "--security-opt=no-new-privileges","-i",image]
ports=("enp1s0","enp2s0")
config=json.loads(usb.live_config("test",{"system":"0"*64,"data":"1"*64},"2"*64,ports))
profiles=[x for x in config["storage"]["files"] if x["path"].endswith(".nmconnection")]
assert len(profiles)==3
for item in profiles:
    raw=b64decode(item["contents"]["source"].split(",")[1],validate=True)
    name=Path(item["path"]).stem
    data=subprocess.check_output([*run,"nmcli","--offline","connection","modify","connection.id",name],input=raw)
    if name=="strix-bond":
        assert all(x in data for x in (b"mode=802.3ad",b"xmit_hash_policy=layer3+4",b"method=auto")),data
    else:
        assert b"bond0" in data and name.removeprefix("strix-").encode() in data,data
    print("PASS NetworkManager accepted",name)

# Archive regular firmware contents only. Nothing is extracted to the worker filesystem.
script = r'''set -euo pipefail
cd /usr/lib/firmware
files=(mediatek/mt7925/{WIFI_MT7925_PATCH_MCU_1_1_hdr,WIFI_RAM_CODE_MT7925_1_1,BT_RAM_CODE_MT7925_1_1_hdr}.bin*
    rtl_nic/rtl8127a-1.fw* amdgpu/gc_11_5_1_{imu,me,mec,mes1,mes_2,pfp,rlc}.bin*)
for rev in 10 11; do
    for file in amdnpu/17f0_$rev/npu{_7,}.sbin{,.xz,.zst}; do
        if [[ -s $file ]]; then files+=("$file"); break; fi
    done
done
tar -chf - "${files[@]}"
'''
data=subprocess.check_output([*run,"bash","-ec",script])
length=0
with tarfile.open(fileobj=io.BytesIO(data)) as archive:
    for info in archive:
        assert info.isfile() or info.islnk()
        name = info.name
        payload = archive.extractfile(info).read()
        if name.endswith(".xz"):
            name, payload = name[:-3],lzma.decompress(payload)
        elif name.endswith(".zst"):
            name = name[:-4]
            payload = subprocess.check_output(["zstd","-qdc"],input=payload)
        assert payload
        print("FIRMWARE",hashlib.sha256(payload).hexdigest(),len(payload),name)
        length+=1
assert length>=13
