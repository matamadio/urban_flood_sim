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

Tested so far: the CPU build on Ubuntu 24.04 (GCC 13, CMake 3.28, libnetcdf 4.9). The CUDA build is not yet
tested by this project. 8.3 states it fixes the build failure of 8.2 with CUDA 12.

LISFLOOD-FP's own quick test, on a CUDA build:

```bash
engine/.build/LISFLOOD-FP-8.3/tests/quick_test.sh engine/.build/build/lisflood
```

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

Tested on Windows 11, Docker Desktop 26.1.1, RTX 3060: the image builds (283 MB) and the analytic verification
passes on the CPU solvers. CUDA does not start in any container there (`cuInit`: named symbol not found, code
500; `nvidia-smi` works). NVIDIA drivers from 555 on need `libnvdxgdmal.so.1` mapped into containers, which Docker
Desktop does only from 4.31.1 (nvidia-container-toolkit issue 520); that machine has driver 610.88 and an older
Docker Desktop (engine 26.1.1). Updating WSL alone (to 3.0.5) did not help. The GPU solver is still untested.

Zenodo refused the source download from inside the container (403). Put `LISFLOOD-FP-8.3.zip` in `engine/`
first (download it on the host); the Dockerfile uses it, and the script checks its MD5 either way.
