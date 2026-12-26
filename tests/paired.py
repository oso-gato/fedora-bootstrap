#!/usr/bin/env python3
"""Opt-in integration test for two real codex-box instances in an empty lab.

Use only in a disposable, offline VM. See VALIDATION.md. No API key or
interactive terminal is needed. This test never starts or replaces a box.
"""
import hashlib
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import threading
import time
import tomllib

from local_model import LocalModel

home = Path.home()
state = home / ".codex-box"
done = threading.Event()
failures = []
ids = []
initial = 'print("machine=aarch64 kernel=0")\n'
verifier = """set -eu
test "$PWD" = /build
test ! -w /src
if test "$1" = 1; then
    test ! -e last
else
    test "$(cat last)" = "$(($1 - 1))"
fi
echo "$1" > last
uname -m
uname -r
"""


def profile(role):
    port = 18371 if role == "host" else 18372
    return f"""model="local-pair"
model_provider="pair"
check_for_update_on_startup=false
[model_providers.pair]
name="Test only"
base_url="http://127.0.0.1:{port}/v1"
wire_api="responses"
"""


def output(message, code=0):
    assert message["type"] == "function_call_output", message
    text = message["output"]
    assert f"exited with code {code}" in text, text
    return text


def lab_profile(role):
    config = tomllib.loads((home / ".codex/config.toml").read_text())
    # The CLI records the project trust decision when a conversation starts.
    # Only accept records for earlier test checkouts in this lab home.
    projects = config.pop("projects", {})
    if not isinstance(projects, dict) or config != tomllib.loads(profile(role)):
        return False
    root = home / "work" if role == "dev" else state / "host"
    return all(Path(path).parent == root and re.fullmatch("pair[a-z0-9]{1,20}", Path(path).name)
               and settings == {"trust_level": "trusted"} for path, settings in projects.items())


def received(message, pattern):
    uid = re.search(pattern, json.dumps(message))[1]
    assert uid not in ids, "Duplicate turn"
    ids.append(uid)
    return uid


def reviewer(job):
    for attempt in range(1, 4):
        uid = received((yield), r"Host review ([a-f0-9]{32}) is pending")
        data = output((yield f"~/.codex-box/host-review inbox {uid}"))
        assert uid in data and f'"job": "{job}"' in data and f'"attempt": {attempt}' in data
        # Parse only the two bounded values. Never run any request text.
        proposed = re.search(r'"acceptance": "(machine=[a-z0-9_]+ kernel=[0-9]+)"', data)[1]
        digest = hashlib.sha256(f'print("{proposed}")\n'.encode()).hexdigest()
        assert "SHA-256 " + digest in data
        # Reuse a separate host tree, with a known verifier from this test.
        command = f'build-tree run {job} "$HOME/.codex-box/host/{job}" -- bash /src/observe {attempt}'
        observation = output((yield command)).splitlines()
        machine, kernel = observation[-2], observation[-1].split(".")[0]
        assert machine == "x86_64" and kernel.isdigit() and int(kernel) > 0
        actual = f"machine={machine} kernel={kernel}"
        verdict = "pass" if proposed == actual else "fail"
        if attempt == 3:
            assert f"retired {job}" in output((yield f"build-tree finish {job}"))
        output((yield f"echo 'Observed {actual} via uname' | ~/.codex-box/host-review reply {uid} {verdict}"))
        print(f"Host {attempt} {uid} {proposed} against {actual} {verdict}", flush=True)
    done.set()


def readback(job, tid, commit, attempt, expected):
    uid = received((yield), r"host-check result ([a-f0-9]{32})")
    result = output((yield f'echo "$CODEX_THREAD_ID"; host-check status {job} && host-check result {uid}'),
                    {"fail": 1, "blocked": 2, "pass": 0}[expected])
    assert tid in result and uid in result and '"current": true' in result
    answer = json.loads((Path("/checks/out") / uid).read_bytes())
    request = answer["request"]
    saved = state / "jobs" / job / uid
    raw = saved.with_suffix(".request").read_bytes()
    assert json.loads(raw) == request and answer["sha256"] == hashlib.sha256(raw).hexdigest()
    assert saved.with_suffix(".turn").read_text() == f"queued {tid} result-{uid}"
    assert request["commit"] == commit and request["attempt"] == attempt
    assert answer["status"] == expected
    return uid, request, answer


def desktop(job, tid, commit, image):
    assert "Check the desktop" in json.dumps((yield))
    incorrect = ("1" if image[0] == "0" else "0") + image[1:]
    for attempt, artifact, expected in [(1, incorrect, "blocked"), (2, image, "pass")]:
        output((yield f"host-check submit {job} {attempt} desktop 'Verify the exact running lab desktop' {artifact}"))
        uid, request, answer = yield from readback(job, tid, commit, attempt, expected)
        assert request["artifact"] == artifact
        evidence = answer["observed"]
        if attempt == 1:
            assert evidence.startswith("Deployed desktop image differs: ") and evidence.endswith(image)
        else:
            instance, actual, detail = evidence.split(maxsplit=2)
            assert re.fullmatch("[0-9a-f]{64}", instance) and actual.removeprefix("sha256:") == image
            assert "GALLIUM_DRIVER=llvmpipe" in detail and "Omarchy shell, RDP and guacd ready" in detail
        print(f"Desktop {attempt} {uid} {expected} in {tid}: {evidence}", flush=True)
    done.set()


