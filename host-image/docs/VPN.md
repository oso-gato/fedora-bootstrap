# Keep private access during the VPS image switch

On stock CoreOS, Bootstrap runs the Tailscale daemon in Podman. The VPS
image runs the signed Tailscale package as `tailscaled.service`. Ordinary
OpenSSH accepts your key on the host. Keep Tailscale SSH disabled unless
you deliberately change that access policy.

## Before the first switch

The [Bootstrap login prompt](../../README.md#2-authenticate-tailscale)
appears on the first interactive SSH login as `core`. Press Enter for
a browser link, paste a single-use auth key at the hidden prompt or
type `skip`. Resume with `host-setup`. Keep the provider console available.

Guided mode verifies the exact private connection and saved node state
automatically. Opening an interactive private SSH session starts the
switch. For an independent comparison, record the current node ID and
addresses in the public SSH session **before** opening the private one.

```sh
systemctl is-active vps-tailscale.service &&
sudo podman volume exists vps-tailscale-state &&
sudo tailscale status --json | jq -er 'select(.BackendState=="Running") | [.Self.ID, (.TailscaleIPs | join(","))] | @tsv'
```

Proceed with the [verified switch](../README.md)
only if both checks succeed and you see a node ID and private address.
Never put a Tailscale key, operator password or node state in the OS image.

## On the first custom boot

The custom deployment skips the old Quadlet. Before the native daemon
starts, [the importer](../vps/rootfs/usr/libexec/fedora-vps-vpn) locates
Bootstrap's rootful volume through Podman. It copies the Tailscale state,
HTTPS certificates and Tailnet Lock data into a private directory under
`/var/lib`, then renames it to `/var/lib/tailscale` and restores SELinux
labels. Downloaded Taildrop files remain in the original volume.

An existing native identity takes precedence. The importer only updates
the original, unedited Bootstrap 9b1b53e CLI wrapper to select the native
client on this image. Operator-modified wrappers remain untouched. The
commands below always use the native client explicitly.

Once `/var/lib/fedora-vps-vpn.imported` exists, normal native starts
need no Podman or old volume. Removing native state cannot silently
restore old credentials. A fresh installation without the Bootstrap
Quadlet starts with an unenrolled native daemon.

```sh
systemctl is-active tailscaled.service
systemctl is-active vps-tailscale.service   # expected to be inactive
sudo /usr/bin/tailscale status --json | jq -er 'select(.BackendState=="Running") | [.Self.ID, (.TailscaleIPs | join(","))] | @tsv'
```

Compare the results and open a new private SSH session. Verify the
Cockpit tunnel from that session. For a first enrollment when the native
daemon reports `NeedsLogin`, run `sudo /usr/bin/tailscale up --accept-dns=false`
from the console and follow the browser login instructions.

## Recovery

If the original volume is unavailable or unsafe, the importer stops the
native daemon from creating another identity. Use the console to inspect
`sudo journalctl -b -u fedora-vps-vpn -u tailscaled`. Correct the underlying
problem and run `sudo systemctl restart tailscaled.service`, or select
the previous deployment in the boot menu. Avoid displaying the state
files or attaching them to diagnostics.

Keep the original volume as long as you need rollback to stock. Booting
stock removes the custom service overrides and restores the original
container startup path. Its volume contains the identity at the time of
the switch. Later key rotations, logouts and other changes to native state
do not copy back. After such changes you may need to authorize the stock
node again with `sudo tailscale join` from the console. Check node identity
and access again before closing the recovery console.
