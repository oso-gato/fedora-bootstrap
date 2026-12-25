# Host image validation

The [Bootstrap test record](../VALIDATION.md) covers the installer, host
agent, development handoff and rollback. These tests cover the additional
VPS packages, access policy, update verification and recovery. No production
tailnet, VPS disk, Strix machine, registry package or release was modified.

## 25 December 2026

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

## Release checks

Production publication requires a reviewed main branch. Verify that a
clean client can read the GHCR package anonymously and that `vps-image check`
accepts the release on a bootstrapped stock system. Then validate a first
switch and a later staged update on a disposable VPS with independent
console recovery. Do not install a test archive in place of the signed
release. Compare the deployment digest, node ID, private SSH connection,
Cockpit pages and rollback target after each boot.
