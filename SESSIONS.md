# Keep working across devices

Use Ghostty on the Mac or Prompt 3 on iPhone, iPad or Mac. Both connect
over SSH. Neither host nor Dev needs a monitor, desktop, GPU, Mosh or Ghostty
installation. Codex draws directly into the connecting terminal. Use the
same conversation name from each device.

| In an SSH terminal on the VPS or Strix | What opens |
|---|---|
| `codex-box` | The host conversation named `main` |
| `codex-box session ops` | A separate administration conversation |
| `codex-box session reviews` | A dedicated validation conversation with its own reply directory |
| `codex-box sessions` | Registered names, exact thread UUIDs, server state and projects |
| `./run.sh` from Fedora Dev | The development conversation named `main` |
| `./run.sh session editor desktop` | A Dev conversation rooted at the existing `~/work/desktop` checkout inside Dev |
| `./run.sh session editor` | Reconnect to the same project and history |
| `./run.sh sessions` | Only Dev conversations |

The custom CoreOS login runs `host-setup`. It offers Codex device login
and prepares both host sessions without a model turn. If disconnected,
reconnect to continue. A pre-login health check uses a temporary server
so the persistent server sees the new credentials. For manual setup,
run `codex-box login --device-auth` then `codex-box init-host`.
Dev uses a separate `./run.sh login --device-auth` inside its nested box.

For a one-command connection from the Mac, replace the host and path below.
Prompt 3 can send the same remote command after an ordinary SSH login.

```sh
ssh -t core@YOUR_TAILSCALE_HOST codex-box
ssh -t core@YOUR_TAILSCALE_HOST 'cd ~/fedora-dev && ./run.sh session editor'
```

Use an ordinary SSH connection from Ghostty. Its
[window-save-state](https://github.com/ghostty-org/ghostty/blob/v1.4.0/src/config/Config.zig#L2268-L2300)
restores the Mac window layout. [Ghostty +ssh](https://ghostty.org/docs/install/release-notes/1-4-0#ssh-integration-with-ghostty-ssh)
can install terminfo in the remote account. Plain SSH also works. If the
host lacks the Ghostty terminfo entry the launcher uses `xterm-256color`.
Set Prompt 3 to a compatible UTF-8 terminal. Use SSH keepalives if useful.
A network change may require reconnecting. Return using the same command.

## What survives

An SSH disconnect closes a view. The running Codex server lives inside the
role's Distrobox in a detached Podman exec. It listens on a private Unix
socket under the user's home, with no network listener. A new TUI redraws
the conversation at the new terminal's rows and columns. It has its own
cursor and viewport. Finish typing a draft before moving devices. An
unsubmitted draft belongs to its current TUI. A pending approval can still
require your attention after reconnect.

Each managed name has its own entry in `~/.codex-box/sessions` in the
appropriate home. Codex stores its own history and authentication in
`~/.codex`. Keep each home private. The host and Dev have separate homes,
even for identical names. Only the host can read the host socket. This uses
the [Codex app-server API](https://github.com/openai/codex/tree/rust-v0.177.4/codex-rs/app-server)
and its experimental queue. A fresh server resumes all registered threads
by UUID during an image refresh. Reconnecting does not resubmit an old
prompt or consume a new model turn.

Restoring a thread keeps its identity. It can also keep its original model
provider. If a custom check stays at `review-notified` after an account or
provider change, open `codex-box session reviews` and check the sign-in
and request. A notification confirms delivery to the conversation. A
[reply with evidence](CHECKS.md) confirms that the check actually ran.
Do not repeat a host action until you know what completed.

An idle conversation can later show `notLoaded` in the sessions list.
Codex has released it from memory. Its registration and history remain.
Opening that name or delivering a new validation message resumes the
same UUID. Use `codex-box restore` on the host or `./run.sh restore`
from the Dev checkout to reopen all registered conversations explicitly.

* Refresh takes an exclusive lease. Connected clients, active background
  turns, pending approvals and queued work defer the switch. Disconnect
  idle views to allow the hourly retry, or run `codex-box refresh` or
  `./run.sh refresh` after closing them.
* The launcher tests the new slot, checks the old server again and stops it
  before restoring the saved conversations in the new slot. The old image
  remains selected until restoration succeeds. If restoration fails, the
  launcher stops the replacement and tries to reopen the previous conversations
  immediately. Inspect errors before retrying.
* On a reboot the lingering user manager starts `codex-box-restore.service`
  when the host has registered threads. The Dev launcher installs
  `fedora-dev-restore.service` to reopen its exact container and nested
  agent. Both use the last verified slot and skip network updates during
  recovery. The regular timer still handles refreshes. A lost server can
  also reopen saved histories on the next managed connection.
* If a project was moved, restoration reports it and still attempts every
  other conversation. Restore the checkout to its original location and
  run `codex-box restore` or `./run.sh restore` for the affected role.
  Inspect `journalctl --user -b -u codex-box-restore -u fedora-dev-restore`
  on the VPS for errors. Reconnect and inspect in-flight work before
  retrying. A process killed by a reboot cannot resume at its former
  instruction. No service replays your last shell command.
* For an existing standalone Codex chat, find its UUID with `codex-box resume`
  and register it once with `codex-box adopt NAME UUID`. In Dev use
  `./run.sh adopt NAME UUID [JOB]` in the correct workspace. Release a name
  with `codex-box retire-session NAME` after finishing its checks. The chat
  history remains in Codex. Retiring `reviews` stops new review notifications.
  Raw CLI subcommands and chats created through a separate picker remain
  outside automatic restoration until registered.

## Ordinary shells

If you need a long-running interactive shell, use `codex-box terminal ops`
or `./run.sh terminal build`. This optional path uses one private tmux
server on the VPS. On CoreOS, tmux runs in the rootless `codex-box-terminal`
container with no network access. It starts the actual shell through
the operator's host session. Normal SSH is sufficient and no Mosh port
is needed. The Dev shell runs through `podman exec` in the outer
container. There is no second multiplexer. Leave with Ctrl+B then D.
Reconnect with the same name. The previous client detaches and the latest
client sets the window size, including during rotation or a live resize.
Use Ctrl+B then R for a full redraw, or Ctrl+B then [ for scrollback.
Exit the shell normally when finished. A shell survives a dropped SSH
connection and inner agent refresh. It ends if its own container or the
VPS stops. A program that ignores terminal resize signals may need its
own redraw. Run Codex directly for a fresh view on every device.

## Reproduce the tests

Run `python3 tests/terminals.py` with tmux installed and
`python3 -B tests/live-sessions.py` with Codex, Python websockets and the
[build runner's dependencies](install-codex.sh) installed. The first
exercises real PTYs and tmux with stand-ins for
systemd and the Dev shell. The second runs real Codex against a loopback
model fixture in temporary homes. It checks disconnection mid-turn, a
repeated result, replacement of the server process, multiple UUIDs,
reconnection, six live size changes and retirement in each role. It also
executes the review helper and a two-step build through Codex's own
command sandbox. Neither test signs in to an account or needs a VPS.

Run `python3 -B tests/cycle.py` on x86-64 Linux with the Codex binary on
`PATH`, unprivileged user namespaces enabled and Fedora Dev checked out
next to Bootstrap. This exercises [failure, correction and a second host
decision](VALIDATION.md#failure-and-recovery) with no attached terminals.