def verify(job):
    """Read the lab's saved receipts from the operator home, even after reboot."""
    if sys.flags.optimize or not re.fullmatch(r"pair[a-z0-9]{1,20}", job):
        sys.exit("Use the lab job name and enable Python assertions")
    dev = state / "dev/.codex-box"
    folder = dev / "jobs" / job
    record = json.loads((dev / "sessions" / (job + ".json")).read_bytes())
    assert record["job"] == job
    tid = record["id"]
    rows = []
    for path in folder.glob("*.request"):
        uid = path.stem
        assert re.fullmatch("[0-9a-f]{32}", uid)
        raw = path.read_bytes()
        q = json.loads(raw)
        answer = (state / "out" / uid).read_bytes()
        reply = json.loads(answer)
        phase = json.loads((state / "out" / (uid + ".state")).read_bytes())
        assert q["job"] == job and q["id"] == uid and q == reply["request"]
        assert hashlib.sha256(raw).hexdigest() == reply["sha256"]
        assert (folder / (uid + ".json")).read_bytes() == answer
        assert (folder / (uid + ".origin")).read_text() == tid
        assert (folder / (uid + ".turn")).read_text() == f"queued {tid} result-{uid}"
        assert phase["phase"] == "queued", "Wait for the host to record delivery"
        assert all(not (state / d / uid).exists() for d in ("claimed", "in"))
        rows.append((q["attempt"], q["check"], reply["status"], uid, q["commit"]))
    rows.sort()
    assert len({r[-1] for r in rows}) == 1, "Expected one unchanged lab checkout"
    if rows[0][1] == "desktop":
        expected = [(1, "desktop", "blocked"), (2, "desktop", "pass")]
    else:
        expected = [(1, "review", "fail"), (2, "review", "fail"),
                    (3, "review", "pass"), (4, "selinux", "pass")]
    assert [row[:3] for row in rows] == expected
    if rows[0][1] == "review":
        digest = hashlib.sha256((folder / "release.py").read_bytes()).hexdigest()
        accepted = json.loads((folder / (rows[2][3] + ".request")).read_bytes())
        assert accepted["reference"] == "SHA-256 " + digest
        print("Accepted SHA-256", digest)
    assert not any((root / "builds" / job).exists() for root in (state, dev))
    for row in rows:
        print(*row)
    print("PASS saved requests, answers, receipts and cleanup", tid)


def developer(job, tid, commit):
    assert "Build the target" in json.dumps((yield))
    # Correct the first mismatch on each iteration, keeping the same lane.
    edit = "cp /src/product.py ."
    digests = set()
    for attempt in range(1, 5):
        if attempt < 4:
            command = f"""set -eu
echo "$CODEX_THREAD_ID"
built=$(build-tree run {job} "$HOME/work/{job}" -- bash -ec '
    test "$PWD" = /build
    test ! -w /src
    {edit}
    python3 -m py_compile product.py
    python3 product.py
    sha256sum product.py')
echo "$built"
target=$(echo "$built" | head -n1)
digest=$(echo "$built" | tail -n1 | cut -c1-64)
host-check submit {job} {attempt} review 'Compare both target fields to the host' \
    --expect "$target" --reference "SHA-256 $digest" --next 'Correct the first mismatch and retest'"""
            built = output((yield command))
            assert tid in built
            digest = re.search(r"([0-9a-f]{64})  product.py", built)[1]
            assert digest not in digests
            digests.add(digest)
        else:
            output((yield f"host-check submit {job} 4 selinux 'Verify enforcing mode before release'"))
        expected = "fail" if attempt < 3 else "pass"
        uid, request, answer = yield from readback(job, tid, commit, attempt, expected)
        if attempt < 4:
            assert request["reference"] == "SHA-256 " + digest
            machine, kernel = re.search(r"machine=(x86_64) kernel=([0-9]+)", answer["observed"]).groups()
            if attempt == 1:
                edit = f'sed -i "s/aarch64/{machine}/" product.py'
            elif attempt == 2:
                edit = f'sed -i "s/kernel=0/kernel={kernel}/" product.py'
        else:
            assert answer["observed"] == "Enforcing"
        print(f"Dev {attempt} {uid} {expected} in {tid}: {answer['observed'].strip()}", flush=True)

    proof = output((yield f"""set -eu
build-tree run {job} "$HOME/work/{job}" -- python3 product.py
cd "$HOME/.codex-box/jobs/{job}"
cp "$HOME/.codex-box/builds/{job}/main/product.py" release.py
echo "{digest}  release.py" | sha256sum -c -
build-tree finish {job}"""))
    assert "release.py: OK" in proof and f"retired {job}" in proof
    print("Released SHA-256", digest, flush=True)
    done.set()


