# Host image validation

The [Bootstrap test record](../VALIDATION.md) covers the installer, host
agent, development handoff and rollback. These tests cover the additional
host packages, access policy, update verification and recovery. No production
tailnet, VPS disk, Strix machine, registry package or release was modified.

## Two CoreOS profiles

The [inventory](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51983066063)
used Fedora's signed x86-64 CoreOS Stable `45.20261201.3.2` with kernel
`7.3.6-300.fc45.x86_64`. The base already contained the signed AMD GPU,
XDNA, Realtek and MediaTek kernel drivers. Strix adds the missing wireless
userspace, MediaTek firmware and system VM support. Both profiles use
build-time packages and separate update channels.

### Strix recovery on two drives

The [boot test](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52117887842/job/161155651444) used [source 9693268](https://github.com/oso-gato/fedora-bootstrap/tree/969326843426b64fdecd4bac381f2c5b690ebb6d).
The [record](docs/strix-recovery-20261227.json) identifies the exact
image, lab ISO copies, firmware checks and Strix-only RPMs. The
[macOS](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52119671040/job/161161358080) and [Linux](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52114178254/job/161143834643)
clients exercised personalization and simulated writes. The same
installer files ran on Linux and Intel macOS 26.7.3. The Mac queried
its disk inventory read-only. No Apple Silicon runner picked up this
revision. This trial did not publish a signed release.

1. The live Fedora USB and the installed OS used separate Ignition files.
   On the default path, two virtual NVMe drives were present. The installer
   refused the wrong serial. After keyboard approval it wrote the 2 TB
   system drive. The virtual disk then booted without the USB. Both marker
   regions and the allocation map of the 4 TB data drive stayed unchanged.
2. A second USB selected `--reuse-data`. A blank drive and an invalid
   home failed before the erase prompt. The [fixture](ci/fixture-strix-data)
   created four XFS partitions on a disposable disk. Two fresh system
   overlays booted independently from the same installed image. Only the
   data disk held VM state and Podman volumes between them. Both logins
   accepted the new key and refused the old key on the retained home.
3. [System libvirt](ci/guest-strix-vm) booted two persistent UEFI Linux
   guests with virtual NICs on the default NAT network and file-backed
   virtio disks. One used nested KVM without a TPM. The other used QEMU
   software emulation with a TPM 2.0. The second host boot recovered both
   original definitions and UUIDs without redefining them. The lab checked
   SHA-256 for each disk, firmware variables, kernel, initramfs and the
   emulated TPM state before restarting. Each guest reached PID 1 and
   read its own seeded block on both boots.
4. [Podman](ci/guest-strix-volumes) recovered actual volume markers in
   the operator and system stores. A different synthetic NVMe with cloned
   UUIDs failed the identity check before normal startup. Its allocation
   map, including zeroed extents, was unchanged.
5. The [network test](ci/guest-strix-net) negotiated two active links with
   a virtual 802.3ad switch, obtained DHCP and exchanged packets. It then
   restarted the test links in single-port DHCP mode and repeated the
   exchange. The [radio test](ci/guest-strix-radio) loaded the drivers
   and NetworkManager Wi-Fi plugin, parsed a sample SSID and checked the
   supplicant and BlueZ on D-Bus.
6. The system-only installation also ran the agent and private-network
   tests, including the nested Dev handoff and the Cockpit browser test.
   The Virtual Machines page displayed a test system domain. The lab used
   actual Codex binaries with scripted replies and temporary credentials.
7. The [recovery lab](ci/metal-reuse) used the same home on a clean
   system deployment. Tailscale prompted again. The lab joined an isolated
   coordinator and confirmed a different node public key. The agent image
   and both saved thread IDs (`main` and `reviews`) matched the originals.
   A subsequent interactive SSH login skipped setup. This tests an
   existing local credential, without a real OpenAI sign-in.
8. An [earlier reset](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52111387634/job/161134984191)
   restored both sessions, but the validation service stopped. In a
   separate PID 1 test the previous Python worker still held the mailbox
   lock after a stop signal. The updated worker stopped and released it
   on three consecutive attempts. On the recovered Fedora system the
   [Dev client](https://github.com/oso-gato/fedora-dev/blob/bf163b920bba50007b3750b99db439e7be20fa25/host-check)
   in an isolated Podman container received `Enforcing` and `true`
   from the host. Stopping the service released its lock. Starting it
   again allowed another check to return `Enforcing`.

**Test boundary** · Nested KVM guests with a software TPM stalled in UEFI
using both the [CRB](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52102733474/job/161107239008)
and [TIS](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52108040890/job/161124315152)
interfaces. Neither reached the Linux marker in 240 seconds. These
results leave the combination unverified on physical Strix hardware.
The lab tested KVM and software TPM separately, without Secure Boot
inside the guests. It did not restore a VM taken from real hardware.

An [earlier run](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52114178254/job/161143834730)
passed mailbox recovery. Its accelerated guest entered Linux but did
not finish startup on the second boot. The browser also saw a blank
Podman frame. The current lab uses serial-only test guests with a
virtio entropy source and no legacy keyboard or mouse probes. The
browser waits for visible plugin content and can reload a blank frame
once. A missing container name still fails the test. The cause of the
earlier stalls was not isolated. These changes affect test guests and
the browser check only. The passing run needed no browser reload.

The [disk guide](../STRIX-STORAGE.md) describes the physical checks.
The lab requires `strix-check` to report missing physical devices on
the VM. Its expected failure appears in the log. The separate image
check passed. The trial used no physical Strix controller, personal
guest workload, switch, Wi-Fi access point, Bluetooth accessory,
private tailnet, USB stick or production SSD.
The earlier candidate downloads below predate this recovery work.

### Verified candidates, 27 December 2026

The [machine-readable evidence](docs/verification-20261227.json) records
job links, build revisions, booted digests, original archive checksums,
test-only thread IDs and four handoff receipts per host. **These are
unsigned trial downloads.** A signed release from `main` is still needed.
No production channel, hardware or personal account was provisioned.

#### Strix installer and first boot

The [full Strix build](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52048748883/job/160934509998)
passed on [7e8d508](https://github.com/oso-gato/fedora-bootstrap/tree/7e8d508e5fbf2f3be1670e402dbc54b29eec13fd).
A live UEFI guest booted the personalized hybrid USB without Internet
access. Both the SSH prompt and virtual keyboard worked. A wrong serial
was rejected. After approval the installed system booted directly via
NVMe with the USB removed. The 4 TB data drive came first in enumeration
and retained its allocation map and test patterns. The [rehearsal](../VALIDATION.md#personal-usb-installation-27-december-2026)
describes the disk layout and how the separate agent tests use the same
installed bytes.

The [firmware comparison](docs/firmware-20261227.json) covers 13 files
from the [initial inspection](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52047616436/job/160930878546).
All 13 hashes matched the second build. NetworkManager parsed the optional
bond and both port configurations. This checks the file format. The
switch, real adapters, radio links and accelerator workloads still need a
physical test.

- [OCI download](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52050475544/job/160940090073)
  verified 307 content blobs, 306 layers, Linux amd64, source revision,
  profile and exact manifest after a separate download.
- [USB download](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52050475544/job/160940090373)
  checked the hybrid boot layout, blank Ignition space, installer payload,
  ISO and embedded compressed disk. Decompression reproduced the pristine
  disk's SHA-256. The client rejected the unsigned trial.
- Two Macs running macOS 26.7.3, one on
  [Apple silicon](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52050475544/job/160950379046)
  and one on [Intel](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52051689385/job/160943994911),
  downloaded the full archive, verified both digests and rejected the
  test signature in the production client. Each created a personal ISO
  with a test copy trusting a disposable signer. Only bytes in the
  reserved 256 KiB Ignition area changed. Each Mac verified the file
  checksum, temporary SSH key and three network profiles in both live
  and installed configurations. No physical stick was used.
- [macOS 15](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52049940230/job/160938342129)
  and [macOS 26](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52049940230/job/160943750797)
  on Apple silicon, plus [Ubuntu](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52049940230/job/160938341628)
  exercised the inventory and release checks, cancellation, bad media,
  wrong keys and simulated write failures. Native Mac checks queried
  `diskutil` read-only. No physical USB device was written.

#### Hostinger KVM 4 rehearsal

The [VPS test](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52049599616/job/160937683721)
used [b8414d7](https://github.com/oso-gato/fedora-bootstrap/tree/b8414d79544fa88445e3dde937f3330ab2ec6f89)
with four vCPUs, 16 GiB RAM and a single 200 GB disk. It started on
Fedora Cloud 44 with SELinux disabled. It checked GitHub public key
selection in plan mode, booted RAM recovery with a disposable key and
tested cancellation before installation. One guided authorization then
installed enforcing CoreOS. Private SSH triggered the verified image
switch, reboot and reconnection. Codex setup resumed after interruption.
A later rollback preserved the Tailscale identity and both original
host conversations. Dev could still request validation after recovery.
The [independent VPS download](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52052263439/job/160945856920)
matched the booted manifest. All 307 content blobs, 306 layer
descriptors and the profile and source labels passed verification.

An [earlier trial](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52047616436/job/160931308616)
had timed out while waiting for Zincati during initial downloads. The
stock unit reported `After=` dependencies on `multi-user.target` and
`boot-complete.target`. The [test](ci/boot-cloud) now waits for the VPN,
agent and those two targets before timing Zincati separately. It still
requires every check to pass. The separate [Strix client](../coreos/strix_usb.py)
requires its own successful release job on a completed `main` run. An
unrelated VPS failure no longer hides a successfully published Strix
artifact. Digest, source and signing identity checks still apply.

#### Both hosts

The profiles used the same signed Fedora CoreOS input. Each ran
Tailscale, six authenticated Cockpit views, a rootless host `codex-box`
and another `codex-box` inside Fedora Dev. Both used the public
[Dev checkout](https://github.com/oso-gato/fedora-dev/tree/bf163b920bba50007b3750b99db439e7be20fa25).
The real Codex CLI used scripted responses. Each original review thread
received three custom requests. Each original Dev thread received four
answers. Two incorrect builds were corrected, the third was accepted and
the automatic SELinux check passed. The final test-file digest matched
across hosts, the source stayed clean and both working trees were removed.
The disposable tailnet, temporary signing keys and local model provider
did not use operator accounts.

### Booted candidates, 26 December 2026

These older records and GitHub links use the previous hardware profile
identifier. All current installer and channel names use `strix`.

Both profiles passed the [same build](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51998288261)
from [`e1a9ce0`](https://github.com/oso-gato/fedora-bootstrap/tree/e1a9ce07188aa708e246c2225c15724615b933cc).
Both used Fedora's signed Tailscale RPM, private Cockpit and enforcing
SELinux. All six console views opened over private SSH. The VM tests
ran Codex CLI 0.180.0 in both roles with the public [Dev launcher](https://github.com/oso-gato/fedora-dev/tree/bf163b920bba50007b3750b99db439e7be20fa25).

| Candidate | What passed |
|---|---|
| [VPS](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51998288261/job/160772679517) | One disk confirmation from Fedora Cloud, RAM recovery, stock install, private SSH, automatic image switch and reconnect, interrupted Codex login, both conversations, nested Dev and rollback on the same disk |
| [Strix](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51998288261/job/160772679511) | Media preparation, live UEFI installation, wrong-serial refusal, second-drive marker intact, exact RAW manifest, driver and firmware checks, real agent refresh, two cold boots and nested Dev |
| [Repeated validation](../VALIDATION.md#end-to-end-result-26-december-2026) | On both custom images the original host reviewer handled three requests, Dev received all four results and the accepted artifact hash matched across machines |

The [verification record](docs/verification-20261226.json) gives the
booted manifests, package samples, disk and ZIP hashes, download links,
expiry times and handoff receipts. GitHub lists 9 January 2027 as the
expiry date. A GitHub sign-in may be required. **These are lab builds.**
Neither signed production channel was advanced. Use only a signed
`main` release for installation.

An [independent download check](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52001255404)
fetched all three original archives on separate workers and checked
their sizes and SHA-256 values. The [VPS](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52001255404/job/160781789209)
and [Strix](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52001255404/job/160781789550)
archives each passed the [OCI verifier](ci/verify-archive.py) for 307
blobs, 306 layers, platform, host profile, source revision and exact booted
manifest. The [metal download](https://github.com/oso-gato/fedora-bootstrap/actions/runs/52001255404/job/160781789499)
matched both the compressed file and the original 10 GiB disk before
personalization. The preparation command correctly refused to turn this
unsigned test archive into installation media.

### Installer and recovery

| Experiment | Result |
|---|---|
| [Guided installation with a routed /32](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51990133967/job/160746230764) | Four vCPUs, 16 GiB RAM, a single 200 GB disk, Fedora Cloud 44 with SELinux off. The README key selector used GitHub in plan mode. An ephemeral key was used for actual boots. Cancelling the separate manual path returned to Cloud. Guided mode then required one exact disk authorization. |
| [Private switch and rollback](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51990133967/job/160746230764) | An unreachable registry and a wrong profile were refused. A signed guest registry supplied the exact tested image. A deliberate SSH disconnection during staging did not interrupt the switch. Native Tailscale kept the same node ID, address and public key. Device sign-in resumed after interruption. A rollback reached the original stock digest and restored the VPN container and Zincati without immediately switching back. |
| [DHCP and automatic SSH reconnection](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51989697246/job/160745274953) | The Mac-compatible helper ran under Linux with a real OpenSSH client. It kept the installed host key while moving to the private peer, triggered the signed switch, followed the reboot and reached the Codex device prompt. Nested Dev requested fresh checks on stock, custom and recovered stock. This VPS job passed. Its separate Strix job encountered a test profile permissions issue. |
| [macOS 15](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51993434016/job/160756759353) and [macOS 26](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51995870494/job/160764469617) | Bash and zsh passed the README paste, integrity and reconnection scenarios on Apple silicon. OpenSSH parsed the flags using simulated peer responses. Each Mac generated an Ignition file with one disposable key. macOS 26 also exercised the complete Strix media command. |
| [Two-disk installer](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51988155881/job/160739945216) | The official Fedora live ISO booted with UEFI and two virtual NVMe disks. A 4 TB data disk was enumerated before the 200 GB system drive. The installer rejected the wrong serial before writing and accepted the correct system disk. A 1 MiB marker on the data drive was unchanged. The system disk was then booted under UEFI with a virtio disk controller. |
| [Strix first boot and cold starts](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51988155881/job/160739945216) | The disk grew to the expected size. Enforcing SELinux, native Tailscale, private SSH, six authenticated Cockpit views, the host agent, nested Fedora Dev, automatic management and review initialization and stable thread IDs passed. A VM correctly failed the physical hardware check. |

### Test boundaries

The lab used Fedora signatures for stock inputs. Its private registry and
RAW checksum used **ephemeral lab signing keys**. Only disposable copies
of the verification helpers referenced those keys. Production scripts
require the exact GitHub Actions identity on `main` and a matching
profile for OCI. The test archives cannot meet the production checks.

The lab included a real CLI, Distrobox, Podman, OpenSSH and two Tailscale
peers on an isolated coordinator. It used a dummy login and scripted local
responses. There was no personal OpenAI authorization, live tailnet or
provider console test. Physical boot, Secure Boot, link speeds and
accelerator workloads on Strix remain unverified. The records below describe
prior builds and are retained for reproducibility.

## Distrobox commands

The [command test record](docs/commands-20261226.json) identifies the
two builds, test revisions and package sources. The lab used rootless
Podman, SELinux enforcing and the same verified CoreOS image as the
guided installation. The temporary test workflow did not publish an image.

| Path | Verified result |
|---|---|
| [SSH to the host box and back](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51928785365/job/160552791085) | The terminal reached the box and returned to the host. On stock CoreOS, the custom image and the restored stock deployment, the host OS, user, SELinux mode and Podman container ID matched direct observations. |
| [Local commands and exports](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51928785365/job/160552790676) | Quoted and empty arguments, a shared directory with spaces, a binary pipe, separate output and error streams and exit code 37 survived both directions. A native export worked on the shell search path. The Bash function selected the new box after a real refresh. |
| [Codex conversation](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51928785365/job/160552790676) | The installed host instructions reached the first turn. The server ran a box command successfully. An unapproved host read returned 127 without output. The identical read returned the CoreOS release after a simulated operator accepted that one command. |
| [Nested Fedora Dev](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51928785365/job/160552790676) | The operator passed a 256 KiB binary stream through both containers without a byte changing. Arguments, separate streams, exit code 37, a real SSH terminal, a reusable build tree and real host checks passed. Dev had no VPS bus or Podman socket. |

The host agent test used a temporary home and no OpenAI credentials.
A local responder supplied the tool calls. The installed Codex server ran
them and the guest supplied the actual OS release. The only simulated
approval covered that one read in the offline VM. Bootstrap does not
install the test driver or automatically approve commands.

Earlier tests caught a file bind mount rejected by the nested builder
and a test that typed into the terminal before the login helper had
released it. The builder now copies the public installer into the
temporary image and removes it before committing. The login test waits
for the Bash prompt. The CLI probe runs as the operator so it cannot
create root-owned scratch files in that user's profile.

To repeat the tests, follow [Reproduce](#reproduce). Set
`VPS_TEST_COMMANDS=1` for the additional raw guest refresh, nested Dev and
Codex tests. The [exact paired test](https://github.com/oso-gato/fedora-bootstrap/blob/c70896994593a4f7d653725fa8c2db066282266b/host-image/ci/check-dev-commands)
applies the two Fedora Dev runtime and test files by checksum in a throwaway
guest. For the matching Dev checkout, run `./run.sh smoke` and
`bash tests/commands.sh` from the operator's shell.

## Guided SSH setup

The [26 December test record](docs/login-20261226.json) lists the script,
guest hardware, source revisions, image digest and limits. Both guests used
the same candidate image. Ignition installed the login hook in
`/etc/profile.d`. The OS image itself was unchanged.

| Verification | Observed result |
|---|---|
| [Cloud to stock CoreOS](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51891909300/job/160435068758) | A plain interactive SSH login offered the erase phrase. Cancelling preserved Cloud. After a second RAM boot the exact phrase started installation. Success triggered the reboot without an extra command. |
| [Enrollment and recovery](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51891909300/job/160435068758) | The first interactive login to installed CoreOS offered Tailscale setup. Typing `skip` opened a shell. The next login prompted again. Enter joined the isolated test network. Later logins opened a shell without prompts on stock, custom and recovered stock. The same private node and SSH identity worked on all three. |
| [Fresh custom disk](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51891909300/job/160435069188) | The first interactive login offered enrollment with native Tailscale. After deferral the lab joined the private controller explicitly. The helper recognized the saved state. The next login stayed quiet, including after another cold boot. |
| [Distrobox placement](ci/check-tools) | Booted deployments were locked and had zero local package layers. The host had Podman and no Distrobox RPM. Each private Distrobox script matched the signed Fedora package in the rootless tools image. Codex ran in the separate agent container. |

The [SSH probe](ci/login-probe.py) opens a login shell with no remote
command. Tests use temporary SSH keys. In the stock guest, a test-only
mount directs the CLI to Tailscale's isolated test controller. That
controller admits test peers without a human login. A separate offline
terminal check ran the real Tailscale 1.102.5 CLI against a simulated
daemon for 14 cases. Both deployment types kept input hidden, displayed
the supplied test URL on Enter and recognized an existing identity.
These tests did not enroll a production device or use a customer's account.

## GitHub key selection and Tailscale enrollment

The [Cloud 44 rehearsal](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51864057142/job/160345486770)
used the [current installation block](../README.md#1-start-from-the-cloud-root-shell)
on a KVM 4 profile. The [access test record](docs/bootstrap-access-20261225.json)
identifies the exact revision, script checksum and test changes.

- The VM cloned the test branch and ran `plan --github oso-gato`. It
  selected the first key and matched its fingerprint to a separate
  download. Fedora validated both Ignition files. No kernel was loaded.
  Separately, each of the three keys was selected in turn. Each pair of
  generated files authorized only the selected key for `core`.
- Both real RAM boots used a disposable SSH key. The host agent,
  validation service and daily timer passed on stock CoreOS, the custom
  image and restored stock. OpenSSH worked across the isolated Tailscale
  network with the same node identity throughout. Cockpit displayed the
  host `codex-box` on its Podman page.
- A separate offline terminal test used the real Tailscale CLI 1.102.5
  with a simulated Podman command and local daemon. The hidden key reached
  the CLI over standard input. Blank input displayed a test login URL.
  Repeating the command after enrollment skipped the prompt. No real
  Tailscale or OpenAI account was involved.

## KVM 4 verification

The [earlier results](docs/verification-20261225.json) identify
the exact jobs, source commits, disk and Ignition checksums. Each run used
the same [candidate OCI archive](docs/candidate-20261225.json) on a
disposable x86-64 KVM guest. The profile was **4 vCPUs, 16 GiB RAM and a
200,000,000,000-byte virtio RAW disk**. These are virtual hardware settings.
The tests did not use a Hostinger account, hPanel or a production tailnet.

| Path | Result |
|---|---|
| [Clean RAW boot](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51857585525/job/160324808371) | A separate Fedora guest installed the checked OCI manifest onto a blank disk. The test compressed and restored the disk, verified both checksums and expanded it to 200 GB. On first boot the root partition grew past 190 GB. There was just one OS deployment, SELinux was enforcing and Tailscale had no prior identity. |
| [Clean RAW boot with the host agent](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51861111165/job/160336090621) | Fedora validated `native.ign`. The directly booted image applied all 17 files and started rootless `codex-box`, the validation service and refresh timer. There was no stock VPN volume. Two cold boots without Ignition input retained the host setup. Native Tailscale retained its new identity across a power cycle. |
| [Fedora Cloud with DHCP](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51859219714/job/160330018631) | The earlier README block ran in a terminal with a manually supplied public key and `BOOT LIVE`. Only the Git branch argument changed. Cancelling the disk confirmation returned to the original Cloud SSH host key. The next boot installed stock CoreOS. The same disk booted the custom image, then rolled back to the original stock digest. |
| [Fedora Cloud with a routed IPv4 address](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51858609286/job/160328054773) | The guest kept its /32 address and off-subnet gateway through the RAM installer, installed stock, custom image and rollback. On the isolated guest, `vps-image check` and `vps-image switch` refused an unreachable registry. Both left stock running with no pending deployment. |

The Cloud tests started with SELinux disabled. Fedora's validator checked
`live.ign` and `host.ign`. The plan and two RAM boots reported identical
checksums for both files on each machine. The test compared the
operator key, network interface, root partition identifier and disk size. All 22 files
from `host.ign` matched on stock, custom and recovered stock. The local
OCI switch preserved the Tailscale node ID, public key, private IP, SSH
host key and `codex-box` image. The throwaway test credentials and disk
were discarded. The RAW checksums are evidence of the test run only.

### What Cockpit displayed

Chrome signed in as `core` through a loopback SSH tunnel across a private
two-node Tailscale network. The client used a temporary account password.
The VM accepted key-only SSH and Cockpit listened only on `127.0.0.1:9090`.

| View | Observed in the real page |
|---|---|
| System | Fedora CoreOS |
| Files | A file created in the operator's home directory |
| Podman | The user's `codex-box` container on provisioned guests and a test container on the minimal disk |
| Networking | The kernel interface `tailscale0` |
| SELinux | Enforcing |
| Software updates (OSTree) | The running CoreOS version with administrative access |

The [first browser run](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51855948315/job/160319502841)
reported an authorization error on the last page. The
[OSTree client](https://github.com/cockpit-project/cockpit-ostree/blob/225/src/client.js)
requests a privileged system bus connection. Switching to **Administrative
access** through Cockpit resolved it without changing the OS policy.
These tests read live data. They did not change network settings in
Cockpit, apply OS updates from the UI or test every editing operation.
Storage is excluded. Files handles file management.

### Corrections made during verification

The Cockpit packages and the Tailscale RPM were unchanged. The clean
disk tests exposed two problems in the test script.

- The first [agent provisioning test](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51859219714/job/160330019017)
  stopped after SSH became available. The next run showed that the root
  shell found `/usr/sbin/tailscale`. On this Fedora image it resolves to
  `/usr/bin/tailscale`. The test now checks the resolved executable and
  waits for first-boot cleanup.
- In the [next run](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51859955742/job/160332373534),
  the version command read the remaining guest script from standard input.
  The job exited successfully without the last three checks. A local
  reproduction confirmed the omission. The final job separates CLI input
  from the script and requires a completion line after checking the
  validation service, daily refresh timer and absence of a stock VPN
  volume. The verification record includes only the complete test.

The Cloud path used a verified local archive for the custom OS switch.
A production signature, public registry download and Hostinger's own
network, kernel handover, independent console and recovery remain unverified.

## Candidate built on 25 December 2026

The [image build](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51814734925)
used [revision 8ac0b15](https://github.com/oso-gato/fedora-bootstrap/commit/8ac0b15d24752273c254c596b4e9538370656292).
A [fresh worker](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51815876049)
downloaded the [test archive](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51814734925/artifacts/17859119926)
and repeated the boot and recovery test. The [receipt](docs/candidate-20261225.json)
lists the archive, OS and base digests, selected RPM versions, source
revisions and run links. GitHub requires sign-in and reports that this
archive expires on **8 January 2027 at 16:36 UTC**.

| Test | Observed result |
|---|---|
| Download | The ZIP matched GitHub's SHA-256 digest. The OCI tar, image metadata and package list matched their checksums. All 307 blobs checked out. The 306 layers resolved to the same booted manifest and build revision. |
| Stock CoreOS | A disposable KVM guest used the Bootstrap Ignition configuration and VPN container. A second node on an isolated test tailnet authenticated to the guest's OpenSSH with an ephemeral key. |
| Switch | The real launcher verified the private connection, then refused to switch before first-boot setup was complete. The isolated test pinned the stock deployment and staged the downloaded OCI image locally with bootc. |
| Native Tailscale | The copied state matched the old volume byte for byte before the native service started. The original volume remained intact. Only the native daemon was active. The same SSH key worked with the same node ID, node public key and private address. |
| Cockpit | Port 9090 listened only on 127.0.0.1. An ephemeral PAM account established a session and started its own bridge. The authenticated page list included System, Files, Podman, Networking, SELinux and OSTree. Storage was absent. SSH still required a key. |
| Recovery | After `bootc rollback` and reboot, the exact original stock digest, Zincati, the VPN container and private SSH access returned. SELinux was enforcing on all three boots. |

The initial management test checked authentication and component
availability. The later KVM 4 tests above also verified the live browser
views. The VM performed a local
OCI switch. Production signing, release promotion and the first download
from the signed registry still need the release checks below.

### Full test on one disk

The [combined run](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51818950035)
started from the signed Fedora Cloud 44 template with SELinux disabled.
It cancelled a live install, booted the original Cloud disk, then completed
the CoreOS install. On that same disk it started the rootless Bootstrap
agent, disconnected the VM from the Internet and tested the exact archive
from the build. After switching and after rolling back it checked the
following again.

- The original SSH host key authenticated the guest and the operator key
  authenticated the client over the isolated tailnet.
- The host used the same rootless `codex-box` image ID. The real CLI reported
  `codex-cli 0.180.0` on stock, custom and recovered stock. Host validation
  and the refresh timer were active. There was no OpenAI sign-in or live
  model conversation in this test.
- The final stock deployment had its original OS digest, enforcing SELinux
  and an active Tailscale container. The application checks passed again.

One [earlier attempt](https://github.com/oso-gato/fedora-bootstrap/actions/runs/51817932971)
stopped during first-boot agent setup. Its system service log recorded
the exit code without the underlying error. The test now collects extra
diagnostics and allows a single documented restart of that service on
the installed disk. The final run succeeded on the first attempt. The
cause of the earlier failure remains unknown.

### Inspect the archive without installing it

Use the integrated repository, a signed-in GitHub CLI, Python 3.11 or
newer and about 3 GiB of temporary space. This creates a fresh directory
with the ZIP and verified files. The archive is a test build and cannot
pass the host's signed release check. Remove this temporary directory
when you have finished inspecting the files.

```bash
(
  set -euo pipefail
  lab=$(mktemp -d)
  printf 'Test files are in %s\n' "$lab"
  gh api repos/oso-gato/fedora-bootstrap/actions/artifacts/17859119926/zip >"$lab/image.zip"
  python3 host-image/ci/verify-archive.py "$lab/image.zip" \
    sha256:43c9a801968b2c67bc7fe187493de8aa085a08b4240c82e1434d8c06173e8673 \
    sha256:ce917c5592e11c096712a6a6e28befe870639ae22aadeb28d8d67f23f1151f16 \
    8ac0b15d24752273c254c596b4e9538370656292
)
```

### Base and package tests

- Fedora CoreOS Stable `45.20261201.3.2`, x86-64 base manifest
  `sha256:8d586cb375fe95c4a8931cb4f1c2c255bc823b364537d4c762291b272ee571e3`.
  The builder used the Fedora OCI signature policy. The separate QEMU
  disk passed the Fedora 45 GPG signature check.
- CI built the OS from Fedora-signed RPMs including Tailscale
  `1.102.5-1.fc45`. The complete original base RPM inventory was retained.
  CoreOS's audit and SELinux libraries constrained which additional packages
  were compatible. The builder selected matching audit bindings and did
  not replace the installed Fedora policy to take a newer web server.
- The built OS passed `bootc container lint`, service, package and Cockpit
  page manifest checks. The native daemon started with temporary in-memory
  state and reported that no user was enrolled.
- The offline suites passed 30 updater and publication checks, 17 package
  selection cases and 11 migration tests. They use test doubles to exercise
  failure paths such as invalid signatures, a pending update, a stale
  sequence, a changed upload, private registry access, unsafe state and interrupted migration.
- An additional three independent two-node Linux namespace tests used
  Tailscale 1.106.6 from its signed upstream RPM, a local upstream test
  controller and the real migration helper. Both nodes retained connectivity
  to OpenSSH via a kernel tunnel after the state transfer. The test
  substituted the Podman mount lookup, SELinux relabel and unit path.
  It checked an SSH banner, separate from actual login in the VM.

## Reproduce

Use the integrated Fedora Bootstrap checkout. Run from its root with Bash,
Python 3, GnuPG, jq, Bubblewrap, ShellCheck and actionlint.

```sh
host-image/tests/run
python3 -B tests/coreos.py
tests/coreos.sh
actionlint .github/workflows/images.yml
```

For the full VM run, use a clean x86-64 Linux CI worker with KVM, Podman,
Skopeo, QEMU, ACL tools, OpenSSH, a current Go toolchain and passwordless
sudo. The test builds only local images on this disposable worker.
The disposable controller uses Go's checksum database and verifies the
Tailscale module hash. No Tailscale or OpenAI account is required.

```sh
lab=$(mktemp -d)
sudo host-image/ci/build vps 1 "$(git rev-parse HEAD)"
host-image/ci/build-controller "$lab"
VPS_TESTCONTROL="$lab/testcontrol" VPS_TESTED_ARCHIVE="$lab/fedora-vps.oci.tar" \
  host-image/ci/boot-vps localhost/oso-gato/vps:test
```

The manifest digest in `fedora-vps.oci.tar.digest` identifies the OS
manifest. A checksum of the entire tar archive is a separate value.
The test VM is discarded. Test keys, node state and PAM credentials do
not enter the archive. No CI test can validate Hostinger's actual network,
template partition map, lockdown, recovery console or support for kexec.

On a disposable GitHub-hosted KVM runner, the [release workflow](../.github/workflows/images.yml)
also runs [the Cloud installer test](ci/boot-cloud) on a push to main or
a manual VPS release. It passes the archive from the first test, its
manifest digest and the same controller binary. The test takes no disk or
target host argument. It creates a new VM and checks its unique virtual disk
serial and size before writing. It also requires `cloud-image-utils`, Chrome
and ChromeDriver. The scheduled build uses only the CoreOS boot test.

The regular VM test uses a temporary SSH key. To include the live GitHub
lookup, set `VPS_TEST_GITHUB_KEYS=1` for `host-image/ci/boot-cloud` in
the disposable runner. The GitHub key is only used for the plan. The
VM still boots using the temporary key. The offline [shell test](../tests/coreos.sh)
also checks the numbered live selection, invalid downloads and cancellation.

To repeat the separate [blank RAW disk check](ci/boot-raw) on the same
kind of disposable GitHub runner, also install `zstd`, Chrome and a matching
ChromeDriver. Use the verified OCI archive and controller from the previous
block. Set `VPS_CI_ENVIRONMENT` from the Actions `runner.environment`
context as in the release workflow. Run the check before loading any
publishing credentials. It needs no registry write access and accepts
no disk or address from the operator.

```bash
(
  set -euo pipefail
  [[ ${VPS_CI_ENVIRONMENT:-} == github-hosted ]]
  export VPS_TEST_BROWSER=1
  export VPS_TESTCONTROL="$lab/testcontrol"
  export VPS_RAW_ARCHIVE="$lab/fedora-vps.oci.tar"
  read -r TESTED_MANIFEST < "$VPS_RAW_ARCHIVE.digest"
  export TESTED_MANIFEST
  host-image/ci/boot-raw
)
```

The [assembly script](ci/guest-raw) runs inside a separate, temporary
Fedora CoreOS guest. It accepts only its own empty second disk with
the exact test serial and size. It follows Fedora's
[x86-64 disk layout](https://github.com/coreos/fedora-coreos-config/blob/stable/overlay.d/10disk-images/usr/lib/image-builder/bootc/x86_64.yaml)
and [CoreOS Assembler bootc method](https://github.com/coreos/coreos-assembler/blob/main/src/osbuild-manifests/build.raw-image-bootc.ipp.yaml).
The builder uses a private mount namespace to exclude its own repository
from the source selection. The test keeps SELinux enforcing. It checks
the compressed and unpacked disk before creating the consumer VM's login.
Only the temporary RAW disk follows this procedure. The VPS installer
keeps Fedora's own recovery deployment.

The [Cloud test](ci/boot-cloud) defaults to DHCP. Setting
`VPS_TEST_NETWORK=routed` sets the disposable guest to a routed IPv4
address with a /32 mask. `VPS_TEST_BROWSER=1` runs the
[browser checks](ci/cockpit-browser.py). `VPS_TEST_OFFLINE_GATE=1`
exercises the signed-release commands while the guest has no public
network. The guest clones `main` by default. For a test branch, set
`VPS_TEST_REF` to its name. The guest fetches and verifies the exact runner revision.
Set `VPS_GUIDED=1` to exercise the signed lab registry. Use
`VPS_TEST_DROP=1` to disconnect the SSH client during staging or
`VPS_TEST_CONNECT=1` to run the reconnect helper. The two modes exercise
different client behavior. `VPS_TEST_COMMANDS=1` adds real nested Dev
requests on stock, custom and recovered CoreOS. No personal account is
required. The isolated Strix boot uses `VPS_TEST_HANDOFF=1` to run the
paired lab with the two locally scripted responders.

## Release checks

Production publication requires a reviewed main branch. Verify that a
clean client can read the GHCR package anonymously and that `vps-image check`
accepts the release on a bootstrapped stock system. Then validate a first
switch and a later staged update on a disposable VPS with independent
console recovery. Do not install a test archive in place of the signed
release. Compare the deployment digest, node ID, private SSH connection,
Cockpit pages and rollback target after each boot.
