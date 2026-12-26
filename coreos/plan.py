"""Inspect a fresh Fedora Cloud VPS. Never select a disk supplied by the caller."""
import ipaddress
import json
from pathlib import Path
import re
import socket
import subprocess
import sys

from ignition import render


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(*args, data=None):
    return subprocess.run(args, text=True, input=data, check=True, stdout=subprocess.PIPE).stdout.strip()


def key_details(text):
    # No authorized_keys options, extra keys, arbitrary comments or private material.
    fields = text.strip().split()
    require(len(text.strip().splitlines()) == 1 and len(fields) >= 2 and
            fields[0] in ("ssh-ed25519", "ssh-rsa", "ecdsa-sha2-nistp256",
                          "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521") and
            re.fullmatch(r"[a-zA-Z0-9+/]{32,2048}={0,2}", fields[1]),
            "Supply one plain OpenSSH public key, preferably ssh-ed25519.")
    key = " ".join(fields[:2])
    fingerprint = run("ssh-keygen", "-lf", "-", "-E", "sha256", data=key + "\n")
    require(fields[0] != "ssh-rsa" or int(fingerprint.split()[0]) >= 3072,
            "RSA keys must be at least 3072 bits.")
    return key, fingerprint


def public_key(text):
    key, fingerprint = key_details(text)
    print("Operator key:", fingerprint)
    return key


def github_key(text):
    # Never display remote comments or implicitly grant access to every key.
    lines = [line for line in text.splitlines() if line.strip()]
    require(lines, "GitHub returned no SSH keys.")
    choices = [key_details(line) for line in lines]
    print("Compare the SHA256 fingerprint with your SSH client before selecting.")
    for number, (_, fingerprint) in enumerate(choices, 1):
        print(f"  {number}) {fingerprint}")
    choice = input("Choose one SSH key number (Enter to cancel): ").strip()
    require(choice, "Key selection cancelled.")
    require(choice in {str(i) for i in range(1, len(choices) + 1)}, "Invalid SSH key number.")
    key, fingerprint = choices[int(choice) - 1]
    print("Operator key:", fingerprint)
    return key


def only(items, message):
    items = list(items)
    require(len(items) == 1, message)
    return items[0]


def disk_plan(blocks, root):
    # Fedora Cloud reports its compressed RAM swap as a disk in lsblk.
    # Continue to reject every unrecognized disk or extra physical drive.
    def ram_swap(b):
        return (re.fullmatch(r"zram[0-9]+", b.get("name", "")) and not b.get("children")
                and all(m in (None, "[SWAP]") for m in b.get("mountpoints", [])))

    disk = only((b for b in blocks if b["type"] == "disk" and not ram_swap(b)),
                "Expected exactly one whole disk. Detach extra disks before preparing.")
    name = disk["name"]
    require(re.fullmatch(r"(?:vd[a-z]|sd[a-z]|nvme[0-9]+n[0-9]+)", name)
            and not disk["ro"] and not disk["rm"] and disk["size"] >= 20 * 1024**3
            and disk["log-sec"] == 512, "Need a writable, fixed 512-sector VPS disk of at least 20 GiB.")
    parts = disk.get("children", [])
    require(all(p["type"] == "part" and not p.get("children") for p in parts),
            "Only plain partitions are supported. Stop for LUKS, LVM or RAID.")
    part = only((p for p in parts if "/dev/" + p["name"] == root),
                "The Cloud root must be a partition of that disk.")
    ident = (part.get("partuuid") or "").lower()
    require(re.fullmatch(r"(?:[0-9a-f]{8}-[0-9a-f]{2}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})", ident),
            "No usable root PARTUUID. Cannot re-identify this disk after kexec.")
    require(all(m in (None, "/", "/boot", "/boot/efi", "/home", "/var", "[SWAP]")
                for p in parts for m in p.get("mountpoints", [])),
            "Unexpected mount on the Cloud disk. Use only a disposable Cloud template.")
    return {"device": "/dev/" + name, "bytes": disk["size"], "root_partuuid": ident,
            "parts": len(parts)}


