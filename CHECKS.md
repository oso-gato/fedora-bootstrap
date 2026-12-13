# Host checks for Fedora Dev

The bootstrap user's `codex-box-checks.service` reads requests from
`~/.codex-box/in` and publishes replies in `~/.codex-box/out`. Fedora Dev
mounts these at `/checks/in` and `/checks/out` with replies read-only.
Keep `fedora-dev` running and sign in to its nested `codex-box` before
submitting work. A terminal can close after submission.

## Run a check from Dev

For an immediate observation use `host-check selinux`, `host-check tailscale`,
`host-check podman` or `host-check desktop`. These do not start another turn.
The desktop probe checks the already running `fedora-desktop` container
using its installed `/usr/local/bin/desktop-check`. Browser interaction and
testing a new image before deployment require separate validation.

For an automatic follow-up, keep a clean, committed Git checkout under
`/home/dev/work/JOB` and write the plan and next step there. Use one job
per independently edited checkout. From the [Fedora Dev](https://github.com/oso-gato/fedora-dev)
shell or its inner agent, for a project named `desktop`, run

```sh
id=$(host-check submit desktop 1 podman 'Verify the VPS engine is rootless before packaging')
host-check result "$id"
```

Use a larger attempt number for each new check. A later request supersedes
the earlier checkpoint. For a desktop check, supply the full local image ID
from the candidate build record. The host compares it against the running
container and runs the probe by container ID. A different image blocks the check.

```sh
host-check submit desktop 2 desktop 'Verify CPU desktop startup on the VPS' "$image_id"
```

The service takes a private copy of the request, runs a named probe and
publishes a JSON result with its observation, expected outcome, timestamps
and request hash. It does not build, transfer or deploy the artifact. Dev
verifies the active request bytes and clean Git revision before it starts
a fresh `codex-box exec` turn in the same checkout. A new turn uses the plan
and evidence as its checkpoint. The service continues processing checks
during that turn. Only the host user can operate the host engine.

| `host-check result ID` exit | Meaning |
|---|---|
| 0 | Passed |
| 1 | Failed |
| 2 | Blocked |
| 75 | Pending |

## Custom review

For a check outside the catalog use `host-check submit JOB 3 review "description"`.
Include the reason, expected outcome and a reference the host can verify.
Avoid secrets. The interactive host agent or operator runs `codex-box inbox`,
reviews the request independently and returns sanitized observations with
`codex-box reply ID 0 < observations.txt` or exit value `1` for failure or
refusal. Delivery back to Dev is automatic. For a manual request without
a follow-up turn use `host-check review "description"`.

## Recovery

The service retries delivery after restarts or Dev downtime. It serializes
turns per job. See `~/.codex-box/jobs/JOB/ID.{json,turn,log}` inside Dev for
evidence, state and the last 64 KiB of turn output. A changed checkout,
failed turn or interrupted launch stays recorded. Check the log and current
revision before using `host-check retry ID` in the Dev shell. A completed
turn is never launched again. For a changed candidate, submit a new attempt.
Run `journalctl --user -u codex-box-checks.service` on the VPS for service errors.

Run `python3 tests/exchange.py ../fedora-dev/host-check` from this repository
for the isolated protocol test. It uses real Git and temporary directories
with stand-ins for the VPS probes, Podman and Codex. It makes no API calls.
