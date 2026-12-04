# Benchmarks

Published test cases, run with `urbanflood bench <case>`. Each command downloads the inputs from their archive
(pinned MD5), runs the engine and writes `benchmarks/<case>/report.md`, `results.json` and plots. The reports
committed here are from the CPU build of LISFLOOD-FP 8.3 on 4 cores, 3 December 2026.

| Case | What it checks | Reference | Report |
|---|---|---|---|
| EA Test 4: flood wave over a flat floodplain | Our engine build | Outputs published with LISFLOOD-FP 8.0 (Shaw et al. 2021) | [ea4](../benchmarks/ea4/report.md) |
| EA Test 8A: rain and a point source in Glasgow | The tool's solver settings, urban pluvial | LISFLOOD-FP's full shallow water solver (FV1) on the same grid | [ea8a](../benchmarks/ea8a/report.md) |

The Environment Agency tests are specified in Néelz & Pender (2010, 2013), *Benchmarking the latest
generation of 2D hydraulic modelling packages*, Environment Agency report SC120002.

## EA Test 4: the build reproduces the published results

Same inputs, same solvers, 5 m. Our 8.3 build is compared with the published 8.0 outputs at the six output
points over 5 h:

| Test | Reference | Max depth diff | Depth RMSE | Max speed diff |
|---|---|---|---|---|
| ours ACC | published ACC | 5.5 mm | 0.3 mm | 0.04 m/s |
| ours FV1 | published FV1 | 2.8 mm | 0.1 mm | 0.008 m/s |
| ours ACC | published DG2 (second order) | 17 mm | 1.1 mm | 0.09 m/s |

The differences between the two builds are a small fraction of those between solvers, so the 8.3 build
(single precision, CPU) behaves like the published model.

## EA Test 8A: urban rain and inflow

A 0.39 km² Glasgow district on a 2 m bare-earth LiDAR grid, with 95,719 cells:
- 20 mm of rain in 3 minutes;
- a culvert surcharging up to 5 m³/s;
- closed edges, run for 5 h.

There is no exact solution, and the EA compared packages with one another. The reference here is LISFLOOD-FP's
FV1 solver, which solves the full shallow water equations, on the same grid.

| Run | Water balance | Mean / max peak depth diff vs FV1 (9 points) | Max depth map RMSE | Area > 0.1 m, CSI | Time (CPU) |
|---|---|---|---|---|---|
| **Local inertial, θ = 0.85 (default)** | −0.013 % | 1.0 / 4.6 cm | 1.3 cm | 0.92 | 61 s |
| Local inertial, θ = 1 (LISFLOOD-FP default) | **−6.2 %**: creates 740 m³ | 2.9 / 4.9 cm | 4.0 cm | 0.85 | 59 s |
| FV1 (reference) | +0.006 % | – | – | – | 104 s |

![EA Test 8A depth at the output points](../benchmarks/ea8a/gauges.png)

Reading the results:

- **Agreement:** with θ = 0.85 the tool's solver follows FV1 closely. The largest gap is the peak at point 2,
  4.6 cm lower; the local inertial scheme drops inertia terms and caps speed, and that is the point with the
  fastest flow. Peak speeds there and at points 6 and 9 differ by up to 0.4 m/s. Speeds are the weaker output
  of the local inertial scheme, as the literature says.
- **The θ = 1 failure:** the water appears while the culvert inflow is running, oscillates at points 4, 6, 8
  and 9, and stays ponded at points 3 and 5 (3–4 cm too high at the end). This is why the default is
  θ = 0.85; see [METHOD.md](METHOD.md#the-weighting-θ).
- **Not yet compared:** the other packages of the EA report (TUFLOW, MIKE, InfoWorks and others). The report
  and its participant results are on gov.uk, which this project's build environment cannot reach yet. The
  0.5 m run (1.5 M cells, the resolution check) is left for the GPU: `urbanflood bench ea8a --gpu`.

## Tier B inputs against LiDAR (EA 8A area)

`urbanflood bench tierb` replaces 8A's LiDAR DTM with the global pipeline's terrain (Copernicus GLO-30,
ground-filtered) and adds Overture buildings. Overture buildings move the flooded area little (CSI 0.74, area
ratio 0.99); GLO-30 terrain does not reproduce the street-scale result (CSI 0.17-0.20, elevation spread 1.2 m).
Details and the reading of it: [PIPELINE.md](PIPELINE.md#validation-tier-b-against-lidar-on-ea-test-8a);
report: [benchmarks/tierb/report.md](../benchmarks/tierb/report.md).

## Inputs and licences

- **EA Test 4:** Zenodo [10.5281/zenodo.4661888](https://doi.org/10.5281/zenodo.4661888), `ea4.zip`, CC-BY-4.0
  (Shaw et al. 2021, LISFLOOD-FP 8.0).
- **EA Test 8A:** Zenodo [10.5281/zenodo.6907286](https://doi.org/10.5281/zenodo.6907286), `4-Glasgow.zip`,
  CC-BY-4.0 (Sharifian et al. 2023, LISFLOOD-FP 8.1). It includes the EA test specification. We use its 2 m and
  0.5 m grids, Manning map, gauges, and inflow hydrograph; the rain is rebuilt from the specification
  (400 mm/h, minutes 1–4).
