# Roadmap

Scope is urban pluvial flooding first, run on a local GPU, with the 3D viewer last.

## 1. Engine and verification (this milestone, in progress)

- [x] Pinned LISFLOOD-FP 8.3 download and build (CPU here; CUDA by the same script, still to be tested on a GPU).
- [x] The CUDA build in a container (`engine/Dockerfile`), run through `LISFLOOD_DOCKER` on Windows.
- [x] Scenario file, design storms (block, Chicago, table), runoff shares, buildings as walls with drained roofs.
- [x] GeoTIFF outputs, manifest with checksums and water balance.
- [x] Analytic verification: conservation, still water, kinematic plane, street grid balance.
- [x] CUDA build running on a local GPU (Docker, RTX 3060): matches the CPU within 2 mm on the Glasgow case.
- [ ] Run the verification and `tests/quick_test.sh` of LISFLOOD-FP on the CUDA build; the GPU solver does not
  report rain or outflow, so the balance checks need the stored volume against the inputs.
- [x] Maximum speed and hazard on the GPU: patch to LISFLOOD-FP's CUDA solver (`engine/patches`), matches the CPU.
- [ ] Find out why FV1 diverges on the street grid.

## 2. Benchmarks ([results](BENCHMARKS.md))

- [x] EA Test 4 at 5 m: the 8.3 build reproduces the published 8.0 outputs (depth RMSE 0.3 mm ACC, 0.1 mm FV1).
- [x] EA Test 8A at 2 m: local inertial against FV1; found θ = 1 creates 6 % water, default set to θ = 0.85.
- [ ] EA Test 8A at 0.5 m (GPU), for the resolution check.
- [ ] EA Test 8A against the other packages of the EA report (needs the gov.uk report and data).
- [ ] EA Test 8B (8A with the sewer network), once drainage is modelled.
- [ ] Cockermouth (Zenodo 6907286), a real urban flood with observations.

## 3. Global data pipeline

Data tiers, recorded in every manifest:

- **Tier A, street level:** LiDAR DTM ≤ 2 m, official footprints, sewer capacity.
- **Tier B, screening:**
  - *terrain:* Copernicus GLO-30 (free; FABDEM if non-commercial);
  - *buildings:* Overture, OSM, Google or Microsoft footprints, with heights from 3D-GloBFP or GlobalBuildingAtlas;
  - *land cover:* ESA WorldCover, setting runoff and Manning per class;
  - *rainfall:* BURGER from a local file (gauge-based, non-commercial), else PXR-4 (GSDR-IDF's release is
    defective; see [PIPELINE.md](PIPELINE.md)).

Steps:
- [x] Area of interest → UTM zone → fetchers per source with caching and licence records → aligned rasters
  (`urbanflood prepare`, with `--dem`, `--buildings`, `--idf` overrides).
- [x] Tier B validated against LiDAR on EA 8A (`urbanflood bench tierb`): buildings fine, terrain screening only
  (CSI 0.2 against LiDAR).
- [ ] Burn roads into Tier B terrain and measure the gain on the same benchmark.
- [x] BURGER as a design rainfall source (`--rainfall-file`), compared with PXR-4 at Glasgow, Mumbai, Houston, Rio.
- [ ] Check PXR's fixed GEV shape against the paper; compare BURGER and PXR-4 with national IDF tables
  (FEH, NOAA Atlas 14, IMD) at a few cities; BURGER's 24 h value in Mumbai looks far too low.
- [ ] Sub-hourly design rainfall: both sources start at 1 h, so the Chicago peak is extrapolated.
- [ ] A second validation site with LiDAR in another climate.
- [ ] Loss models beyond a share: SCS-CN, Green–Ampt per soil class.
- [ ] A Tier A pilot city with a recorded event. Valencia, October 2024, has Copernicus EMS flood extents, but it
  was mostly fluvial. Look for a pluvial event with observations.

## 4. Physics

- [ ] Sewer capacity: a uniform drainage rate as a first step, then SWMM coupling (as in Itzï or Inunda).
- [ ] FD2320 hazard from depth and speed at the same instant.
- [ ] Ensembles: Manning, runoff and storm uncertainty, with result bands.

## 5. Viewer

- [ ] A 3D web viewer of the results (CesiumJS / 3D Tiles, or the isometric-cities renderer generalised), with
  a time slider, depth probe, legends and scenario comparison.
