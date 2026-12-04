"""Building footprints from Overture Maps (OpenStreetMap, Microsoft, Google, Esri and others, deduplicated).

Read straight from Overture's public GeoParquet release on S3 with pyarrow, filtered on each feature's bbox, so
no other service or API key is needed. Footprints become a mask on the model grid (cell centre inside).
"""
from __future__ import annotations

import re
import urllib.request

import numpy as np

from ..raster import Grid
from .aoi import Area, transform_of

SOURCE = "Overture Maps Foundation, buildings theme"
LICENCE = "ODbL-1.0 (Overture buildings; per-feature sources recorded: OpenStreetMap, Microsoft, Google, Esri...)"
BUCKET = "overturemaps-us-west-2"


def latest_release() -> str:
    url = f"https://{BUCKET}.s3.us-west-2.amazonaws.com/?list-type=2&prefix=release/&delimiter=/"
    with urllib.request.urlopen(url, timeout=60) as r:
        text = r.read().decode()
    releases = sorted(re.findall(r"<Prefix>release/([^/<]+)/</Prefix>", text))
    if not releases:
        raise RuntimeError("no Overture release listed")
    return releases[-1]


def query(area: Area, release: str) -> list[dict]:
    """Buildings whose bbox lies in `area`: id, height (m or None), floors, first source, geometry (shapely)."""
    import pyarrow.compute as pc
    import pyarrow.dataset as ds
    import pyarrow.fs as pafs
    from shapely import from_wkb

    fs = pafs.S3FileSystem(anonymous=True, region="us-west-2")
    data = ds.dataset(f"{BUCKET}/release/{release}/theme=buildings/type=building/", filesystem=fs, format="parquet")
    f = ((pc.field("bbox", "xmax") > area.west) & (pc.field("bbox", "xmin") < area.east)
         & (pc.field("bbox", "ymax") > area.south) & (pc.field("bbox", "ymin") < area.north))
    table = data.to_table(columns=["id", "height", "num_floors", "geometry", "sources"], filter=f)
    rows = []
    for r in table.to_pylist():
        src = (r["sources"] or [{}])[0]
        rows.append({"id": r["id"], "height": r["height"], "floors": r["num_floors"],
                     "source": src.get("dataset"), "geometry": from_wkb(r["geometry"])})
    return rows


def mask(buildings: list[dict], grid: Grid) -> np.ndarray:
    """True where a footprint covers a cell centre."""
    from rasterio.features import rasterize
    from rasterio.warp import transform_geom
    from shapely.geometry import mapping

    shapes = [(transform_geom("EPSG:4326", grid.crs, mapping(b["geometry"])), 1)
              for b in buildings if not b["geometry"].is_empty]
    if not shapes:
        return np.zeros(grid.shape, dtype=bool)
    return rasterize(shapes, out_shape=grid.shape, transform=transform_of(grid), fill=0, dtype="uint8").astype(bool)


def summary(buildings: list[dict]) -> dict:
    sources: dict[str, int] = {}
    for b in buildings:
        sources[b["source"] or "unknown"] = sources.get(b["source"] or "unknown", 0) + 1
    with_height = sum(1 for b in buildings if b["height"] is not None)
    return {"count": len(buildings), "by_source": sources, "with_height": with_height}


def write_geojson(buildings: list[dict], path) -> None:
    import json

    from shapely.geometry import mapping

    features = [{"type": "Feature", "geometry": mapping(b["geometry"]),
                 "properties": {k: b[k] for k in ("id", "height", "floors", "source")}} for b in buildings]
    path.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
