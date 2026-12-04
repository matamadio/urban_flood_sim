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
| Rainfall (default with a local file) | BURGER v1.0 (Hoch et al. 2025, Fathom), SMEV regionalised from GSDR gauges, 0.1° | T-year intensity for 1-24 h → Sherman IDF → Chicago storm | CC BY-NC-SA 4.0, **non-commercial**; not downloaded |
| Rainfall (fallback) | PXR-4 v2.1.0 (Courty et al. 2019), ERA5 1979-2018, 0.25° | GEV intensity for 1-24 h → Sherman IDF → Chicago storm | ODbL-1.0 |

Everything is cached under `$URBANFLOOD_CACHE` (default `~/.cache/urbanflood`); COGs are read only over the
box. Each case folder gets `dem.tif`, `dsm.tif` (unfiltered), `buildings.tif` and `.geojson`, `landcover.tif`,
`permanent_water.tif` (WorldCover class 80: rivers, lakes, sea; left out of the flooded area in the summary),
`manning.tif`, `runoff.tif`, `scenario.toml` and **`sources.json`**: every URL, release, licence, parameter and
class share used, so the case can be traced and credited.

### Local overrides (Tier A)

- `--dem file.tif`: a bare-earth DTM (metric CRS); reprojected to the case grid.
- `--buildings mask.tif`: a building mask on any grid with the same CRS and cells.
- `--rainfall-file BURGER_1.0.nc`: use BURGER (the default once a file is given); `--rainfall pxr4` forces PXR-4.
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

**Rainfall, BURGER.** BURGER v1.0 (Zenodo 10.5281/zenodo.15473689) stores, on a 0.1° land grid, the mean
intensity (mm/h, int16 × 0.01) for 1, 3, 6, 12 and 24 h and 16 return periods from 2 to 10,000 years. Its
values come from SMEV (simplified metastatistical extreme value) parameters fitted at GSDR rain gauges and
regionalised worldwide by multivariate regression. `pipeline/burger.py` reads the five durations at the cell
over the box, fits the same Sherman curve (misfit under 1 % at the test cities) and records the file's SHA-256 in
`sources.json`.
- Its licence is **non-commercial, share-alike**: the file is never downloaded or committed, and cases built on it
  inherit the licence.
- Sea and many coastal cells are empty. The nearest valid cell within 3 cells (about 30 km) is used and its
  distance recorded (Rio de Janeiro: 6.9 km); beyond that, prepare stops.
- Return periods between the stored ones are interpolated linearly in the Gumbel variate; outside 2-10,000 years
  they are refused. There is no duration below 1 h.

**BURGER against PXR-4**, 100-year depths (mm) at the cell over each city centre:

| City | BURGER 1 h | PXR-4 1 h | ratio | BURGER 24 h | PXR-4 24 h | ratio |
|---|---|---|---|---|---|---|
| Glasgow | 20.4 | 12.1 | 1.69 | 80.9 | 61.6 | 1.31 |
| Mumbai | 93.4 | 73.3 | 1.27 | 163.9 | 314.6 | **0.52** |
| Houston | 111.2 | 58.2 | 1.91 | 267.1 | 206.3 | 1.29 |
| Rio de Janeiro (coastal cell 6.9 km away) | 105.9 | 57.5 | 1.84 | 236.4 | 178.1 | 1.33 |

- At 1 h, BURGER is 1.3-1.9 times PXR-4, as expected from gauges against a 31 km reanalysis. In Houston its
  1-hour value is close to NOAA Atlas 14's (roughly 4.4 in, 112 mm; check the station table before use).
- At 24 h the two agree within a third, **except Mumbai**, where BURGER's 164 mm is half of PXR-4's and far below
  the monsoon record (944 mm in a day at Santacruz, 26 July 2005). BURGER's regression flattens the long-duration
  growth of monsoon climates: there, use it for storms of a few hours and a local IDF for daily totals.
- With only durations of an hour or more, both fits put Sherman's b near 0, a pure power law. The Chicago storm's
  peak (5-minute steps) is therefore an extrapolation from either source.

Reproduce with `burger.design(lat, lon, 100, path)` and `rainfall.design(lat, lon, 100)`.

**Rainfall, PXR-4.** PXR-4 gives, per 0.25° cell, GEV location a·d^α and scale b·d^β for durations d of 1-360 h; the
shape is fixed. The pipeline takes the T-year intensity at 1, 2, 3, 6, 12 and 24 h, fits a Sherman curve
(misfit under 1 %) and builds a Chicago storm (60 min, peak at 40 %, by default).
- ERA5 is a 31 km reanalysis and smooths convective cells: sub-daily extremes are **low-biased**, often by a
  factor of 2-3 at 1 h against gauges. For Glasgow, PXR-4 gives 12.1 mm for the 100-year hour; Mumbai 73 mm;
  Houston 58 mm. Treat the result as a lower bound; prefer BURGER where its licence allows, and `--idf` whenever a national IDF
  exists.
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
