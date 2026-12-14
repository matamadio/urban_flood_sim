# Engine

`build-lisflood.sh` downloads **LISFLOOD-FP 8.3** from Zenodo
([record 13121119](https://doi.org/10.5281/zenodo.13121119)), checks its MD5, and builds it with CMake:
- **CUDA** when `nvcc` is on the PATH;
- **OpenMP CPU** otherwise, or with `GPU=none`.

Settings:
- **Precision:** single (`config.float.cmake`), as the GPU solvers use.
- **CUDA architecture:** `native` (the GPU of the build machine). Set `CUDA_ARCH=86` etc. to build for another.
- **Output:** the binary goes to `engine/bin/lisflood`, with `lisflood.json` describing the build.
  `urbanflood` finds it there, or through `$LISFLOOD_BIN`.

Tested so far: the CPU build on Ubuntu 24.04 (GCC 13, CMake 3.28, libnetcdf 4.9), and the CUDA build in Docker
(below). 8.3 states it fixes the build failure of 8.2 with CUDA 12.

LISFLOOD-FP's own quick test, on a CUDA build:

```bash
engine/.build/LISFLOOD-FP-8.3/tests/quick_test.sh engine/.build/build/lisflood
```

## Patches

`build-lisflood.sh` applies every `engine/patches/*.patch` to the released source after the MD5 check and lists them
under `patches` in `lisflood.json`, which every run manifest records.

- **`gpu-max-speed-hazard`.** The released CUDA solver (`source/cuda/acc`) keeps running maxima of depth only; the
  code for speed and hazard exists for the CPU solvers alone (`UpdateV`, `util.cpp`). The patch ports `UpdateV`
  into the GPU's maximum-depth kernel, with the same formulas: speed from the larger face velocity in x and in y,
  hazard h × (v + 1.5), and the depth at the time of maximum speed. It updates every time step, as the CPU does, and
  writes `.maxVc`, `.maxVcd` and `.maxHaz` when `voutput` is on. It also zeroes the face velocities at allocation:
  the flux kernels never write the boundary faces.

  Check on the Glasgow case (111,418 cells of 2 m, 100-year BURGER hour), GPU against the CPU solver:

  | Field | Largest | Largest difference | RMSE | Agreement |
  |---|---|---|---|---|
  | Maximum depth | 1.195 m | 0.002 m | 0.0001 m | CSI 0.9997 over 0.1 m |
  | Hazard | 1.793 | 0.039 | 0.0006 | CSI 1.0 over 0.5 |
  | Depth at maximum speed | 0.28 m | 0.16 m | 0.008 m | median ratio 1.00 |
  | Maximum speed | 1.90 m/s | 1.3 m/s | 0.035 m/s | median ratio 1.00, 99 % within 0.15 m/s |

  The large speed differences are in cells whose fastest moment came at the wetting front, about 1 mm deep, where
  speed is discharge over a depth near the 1 mm threshold and the slightly different time steps of the two solvers
  matter. That is a property of LISFLOOD-FP's maximum speed on any solver; hazard, which multiplies by depth, is not
  affected. The analytic verification passes on the patched image.

- **`gpu-dry-check`.** The released CUDA depth update (`update_H`, `cuda/cuda_boundary.cu`) handles a cell that would
  drain below zero by scaling its outflows in local copies only: the neighbours still receive the full inflow and the
  emptied cell is clipped to zero, so water is created. The CPU's `DryCheck` (`util.cpp`) scales the stored fluxes
  instead. The patch does the same in a kernel of its own, before the depth update; each face is an outflow of at most
  one cell, so no two threads write it. It matters where thin films drain fast: rain on steep slopes. On a 3 x 3 km
  piece of Mindelo (Cabo Verde, slopes up to 70°, 38 mm/h for 30 min) the released GPU solver held 36 million m³ at its
  peak, 560 times the rain, then lost most of it across the edges; patched, it holds 37,067 m³ against the CPU's
  37,083 m³ (wet area over 0.1 m: CSI 0.991). On the Glasgow case nothing changes (maximum depth CSI 0.9994, largest
  difference 2 mm). The run's water balance also checks the peak volume now (`Results.balance`), because the final
  volume alone did not show this.

## Docker (Windows, or any machine without the toolchain)

`engine/Dockerfile` runs the same script inside `nvidia/cuda:12.6.3-devel-ubuntu22.04` and copies the binary
into a slim `nvidia/cuda:12.6.3-base` image. The GPU driver comes from the host (Docker Desktop with the WSL 2
backend passes an NVIDIA driver through).

```bash
docker build -t urbanflood/lisflood:8.3-cuda engine          # CUDA_ARCH=86 (RTX 30xx) by default
docker build --build-arg CUDA_ARCH=89 -t urbanflood/lisflood:8.3-cuda engine   # RTX 40xx
```

Then point `urbanflood` at the image:

```bash
export LISFLOOD_DOCKER=urbanflood/lisflood:8.3-cuda     # or LISFLOOD_BIN=docker:urbanflood/lisflood:8.3-cuda
```

Each run mounts its `engine/` folder as `/work` in a throw-away container (`docker run --rm --gpus all`).
`LISFLOOD_DOCKER_GPUS=""` runs without a GPU (CPU solvers only). The run manifest records the image id.
The build stage takes about 9 GB and can be removed afterwards with `docker builder prune`.

Tested on Windows 11, Docker Desktop 4.101.0, NVIDIA driver 610.88, RTX 3060: the image builds (283 MB), the
analytic verification passes on the CPU solvers, and the GPU solver runs. On the Glasgow case (`urbanflood prepare`
on the EA 8A box, 100-year BURGER hour, 111,418 cells of 2 m) GPU and CPU maximum depths differ by 2 mm at most
(RMSE 0.1 mm), with the same flooded cells.
- Docker Desktop must be 4.31.1 or later with NVIDIA drivers from 555: older versions do not map
  `libnvdxgdmal.so.1` and every CUDA call fails with *named symbol not found* (code 500).
- The GPU solver leaves the rain and outflow columns of `res.mass` at zero, so `Results.balance()` takes the rain
  from the inputs and checks only that no water was created (`complete: false`).
- Maximum speed and hazard on the GPU come from our patch (next section). Without it, a GPU run has no `max_speed`,
  `depth_at_max_speed` or `max_hazard`; the manifest lists them under `missing_outputs` and `urbanflood run` says so.

Zenodo refused the source download from inside the container (403). Put `LISFLOOD-FP-8.3.zip` in `engine/`
first (download it on the host); the Dockerfile uses it, and the script checks its MD5 either way.
