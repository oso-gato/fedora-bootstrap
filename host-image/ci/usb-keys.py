"""Type the synthetic target confirmation on QEMU's actual virtual keyboard."""
import json
import socket
import sys
import time

with socket.socket(socket.AF_UNIX) as conn:
    conn.settimeout(8)
    conn.connect(sys.argv[1])
    file = conn.makefile("rb")
    assert "QMP" in json.loads(file.readline())

    def run(name, arguments=None):
        conn.sendall(json.dumps({"execute":name, "arguments":arguments or {}}).encode() + b"\n")
        while True:
            obj = json.loads(file.readline())
            if "event" not in obj:
                assert "return" in obj, obj
                return

    run("qmp_capabilities")
    for char in "ERASE STRIX_SYSTEM\n":
        keys = {" ": ["spc"], "_": ["shift","minus"], "\n": ["ret"]}.get(char, ["shift", char.lower()])
        run("send-key", {"keys":[{"type":"qcode", "data":k} for k in keys], "hold-time":40})
        time.sleep(0.12)
