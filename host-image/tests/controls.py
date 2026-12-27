"""Offline tests run only copies of the publisher and host updater against local command doubles."""
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import os
import subprocess

root = Path(__file__).resolve().parents[1]
image = "ghcr.io/oso-gato/fedora-host-images/vps"
reference = image + "@sha256:" + sha256(b"manifest").hexdigest()
with TemporaryDirectory() as directory:
    lab = Path(directory)
    (lab / "os-release").write_text("ID=fedora\nVARIANT_ID=coreos\n")
    (lab / "sequence").write_text("7001\n")
    (lab / "ready").touch()
    (lab / "ostree-booted").touch()
    fixture = lab / "fixture"
    fixture.write_text(r"""#!/usr/bin/env bash
set -eu
cmd=${0##*/}
echo "$cmd $*" >>"$STATE/log"
if [[ $cmd == cosign && $1 == verify || $cmd == skopeo && $1 == inspect && ${!#} == *:build-9001 ]]; then
    [[ $DOCKER_CONFIG == */public && $REGISTRY_AUTH_FILE == "$DOCKER_CONFIG/config.json" ]]
    [[ $(cat "$REGISTRY_AUTH_FILE") == '{"auths":{}}' ]]
    [[ $CASE != private && $CASE != same_private ]] || exit 1
fi
case "$cmd $1" in
    'sudo '*) exec "$@" ;;
    'bootc status')
        old=quay.io/fedora/fedora-coreos:stable
        [[ $CASE != foreign ]] || old=other
        [[ $ROLE != update ]] || old="$IMAGE@sha256:0000"
        stage=null
        if [[ -f $STATE/staged || $CASE == pending ]]; then
            stage="{\"image\":{\"imageDigest\":\"${TARGET##*@}\"}}"
        fi
        order=default
        [[ $CASE != rollback ]] || order=rollback
        echo "{\"spec\":{\"bootOrder\":\"$order\"},\"status\":{\"booted\":{\"image\":{\"image\":{\"image\":\"$old\"},\"imageDigest\":\"sha256:0000\"}},\"staged\":$stage}}"
        ;;
    'bootc switch') [[ $2 == "$TARGET" && $CASE != failed ]] && touch "$STATE/staged" ;;
    'systemctl stop'|'systemctl start') ;;
    'rpm-ostree status')
        if [[ $CASE == ambiguous ]]; then echo '{"deployments":[]}'; else
            echo '{"deployments":[{"booted":false},{"booted":true}]}'
        fi ;;
    'ostree admin') [[ $* == "admin pin 1" && $CASE != pinfail ]] ;;
    'podman run'|'cosign verify') [[ $CASE != unsigned && $CASE != same_unsigned && " $* " == *" --annotations profile=$PROFILE "* && " $* " == *" --certificate-identity https://github.com/oso-gato/fedora-bootstrap/.github/workflows/images.yml@refs/heads/main "* && " $* " == *" --certificate-oidc-issuer https://token.actions.githubusercontent.com "* && ${!#} == "$TARGET" ]] ;;
    'skopeo inspect')
        if [[ " $* " == *" --raw "* ]]; then
            if [[ $CASE == corrupt || ( $CASE == changed_remote && ${!#} == *:build-9001 ) ]]; then
                printf unexpected
            else
                printf manifest
            fi
            exit
        fi
        if [[ ${!#} == oci-archive:* ]]; then
            profile=${PROFILE}
            [[ $CASE != mismatch ]] || profile=other
            echo "{\"architecture\":\"amd64\",\"os\":\"linux\",\"config\":{\"Labels\":{\"containers.bootc\":\"1\",\"io.oso-gato.profile\":\"$profile\",\"io.oso-gato.sequence\":\"9001\",\"io.oso-gato.inputs\":\"$(cat "$STATE/oso-gato-$PROFILE.inputs")\"}}}"
            exit
        fi
        [[ $CASE != new ]] || { echo 'manifest unknown' >&2;exit 1; }
        [[ $CASE != denied ]] || { echo denied >&2;exit 1; }
        profile=$PROFILE; seq=8001; inputs=0
        [[ $CASE != wrong ]] || profile=alien
        [[ $CASE != stale ]] || seq=6001
        [[ $CASE != same* ]] || inputs=$(cat "$STATE/oso-gato-$PROFILE.inputs")
        echo "{\"architecture\":\"amd64\",\"os\":\"linux\",\"config\":{\"Labels\":{\"containers.bootc\":\"1\",\"io.oso-gato.profile\":\"$profile\",\"io.oso-gato.sequence\":\"$seq\",\"io.oso-gato.inputs\":\"$inputs\"}}}"
        ;;
    'podman build'|'cosign sign'|'skopeo copy') ;;
    'podman push') while [[ $1 != --digestfile ]]; do shift;done;printf '%s' "${TARGET##*@}" >"$2" ;;
    *) exit 8 ;;
esac
""")
    fixture.chmod(0o755)
    for tool in ("podman", "skopeo", "cosign", "sudo", "bootc", "systemctl", "ostree", "rpm-ostree"):
        (lab / tool).symlink_to(fixture)
    host = (root / "vps/rootfs/usr/libexec/fedora-vps-image").read_text()
    host = host.replace("export PATH=/usr/bin:/usr/sbin", 'export PATH="$STATE:/usr/bin:/usr/sbin"')
    for name in ("/run/", "/etc/", "/usr/share/fedora-vps/", "/var/lib/codex-coreos/", "/var/lib/", "/usr/lib/"):
        host = host.replace(name, str(lab) + "/")
    host = host.replace("$EUID == 0", "1 == 1").replace("$(getenforce)", "Enforcing")
    publisher = (root / "ci/publish").read_text().replace("/run/oso-gato-", str(lab) + "/oso-gato-")

    def run(role, case, expect, profile="vps"):
        (lab / f"oso-gato-{profile}.inputs").write_text(("1" if profile == "vps" else "2")*64 + "\n")
        for f in ("log", "staged", "fedora-vps-image.hold"):
            (lab / f).unlink(missing_ok=True)
        if case == "hold":
            (lab / "fedora-vps-image.hold").touch()
        archive = lab / "tested.tar"
        archive.write_text("manifest")
        archive.with_suffix(".tar.digest").write_text(reference.split("@")[1] + "\n")
        if case == "missing":
            archive.unlink()
        pub = role == "publish"
        target = reference.replace("/vps@", f"/{profile}@")
        program = host
        if profile == "strix":
            program = program.replace("/usr/share/fedora-strix/", str(lab)+"/")
        cmd = ["bash", "-c", publisher if pub else program, "test"] + ([profile, "9001"] if pub else [role])
        env = dict(STATE=directory, PATH=f"{lab}:/usr/bin:/bin", CASE=case, ROLE=role,
                   PROFILE=profile, IMAGE=image.replace("/vps", f"/{profile}"), TARGET=target, TESTED_ARCHIVE=str(archive), DOCKER_CONFIG=directory, GITHUB_REF="refs/heads/main",
                   GITHUB_REPOSITORY="oso-gato/fedora-bootstrap", GITHUB_EVENT_NAME="schedule")
        res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=10)
        log = (lab / "log").read_text()
        assert (res.returncode == 0) == expect, (role, case, res.stderr, log)
        assert "systemctl reboot" not in log and "--apply" not in log
        if pub:
            assert log.count("skopeo copy") == (2 if expect and case != "same" else
                                                1 if case in ("changed_remote", "unsigned", "private") else 0), log
            assert ("cosign sign" in log) == (case in ("new", "changed", "unsigned")), log
            if case.startswith("same"):
                assert "cosign verify" in log and "cosign sign" not in log
            assert "podman build" not in log
            if log.count("skopeo copy") == 2:
                assert log.index("skopeo copy") < log.index("cosign sign") < log.index("cosign verify") < log.rindex("skopeo copy")
                assert "oci-archive:" + str(archive) in log
                assert "docker://" + target in log
        else:
            assert ("bootc switch" in log) == (case in ("ok", "failed") and role != "check"), log
            if "bootc switch" in log:
                assert log.index("podman run") < log.index("bootc switch")
                assert "bootc switch " + target in log
            assert ("systemctl start --no-block zincati.service" in log) == (case in ("failed", "pinfail", "ambiguous"))
            assert ("ostree admin pin 1" in log) == (role == "switch" and case in ("ok", "failed", "pinfail"))
        print("PASS", profile, role, case)

    for action in ("switch", "check", "update"):
        run(action, "ok", True)
        run(action, "unsigned", False)
        run(action, "wrong", False)
        run(action, "pending", action == "update")
        run(action, "rollback", action == "update")
    run("update", "stale", False)
    run("update", "hold", True)
    run("switch", "foreign", False)
    run("switch", "ambiguous", False)
    run("switch", "pinfail", False)
    run("switch", "failed", False)
    for name in ("new", "changed", "same", "same_unsigned", "same_private", "denied", "unsigned", "missing", "corrupt", "changed_remote", "private", "mismatch"):
        run("publish", name, name in ("new", "changed", "same"))
    for name in ("new", "changed", "same", "same_unsigned", "same_private", "unsigned", "missing", "private", "mismatch"):
        run("publish", name, name in ("new", "changed", "same"), "strix")
    for name in ("ok", "unsigned", "wrong", "stale", "pending", "rollback"):
        run("update", name, name in ("ok", "pending", "rollback"), "strix")
