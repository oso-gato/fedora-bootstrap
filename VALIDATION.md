# Integration evidence

Tested 14 December 2026 using an isolated Fedora 44 VM under QEMU. This
describes local verification. No customer server, tailnet, account or
production data was used.

## Observed results

| Exercise | Result |
|---|---|
| Nesting | SELinux reported `Enforcing`. Rootless Podman 5.8.11 ran a read-only Fedora Dev container. A second rootless engine and Distrobox operated inside it. The outer Dev shell had no Codex executable or host Podman socket. |
| Host checks | The inner box could submit requests and read the outbox. It could not write the outbox. SELinux returned `Enforcing` and the host's rootless probe returned `true`. |
| Unattended review | Dev submitted an exact Git revision. With both TUIs disconnected the host `reviews` thread read the request, checked the shared kernel with `uname -r`, then sent the observation through the review helper. The service accepted it. Dev retrieved that same ID in the originating thread. |
| Next iteration | The Dev thread created and checked a marker in the same disposable build tree across two tool calls. It submitted the next attempt for host SELinux validation and retrieved the result in that thread. |
| Replacement | Both host names, `ops` and `reviews`, returned with their previous UUIDs after switching Distroboxes. The Dev thread survived an inner switch and recreation of the outer container using its existing home. |
| SSH shell continuity | Across disconnects the host and Dev shells retained their separate PIDs. Each reported the new client geometry at 149×48, 41×21, 93×29, 49×22, 133×48, 68×24 and 156×50 columns by rows. |
| Host and Dev build runner | Source remained read-only. Offline commands shared job output across calls. Local tests checked isolation, conflicting writers, cleanup under pressure, time limits and explicit retirement. |

The VM used a Fedora bootc base and local test images with Distrobox
1.8.2.6, host-spawn 1.6.2 and Codex CLI 0.177.4. The test CLI and its
command sandbox were real. A loopback model supplied scripted responses
so tool calls were repeatable. This verifies message routing and tool
execution. It cannot assess model judgment, account availability or
automatic approval of privileged operations. A host-only observation
that needs additional access can still end in `blocked`.

The package mirrors were unavailable from this lab. The VM used a local
image builder fixture for replacements. The tests exercised the actual
Podman and Distrobox lifecycle without testing a fresh RPM installation
or a live download of a newer agent. The setup test uses isolated
stand-ins for reboot, relabel, package management and Tailscale. Actual
Tailscale enrollment, the provider's boot path and physical Apple clients
remain unverified.

## Failure and recovery

In a separate [repeatable test](tests/cycle.py), two real Codex app servers
used scripted local responses and the production watcher. No terminal was
attached. Dev built a target manifest for `aarch64`. The host reviewer
read the request, ran `uname -m` and returned a failure with the observed
`x86_64`. The same Dev conversation read the evidence, reused its build
tree, regenerated the manifest for the correct architecture and submitted
attempt 2. The reviewer confirmed the match. Dev checked the result and
retired the tree. The test verifies the two distinct artifact digests, one
unchanged Git revision, two request IDs and one Dev thread UUID.

This regression test substitutes the Podman and Distrobox command routing
with local processes in an isolated network namespace. The Fedora VM
exercise above separately checked the real container boundary. The manifest
test does not execute a foreign binary, grant root or test model judgment.

## Repeatable checks

Run these in a disposable development environment with the two repositories
next to each other. Bubblewrap needs unprivileged user namespaces.

```sh
bash tests/setup.sh
bash tests/codex-box.sh
python3 tests/trees.py
python3 tests/exchange.py ../fedora-dev/host-check
python3 ../fedora-dev/tests/namespace.py
python3 tests/terminals.py
python3 -B tests/live-sessions.py
python3 -B tests/cycle.py
```

See [test dependencies](SESSIONS.md#reproduce-the-tests) and the
[Dev smoke test](https://github.com/oso-gato/fedora-dev#smoke-test).
For an end-to-end run with authenticated agents, use the
[round trip](CHECKS.md). Record both job and attempt, the source revision,
observed result, delivery state and resulting Dev action. A queue receipt
only establishes that the message was submitted.
