# Fedora Bootstrap host images

The VPS and [Strix](../STRIX.md) images start with **Fedora CoreOS Stable, x86-64**. One signed
OS update delivers the kernel, native Tailscale and the Cockpit console.
The existing Bootstrap installer establishes a working stock recovery
system on the VPS. Strix boots its own UEFI disk directly. Each profile
has a separate signed channel and cannot adopt the other profile.

| Included on the VPS | How it is delivered |
|---|---|
| SELinux enforcing, OpenSSH, NetworkManager, Podman, bootc | Fedora CoreOS Stable |
| Tailscale | Native signed RPM and service. [First boot copies the existing VPN identity](docs/VPN.md) |
| Cockpit | Web server, bridge, System, Files, Podman, Networking, SELinux and OSTree |
| Verified updates | A daily systemd timer checks the signed VPS channel and stages a new release. The operator reboots |
| Host and Dev `codex-box`, terminal tools and Desktop | Independent container images with their own refresh cycles |

Files provides file management. The optional Storage plugin covers disks,
partitions and filesystems and is excluded. This image also omits Cockpit
session recording, libvirt and the additional Strix Wi-Fi and Bluetooth
packages. Both hosts retain Fedora's standard kernel modules. The stock VPN uses
a Quadlet. The custom image has one native daemon so private administration
can work when the container engine needs repair.

## Install and recover

