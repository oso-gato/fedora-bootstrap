"""Run a copy of the image installer against offline package-manager doubles."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
installer = (root / "vps/install-cockpit").read_text()
fingerprint = "2596a99eaab33821893c0a79458ca832957f5868"
vendor_hash = "53c6f7dfbd774839d9f37e6c5022ba952108aba9a0e556a56f292a9eb605d7cf"
assert vendor_hash in installer and fingerprint in installer

fixture = r"""#!/usr/bin/env bash
set -eu
tool=${0##*/}
printf '%s %s\n' "$tool" "$*" >>"$LAB/log"
case "$tool" in
    rpm)
        if [[ $1 == -q ]]; then
            [[ ${!#} == audit-libs ]]
            echo 'python3-audit-4.2.1-2.fc45.x86_64'
            exit 0
        fi
        if [[ $CASE != replaced || ! -f $LAB/installed ]]; then echo 'kernel-0:1-1.x86_64'; fi
        if [[ -f $LAB/installed ]]; then
            echo 'tailscale-0:1-1.x86_64'
            if [[ $CASE == storage ]]; then echo 'cockpit-storaged-0:1-1.noarch'; fi
        fi ;;
    rpmkeys)
        case "$1" in
            --list)
                echo 'Fedora signing key'
                if [[ $CASE == pretrusted || -f $LAB/key ]]; then echo "${FINGERPRINT^^} Tailscale"; fi ;;
            --erase)
                [[ $2 == "$FINGERPRINT" && -f $LAB/key ]]
                if [[ $CASE != lingering ]]; then unlink "$LAB/key"; fi ;;
            *) exit 2 ;;
        esac ;;
    curl)
        if [[ $CASE == bad-key ]]; then printf 'wrong'; else printf 'test key'; fi >"${!#}" ;;
    dnf)
        case " $* " in
            *" repoquery --available python3-audit-"*)
                [[ $CASE != audit-query-failed ]]
                if [[ $CASE != archive* ]]; then echo python3-audit; fi ;;
            *" install cockpit-bridge "*) [[ $CASE != fedora-failed && $CASE != archive-failed ]] ;;
            *" repoquery "*)
                [[ $CASE != query-failed ]]
                if [[ $CASE == native* || $CASE == archive ]]; then echo tailscale; fi ;;
            *" install /usr/bin/tailscale "*) [[ $CASE != native-failed ]]; touch "$LAB/installed" ;;
            *" install tailscale "*)
                [[ $CASE != vendor-failed ]]
                touch "$LAB/installed" "$LAB/key" ;;
            *) exit 3 ;;
        esac ;;
    tailscale) [[ $1 == version && -f $LAB/installed ]] ;;
    tailscaled) [[ $1 == --version && $CASE != bad-daemon ]] ;;
    *) exit 4 ;;
esac
"""

def run(case):
    with TemporaryDirectory() as directory:
        lab = Path(directory)
        (lab / "fake").write_text(fixture)
        (lab / "fake").chmod(0o755)
        for tool in ("dnf", "rpm", "rpmkeys", "curl", "tailscale", "tailscaled"):
            (lab / tool).symlink_to("fake")
        (lab / "os-release").write_text("ID=fedora\nVARIANT_ID=coreos\n")
        (lab / "install-cockpit").touch()
        if case != "missing-unit":
            (lab / "tailscaled.service").touch()
        if case == "live-host":
            (lab / "ostree-booted").touch()
        program = installer.replace("$EUID == 0", "1 == 1").replace("/usr/bin/tailscale version", "tailscale version")
        for prefix in ("/run/", "/usr/lib/systemd/system/", "/usr/lib/", "/etc/systemd/system/"):
            program = program.replace(prefix, directory + "/")
        program = program.replace(vendor_hash, sha256(b"test key").hexdigest())
        env = dict(CASE=case, LAB=directory, FINGERPRINT=fingerprint, TMPDIR=directory,
                   PATH=f"{directory}:/usr/bin:/bin")
        result = subprocess.run(["bash", "-c", program], cwd=lab, env=env, capture_output=True, text=True, timeout=10)
        log = (lab / "log").read_text() if (lab / "log").exists() else ""
        success = case in ("native", "vendor", "archive")
        assert (result.returncode == 0) == success, (case, result.stderr, log)
        assert not list(lab.glob("tmp.*")), (case, log)
        if case == "live-host":
            assert not log
        else:
            calls = [line.split() for line in log.splitlines() if line.startswith("dnf ")]
            for i, args in enumerate(calls):
                assert {"--repo=fedora", "--repo=updates", "--setopt=*.pkg_gpgcheck=True", "--no-best",
                        "--exclude=audit,audit-libs,audit-rules,selinux-policy,selinux-policy-targeted",
                        "--setopt=*.skip_if_unavailable=False", "--setopt=install_weak_deps=False"} <= set(args)
                if case.startswith("archive") and i == 1:
                    assert {"--repo=updates-archive", "--setopt=updates-archive.includepkgs=python3-audit",
                            "--setopt=updates-archive.pkg_gpgcheck=True",
                            "--setopt=updates-archive.skip_if_unavailable=False"} <= set(args)
                else:
                    assert "--repo=updates-archive" not in args
            audit = "python3-audit-4.2.1-2.fc45.x86_64"
            assert {"repoquery", "--available", audit} <= set(calls[0])
            if case != "audit-query-failed":
                assert set(calls[1][calls[1].index("install")+1:]) == {audit} | {
                    "cockpit-" + x for x in ("bridge", "system", "ws", "ws-selinux", "networkmanager",
                                              "podman", "files", "selinux", "ostree")}
            if case not in ("fedora-failed", "archive-failed", "audit-query-failed"):
                assert "--whatprovides=/usr/bin/tailscale" in calls[2] and "--available" in calls[2]
            if case in ("native", "native-failed", "fedora-failed", "query-failed", "pretrusted",
                        "archive", "archive-failed", "audit-query-failed"):
                assert "curl " not in log and "tailscale-stable" not in log
            elif case == "bad-key":
                assert "tailscale-stable" not in log
            else:
                assert "https://pkgs.tailscale.com/stable/fedora/repo.gpg" in log
                assert {"--repofrompath=tailscale-stable,https://pkgs.tailscale.com/stable/fedora/x86_64",
                        "--setopt=tailscale-stable.includepkgs=tailscale", "--setopt=tailscale-stable.repo_gpgcheck=True",
                        "--setopt=tailscale-stable.pkg_gpgcheck=True", "--repo=tailscale-stable"} <= set(calls[-1])
                assert any(arg.startswith("--setopt=tailscale-stable.gpgkey=file://" + directory + "/") for arg in calls[-1])
            if success:
                assert not (lab / "key").exists()
                assert "tailscale version" in log and "tailscaled --version" in log
        print("PASS package", case)


for scenario in ("native", "vendor", "archive", "audit-query-failed", "archive-failed",
                 "live-host", "fedora-failed", "query-failed", "native-failed", "bad-key",
                 "pretrusted", "vendor-failed", "lingering", "replaced", "storage", "missing-unit", "bad-daemon"):
    run(scenario)
