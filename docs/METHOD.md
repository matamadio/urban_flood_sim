# Method

## Engine

**LISFLOOD-FP 8.3** ([Zenodo 13121119](https://doi.org/10.5281/zenodo.13121119)).
- **What 8.3 is:** the latest version under the record of the official releases. It is 8.2 with faster,
  reproducible CUDA solvers and an Apple Metal back end. Its README states that "the numerical method of 8.2 is
  unchanged".
- **Single precision:** the build uses it, as the GPU solvers do.
- **Provenance:** `engine/build-lisflood.sh` pins the archive's MD5. Each run records the binary's SHA-256.

**Solver.** All runs use the local inertial scheme (`acceleration`):
- Bates, Horritt & Fewtrell (2010), *J. Hydrology* 387, 33–45;
- de Almeida et al. (2012), *WRR* 48, W05528.

It is the scheme LISFLOOD-FP documents for rainfall-driven (pluvial) flooding, and it runs on the GPU with the
`cuda` keyword (Sharifian et al. 2023, *GMD* 16, 2391). Water depth lives in cells; discharge lives on the faces
between them, with Manning friction.

## Inputs

**Terrain.** A bare-earth DEM in a projected, metric CRS with square cells.

**Buildings.** A mask of building cells. They become no-data cells, which the solver treats as walls. The rain
on each roof is added to the nearest open cell (`scipy.ndimage.distance_transform_edt`), as roofs drain to the
street. Total volume is preserved exactly. Why not raised blocks: see [below](#buildings-holes-not-blocks).

**Rain and losses.** Rain enters as a gridded NetCDF of **effective rainfall**:
- each cell receives rain × its runoff share, plus its drained roofs;
- the grid is piecewise constant in time and matches the DEM grid;
- LISFLOOD-FP's own infiltration is a single uniform rate. Doing the losses ourselves lets them vary by land
  cover. A runoff share is the simplest loss model; SCS-CN and Green–Ampt come next ([roadmap](ROADMAP.md)).

**Design storms** (`src/urbanflood/storm.py`):
- **block:** constant intensity;
- **Chicago** (Keifer & Chu 1957): built from an IDF curve i = a/(t+b)^c. Each interval holds the exact
  integral of the continuous curve, so the total equals the IDF depth of the duration. Every window centred on
  the peak holds the IDF depth of its length; both properties are unit-tested;
- **table:** observed or prescribed intensities.

**Edges.** Walls by default. Edges listed as free let water out at normal depth on the local slope (`FREE`).

## Outputs

- **Maximum depth:** `.max`.
- **Speed:** `.maxVc`. Its largest values can come from the wetting front, when the water is about 1 mm deep;
  read it with the depth at that moment (`.maxVcd`), or use the hazard.
- **Depth at the time of maximum speed:** `.maxVcd` (m; the suffix suggests depth × speed, but it is not).
- **LISFLOOD-FP's hazard:** `.maxHaz`. It is h × (v + 1.5), its implementation of Defra 2006. It is not the full
  FD2320 rating with debris factor, which needs depth and speed at the same instant; that is planned.
- **Timing:** time of peak and time first wet.
- **Format:** GeoTIFF in the DEM's CRS, plus the water balance from the `.mass` file.

LISFLOOD-FP writes depths in ASCII to 1 mm, which bounds the precision of every depth check below.

## Verification

`python -m pytest verification` runs each case on the real binary through the same writer the tool uses. The
numbers below are from the CPU build (8.3, single precision, 3 December 2026), with the default θ = 0.85. The
published benchmarks are in [BENCHMARKS.md](BENCHMARKS.md).

| Case | Reference | Result |
|---|---|---|
| Closed basin, Chicago storm 62 mm, runoff 1.0 on half and 0.3 on the other half | stored = Σ rain × share × area | error 3.6·10⁻⁵ |
| Basin after rain, 6 h | still water is flat | surface within 0.97 mm (the 1 mm output resolution) |
| Plane 200 m, slope 0.01, n = 0.03, 100 mm/h | kinematic-wave equilibrium: Q = i·A; h(x) = (i x n / √S)^0.6 | Q within 0.1 %; h within 0.4–6 % at 50–190 m (4 % at 25 m) |
| Street grid with building blocks, Chicago 62 mm, two free edges | rain = stored + outflow | residual 0.05 % |

### Buildings: holes, not blocks

The same street grid was run with each building method. Each run used 62 mm of rain on 400 × 300 m at 2 m.

| Buildings | θ | Water balance | Max depth |
|---|---|---|---|
| Raised 10 m blocks | 1.0 (default) | **−96 %**: the scheme creates water at the walls | 3.7 m |
| Raised 10 m blocks | 0.7 | 0.17 % | 2.7 m |
| **No-data cells, roofs drained** | 1.0 | **0.01 %** | 1.41 m; the underpass is 1.5 m deep |

The tool therefore uses holes, not blocks, and flags any run whose balance is off by more than 1 %.

### The weighting θ

θ blends each face's discharge with its neighbours' (de Almeida et al. 2012); below 1 it damps the oscillations
of the scheme. Three values were tried on three cases:

| θ | EA Test 8A water balance | Still water in the basin | EA 8A vs FV1: mean peak depth diff, CSI of area > 0.1 m |
|---|---|---|---|
| 1 (LISFLOOD-FP default) | **−6.2 %** (creates water; −0.97 % without the point inflow) | flat to 1 mm | 2.9 cm, 0.85 |
| **0.85 (the tool's default)** | **−0.013 %** | **flat to 1 mm** | **1.0 cm, 0.92** |
| 0.7 | −0.005 % | about 2 % of wet cells perched 10–12 cm above the pond, still there after 12 h | 1.3 cm, 0.92 |

θ = 1 also oscillates at several EA 8A output points (see the plot in BENCHMARKS.md). θ = 0.85 is the only one of
the three that passes every check, so it is the default. It is a setting of the scheme, chosen on these cases;
each run records it, and every run's water balance is checked.

The flooded area over 10 cm changed nine-fold between the first and last rows. Building treatment is not a
detail, and recent work says the same:
- Li et al. (2026), *J. Flood Risk Management*, doi:10.1111/jfr3.70178;
- Hunter et al. (2008), the urban benchmark.

### Not working yet

- **FV1 solver:** on the street grid it diverged under both building methods (depths over 60 m), while it passed
  the still-water case. The cause is not known yet; the free edges are a suspect. FV1 is not used until it is.
- **Pending checks:** the CUDA build, the 0.5 m EA 8A run, a comparison with the other packages of the EA
  report, and a real event. See [ROADMAP](ROADMAP.md).

## Limits now

- **Losses:** a fixed runoff share, with no infiltration capacity or soil.
- **Sewers:** no drainage network. Many urban storms below the design capacity of the sewers will be
  overestimated.
- **Buildings:** each cell is either a wall or open; there is no porosity. Lanes narrower than a cell close.
- **Inputs:** synthetic only so far.
