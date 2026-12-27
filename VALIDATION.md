# Integration evidence

These tests use disposable systems. Agent handoff exercises use scripted
model responses. No Hostinger instance or production tailnet was used.

## Guided setup on the VPS and Strix

See [current boot evidence](host-image/VALIDATION.md#two-coreos-profiles)
for release candidates, signatures and the difference between VM tests
and a real installation.

### Personal USB installation, 27 December 2026

The first [end-to-end USB test](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52046429160/job/160927015864)
used the real Fedora CoreOS live ISO and a USB storage device emulated
by QEMU. The [builder](host-image/ci/usb-media) embedded an unprovisioned
Strix disk. The [client](coreos/strix_usb.py) personalized a copy using a
disposable key. The production command rejected the lab signature.
A test copy trusting the disposable signer generated an ISO whose live
and installed Ignition files passed Fedora's validation. The installed
file matched the standalone [generator](coreos/strix.py) byte for byte.

The [VM](host-image/ci/metal-install) started in UEFI mode with SELinux
enforcing and no external network. Its 4 TB data NVMe appeared first.
A regular SSH login and the local console both displayed the erase
prompt. The SSH client supplied the wrong serial. Neither drive gained
partitions. QEMU then typed the correct system serial on the virtual
keyboard. The installer wrote the 2 TB drive and rebooted. The data
drive's first and last MiB still held the original patterns.

The same system disk then booted via the lab's guarded virtio controller
without supplying Ignition again. The booted OCI manifest matched the
tested archive. The lab exercised six authenticated Cockpit pages,
private SSH, a rootless agent refresh, two cold starts, the host review
conversation and a second agent in nested Fedora Dev. The four attempts
below passed on the new media. A VM cannot prove physical radio operation,
NVMe boot firmware behavior or either Ethernet link.

The [direct NVMe test](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52048748883/job/160934509998)
then repeated the installation. It detached the virtual USB,
retained the UEFI variables and both virtual NVMe drives and started
the installed disk through its own NVMe controller. The data drive was
`nvme0n1`. The operating system booted from `nvme1n1p4`, grew to the system
drive, retained enforcing SELinux and matched the tested manifest and
Ignition files. The data drive's allocation map and the patterns in all
allocated regions were unchanged after installation and first boot.
First-boot writes used a temporary copy-on-write disk, so the separate
agent tests could start from the same installed bytes.

An [earlier test](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52045409277/job/160923702276)
caught the live installer losing its confirmation terminal before any
write. The live configuration now reserves tty1 for the installer and
prevents getty or kmsconvt from taking it over. This only affects the USB.

### End-to-end result, 26 December 2026

The older evidence and artifact names below retain the previous profile
identifier. They show the history of the Strix hardware tests. Use the
[Strix guide](STRIX.md) for current setup instructions.

The [VPS](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51998288261/job/160772679517)
and [Strix](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51998288261/job/160772679511)
passed on the same Bootstrap commit. Each machine started its own
rootless host `codex-box` and a separate one nested inside Fedora Dev.
The test used the real Codex CLI and local scripted model responses.
Only the disposable guests used test credentials.

After setup and a further reboot, the [test](host-image/ci/check-handoff)
required the original `reviews` thread to receive each custom request.
The test client closed its chat connection after submitting the task.
The watcher had to return each result to the originating Dev thread
and work had to continue there.

| Attempt | Host observation | What happened next |
|---|---|---|
| 1 | The candidate claimed AArch64. The host measured x86-64. | Dev corrected the architecture and rebuilt. |
| 2 | The candidate claimed kernel major 0. The host measured 7. | Dev corrected the kernel version and rebuilt. |
| 3 | Both fields matched the host. | The review passed. Dev submitted a standard SELinux check. |
| 4 | The host reported `Enforcing`. | Dev retained the accepted file and verified its SHA-256. |

The [record](host-image/docs/verification-20261226.json) contains the
four request IDs per machine, both pairs of test threads and the identical
final artifact hash. Each role reused its own temporary directory.
The [receipt checks](tests/paired.py) required the original source revision,
matching request hashes, exactly one completed notification per request
and removal of both build trees. The VPS then rolled back to stock CoreOS.
Its original Tailscale identity and both host conversations survived. Dev
received a new validation from that recovered host.

### Additional tests and earlier trials

- [Routed VPS, KVM 4](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51990133967/job/160746230764)
  used Cloud 44 with SELinux disabled and a 200 GB virtual disk. The
  approved installation checked the disk and key again in enforcing RAM
  recovery. It installed without a second erase prompt. Tailscale resumed
  after deferral. A real private SSH login triggered the switch. The
  client disconnected while the staging process was active. The host
  booted the verified image and offered Codex device sign-in. A second
  interrupted login resumed with an inert test credential. Rolling back
  kept the node identity and the two original conversation IDs.
- [Strix, two NVMe drives](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51988155881/job/160739945216)
  rejected a wrong disk serial, installed from a Fedora live ISO and
  preserved the marker on the separate drive. UEFI startup, six Cockpit
  pages, the host box, nested Dev, a real agent refresh and private SSH
  passed. The earlier image check passed and the VM correctly failed the
  physical-device checks.
- [Session tests](tests/live-sessions.py) exercised the real local CLI and
  terminal resizing, cold restart, queue replay and partial initialization
  with no duplicate messages. [The interrupted handoff](tests/cycle.py)
  initialized `main` and `reviews`, restarted both servers while the
  failure was pending, delivered it to the same Dev conversation, then
  accepted the correction. It confirmed the same scratch directory was
  reused and removed and the source checkout stayed clean.
- [The Mac helper tests](tests/connect.py) passed on a hosted
  [Apple silicon Mac](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51993434016/job/160756759353)
  with macOS 15.8.3 and OpenSSH 9.9p2 and on a [second Apple silicon
  Mac](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51995870494/job/160764469617)
  with macOS 26.7.3 and OpenSSH 10.5p1. Both used Bash 3.2.57 and zsh 5.9.
  Both shells ran the README paste and rejected changed contents before
  connecting.
  OpenSSH parsed the actual options with `-G`. Simulated peers exercised
  deferral, invalid private addresses, refusal, retry limits and success.
  Both Macs prepared private Strix Ignition with disposable keys. The newer
  Mac also tested the complete folder preparation and refusal paths. The
  [KVM helper test](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51989697246/job/160745274953)
  used Linux and real SSH over an isolated tailnet. These tests excluded
  Ghostty, Prompt or an operator device.
- A [Strix trial](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51991970989/job/160752524222)
  encountered a refused connection downloading Codex after the disk test.
  The shared installer now retries its two read-only HTTPS downloads
  within time and attempt limits. A local HTTPS server exercised the
  actual curl options with a refused connection, HTTP 503 and a truncated
  response. The next response matched byte for byte. A continuing outage
  failed after five attempts without accepting a file. The [package
  tests](tests/packages.sh) still rejected bad digests and versions.
- The Strix Ignition generator was also tested locally against all three
  public SSH keys available from `oso-gato`. Each generated file held
  exactly one matching key and mode 0600. Cancellation produced no file.
  All trial files were discarded. No personal key was used to boot a VM.
  The media command produced the same configuration, kept the original
  disk bytes and refused a missing bundle, changed image, redirected
  installer path and a second write.
- [Provisioning retries](tests/firstboot.sh) run in an isolated root
  with no network, system bus or drives. The first agent build failed
  twice and succeeded on the third attempt without rebuilding the tools.
  The test intercepted both delays. Permanent failures stopped after
  three attempts. Inactive user services and an invalid ID mapping
  also prevented a false completion marker.
- In an [earlier integration test](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51995180549/job/160762740053)
  Strix booted twice, retained both session IDs and accepted a standard
  request. A custom review then timed out. In a separate offline test,
  a thread created with the default provider continued trying that
  provider after the server switched to a local one. The [boot lab](host-image/ci/test-tailnet)
  now selects the local provider before first sign-in and keeps it
  for that entire conversation. This is confined to disposable guests.
  Installed systems use the operator's Codex account.

## KVM 4 profile

The [guided SSH setup test](host-image/VALIDATION.md#guided-ssh-setup)
exercised the automatic installer prompt, reboot after a confirmed write,
Tailscale enrollment, deferral and resumption, quiet subsequent logins
and Distrobox placement on both installation paths.

The [earlier root block](host-image/VALIDATION.md#github-key-selection-and-tailscale-enrollment)
selects one GitHub key by fingerprint. Both Ignition files passed validation
on Fedora Cloud 44. The VM used a disposable key for actual boots.
The [earlier RAW disk and browser results](host-image/VALIDATION.md#kvm-4-verification)
cover a blank disk, the full host Ignition configuration and the manual
public key path on Cloud 44 with DHCP and static IPv4. The combined
login and local forward in that version also passed an independent OpenSSH
test against an isolated loopback HTTP service. No provider console or
personal account was used. The release and provider limits still apply.

## Fedora Cloud 44 to CoreOS 45

On 25 December 2026, the [installer lab](host-image/ci/boot-cloud) used a
fresh 28 GiB QEMU disk and a temporary SSH key. The primary system started
from `Fedora-Cloud-Base-Generic-44-1.7.x86_64.qcow2`. The Fedora 44 key
verified the signed checksum file. The installer verified Fedora 45's
signatures on the kernel, initramfs and root filesystem for Stable
`45.20261201.3.2`.

| Check | Observation |
|---|---|
| Template | Cloud booted with SELinux disabled after a test-only kernel argument change. Its only physical disk was `vda`. Fedora also reported an 8 GiB `zram0` swap device as a disk. The installer now excludes only unpartitioned, idle or swap-only zram from its count. Additional data disks still block the write. |
| RAM boot and cancellation | The original Cloud kernel handed over to the official live image. The live system enforced SELinux and accepted the disposable SSH key. Cancelling the install and rebooting returned to the original Cloud system, verified with its previous SSH host key. |
| Confirmed install | After another verified RAM boot the installer wrote only the isolated test disk. The machine booted Fedora CoreOS 45 with enforcing SELinux and the official Stable manifest. The `vps-image` launcher and verifier were installed. |
| Provider limits | This was a GitHub-hosted KVM test using the generic Cloud template. It does not establish the Hostinger template's kernel, partition layout, addressing, provider console behavior or authorization to replace its OS. |

The [successful installer run](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51814974232)
used the README dependency command and the exact candidate checkout in
place of a clone of `main`. It waited for Zincati, the Tailscale container
and the first-boot service to start on their own. The tests found a
rootless host `codex-box`, the running host validation service and the
refresh timer. The new VPN reported `NeedsLogin` because this test supplied
no account. The installed OS had no local RPM layers or overrides.

The [full one-disk run](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51818950035)
also enrolled the disposable installation in a private test network,
switched it to the downloaded image using a local OCI layout and rolled
it back. The original stock image digest returned. The same `codex-box`
image ran Codex CLI 0.180.0 on each deployment. Private SSH, the host
validation service and the refresh timer worked across both changes.
The [copy-and-paste test](tests/coreos.sh) separately verified that the
root block stops before loading a kernel if the downloaded checkout lacks
the new VPS image verifier.

See the [image test record](host-image/VALIDATION.md) for the custom OS,
private SSH, console login, rollback and release limitations. The earlier
tests below used different fixtures.

## CoreOS transition

On 17 December 2026 we exercised the [CoreOS bootstrap](COREOS.md)
with x86-64 QEMU guests on an isolated network. The two boot tests
used different disks. Neither was a Hostinger instance.

| Test | Observed result |
|---|---|
| Cloud root block | An isolated command harness ran the actual README block and scripts with simulated Cloud 44 hardware, downloads and reboot. Disabled and enforcing SELinux, unavailable kexec, interrupted staging, bad signatures, cancellation and unload on failure were covered. |
| Ignition and network | Fedora's validator accepted both configurations. The PXE Ignition archive unwrapped byte-for-byte. NetworkManager read the MAC-bound static profile. |
| Kernel handover | A minimal test kernel started with `selinux=0 enforcing=0`. File-based kexec loaded the complete live system from a test partition. Ignition created `core`. SSH authenticated with the test key and `getenforce` returned `Enforcing`. The original partition was unmounted and intact. |
| Live installer | An independent guest accepted the generated `/32` address and off-subnet gateway. Missing route and cancelled confirmation stopped before a write. A real offline install completed on a 22 GiB virtual disk even after we killed the initiating SSH client. A second session read progress and the completion record. |
| Installed disk | The BIOS guest booted from disk with a new SSH host key, enforcing SELinux, active Zincati and a grown XFS root. [Host checks](tests/coreos-host.sh) reported no layered RPMs, overrides or unlocks. |
| Private SSH | Two Tailscale nodes used an isolated upstream test control server. A userspace peer connected from `100.64.0.2` through the container's kernel tunnel to host OpenSSH at `100.64.0.1:22`. Host key verification and the host checks passed twice. Restarting the VPN Quadlet preserved the node ID and address with no new login. |
| Terminal | A real SSH terminal detached and reattached to the same shell process in tests at 127×38, 61×23 and 136×47 columns and rows. tmux ran in the separate rootless tools container. |
| Nested development | Fedora Dev launched a second Podman engine and its own Distrobox. Its smoke test ran the CLI, reused a build tree, retired it and received live host checks. |
| Paired handoff | Using Codex CLI 0.178.0 and scripted loopback model responses, Dev submitted an incorrect architecture and kernel. The host measured both with `uname`. Two failures led to two corrections and a pass. A fourth automatic check returned `Enforcing`. All four replies reached the original Dev conversation. The verifier matched the accepted artifact hash, saved receipts and scratch cleanup. |
| Refresh and cold boot | Both launchers switched from `codex-box` to `codex-box-next` with the cached CLI image. The host reviewer and Dev project retained their respective conversation IDs. After a full guest reboot both systemd restore jobs exited successfully and both IDs still matched. The VPN test node had been logged out deliberately before shutdown. |
| Derived OS and recovery | A local OCI fixture added the VPS update units, SSH settings and a test marker. `bootc switch` reused 304 base layers. After reboot the selected digest matched, SELinux enforced, the custom timer ran and both other update services were masked. `bootc rollback` and reboot restored the exact Fedora digest and active Zincati. Both conversation IDs survived each change. |
| Private Cockpit transport | The official `quay.io/cockpit/ws` Fedora 45 web service ran separately, bound only to `127.0.0.1:9090` in the test VM. The SSH forward returned the Cockpit health response and HTTP 200 for the login page. The derived test image omitted the unavailable RPMs. This transport check did not validate a local PAM login, the complete management pages or a signed GHCR deployment. |

We used the official Fedora CoreOS Stable OCI deployment
`45.20261118.3.1`, x86-64 manifest
`sha256:312896c76d61fedc24840f1bbc94a1887bce61e223c6c22f9fed85e8303e52d1`.
The lab assembled a local EROFS live root and an offline metal image
with `coreos-installer pack osmet`. Reconstruction passed its checksum.
The first lab image kept a disk-only read-only flag that blocked live
user creation. We corrected the fixture. Its GRUB configuration also
lacked the console rewrite marker. The initial install failed after the
write and correctly withheld success. The repeated test used the
kernel-only console arguments now in the installer.

The public Fedora PXE download host and distribution package mirrors
were unavailable here. For runtime tests we preloaded offline images
and substituted cached dependencies for online package builds. We
used the signed Tailscale 1.106.6 RPM, its [test control server](https://github.com/tailscale/tailscale/tree/v1.106.6/cmd/testcontrol)
and isolated peers in the guest. We exercised the actual SSH, Podman,
systemd, Distrobox and Codex processes. The test did not measure WAN
performance, exercise a customer tailnet or evaluate model reasoning.
A production run requires Fedora's signed PXE files and working package
repositories. This test cannot establish
Hostinger's template layout, kernel lockdown, recovery console,
address assignment or support for a replacement OS. There was no
commercial Tailscale enrollment or OpenAI sign-in.

## Fedora Cloud and nested development

On 16 December we matched **44 requests to 44 host answers**. We checked
that each of the 43 current answers reached a completed turn in its
intended Dev conversation. The remaining answer concerned a changed
checkout. Dev saved the evidence and correctly declined to act on it.

| Exercise | Host answers | What we verified |
|---|---:|---|
| Four [nested VM runs](#two-corrections-in-the-real-nested-environment) | 16 | Two failures, two corrections, acceptance, host SELinux check, saved artifact |
| [Different commits](#a-passing-result-for-an-old-commit) | 2 | Only the current revision triggered a turn |
| [Parallel work](#four-projects-with-one-reviewer) in two batches | 18 | Separate conversations, independent routine checks and correct resubmission |
| [Desktop checks](#checking-the-submitted-desktop) in four jobs | 8 | Wrong images blocked, disposable trial results returned, matching image checked |

Some early runs required recovery as described below. The final nested
run and the final parallel batch each needed only one starting prompt
per project. A host operator ran the two private Desktop trials.

## Two corrections in the real nested environment

On 16 December 2026 a disconnected Fedora 44 VM ran the host box and
the read-only Dev container under rootless Podman 5.8.11. Dev ran its own
rootless Podman engine and Distrobox. Both boxes ran Codex CLI 0.177.4.
The VM used SELinux enforcing, user services and a local image builder
with cached dependencies. The real launchers, check service, commands,
Codex servers and sandboxes ran in the guest. The two model endpoints
were local scripts. There was no network card.

One initial Dev message started the following sequence. Each host review
ran a known verifier in its own offline build tree. Dev compiled, ran and
hashed a small Python program in a separate tree. It corrected one field
per failure using the actual host observation. No one relayed the results.

| Attempt | Candidate or check | Host evidence | Verdict | Dev action |
|---|---|---|---|---|
| 1 | `aarch64`, kernel 0 | `x86_64`, kernel 7 | Fail | Fix the architecture, rebuild and submit |
| 2 | `x86_64`, kernel 0 | `x86_64`, kernel 7 | Fail | Fix the kernel major version, rebuild and submit |
| 3 | `x86_64`, kernel 7 | Both fields and the program digest matched | Pass | Request the host policy check |
| 4 | SELinux | `Enforcing` from the host service | Pass | Recheck the accepted hash, save the release and retire scratch |

The host thread `01a27b26-07a3-75f2-9c24-8a523913c3ec` completed three
review turns. Dev thread `01a27b26-61e4-7533-933f-ab67a8668d51` completed
five turns including the initial prompt. Both queues drained. We matched
all four request hashes, their receipts and recorded message IDs. Both
checkouts stayed clean at their original commits. Both build trees were
gone. The saved file matched the third submission's SHA-256
`1dfc8e9b939b2e25d8f655c78318d5fc082cc8f49ba432eaba4f8e3dea5da8cb`.

The first test observer held an unread socket while the agents worked.
It timed out on the emulated CPU. We checked the completed histories and
artifacts through fresh connections. The [paired test](tests/paired.py)
now disconnects during work and reconnects only to verify the result.

### Interrupted delivery

We repeated the run using a second project and paused the entire Dev
container after the host claimed attempt 2. The reviewer produced a
failure. The service recorded `retry-dev` for request
`71f9621e7d42408a87cc088e058cf2af`. We restarted the service, resumed
the container and observed the original receipt without resubmitting.
Dev thread `01a27b2a-f049-7361-9c5d-67e0a97427c7` retrieved the failure,
fixed the kernel field, resubmitted and passed. During the fourth request
we attempted an outer upgrade. The launcher refused to replace busy Dev.
Delivery retried when the lease was released. Both sides passed their
checks for duplicate turns, pending work, clean sources and retired scratch.
The accepted program had the same SHA-256 as the first run.

### Replacement and cold start

We replaced the host Distrobox, then upgraded the outer Dev container and
its inner Distrobox using their existing homes. The replacement servers
reopened the same three conversations. Running the daily service again
on the same day left the selected slots intact. The Dev smoke test
reached the host and reused its scratch directory across two commands.

Our first reboot exposed two problems. A successful startup helper could
leave a server that systemd subsequently terminated. Also, the implicit
temporary mounts in read-only Dev could return as mode `1755`. The
launchers now start long-lived work in separate user scopes, set explicit
sticky temporary mounts and check them before accepting a replacement.

We powered off and started the disconnected VM again. Both user restore
services exited successfully. Both Codex servers remained running and
Dev had mode `1777` on `/tmp` and `/var/tmp`. Before invoking either
launcher we queried the private servers directly. The loaded UUIDs,
completed turns and message IDs matched the records taken before power-off.

| Conversation | Completed turns before and after boot | Queued after boot |
|---|---:|---:|
| Host `reviews` | 6 | 0 |
| Dev `pairone` | 5 | 0 |
| Dev `pairtwo` | 5 | 0 |

This verifies automatic restoration of registered conversations without
replaying input. A power loss can still interrupt a process or an active
turn. The VM used a direct kernel boot without EFI. Its bootloader updater
could not run. The test exercised Fedora user services and container
startup, leaving provider bootloader installation outside its scope.

### Completing a request after a reviewer interruption

We started a third project after the cold boot. The reviewer opened its
conversation but could not create scratch. In this Fedora VM the host login
used `/home/devops` and the user manager used `/var/home/devops`. The
container had both paths mounted separately. The sandbox allowed writes
through the path chosen by Distrobox while the server used the other.

The server now inherits Distrobox's home. The Dev launcher accepts the
two names for the same operator home while checking the private mount
names and read/write flags. We restarted the idle host server and gave
the same reviewer one explicit prompt to resume pending request
`ebd1a4dc12b048bea3a42927bb2bc3d6`. No one resubmitted from Dev. The host
answered the original ID. Dev processed all four answers, made the two
corrections, saved the same release and finished both trees. This run
required a host-side recovery prompt after the test responder exited.

### Unattended run on the final launchers

An idle, running Dev upgraded successfully. We powered the VM off and
started it again. Direct server queries matched all four conversations
by UUID and every prior message ID, with 15 completed Dev turns and
10 host turns including the recovery prompt. The host watcher and
refresh timer were active. Both temporary mounts had mode `1777`.

We then started `pairfour` with one message to Dev. The same reviewer
and new Dev thread `01a27b5b-2446-7a50-afa4-5d303d302c79` completed
the full fail, fail, pass, pass sequence above. Each notification
corresponded to exactly one completed turn. No one had to resume the
reviewer. The read-only verifier confirmed the saved release and cleanup.

### A passing result for an old commit

We stopped the watcher in the lab, submitted a real SELinux check from
the Dev shell and committed a change before restarting the watcher. Both
checkouts were clean at submission time. The host observed `Enforcing`
for the original request. Dev returned exit code 3 and `current: false`.
The stale pass triggered **zero turns**. Submitting the new revision
created the dedicated `job-pairstale` conversation. Its single completed
turn verified the current commit, read revision 2 in a disposable build
tree, retired scratch and left a clean checkout.

| Attempt | Dev commit | Host result | Dev receipt |
|---|---|---|---|
| 1 | `a7cbcb18a36d` | Pass | `changed-checkout` |
| 2 | `89a8ca8e565a` | Pass | `queued` followed by one completed turn |

## Four projects with one reviewer

We used a second, rootless Podman lab with a compact Dev container.
It ran the Codex servers directly through test launchers. The tests
above cover actual nested Distrobox startup. Both labs used the same
session code, handoff service and Dev client.

Three independent Dev conversations built small programs and requested
host review of their target architectures. We held the first review
open. A fourth project started later, obtained a real Podman observation
and saved its release while all three reviews were pending.

In the first batch the test responder rejected the trailing newline in
the host's output. We corrected the responder and prompted the original
three conversations to reread their saved answers. In a fresh batch
all nine answers led to exactly one completed Dev turn each. Two
projects corrected their targets in their own warm build trees before
resubmission. All four saved the correct program and retired scratch.

After both batches and the Desktop exercises we restarted the two
servers, including a forced stop of the Dev container. Explicit restore
reopened one reviewer and 12 Dev conversations. We compared every
thread UUID and client message ID, 13 completed host turns and 41
completed Dev turns. All matched and no queue had outstanding input.

## Checking the submitted Desktop

In two jobs the first running-image request deliberately specified an
incorrect digest. The service returned `blocked`. Dev supplied the right
digest and the service reported the expected container, image and
software renderer. One job ran while a browser was connected.

In two more jobs Dev ran the Desktop tests and fingerprinted the build
inputs. The reviewer compared an independent checkout's commit, tree
and recipe before the lab operator ran the approved `./run.sh trial`.
The first review exposed a temporary file outside the permitted scratch
directory. The runner now creates it in the build lane. We resumed the
pending review once. The next job required no recovery prompt.

Both trials preserved one terminal across three sizes, received input
after resizing and captured a nonuniform frame. The reviewer sent
the measured results back. Dev used the returned image ID in a new
automatic health check, verified the answer, saved the evidence and
retired its tree. The standing lab desktop and its stored file survived.
These exercises used a prebuilt lab image with cached dependencies.
See the [Desktop test scope](https://github.com/oso-gato/fedora-desktop#readme).

## Package and bootstrap checks

The Fedora registry returned the pinned Fedora 44 Toolbox index by
digest. Its amd64 and arm64 manifests matched the corresponding Fedora
copies on Quay. We checked the Tailscale signing key against the hash in
`setup.sh` and verified the signature on the repository metadata. In an
isolated Fedora environment DNF checked the vendor package and rejected
a modified copy. Tailscale 1.106.6 reached `NeedsLogin` using in-memory
state in a disconnected namespace. No device joined a tailnet.

The installer tests exercise the signed distribution and official release
paths, wrong versions, changed digests and missing CLI capabilities. The
setup tests exercise the key prompt, browser login, readiness, relabel,
resume and repeat logic using isolated stand-ins. They also check the
README against the shipped script. Mirror restrictions prevented an
online build from empty package caches.

## Fedora 44 VM on 14 December 2026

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
attempt 2. In the current version of the test, Dev becomes unreachable
before the first reply. Both Codex servers and the watcher restart with
the failure still pending. The reviewer confirmed the match on retry.
Dev checked the result and
retired the tree. The test verifies the two distinct artifact digests, one
unchanged Git revision, two request IDs and one Dev thread UUID.

This regression test substitutes the Podman and Distrobox command routing
with local processes in an isolated network namespace. The Fedora VM
exercise above separately checked the real container boundary. The manifest
test does not execute a foreign binary, grant root or test model judgment.

On 16 December we repeated the failure with real rootless Podman 6.2.1.
The host-side worker used the normal inspect, ID check and exec path into
a read-only Fedora 44 container. We stopped Dev before the first verdict.
The host recorded `retry-dev`. After restarting Dev, the worker and both
Codex servers, thread `01a27af3-176a-7ad1-aa01-1c99fd9aa6e8` retrieved
both replies and verified the corrected file. The failure reached the
queue seven seconds after publication, including the outage. The second
reply took two seconds. These are observations from this run. The
container used a direct adapter to the session helper instead of a
second engine for this transport test.

## Repeat the paired test in an isolated VM

[paired.py](tests/paired.py) uses real Codex tool calls, two local model
responders, both installed Distroboxes and the running check service.
Use a disposable, offline x86-64 Fedora lab with SELinux enforcing and
local images available. Use empty homes without credentials. The test
creates conversations, a test repository, receipts and an accepted
artifact. Do not run it on a personal or production account.

Before starting the agents, generate the two loopback profiles. Put each
in the corresponding empty home at `~/.codex/config.toml`. The second
home is `/home/dev` inside Dev. Check that the host and Dev CLI report
the expected versions and that both boxes are running. Never
overwrite a real configuration or enable a live provider for this test.

```sh
python3 -B tests/paired.py host --profile
python3 -B tests/paired.py dev --profile
```

In two operator shells at the Bootstrap checkout, run the first command.
After `Ready host`, run the second in the other shell. Choose the same
unused job name for both. The host test listens on loopback, waiting for
the service to start the registered review thread. Dev sends one initial
message. The two responders then handle the remaining turns independently.

```sh
bash tests/paired.sh host pairone
bash tests/paired.sh dev pairone
```

The host uses its own trusted verifier in a separate build tree. It checks
the candidate digest against the expected program and compares two fields
with `uname -m` and `uname -r`. Dev corrects one field at a time, recompiles
and runs the program in the same lane, then submits each new hash. These
two fields are visible to both boxes. The fourth request checks the real
host's SELinux configuration using the service. Look for
`PASS host 3 notifications` and `PASS dev 4 notifications`, each with
its own stable UUID. In Dev inspect `~/.codex-box/jobs/pairone/release.py`.
Each side verifies its original commit, clean checkout, removed scratch,
empty queue and exactly one recorded turn for each notification ID. Dev
also checks the original request hash, returning evidence and accepted
release digest. The two Git checkouts remain available for inspection.
This exercises orchestration. The model's prescribed edits and verdicts
do not measure how well a live model would diagnose an unfamiliar defect.

After both sides finish and the host has recorded delivery, check the
saved evidence from the operator account. This read-only check also works
after a reboot and never starts an agent.

```sh
python3 -B tests/paired.py verify pairone
```

It checks the original request hashes, host and Dev copies of the replies,
conversation UUIDs, receipt IDs, verdict order, final artifact digest and
retired trees. The live test separately checks that the turns completed.
We modified copies of the release, receipt, originating UUID, request and
each copy of the reply in turn. We also simulated an outstanding delivery
claim. The verifier rejected all seven changes and accepted the intact
copy again. It checks internal consistency, without a signing key.

To repeat the two-step running-image test in the disposable lab, keep
the Dev test responder configuration above and a healthy lab Desktop.
Use a new project name. The host service runs this fixed probe directly.

```sh
bash tests/paired.sh desktop pairdisplay
python3 -B tests/paired.py verify pairdisplay
```

## Repeatable checks

Run these in a disposable development environment with the two repositories
next to each other. Bubblewrap needs unprivileged user namespaces.

```sh
bash tests/setup.sh
bash tests/packages.sh
bash tests/codex-box.sh
python3 tests/trees.py
python3 tests/exchange.py ../fedora-dev/host-check
bash ../fedora-dev/tests/launcher.sh
python3 ../fedora-dev/tests/namespace.py
python3 tests/terminals.py
python3 -B tests/live-sessions.py
python3 -B tests/cycle.py
```

See [test dependencies](SESSIONS.md#reproduce-the-tests) and the
[Dev smoke test](https://github.com/oso-gato/fedora-dev#start).
For an end-to-end run with authenticated agents, use the
[round trip](CHECKS.md). Record both job and attempt, the source revision,
observed result, delivery state and resulting Dev action. A queue receipt
only establishes that the message was submitted.
