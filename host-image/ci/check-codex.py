"""Isolated VM only. Exercise the installed Codex server with a local test responder."""
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import tempfile
import threading
import time

from local_model import LocalModel

slot = os.environ.get("CONTAINER_ID")
helper = "/usr/local/bin/codex-box-sessions"
if (slot not in ("codex-box", "codex-box-next") or not Path("/run/codex-box-host.md").is_file()
        or Path("/sys/block/vda/serial").read_text().strip() != "FCOS_CI_ONLY"
        or (Path.home() / ".codex/auth.json").exists()
        or any(os.getenv(k) for k in ("OPENAI_API_KEY", "CODEX_API_KEY"))):
    raise SystemExit("Requires a disposable host agent without user credentials")

read = "distrobox-host-exec cat /etc/os-release"
reason = "Read the OS release on the disposable CoreOS test guest once?"
local = "echo BOX-SHELL; command -v distrobox-host-exec && command -v host-spawn && id -un"
packets = []
guide = (Path.home() / ".codex-box/host/AGENTS.md").read_text()
assert guide == Path("/run/codex-box-host.md").read_text()


def host_release(output):
    return "VARIANT_ID=coreos" in output.replace('"', '')


class Probe(LocalModel):
    received_guide = False

    def reply(self, packet):
        packets.append(packet)
        if len(packets) == 1:
            Probe.received_guide = read in json.dumps(self.context)
            return local
        if len(packets) == 2:
            return read
        if len(packets) == 3 and not host_release(packet.get("output", "")):
            return dict(cmd=read, login=False, yield_time_ms=20000,
                        sandbox_permissions="require_escalated", justification=reason)


def verify(socket, cwd):
    api = runpy.run_path(helper)
    server = api["Server"](socket)
    try:
        if server.call("config/read")["config"]["model_provider"] != "fixture":
            raise RuntimeError("Only the loopback responder may run")
        tid = api["conversation"](server, "host", "probe")
        server.deliver(tid, "command-read", "Check the box tools and read the VM's OS release.")
        deadline = time.monotonic() + 75
        accepted = False
        while len(packets) < 3 or (len(packets) == 3 and not host_release(packets[2].get("output", ""))):
            if time.monotonic() >= deadline:
                raise RuntimeError("Missing Codex tool response")
            try:
                item = json.loads(server.ws.recv(timeout=1))
            except TimeoutError:
                continue
            if "id" not in item or "method" not in item:
                continue
            # Simulate the operator in this offline VM for exactly one fixed
            # diagnostic read. Never accept a rule, a prefix or a different call.
            params = item["params"]
            cmd = shlex.split(params.get("command", ""))
            if (accepted or len(packets) != 3 or item["method"] != "item/commandExecution/requestApproval"
                    or params.get("threadId") != tid or params.get("reason") != reason
                    or params.get("cwd") != str(cwd) or params.get("environmentId") != "local"
                    or cmd not in (["/usr/bin/bash", "-c", read], ["/bin/bash", "-c", read])):
                raise RuntimeError("Unexpected request", item["method"], cmd, params.get("reason"))
            accepted = True
            server.ws.send(json.dumps(dict(id=item["id"], result={"decision": "accept"})))
            print("PASS one-time approval prompt for the exact OS release read on the disposable VM")
        assert Probe.received_guide, "Missing host command guidance in the first turn"
        print("PASS installed host command guidance reached the first Codex turn")
        for result in packets[1:]:
            assert result["type"] == "function_call_output", result["type"]
            print("Tool observation", result["output"][:480])
        box, first, last = (packets[i]["output"] for i in (1, 2, -1))
        assert "exited with code 0" in box and "BOX-SHELL" in box and "/distrobox-host-exec" in box, box
        if not host_release(first):
            assert accepted and len(packets) == 4
            print("PASS ordinary box shell ran and the direct host call required operator approval")
        assert "exited with code 0" in last and host_release(last), last
        print("PASS host Codex received the real CoreOS release through distrobox-host-exec")
    finally:
        server.ws.close()


with tempfile.TemporaryDirectory(dir=Path.home() / ".codex-box") as tmp, \
        ThreadingHTTPServer(("127.0.0.1", 0), Probe) as http:
    home = Path(tmp).resolve()
    cwd = home / ".codex-box/host"
    for directory in (home / ".codex", cwd, home / ".codex-box/builds"):
        directory.mkdir(mode=0o700, parents=True)
    (cwd / "AGENTS.md").write_text(guide)
    os.environ.update(HOME=str(home), CODEX_HOME=str(home / ".codex"), RUST_LOG="warn")
    assert host_release(subprocess.check_output(shlex.split(read), cwd=cwd, text=True, timeout=15))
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
    proc = subprocess.Popen([helper, "host", slot, "serve"], cwd=cwd, stdin=subprocess.DEVNULL)
    try:
        verify(home / ".codex-box" / (slot + ".sock"), cwd)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        http.shutdown()
