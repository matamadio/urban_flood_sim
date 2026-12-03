"""Published benchmark cases, fetched from their archives with pinned checksums."""
from __future__ import annotations

import hashlib
import os
import urllib.request
import zipfile
from pathlib import Path


def cache_dir() -> Path:
    path = Path(os.environ.get("URBANFLOOD_CACHE", Path.home() / ".cache" / "urbanflood"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def fetch_zip(url: str, md5: str, name: str) -> Path:
    """Download `url` once into the cache, check its MD5, unpack it; returns the unpacked folder."""
    root = cache_dir() / name
    archive = cache_dir() / f"{name}.zip"
    if not archive.exists():
        part = archive.with_suffix(".part")
        urllib.request.urlretrieve(url, part)
        part.rename(archive)
    digest = hashlib.md5(archive.read_bytes()).hexdigest()
    if digest != md5:
        raise RuntimeError(f"{archive}: MD5 {digest}, expected {md5}; delete it to download again")
    if not root.exists():
        with zipfile.ZipFile(archive) as z:
            z.extractall(root)
    return root
