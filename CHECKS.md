# A validation round trip

The host owns the checks. Dev owns the candidate and decides what to change
next. Two private directories carry small JSON files. There is no inbound port,
VPS engine socket in Dev, or shared agent home. No service checks out,
deploys or executes code supplied in a request.

## How the loop closes

Dev builds and validates locally until a question needs the real host.
It submits that question once and can leave the terminal. The host checks
for work every two seconds. Its reply wakes the original Dev conversation.
Dev checks that the evidence still applies, then acts on it.

| Host result | Next Dev action |
|---|---|
| Pass | Record the evidence and advance the plan. Retire the build tree only after delivery or retirement of the candidate. |
| Fail | Use the observations to fix the candidate, rebuild in the same tree, test locally and submit the next attempt. Commit any changed sources first. |
| Blocked | Record the exact missing capability and continue other work. Request the next attempt when the blocker is resolved. |

A requirement for host access does not always require root. If a specific
privileged operation is essential, the host reviewer identifies it and
requests the necessary approval or reports the blocker. Dev never needs
the host's credentials. See the [tested failure and recovery](VALIDATION.md#failure-and-recovery).

## One-time setup

1. On either custom CoreOS host the guided sign-in initializes `main`
   for management and `reviews` for validation. Resume with `host-setup`.
   Sign in separately inside [Fedora Dev](https://github.com/oso-gato/fedora-dev)
   with `./run.sh login --device-auth`.
2. On a manually configured host use `codex-box login --device-auth`
   and `codex-box init-host` once. Initialization sends no model turn.
   Subsequent custom reviews can use the host Codex allowance even while
   disconnected. Without a reviewer, custom requests stay in `codex-box inbox`.
   The four built-in checks work independently of model availability.
3. Keep the Dev container available for delivery. Reopen a stopped one
   with its launcher. The host timer and check service run under the
   bootstrap operator's lingering user manager.

### Check the mailbox after a Strix reset

On CoreOS, systemd waits for the worker to hold its exclusive mailbox
lock. The file can remain on the data drive after shutdown. Its presence
alone does not indicate a running service. On first boot a worker that
already started from the retained home can keep processing requests.

From the Fedora Dev checkout on the host, run the following after Dev
has started. The answers should be `Enforcing` and `true`. Both checks
use the actual request and response directories without a model call.

```sh
systemctl --user is-active codex-box-checks.service
./run.sh run host-check selinux
./run.sh run host-check podman
```

For a failure inspect `journalctl --user -b -u codex-box-checks.service`.
Keep the request IDs, replies and lock file intact. After resolving a
service problem run `systemctl --user restart codex-box-checks.service`.
Use `host-setup` to finish an interrupted login. See the [two-drive
test](host-image/VALIDATION.md#strix-recovery-on-two-drives).

## What Dev sends

Inside the development box keep a dedicated checkout at `~/work/JOB`.
Commit the candidate, plan and local results first. Use one increasing
attempt number for each host dependency in that checkout. Include the
smallest observation needed, how to judge it and the next action. For example,
while developing a project checked out at `~/work/desktop` run

```sh
id=$(host-check submit desktop 1 selinux 'Confirm real host policy before the Podman test' \
    --expect 'Enforcing' --next 'Record the policy, then test the disposable pod')
host-check status desktop
host-check wait "$id" 60
```

The wait is optional. A submission already requests a follow-up turn.
Leave the candidate clean. Use separate jobs and checkouts for independent
work. A higher attempt supersedes the previous one. On pickup or restart,
the host closes older unanswered reviews for that job without spending a
new Dev turn. Their results show `blocked`, the superseding attempt and
`current: false`. Existing evidence stays available. A host turn that
already started may still finish. Skip an empty inbox lookup.

| Check | Host observation | What a pass means |
|---|---|---|
| `selinux` | `getenforce` | The real kernel is enforcing |
| `tailscale` | `tailscale ip -4` | A Tailscale IPv4 address exists |
| `podman` | Host Podman security information | The operator's engine is rootless |
| `desktop` | Installed check in the running desktop, pinned by container and image IDs | That exact running image passed its own health check |
| `review` | Independent host review of a scoped question | The reviewer verified the stated criterion and supplied evidence |

The fixed probes use their own criteria. `--expect` describes the product's
acceptance condition and cannot change a built-in test. For desktop, append
the full 64-digit local image ID (optional `sha256:` prefix) as the next
positional argument. Keep its association with the source commit in the build
record. A health check does not prove successful keyboard input or resizing.
Use a review for a new candidate, a browser exercise or other host-only work.

```sh
id=$(host-check submit desktop 2 review 'Check the same running session through both clients' \
    --reference 'Independent checkout of the recorded commit, isolated test home and ports' \
    --expect 'The same Foot PID survives RDP to browser and back at changed sizes' \
    --next 'Save the observed PID and sizes, diagnose a mismatch before release')
```

Do not send secrets, login links, tokens, scripts or arbitrary commands.
For an observation with no automatic follow-up use `host-check podman` or
`host-check review "description"`. The client prints a retrieval command.
Only `submit` asks Dev Codex to continue.

## How each side wakes up

1. Dev saves its request, exact commit, optional artifact ID and submitting
   conversation UUID locally. It atomically publishes only the request at
   `/checks/in/ID`. The UUID of the conversation stays in Dev.
2. On startup and every two seconds, `codex-box-checks.service` checks
   `~/.codex-box/in`. It validates the request and saves a private copy
   under `claimed`. Slow Dev deliveries use separate workers so ordinary
   host checks still run.
3. The service runs the named read-only probe or queues a fixed message
   containing the request ID for the host `reviews` conversation. Requests
   and output remain data. A normal reconnect preserves the reviewer UUID
   and leaves pending messages alone. If you retire that conversation and
   create another `reviews` session, the service notifies the new reviewer
   of open requests. The receipt stores a per-request hash of the host
   UUID. This keeps the raw UUID private.
4. A reviewer writes an answer to its own `~/.codex-box/review-replies`
   directory. The service checks the request hash, verdict and size before
   accepting it. The host atomically publishes the outcome, original request and SHA-256,
   criterion, observed output and timestamps in `~/.codex-box/out/ID`.
   Dev sees it at `/checks/out/ID`, read-only. The adjacent `.state`
   receipt reports pickup and delivery progress.
5. The host waits out a Dev replacement, checks the running container's
   label, pins its ID and invokes `host-check continue ID` as Dev. Dev serializes
   submissions and delivery for that job. It verifies the request hash,
   active attempt, clean checkout and exact HEAD. A stale result stays
   available for inspection without triggering work.
6. Dev queues one message in the submitting Codex thread. If the submission
   came from an ordinary shell, Dev opens `job-JOB` in the project directory.
   An unregistered Codex thread must submit from a named Dev session.
   The private server wakes an idle thread or waits for its active turn.
   The agent reads the evidence and checks the current attempt again before
   acting. The host drops its delivery claim only after acknowledgement.
   Queue acceptance and successful product validation are separate events.

## Operator view and replies

On the VPS run `codex-box checks` for the last 20 receipts plus any older
requests that still need review or delivery. Use `codex-box checks JOB`
to trace every attempt in a project or `codex-box checks ID` for one
receipt. Each row shows the ID, job, check, phase, outcome, attempt and
abbreviated revision. Use `codex-box inbox` for open reviews and
`codex-box inbox ID` for one request. In the host
`reviews` conversation use `~/.codex-box/host-review inbox ID` and pipe
the evidence to `~/.codex-box/host-review reply ID pass`, `fail` or `blocked`.
These operations work through files with the default network restrictions.
The review workspace is separate from the authoritative outbox. Direct
host control through `distrobox-host-exec` may require approval for an
individual operation. Never enable unrestricted D-Bus access for the queue.
Independently
verify the source and test in a dedicated throwaway tree. Use a private
disposable target and test credentials. Never install dependencies in a
live OS, run payloads from the queue or deploy during validation. If a
check cannot be performed safely, describe the limitation and reply
`blocked`. Give concrete evidence in at most 4096 bytes. For example

```sh
printf '%s\n' 'The candidate is missing from the isolated test store. No deployment performed.' |
    codex-box reply "$id" blocked
```

Allowed outcomes are `pass`, `fail` and `blocked` (also 0, 1 and 2). A
staged reply leaves the inbox immediately. A second reply through either
shell cannot overwrite the first, even during service downtime. If a
damaged staged reply keeps showing `retry-review`, inspect and preserve
`~/.codex-box/review-replies/ID`. Move that file aside only after
confirming the damage, then reply to the same ID with verified evidence.

The service redelivers after a restart or Dev downtime with increasing
delays up to 60 seconds. Each notification must match the request ID and
the registered conversation UUID. On a missing receipt the server checks
queued and recorded user messages before adding a duplicate.

If the review turn itself stops after notification, the unanswered ID
stays in the inbox. Open `codex-box session reviews` and ask it to resume
the pending ID after resolving the blocker. Check for existing evidence
before repeating a test. The service will deliver the answer to the
waiting Dev thread. Dev does not need to submit another copy. Automatic
retries cover message transport. They do not replay an interrupted
host operation that might already have had an effect.

## Dev view and recovery

Use `host-check status` for all active jobs or `host-check status JOB` for
one. The output includes the request ID, revision, artifact, latest phase,
outcome and continuation. Check `current` before acting on any outcome.
It requires the active request and a clean checkout of the same commit.
Unix timestamps `submitted`, `finished` and `queued` show
when Dev submitted the request, the host answered and Dev received its Codex
receipt. A missing step has a null timestamp. Use `host-check result ID` at any time. Use
`host-check wait ID [SECONDS]` to block up to 300 seconds by default.
Exit codes are 0 for pass, 1 for fail, 2 for blocked, 3 for stale and
75 for pending. An older attempt or a dirty, missing or changed checkout
sets `current` to false. Both `result` and `wait` return 3 in that case,
even if the historical test passed. The JSON preserves the original outcome.

| Phase or continuation | Meaning and action |
|---|---|
| `submitted`, `received`, `testing` | Published, claimed or executing on the host |
| `inbox`, `notifying-reviewer`, `review-notified` | Pending custom review. Open the host reviews conversation or reply manually |
| `returning` | Evidence is available. The host is waiting for Dev to acknowledge delivery |
| `retry-dev`, `retry-review` | Automatic delivery retry. Check the service journal, agent login and the available box |
| `queued` | Codex accepted the continuation. Inspect the exact thread with `./run.sh sessions` and open it by name |
| `changed-checkout`, `superseded`, `no-checkpoint` | No automatic continuation. Check the current attempt and revision. Submit a new attempt for a changed candidate |

For a restored, unchanged checkout use `host-check retry ID` in the outer
Dev shell. If submission stopped before publication, retry republishes
the same request ID. A queued result is not sent again. On migration,
`already-completed` preserves a finished v1 turn. Inspect the prior log
before retrying a `legacy-review` result interrupted under v1. Inspect evidence and delivery
receipts under `~/.codex-box/jobs/JOB/ID.*` in Dev. If the original Dev
conversation was retired, use the UUID from `ID.origin` with
`./run.sh adopt NAME UUID JOB` from Fedora Dev on the host. Omit `JOB`
for a conversation originally opened without a project. A dash in
`ID.origin` indicates a shell submission to `job-JOB`. Check
`journalctl --user -u codex-box-checks.service` on the host. Keep diagnostics
private. If a queued turn needs sign-in, an approval or manual intervention,
open that conversation. Reconnecting never blindly repeats paid work.

Run `python3 tests/exchange.py ../fedora-dev/host-check` for the isolated
protocol test and see [session tests](SESSIONS.md#reproduce-the-tests) for
the live CLI tests.
