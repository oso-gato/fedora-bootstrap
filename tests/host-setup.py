#!/usr/bin/env python3
"""Exercise the real login and staging scripts on private paths with no system bus, OS edits or account."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
with TemporaryDirectory() as directory:
    lab = Path(directory)
    state = lab / "home/.codex-box"
    marker = state / "host-initialized"
    ready = lab / "var/lib/codex-coreos/ready"
    receipt = ready.with_name("switch-requested")
    joined = lab / "var/lib/vps-tailnet-joined"
    guided = lab / "etc/codex-host/auto-stage"
    native = lab / "usr/libexec/fedora-vps-image"
    strix = native.with_name("fedora-strix-image")
    for d in ("bin", "home", "run", "etc/codex-host", "var/lib/codex-coreos", "usr/local/bin", "usr/local/libexec", "usr/libexec"):
        (lab / d).mkdir(parents=True, exist_ok=True)
    (lab / "run/ostree-booted").touch()

    for script in ("host-setup", "activate-vps"):
        data = (root / "coreos" / script).read_text()
        data = data.replace("export PATH=/usr/local/bin:/usr/bin:/usr/sbin", 'export PATH="$LAB/bin:/usr/bin"')
        data = data.replace("export PATH=/usr/bin:/usr/sbin", 'export PATH="$LAB/bin:/usr/bin"')
        for base in ("/run/", "/var/lib/", "/usr/local/", "/usr/libexec/", "/etc/codex-host/", "/etc/strix/", "/etc/machine-id"):
            data = data.replace(base, str(lab)+base)
        data = data.replace("$EUID == 0", "1 == 1")
        (lab / script).write_text(data)
    fixture = lab / "fixture"
    fixture.write_text(r'''#!/usr/bin/bash
set -eu
tool=${0##*/}
echo "$tool $*" >>"$LAB/trace"
case "$tool" in
    id) echo core ;;
    getenforce) echo Enforcing ;;
    sudo) [[ $1 == -n && $2 == "$LAB/"* || $2 == systemctl ]]; shift; exec "$@" ;;
    vps-join) if [[ $CASE != skip ]]; then touch "$LAB/var/lib/vps-tailnet-joined"; fi ;;
    ip) echo '[{"addr_info":[{"local":"100.64.0.5"}]}]' ;;
    tailscale) [[ $1 == wait ]] || echo 100.64.0.5 ;;
    vps-image) [[ $1 == bootstrap ]] ;;
    codex-box)
        case "$*" in
            'login status') test -e "$LAB/logged-in" ;;
            'login --device-auth')
                [[ $CASE != interrupted ]] || exit 130
                if [[ $CASE != unconfirmed ]]; then touch "$LAB/logged-in"; fi ;;
            'init-host') [[ $CASE != incomplete ]] ;;
            *) exit 2 ;;
        esac ;;
    systemctl)
        if [[ $1 == start && $CASE != build-failed ]]; then touch "$LAB/var/lib/codex-coreos/ready"; fi
        [[ $CASE != service-failed ]] ;;
    fedora-vps-image) [[ $1 == switch && $CASE != unsigned ]] ;;
    bootc) [[ $* == 'status --json' ]]; cat "$LAB/deployment" ;;
    systemd-run) [[ $* == *'--on-active=5s /usr/bin/systemctl reboot' ]] ;;
    *) exit 2 ;;
esac
''')
    fixture.chmod(0o755)
    for tool in ("id", "getenforce", "sudo", "ip", "systemctl", "systemd-run", "bootc", "codex-box", "tailscale"):
        (lab / "bin" / tool).symlink_to(fixture)
    for tool in ("bin/vps-join", "bin/vps-image", "bin/tailscale", "libexec/fedora-vps-image"):
        (lab / "usr/local" / tool).symlink_to(fixture)

    def run(case, good=True, private=True, stage=False):
        trace = lab / "trace"
        trace.write_text("")
        address = "100.64.0.5" if private else "192.0.2.44"
        env = dict(HOME=str(lab/"home"), PATH="/usr/bin", LAB=str(lab), CASE=case, SHELL="/usr/bin/bash",
                   SSH_CONNECTION=f"100.64.0.2 4250 {address} 22")
        cmd = ["bash", "activate-vps"] if stage else ["script", "-qec", "bash host-setup --auto", "/dev/null"]
        ret = subprocess.run(cmd, cwd=lab, env=env, input="", text=True, capture_output=True, timeout=10)
        calls = trace.read_text()
        assert (ret.returncode == 0) == good, (case, ret.stdout, ret.stderr, calls)
        print("PASS host setup", case)
        return calls

    guided.touch()
    assert "vps-image" not in run("skip") and not joined.exists()
    assert "vps-image" not in run("public", private=False) and joined.exists()
    assert "vps-image bootstrap" in run("confirmed")
    digest = "sha256:" + "a"*64
    for case in ("build-failed", "unsigned", "foreign", "rollback", "missing", "staged"):
        deployment = {"spec": {"bootOrder": "rollback" if case == "rollback" else "default"},
                      "status": {"booted": {"image": {"image": {"image": "quay.io/fedora/fedora-coreos:stable"}}}}}
        if case != "missing":
            repo = "strix" if case == "foreign" else "vps"
            target = f"ghcr.io/oso-gato/fedora-host-images/{repo}@{digest}"
            deployment["status"]["staged"] = {"image": {"image": {"image": target}, "imageDigest": digest}}
        (lab / "deployment").write_text(json.dumps(deployment))
        calls = run(case, case == "staged", stage=True)
        assert (case == "staged") == receipt.exists() == ("systemd-run " in calls)
    assert receipt.read_text().strip() == digest
    assert "vps-image bootstrap" not in run("stock-recovery")
    assert "systemd-run" not in run("no-second-reboot", False, stage=True)
    native.symlink_to(fixture)
    for case in ("service-failed", "interrupted", "unconfirmed", "incomplete"):
        calls = run(case, False)
        if case != "incomplete":
            assert "init-host" not in calls
        assert not marker.exists()
    calls = run("resume")
    assert "init-host" in calls and "device-auth" not in calls and marker.exists()
    assert "codex-box" not in run("quiet")
    native.unlink()
    strix.symlink_to(fixture)
    marker.unlink()
    (lab / "logged-in").unlink()
    ready.unlink()
    calls = run("strix")
    assert "init-host" in calls and "device-auth" in calls and "vps-image bootstrap" not in calls and marker.exists()
    (lab/"etc/strix").mkdir()
    (lab/"etc/strix/data.json").write_text("{}")
    machine = lab/"etc/machine-id"
    for version in ("first", "second"):
        machine.write_text(version)
        joined.unlink()
        ready.unlink()
        assert "vps-join" in run("skip") and not joined.exists()
        calls = run("reused-home-" + version)
        assert "vps-join" in calls and "init-host" in calls and "device-auth" not in calls and ready.exists()
        assert "codex-box" not in run("same-install-" + version)