def family(version, method, addresses, routes, servers):
    section = f"[ipv{version}]\n"
    allowed = ("manual", "auto") if version == 4 else ("manual", "auto", "dhcp", "disabled", "link-local")
    require(method in allowed, f"Unsupported IPv{version} method. Review networking before proceeding.")
    section += f"method={method}\n"
    if method != "manual":
        # Never turn a DHCP lease into a static address.
        return section
    addr = ipaddress.ip_interface(only(addresses, f"Manual IPv{version} needs one global address."))
    require(addr.version == version, "Address family mismatch.")
    gateway = ipaddress.ip_address(only(routes, f"Manual IPv{version} needs one gateway."))
    require(gateway.version == version and not gateway.is_unspecified, "Invalid gateway.")
    section += f"address1={addr}\n"
    if gateway in addr.network or (version == 6 and gateway.is_link_local):
        section += f"gateway={gateway}\n"
    else:
        # VPS providers can route /32 addresses via an off-subnet gateway.
        dst = "0.0.0.0/0" if version == 4 else "::/0"
        section += f"route1={dst},{gateway}\nroute1_options=onlink=true\n"
    dns = [ipaddress.ip_address(s) for s in servers]
    require((dns or version == 6) and all(s.version == version and not s.is_loopback
            and not s.is_unspecified for s in dns), "Static IPv4 needs usable non-loopback DNS servers.")
    if dns:
        section += "dns=" + ";".join(str(s) for s in dns) + ";\n"
    return section


def network():
    def ip(*args):
        return json.loads(run("ip", "-j", *args))

    def nm(field, *args):
        return run("nmcli", "--escape", "no", "--get-values", field, *args)

    default = only(ip("-4", "route", "show", "default"), "Need exactly one IPv4 default route.")
    dev = default["dev"]
    require(re.fullmatch(r"[a-zA-Z0-9_-]{1,15}", dev), "Unsupported interface name.")
    link = only(ip("address", "show", "dev", dev), "Cannot identify the primary network device.")
    mac = link["address"].lower()
    require(re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", mac)
            and nm("GENERAL.TYPE", "device", "show", dev) == "ethernet" and "master" not in link,
            "Need one plain NetworkManager Ethernet connection.")
    require([p.name for p in Path("/sys/class/net").iterdir() if (p / "device").exists()] == [dev],
            "More than one hardware interface or unsupported NIC. Stop for manual provisioning.")
    uuid = nm("GENERAL.CON-UUID", "device", "show", dev)
    require(re.fullmatch("[0-9a-fA-F-]{36}", uuid), "No active NetworkManager profile.")
    mtu = int(link["mtu"])
    require(1280 <= mtu <= 9000, "Unsupported MTU.")
    body = (f"[connection]\nid=vps\nuuid={uuid}\ntype=ethernet\nautoconnect=true\n\n"
            f"[ethernet]\nmac-address={mac}\nmtu={mtu}\n")
    expected = {"mac": mac}
    for v, family_name in ((4, "inet"), (6, "inet6")):
        method = nm(f"ipv{v}.method", "connection", "show", "uuid", uuid)
        addresses = [f"{a['local']}/{a['prefixlen']}" for a in link["addr_info"]
                     if a["family"] == family_name and a["scope"] == "global"]
        if v == 4:
            expected["ipv4"] = str(ipaddress.IPv4Interface(only(addresses, "Need a single IPv4 address.")).ip)
        if method == "manual":
            require(not nm(f"ipv{v}.routing-rules", "connection", "show", "uuid", uuid),
                    "Policy routing needs manual provisioning.")
            routes = ip(f"-{v}", "route", "show", "dev", dev)
            gateways = [r.get("gateway") for r in routes if r["dst"] == "default"]
            require(all(r["dst"] == "default" or r.get("protocol") == "kernel" or
                        r["dst"].split("/")[0] in gateways for r in routes),
                    "Extra static routes need manual provisioning.")
        else:
            gateways = []
        dns = nm(f"IP{v}.DNS", "device", "show", dev).splitlines()
        body += "\n" + family(v, method, addresses, gateways, dns)
    return expected, body


def main(folder, *, guided=False):
    root = str(Path(run("findmnt", "--noheadings", "--raw", "--nofsroot", "--output", "SOURCE", "/")).resolve())
    blocks = json.loads(run("lsblk", "--json", "--bytes", "--output",
                            "NAME,TYPE,SIZE,LOG-SEC,RO,RM,PARTUUID,MOUNTPOINTS"))["blockdevices"]
    disk = disk_plan(blocks, root)
    expected, keyfile = network()
    keys = folder / "github.keys"
    key = github_key(keys.read_text()) if keys.exists() else public_key((folder / "operator.pub").read_text())
    print("Cloud root:", root, "Whole disk:", json.dumps(disk))
    print("Network:", json.dumps(expected))
    print(keyfile)
    name = socket.gethostname().split(".")[0]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,61}[A-Za-z0-9]", name) or name == "localhost":
        name = "fedora-vps"
    render(folder, key, keyfile, {**disk, **expected}, name, guided=guided)


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 2 or sys.argv[2:] == ["guided"], "Invalid planning mode")
        main(Path(sys.argv[1]), guided=len(sys.argv) == 3)
    except (EOFError, KeyError, ValueError, TypeError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Cannot prepare CoreOS. {exc}")
