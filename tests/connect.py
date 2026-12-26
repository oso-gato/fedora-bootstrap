"""Exercise macOS-compatible reconnects with an inert SSH transport and a real PTY."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as home:
    d = Path(home)
    cli = d / "ssh"
    cli.write_text(r"""#!/usr/bin/env bash
set -eu
[[ "$*" == *'HostKeyAlias=192.0.2.13-coreos-installed'* && $* == *'PasswordAuthentication=no'* ]]
echo called >>"$HOME/trace"
n=$(wc -l <"$HOME/trace")
if (( n == 1 )); then
    [[ $* == *'StrictHostKeyChecking=ask'* && $* == *core@192.0.2.13* && $* == *'auto-stage'* ]]
    [[ $CASE != skip ]]
    exit
fi
[[ $* == *'StrictHostKeyChecking=yes'* ]]
if (( n == 2 )); then
    [[ $* == *core@192.0.2.13* && $* == *'tailscale ip -4'* ]]
    case "$CASE" in
        public) echo 192.0.2.55 ;;
        other) echo 100.128.0.1 ;;
        ambiguous) echo 100.076.0.1 ;;
        malformed) echo '100.64.1.2 -o foo' ;;
        *) echo 100.64.12.34 ;;
    esac
    exit
fi
[[ $* == *core@100.64.12.34* ]]
if (( n == 3 )); then
    [[ $* == *'host-setup --auto'* ]]
    [[ $CASE != refused ]] || exit 255
    exit
fi
if [[ $* == *BatchMode=yes* ]]; then
    [[ $* == *'fedora-vps/sequence'* ]] || exit 2
    (( n > 4 )) || exit 255
    [[ $CASE != pending ]]
    exit
fi
[[ ${!#} == core@100.64.12.34 && $n == 6 ]]
echo 'PASS terminal handover'
""")
    cli.chmod(0o755)
    (d / "sleep").symlink_to("/usr/bin/true")
    for case, calls in (("skip", 1), ("public", 2), ("other", 2), ("malformed", 2),
                        ("ambiguous", 2), ("refused", 3), ("pending", 48), ("ready", 6)):
        log = d / "trace"
        log.unlink(missing_ok=True)
        env = {"PATH": f"{home}:/usr/bin:/bin", "HOME": home, "CASE": case, "SHELL": "/bin/bash"}
        proc = subprocess.run(["script", "-qec", "bash connect-vps 192.0.2.13", "/dev/null"],
                              cwd=root, env=env, input="", capture_output=True, text=True, timeout=15)
        assert (proc.returncode == 0) == (case == "ready"), (case, proc.stdout)
        assert len(log.read_text().splitlines()) == calls, (case, proc.stdout)
        assert ("PASS terminal handover" in proc.stdout) == (case == "ready")
        print("PASS client", case)

    # Execute the README as a user would. The fake HTTPS response is
    # either this exact checkout or a changed copy. Never contact a VPS.
    marker = chr(96) * 3
    mac = (root / "README.md").read_text().split("### Optional Mac shortcut", 1)[1]
    block = mac.split(marker + "sh\n", 1)[1].split(marker, 1)[0]
    (d / "mac.sh").write_text(block)
    (d / "curl").write_text(r"""#!/usr/bin/env bash
set -eu
[[ $* == *'--proto =https'* &&
   $* == *'https://raw.githubusercontent.com/oso-gato/fedora-bootstrap/main/connect-vps -o '* ]]
cp connect-vps "${!#}"
if [[ $CASE == altered ]]; then echo changed >> "${!#}"; fi
""")
    (d / "curl").chmod(0o755)
    for case in ("ready", "altered"):
        log.unlink(missing_ok=True)
        env.update(CASE=case, TMPDIR=home, BASH_COMPAT="3.2")
        proc = subprocess.run(["script", "-qec", 'bash "$HOME/mac.sh"', "/dev/null"], cwd=root,
                              env=env, input="", capture_output=True, text=True, timeout=15)
        assert not list(d.glob("tmp.*"))
        if case == "ready":
            assert proc.returncode == 0 and "PASS terminal handover" in proc.stdout, proc.stdout
        else:
            assert proc.returncode and "Unexpected helper version" in proc.stdout and not log.exists()
        print("PASS verified Mac block", case)