class Model(LocalModel):
    def reply(self, packet):
        try:
            if not self.server.checked:
                context = json.dumps(self.context)
                if self.server.role == "dev":
                    assert "Development codex-box" in context and "PAIR_CHARTER_TEST" in context
                else:
                    assert "Host codex-box" in context
                self.server.checked = True
            return self.server.steps.send(packet)
        except StopIteration:
            return None
        except Exception as error:
            failures.append(error)
            done.set()


def run(role, job, image=None):
    if not (re.fullmatch(r"pair[a-z0-9]{1,20}", job) and sys.flags.optimize == 0):
        sys.exit("Use an unused lowercase lab job beginning with pair and enable Python assertions")
    if (home / ".codex/auth.json").exists() or os.getenv("OPENAI_API_KEY") or os.getenv("CODEX_API_KEY"):
        sys.exit("Use a fresh offline account without credentials")
    if not lab_profile(role):
        sys.exit("Install the loopback-only lab profile before starting the box")
    assert (Path("/run") / f"codex-box-{role}.md").is_file()
    slot = (state / "current").read_text().split()[0]
    api = runpy.run_path("/usr/local/bin/codex-box-sessions")
    # A fresh box deliberately stops its protocol probe before first
    # sign-in. Start the same server with the verified local provider.
    # A live server already holds the lock, making this a no-op.
    launcher = subprocess.Popen(["/usr/local/bin/codex-box-sessions", role, slot, "serve"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=True)
    server = api["Server"](state / (slot + ".sock"))
    try:
        assert server.call("config/read")["config"]["model_provider"] == "pair"
        with ThreadingHTTPServer(("127.0.0.1", 18371 if role == "host" else 18372), Model) as model:
            project = (home / "work" if role == "dev" else state / "host") / job
            project.mkdir()

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=project, text=True).strip()

            git("init", "-q")
            if role == "dev":
                (project / "AGENTS.md").write_text("Test charter PAIR_CHARTER_TEST\n")
                if image:
                    (project / "desktop.id").write_text(image + "\n")
                else:
                    (project / "product.py").write_text(initial)
            else:
                (project / "observe").write_text(verifier)
            git("add", ".")
            git("-c", "user.name=Lab", "-c", "user.email=lab@example.org", "commit", "-qm", "Lab input")
            commit = git("rev-parse", "HEAD")
            print("Clean base", commit, flush=True)
            if role == "dev":
                tid = api["conversation"](server, role, job, job)
                model.steps = desktop(job, tid, commit, image) if image else developer(job, tid, commit)
            else:
                tid = api["conversation"](server, role, "reviews")
                model.steps = reviewer(job)
            model.role, model.checked = role, False
            next(model.steps)
            threading.Thread(target=model.serve_forever, daemon=True).start()
            print("Ready", role, slot, tid, flush=True)
            if role == "dev":
                prompt = "Check the desktop with the host." if image else "Build the target and check it with the host."
                server.deliver(tid, job + "-start", prompt)
            # Disconnect just like a departing SSH client. An unread observer
            # socket can fill with tool events and time out on a long run.
            server.ws.close()
            assert done.wait(900), "Timed out waiting for handoff"
            if failures:
                raise failures[0]
            server = api["Server"](state / (slot + ".sock"))
            for _ in range(120):
                if server.call("thread/read", threadId=tid)["thread"]["status"]["type"] == "idle":
                    break
                time.sleep(.5)
            else:
                raise AssertionError("Thread did not return to idle")
            model.shutdown()
            assert not list(server.pages("thread/queue/list", threadId=tid))
            turns = list(server.pages("thread/turns/list", threadId=tid))
            prefix = "result-" if role == "dev" else "review-"
            expected = [prefix + uid for uid in ids]
            if role == "dev":
                expected.insert(0, job + "-start")
                assert len(turns) == len(expected), "Unexpected Dev turns"
            # The host reviewer can also contain earlier lab projects.
            for key in expected:
                statuses = [turn["status"] for turn in turns for item in turn["items"]
                            if item.get("clientId") == key]
                assert statuses == ["completed"], (key, statuses)
            assert git("rev-parse", "HEAD") == commit and not git("status", "--porcelain")
            assert not (state / "builds" / job).exists()
            print("PASS", role, len(ids), "notifications", tid, flush=True)
    finally:
        server.ws.close()
        if launcher.poll() is None:
            launcher.terminate()
            launcher.wait(timeout=10)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "verify":
        sys.exit(verify(sys.argv[2]))
    if (len(sys.argv) == 4 and sys.argv[1] == "dev" and re.fullmatch("[0-9a-f]{64}", sys.argv[3])):
        sys.exit(run(*sys.argv[1:]))
    if len(sys.argv) != 3 or sys.argv[1] not in ("host", "dev"):
        sys.exit("Usage: paired.py host|dev --profile|pairNAME | verify pairNAME")
    if sys.argv[2] == "--profile":
        print(profile(sys.argv[1]), end="")
    else:
        run(*sys.argv[1:])
