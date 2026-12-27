"""Validate an Actions ZIP against trusted run metadata and the booted digest."""
import argparse
import hashlib
import json
import re
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def digest(file):
    return "sha256:" + hashlib.file_digest(file, "sha256").hexdigest()


def verify_oci(path, expected, revision, profile="vps"):
    with tarfile.open(path, "r:") as archive:
        sizes = {}
        seen = set()
        for item in archive:
            if item.isdir():
                continue
            require(item.isfile(), "Non-file OCI entry")
            require(item.name not in seen, "Duplicate OCI file")
            seen.add(item.name)
            if item.name in ("index.json", "oci-layout"):
                continue
            require(re.fullmatch(r"blobs/sha256/[a-f0-9]{64}", item.name), "Unexpected OCI path")
            with archive.extractfile(item) as file:
                actual = digest(file)
            require(actual[7:] == item.name.split("/")[-1], "Corrupt OCI blob")
            sizes[actual] = item.size

        def load(ref):
            require(ref["size"] == sizes[ref["digest"]], "Descriptor size mismatch")
            return json.load(archive.extractfile("blobs/" + ref["digest"].replace(":", "/")))

        require({"index.json", "oci-layout"} <= seen, "Missing OCI layout")
        index = json.load(archive.extractfile("index.json"))
        require(len(index["manifests"]) == 1, "Expected one platform")
        root = index["manifests"][0]
        require(root["digest"] == expected, "Manifest differs from the booted OS")
        manifest = load(root)
        config = load(manifest["config"])
        for layer in manifest["layers"]:
            require(sizes[layer["digest"]] == layer["size"], "Incorrect layer size")
        labels = config["config"]["Labels"]
        require(config["architecture"] == "amd64" and config["os"] == "linux", "Incorrect platform")
        require(labels["io.oso-gato.profile"] == profile and labels["containers.bootc"] == "1", "Incorrect profile")
        require(labels["org.opencontainers.image.revision"] == revision, "Incorrect build revision")
        print(f"PASS {len(sizes)} blobs, {len(manifest['layers'])} layers and booted manifest {expected}")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("zip", type=Path)
    args.add_argument("zip_digest", help="sha256:… from GitHub's artifact record")
    args.add_argument("manifest", help="sha256:… reported by the boot test")
    args.add_argument("revision", help="The full Git commit used for the build")
    args.add_argument("--profile", choices=("strix", "vps"), default="vps")
    opts = args.parse_args()
    require(re.fullmatch("sha256:[a-f0-9]{64}", opts.manifest), "Invalid expected manifest")
    require(re.fullmatch("[a-f0-9]{40}", opts.revision), "Invalid expected revision")
    with opts.zip.open("rb") as file:
        require(digest(file) == opts.zip_digest, "The ZIP differs from GitHub's artifact record")
    name = f"fedora-{opts.profile}.oci.tar"
    with zipfile.ZipFile(opts.zip) as archive:
        if sorted(archive.namelist()) == [name, name + ".digest"]:
            require(archive.getinfo(name + ".digest").file_size <= 80, "Invalid digest file")
            require(archive.read(name + ".digest") == (opts.manifest + "\n").encode(),
                    "Recorded manifest differs from the booted OS")
            require(0 < archive.getinfo(name).file_size <= 4 * 1024**3, "Unexpected OCI size")
            # A regular temporary file avoids unpacking any archive-supplied path.
            with tempfile.TemporaryDirectory(dir=opts.zip.parent) as temp:
                path = Path(temp) / name
                with archive.open(name) as source, path.open("xb") as dest:
                    shutil.copyfileobj(source, dest, length=1024**2)
                verify_oci(path, opts.manifest, opts.revision, opts.profile)
            return
    # Keep support for the older VPS inventory format referenced by the
    # historical validation notes.
    require(opts.profile == "vps", "Unexpected Strix ZIP contents")
    target = opts.zip.parent / "candidate"
    target.mkdir(mode=0o700)
    names = {"packages.txt", "image.json", "fedora-vps.oci.tar"}
    with zipfile.ZipFile(opts.zip) as archive:
        files = archive.namelist()
        require(len(files) == 4 and set(files) == names | {"SHA256SUMS"}, "Unexpected ZIP contents")
        require(archive.getinfo("SHA256SUMS").file_size < 4096, "Invalid checksum file")
        checks = archive.read("SHA256SUMS").decode().splitlines()
        hashes = {line.split()[1]: "sha256:" + line.split()[0] for line in checks}
        require(set(hashes) == names and len(checks) == len(names), "Unexpected checksum entries")
        for name in files:
            require(archive.getinfo(name).file_size <= 4 * 1024**3, "Unexpected artifact size")
            archive.extract(name, target)
        for name in names:
            with (target / name).open("rb") as file:
                require(digest(file) == hashes[name], f"Checksum failed for {name}")
    print("PASS GitHub ZIP digest and all published file checksums")
    verify_oci(target / "fedora-vps.oci.tar", opts.manifest, opts.revision)
    rpms = (target / "packages.txt").read_text().splitlines()
    require(not any(name.startswith("cockpit-storaged-") for name in rpms), "Unexpected Storage plugin")
    print("PASS RPM inventory", len(rpms), "entries, including")
    for package in ("cockpit-ws", "cockpit-system", "cockpit-bridge", "cockpit-files",
                    "cockpit-networkmanager", "cockpit-podman", "cockpit-selinux",
                    "cockpit-ostree", "tailscale", "bootc", "rpm-ostree"):
        print(next(name for name in rpms if re.match("^" + package + "-[0-9]", name)))


if __name__ == "__main__":
    main()
