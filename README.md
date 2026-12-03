# urban_flood_sim

Open, verifiable modelling of **urban pluvial (surface-water) flooding**, meant to run anywhere the data allow.
The hydraulics are not ours: every run uses **LISFLOOD-FP**, a peer-reviewed 2D flood model with GPU solvers
(University of Bristol and contributors, GPL). This project supplies everything around it: scenario files,
design storms, buildings and runoff losses, run provenance, GIS outputs and checks against exact solutions.

> Status: **0.2.** The chain from scenario to GeoTIFF works, is verified on exact solutions and is benchmarked on
> EA Tests 4 and 8A. There is no real-city case, global data pipeline or viewer yet ([roadmap](docs/ROADMAP.md)).

## Quick start (Linux, NVIDIA GPU optional)

```bash
sudo apt-get install cmake g++ unzip libnetcdf-dev libnuma-dev   # plus the CUDA toolkit for the GPU build
```

```bash
engine/build-lisflood.sh          # downloads LISFLOOD-FP 8.3 from Zenodo, checks its MD5, builds CUDA or CPU
```

```bash
pip install -e '.[test]'
```

```bash
python -m pytest                  # unit tests + verification runs on the real engine
```

```bash
python examples/synthetic-street/make_inputs.py
```

```bash
urbanflood run examples/synthetic-street/scenario.toml          # add --gpu with the CUDA build
```

A run folder holds `scenario.toml` (a copy), `engine/` (the exact LISFLOOD-FP inputs and outputs),
`results/*.tif` (maximum depth, speed, depth × speed, hazard, time of peak, time first wet) and `manifest.json`:
engine version and checksum, input checksums, storm, solver settings, timings, summary and the **water balance**
(rain = stored + outflow). A run whose balance is off by more than 1 % is flagged as unusable.

## Scenario file

```toml
name = "synthetic-street"

[domain]
dem = "dem.tif"              # bare-earth elevation, projected CRS in metres, square cells
buildings = "buildings.tif"  # nonzero where a building stands
free_edges = ["E", "S"]      # edges where water leaves; the others are walls

[surface]
manning = 0.02               # number or raster
runoff = "runoff.tif"        # share of rain that runs off, number or raster

[storm]
type = "chicago"             # block | chicago | table
idf = { a = 1500.0, b = 10.0, c = 0.75 }   # i = a / (t + b)^c, mm/h, t in minutes
duration_min = 60
step_min = 5
peak = 0.4

[run]
duration_h = 2
save_every_min = 10
gpu = false
# theta = 0.85               # local inertial weighting; see docs/METHOD.md
# [run.lisflood]             # any further LISFLOOD-FP .par keys
```

`urbanflood storm scenario.toml` prints the hyetograph.

## Method, verification and benchmarks

- [docs/METHOD.md](docs/METHOD.md): the model, how buildings and losses enter it, and the verification against
  exact solutions, with numbers, including what failed.
- [docs/BENCHMARKS.md](docs/BENCHMARKS.md): Environment Agency Tests 4 and 8A (`urbanflood bench ea4`,
  `urbanflood bench ea8a [--gpu]`).

## Licences

- This project: Apache-2.0.
- LISFLOOD-FP is downloaded and built by `engine/build-lisflood.sh`, never vendored here. Its 8.3 release
  states GPL-3.0 in its `LICENSE` file, while its Zenodo record states GPL-2.0.
- Data licences will be recorded per source in the pipeline. FABDEM, for example, is non-commercial
  (CC BY-NC-SA 4.0), whereas Copernicus GLO-30 is free.
