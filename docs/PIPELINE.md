# Real-city pipeline

`urbanflood prepare` builds a runnable scenario for any urban box from global open data, so a first answer
needs nothing but coordinates. Each global layer can be replaced with a local one, and the validation below says
when that matters: **for street-level depths it always does.**

```bash
pip install -e '.[pipeline]'
```

```bash
urbanflood prepare --bbox=-4.1747,55.8536,-4.1591,55.8575 --out cases/glasgow --cell 2 --return-period 100
```

```bash
urbanflood run cases/glasgow/scenario.toml
```

## Sources (Tier B, worldwide)

| Layer | Source | Use | Licence |
|---|---|---|---|
| Terrain | Copernicus DEM GLO-30 (DSM, 1″, EGM2008), public COGs on AWS | ground-filtered, bilinear to the model grid | free, with attribution to DLR/Airbus/ESA |
| Land cover | ESA WorldCover 10 m 2021 v200, public COGs on AWS | Manning's n and runoff share per class; where to filter the DSM | CC-BY-4.0 |
| Buildings | Overture Maps buildings theme, latest release, GeoParquet on S3 (read with pyarrow, no API) | walls to the water, roofs drained to the street | ODbL-1.0 (sources per feature: OSM, Microsoft, Google, Esri…) |
| Rainfall | PXR-4 v2.1.0 (Courty et al. 2019), ERA5 1979-2018, 0.25° | GEV intensity for 1-24 h → Sherman IDF → Chicago storm | ODbL-1.0 |

Everything is cached under `$URBANFLOOD_CACHE` (default `~/.cache/urbanflood`); COGs are read only over the
box. Each case folder gets `dem.tif`, `dsm.tif` (unfiltered), `buildings.tif` and `.geojson`, `landcover.tif`,
`manning.tif`, `runoff.tif`, `scenario.toml` and **`sources.json`**: every URL, release, licence, parameter and
class share used, so the case can be traced and credited.

### Local overrides (Tier A)

- `--dem file.tif`: a bare-earth DTM (metric CRS); reprojected to the case grid.
- `--buildings mask.tif`: a building mask on any grid with the same CRS and cells.
- `--idf a,b,c`: a local IDF curve i = a/(t+b)^c (mm/h, t in minutes), e.g. fitted to national tables.
- Manning's n and runoff can be edited in the rasters, or set to numbers in `scenario.toml`.

## Choices and their limits

**Terrain.** GLO-30 is a surface model: it sees roofs and canopies. Where WorldCover says built-up or trees, a
morphological opening (Zhang et al. 2003) with a 150 m window lowers it towards the ground; elsewhere the DSM is
kept. A 30 m pixel cannot hold a street, a kerb or an underpass, so the model's 2 m grid only refines the
buildings, not the ground.

**Buildings** are walls (no-data cells) whose rain is moved to the nearest open cell: the scheme verified in
[METHOD.md](METHOD.md). Heights are recorded but not used.

**Surface.** Manning's n after Chow (1959) and runoff shares after rational-method tables (ASCE & WEF 1992) per
WorldCover class; roofs 0.95. They are uncalibrated defaults, listed in `sources.json` and `landcover.py`.

**Rainfall.** PXR-4 gives, per 0.25° cell, GEV location a·d^α and scale b·d^β for durations d of 1-360 h; the
shape is fixed. The pipeline takes the T-year intensity at 1, 2, 3, 6, 12 and 24 h, fits a Sherman curve
(misfit under 1 %) and builds a Chicago storm (60 min, peak at 40 %, by default).
- ERA5 is a 31 km reanalysis and smooths convective cells: sub-daily extremes are **low-biased**, often by a
  factor of 2-3 at 1 h against gauges. For Glasgow, PXR-4 gives 12.1 mm for the 100-year hour; Mumbai 73 mm;
  Houston 58 mm. Treat the result as a lower bound and pass `--idf` whenever a national IDF exists.
- Below 1 h the curve is an extrapolation.
- The fixed shape, 0.114 in Coles' convention (heavy tail), is the global value of Papalexiou & Koutsoyiannis
  (2013) adopted by PXR v2. The file does not store it and the paper could not be read from this environment:
  check it before relying on long return periods (`rainfall.SHAPE`).
- **GSDR-IDF** (Zenodo 10.5281/zenodo.18152624), gauge-based and so the better source, was the first choice,
  but its only release is defective: all 4,284 regional station files are byte-identical, and so are all 2,050
  single-gauge files (every station returns the same curve). Revisit when it is fixed.

**Edges.** Every edge of the box is free: water leaves the area. Choose a box that contains the catchment of
the streets of interest, or close the edges that face higher ground.

## Validation: Tier B against LiDAR on EA Test 8A

`urbanflood bench tierb` builds the Tier B ground and the Overture buildings on the 2 m LiDAR grid of EA Test 8A
(Glasgow) and runs the 8A event (20 mm in 3 minutes and a 5 m³/s culvert surge, closed edges) on each
combination. Full report: [benchmarks/tierb/report.md](../benchmarks/tierb/report.md).

**Terrain, away from buildings (86,000 cells):**

| Layer | Bias | RMSE | 95 % of errors within | Correlation |
|---|---|---|---|---|
| Tier B ground (filtered) | +0.06 m | 1.16 m | 2.55 m | 0.954 |
| GLO-30 surface (unfiltered) | +0.51 m | 1.40 m | 2.81 m | 0.944 |

The filter removes the surface bias and a sixth of the error; the 1.2 m spread left is the 30 m pixel.

**Flood (maximum depth over 0.1 m, critical success index against the reference):**

| Inputs | vs | CSI | Area ratio | Depth RMSE |
|---|---|---|---|---|
| LiDAR + Overture buildings | LiDAR | 0.74 | 0.99 | 0.07 m |
| Tier B ground | LiDAR | 0.17 | 0.80 | 0.18 m |
| Tier B ground + buildings (the pipeline) | LiDAR + buildings | 0.20 | 0.87 | 0.19 m |

![Maximum depth on the four inputs](../benchmarks/tierb/max_depth.png)

Read it plainly:
- **Buildings from Overture are good enough**: they change the result little and where expected.
- **The terrain is not.** On GLO-30 the flooded total is about right (area ratio 0.8-0.9) and the main hollow
  is in the right place, but water gathers in pits of the 30 m surface instead of along the streets; points
  that hold 0.2-0.8 m on LiDAR stay dry, one that is dry gets 0.2 m.
- Tier B results are therefore **screening**: where water may gather, how much in total, which districts to
  look at. Street-level depths, hazard ratings or decisions need a LiDAR DTM (`--dem`), which many cities
  publish (England, Scotland, the Netherlands, Spain's PNOA, the USGS 3DEP, Japan, Australia...).

## Next

- Road burning: lower OSM/Overture road lines into the ground to restore street channels (expected to raise
  the CSI on GLO-30; to be measured on the same benchmark).
- Better global terrain where licences allow: FABDEM (non-commercial), and GLO-30 successors.
- A second validation site with a different climate and LiDAR (e.g. a PNOA city in Spain).
- Loss models beyond a share (SCS-CN, Green-Ampt) and a sewer drainage rate.
