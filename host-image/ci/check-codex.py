"""Disposable guest only. Use the installed Codex server and a local test responder."""
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import threading
import time

from local_model import LocalModel

slot = os.environ.get("CONTAINER_ID")
assert slot in ("codex-box", "codex-box-next") and Path("/run/codex-box-host.md").is_file()
assert not (Path.home() / ".codex/auth.json").exists()
assert not any(os.getenv(k) for k in ("OPENAI_API_KEY", "CODEX_API_KEY"))
helper = "/usr/local/bin/codex-box-sessions"
packets = []


class Probe(LocalModel):
    def reply(self, packet):
        packets.append(packet)
        if len(packets) == 1:
            return "distrobox-host-exec cat /etc/os-release"


def verify(socket):
    api = runpy.run_path(helper)
    server = api["Server"](socket)
    try:
        assert server.call("config/read")["config"]["model_provider"] == "fixture"
        tid = api["conversation"](server, "host", "probe")
        server.deliver(tid, "command-read", "Read the host OS release using Distrobox.")
        deadline = time.monotonic() + 45
        while len(packets) < 2:
            try:
                item = json.loads(server.ws.recv(timeout=1))
            except TimeoutError:
                if time.monotonic() >= deadline:
                    raise RuntimeError("No Codex tool response")
                continue
            if "id" in item and "method" in item:
                # Never grant approvals in an unattended test.
                if item["method"] == "item/commandExecution/requestApproval":
                    print("OBSERVED Codex requested approval for the host command. No approval granted.")
                    return
                raise RuntimeError(item["method"])
        result = packets[1]
        assert result["type"] == "function_call_output", result["type"]
        output = result["output"]
        if "exited with code 0" in output and "VARIANT_ID=coreos" in output.replace('"', ''):
            print("PASS host Codex read CoreOS through distrobox-host-exec under the standard session policy")
        elif "Operation not permitted" in output or "Permission denied" in output:
            print("OBSERVED host command permission error", output[:420])
        else:
            raise RuntimeError(output[:420])
    finally:
        server.ws.close()


with tempfile.TemporaryDirectory(dir=Path.home() / ".codex-box") as tmp, \
        ThreadingHTTPServer(("127.0.0.1", 0), Probe) as http:
    home = Path(tmp).resolve()
    cwd = home / ".codex-box/host"
    for directory in (home / ".codex", cwd, home / ".codex-box/builds"):
        directory.mkdir(mode=0o700, parents=True)
    os.environ.update(HOME=str(home), CODEX_HOME=str(home / ".codex"))
    (home / ".codex/config.toml").write_text(f"""
model="local-test"
model_provider="fixture"
check_for_update_on_startup=false
[model_providers.fixture]
name="Loopback"
base_url="http://127.0.0.1:{http.server_port}/v1"
wire_api="responses"
[projects."{cwd}"]
trust_level="trusted"
""")
    threading.Thread(target=http.serve_forever, daemon=True).start()
    proc = subprocess.Popen([helper, "host", slot, "serve"], cwd=cwd,
                            stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        verify(home / ".codex-box" / (slot + ".sock"))
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        http.shutdown()
