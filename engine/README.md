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
