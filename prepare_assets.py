"""Prepare public inference assets and the compressed GeoNames index."""
from pathlib import Path
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import urllib.request

MODELS = Path(__file__).resolve().parent / "models"


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(name, source, expected):
    destination = MODELS / name
    if destination.is_file() and checksum(destination) == expected:
        return
    print("Preparing", name, flush=True)
    with tempfile.TemporaryDirectory(dir=MODELS) as tmp:
        path = Path(tmp) / name
        path.parent.mkdir(parents=True,exist_ok=True)
        destination.parent.mkdir(parents=True,exist_ok=True)
        if name == "places.db":
            with gzip.open(MODELS / source, "rb") as data, path.open("wb") as out:
                shutil.copyfileobj(data, out)
        elif os.name == "nt" and shutil.which("curl.exe"):
            subprocess.run(["curl.exe", "--proto", "=https", "--proto-redir", "=https",
                            "--retry", "3", "--connect-timeout", "20", "-fsSL",
                            "-o", str(path), source], check=True)
        else:
            with urllib.request.urlopen(source, timeout=90) as data, path.open("wb") as out:
                shutil.copyfileobj(data, out)
        if checksum(path) != expected:
            raise RuntimeError(f"Unexpected checksum for {name}. Check the model version.")
        path.replace(destination)


if __name__ == "__main__":
    for name, (source, digest) in json.loads((MODELS / "assets.json").read_text()).items():
        prepare(name, source, digest)
    print("SatyaKhoj assets verified.")
