# Host image validation

The [Bootstrap test record](../VALIDATION.md) covers the installer, host
agent, development handoff and rollback. These tests cover the additional
VPS packages, access policy, update verification and recovery. No production
tailnet, VPS disk, Strix machine, registry package or release was modified.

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

The management page test checked authentication and component availability.
It did not exercise every action in the browser. The VM performed a local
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
serial and size before writing. It requires `cloud-image-utils` in addition
to the tools above. The scheduled build uses only the CoreOS boot test.

## Release checks

Production publication requires a reviewed main branch. Verify that a
clean client can read the GHCR package anonymously and that `vps-image check`
accepts the release on a bootstrapped stock system. Then validate a first
switch and a later staged update on a disposable VPS with independent
console recovery. Do not install a test archive in place of the signed
release. Compare the deployment digest, node ID, private SSH connection,
Cockpit pages and rollback target after each boot.