Follow [Bootstrap's root block and numbered steps](../README.md#install-fedora-coreos).
The [recovery guide](../COREOS.md#recovery) distinguishes returning from a
RAM boot, recovering after a disk write, and rolling back a bootc deployment.
Guided mode automatically verifies the private SSH session, stages the
release and reboots once. Wait for a published release. Only for manual
adoption on stock CoreOS, use these commands as `core` over a second
private SSH connection.

```sh
vps-image check
vps-image switch
sudo bootc status
```

Review each result before continuing. The launcher verifies the private
login and state volume. The verifier checks the exact digest, signature,
GitHub workflow identity, VPS profile, CPU architecture and increasing
build sequence. It pins the booted Fedora deployment on the first switch.
If a deployment is already pending, inspect it before making changes.

For a manual switch, reboot during a maintenance window. Compare the running digest and
[private identity](docs/VPN.md) with the expected values. Verify key-only
SSH, the new agent services and a fresh private connection before closing
public SSH. Never expose TCP 9090. Combine the final login and tunnel by
running this on the client.

```sh
ssh -o ExitOnForwardFailure=yes -L 127.0.0.1:9090:127.0.0.1:9090 core@100.x.y.z
```

Set the local account password with `sudo passwd core`, keep this SSH
window open and visit [Cockpit](http://127.0.0.1:9090/). The tunnel encrypts the network
hop. System, Files, Podman, Networking and SELinux display information
in limited access mode. For OSTree, select **Limited access**, switch
to **Administrative access** and open **Software updates**. Switch back
when finished. Keep image selection with the signed updater. For manual staging use `vps-image update`. Inspect
`sudo journalctl -u fedora-vps-image.service -n 30 --no-pager`. A hold at
`/var/lib/fedora-vps-image.hold` pauses new staging. Existing staged changes
and files in `/var` survive that action.

## Build and publication policy

The [workflow](../.github/workflows/images.yml) belongs in
`oso-gato/fedora-bootstrap`. Pull requests have read-only permissions.
Only reviewed code on `main` can sign and publish. A manual build, push
to main or daily check at 04:23 UTC rebuilds against Fedora Stable and
signed repository packages. An unchanged base, recipe and package
inventory leaves the current release in place. The daily run still checks
that the existing release is accessible without credentials and that the
profile signature verifies.

1. [Verify the Fedora manifest](ci/import-fcos) using the Fedora CoreOS
   signature policy and public keys for releases 44–46. Update that trust
   set explicitly as Fedora rotates signing keys.
2. [Build the additional packages](vps/install-cockpit) in CI. The job
   stops if dependencies would replace a Fedora base RPM. A matching
   signed audit binding may come from Fedora's updates archive. Tailscale
   uses Fedora first. Its signed vendor RPM is only a fallback when a
   successful query finds no Fedora provider. No local DNF installation or
   rpm-ostree layering runs on the installed VPS.
3. Lint the final image, check the RPMs and service configuration, then
   [boot it in QEMU](ci/boot-vps). The disposable guest starts with
   Bootstrap's Ignition files, the stock VPN and an ephemeral SSH key.
   Agent downloads stay disabled in this offline image test. The test
   checks migration, Cockpit login, plugin availability and stock rollback.
   Pushes to main and manual release runs also [rehearse installation](ci/boot-cloud)
   from Fedora Cloud on one disposable RAW disk. They check the same rootless
   agent, private connection, six browser views and recovery after each
   change. A manual VPS release also [boots a clean RAW disk](ci/boot-raw)
   with the custom image as its only deployment. The daily job uses
   the shorter CoreOS boot test so it can check for security updates
   independently of Cloud template availability.
4. [Publish](ci/publish) the boot-tested archive by digest. The release
   job checks the manifest after upload, signs the digest with Cosign
   using GitHub's job identity and verifies the signature before advancing
   `ghcr.io/oso-gato/fedora-host-images/vps:stable`. The host accepts only
   `https://github.com/oso-gato/fedora-bootstrap/.github/workflows/images.yml@refs/heads/main`
   from GitHub's OIDC issuer and a signature marked `profile=vps`.

The public repository and GHCR package have independent visibility.
For each profile the release job checks the candidate and signature without the publisher's
credentials before advancing the channel. If the first GHCR package is
private, the job stops until its owner selects public visibility. CI never
changes package visibility. Verify access again from a clean client. No
host credentials are needed for CI. The custom image masks Zincati and
the generic bootc timer to prevent competing updates. Stock continues
using Zincati. Monitor failed or disabled workflow runs. Until a new
release passes verification, the prior deployment stays in service.

## Strix bare metal

The [MS-S1 MAX recipe](strix/install-hardware) uses the same verified
CoreOS input and Cockpit, Tailscale and SSH configuration as the VPS.
Only Strix adds the wireless stack, Cockpit Virtual Machines and its
local libvirt/QEMU services. See the [two-drive recovery plan](../STRIX-STORAGE.md).
The previous [bootc project](https://github.com/oso-gato/strix-ms-s1-bootc)
and [FCOS project](https://github.com/oso-gato/noir-strix-halo-fcos)
remain separate. This workflow does not update their images or branches.

The [Strix lab](ci/test-strix) exports the exact OCI manifest, installs it
on a blank virtual disk with metal Ignition and compresses it before any
personal configuration. It boots with UEFI, checks the agent, private
Tailscale access and recovery of the same conversations across cold boots.
Every Strix release run uses a [USB installer](ci/metal-install), a
temporary signing identity, a disposable SSH key and two virtual NVMe
drives. It exercises the automatic install prompt, boots the installed
NVMe with the USB removed and verifies the second disk was preserved.
The [reuse rehearsal](ci/metal-reuse) separately uses a synthetic XFS
data drive, a second installer profile and two pristine system disks.
It checks Linux guest startup, VM state, system and rootless Podman
volumes, login keys and rejection of a disk clone with a different
identity. The [network check](ci/guest-strix-net) exercises a virtual
LACP switch and DHCP fallback. The [radio check](ci/guest-strix-radio)
tests kernel module loading and services without a physical radio.
The system-only install is then used for agent and recovery tests.
The private setup belongs only on the operator's computer. Test keys
never enter a release archive.

The signed channel is `ghcr.io/oso-gato/fedora-host-images/strix:stable`.
The verifier requires the same GitHub workflow identity and
`profile=strix`. For the published manifest the workflow signs the
compressed RAW checksum and a separate USB manifest. The preferred
`strix-coreos-usb` artifact contains `strix-usb.iso`, `USB.json` and
`USB.sigstore.json`. The latter two authenticate the blank USB master's
digest, the embedded RAW, the setup payload, revision and Ignition extent.
The alternative `strix-coreos-metal` holds the signed disk for manual
recovery. Both have a 60-day retention period. See [installation](../STRIX.md)
and the [base and firmware decision](docs/STRIX-BASE.md).

See [validation and remaining release checks](VALIDATION.md).
