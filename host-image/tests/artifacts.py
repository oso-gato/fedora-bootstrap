"""Small offline OCI ZIP fixtures for the two downloadable candidates."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tarfile import TarInfo, open as tar_open
from tempfile import TemporaryDirectory
from zipfile import ZipFile

verifier = Path(__file__).resolve().parents[1] / "ci/verify-archive.py"
revision = "a" * 40


def fixture(name, profile, case):
    raw = BytesIO()
    with tar_open(fileobj=raw, mode="w") as archive:
        def add(value, filename=None):
            data = json.dumps(value).encode()
            digest = sha256(data).hexdigest()
            obj = TarInfo(filename or "blobs/sha256/" + digest)
            obj.size = len(data)
            archive.addfile(obj, BytesIO(data))
            return dict(digest="sha256:" + digest, size=len(data))

        labels = {"io.oso-gato.profile": "other" if case == "profile" else profile,
                  "containers.bootc": "1", "org.opencontainers.image.revision": revision}
        config = add(dict(architecture="amd64", os="linux", config={"Labels": labels}))
        layer = add("fixture")
        if case == "size":
            layer["size"] += 1
        manifest = add(dict(config=config, layers=[layer]))
        add({"imageLayoutVersion": "1.0.0"}, "oci-layout")
        index = dict(manifests=[manifest])
        add(index, "index.json")
        if case == "duplicate":
            add(index, "index.json")
    dest = "fedora-" + profile + ".oci.tar"
    expected = manifest["digest"]
    with ZipFile(name, "w") as z:
        z.writestr(dest, raw.getvalue())
        z.writestr(dest + ".digest", ("other" if case == "digest" else expected) + "\n")
    return expected


with TemporaryDirectory() as temp:
    path = Path(temp) / "candidate.zip"
    for kind in ("vps", "strix"):
        for failure in ("valid", "profile", "size", "duplicate", "digest", "revision", "zip"):
            actual = fixture(path, kind, failure)
            record = "sha256:" + sha256(path.read_bytes()).hexdigest()
            result = subprocess.run([sys.executable, "-B", verifier, "--profile", kind, path,
                                     "wrong" if failure == "zip" else record, actual,
                                     "b" * 40 if failure == "revision" else revision],
                                    capture_output=True, text=True, timeout=10)
            assert (result.returncode == 0) == (failure == "valid"), (kind, failure, result)
            assert "Traceback" not in result.stderr and list(path.parent.iterdir()) == [path]
        print(f"PASS {kind} ZIP, manifest, profile, revision, label and size checks")
