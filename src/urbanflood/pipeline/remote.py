"""Reading remote Cloud-Optimised GeoTIFFs through GDAL, and caching small downloads."""
from __future__ import annotations

import hashlib
import os
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from ..benchmarks import cache_dir


@contextmanager
def gdal_env():
    """GDAL settings for anonymous HTTPS reads of public COGs, honouring the system proxy and CA bundle."""
    import rasterio

    ca = os.environ.get("CURL_CA_BUNDLE") or os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
    opts = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
                GDAL_HTTP_MAX_RETRY="4", GDAL_HTTP_RETRY_DELAY="2", VSI_CACHE="TRUE")
    if ca:
        opts["CURL_CA_BUNDLE"] = ca
    with rasterio.Env(**opts):
        yield


def exists(url: str) -> bool:
    req = urllib.request.Request(url, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):
            return False
        raise


def download(url: str, name: str, md5: str | None = None) -> Path:
    """Download once into the cache; check the MD5 when given."""
    path = cache_dir() / name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(path.suffix + ".part")
        urllib.request.urlretrieve(url, part)
        part.rename(path)
    if md5:
        digest = hashlib.md5(path.read_bytes()).hexdigest()
        if digest != md5:
            raise RuntimeError(f"{path}: MD5 {digest}, expected {md5}; delete it to download again")
    return path
