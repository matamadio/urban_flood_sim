#!/usr/bin/env bash
# Download, verify and build LISFLOOD-FP into engine/bin/lisflood.
#
#   engine/build-lisflood.sh            CUDA if nvcc is found, else CPU (OpenMP)
#   GPU=none engine/build-lisflood.sh   force the CPU build
#   CUDA_ARCH=86 engine/build-lisflood.sh   compute capability (default: native)
#
# Needs cmake, a C++14 compiler, libnetcdf-dev and libnuma-dev
# (Debian/Ubuntu: apt-get install cmake g++ libnetcdf-dev libnuma-dev unzip),
# plus the CUDA toolkit for the GPU build.
set -euo pipefail

VERSION=8.3
RECORD=13121119
FILE=LISFLOOD-FP-8.3.zip
MD5=abaa2e41b58f6c7df4443274bf130d4a

HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${WORK:-$HERE/.build}
SRC=$WORK/LISFLOOD-FP-$VERSION
mkdir -p "$WORK" "$HERE/bin"

if [ ! -f "$WORK/$FILE" ]; then
  echo "Downloading LISFLOOD-FP $VERSION from Zenodo record $RECORD"
  curl -fL --retry 4 -o "$WORK/$FILE.part" "https://zenodo.org/api/records/$RECORD/files/$FILE/content"
  mv "$WORK/$FILE.part" "$WORK/$FILE"
fi
echo "$MD5  $WORK/$FILE" | md5sum -c -
rm -rf "$SRC"
unzip -q "$WORK/$FILE" -d "$WORK"

# Our patches to the released source (engine/patches, see engine/README.md). The release has CRLF line ends: the
# files a patch touches are converted to LF first, so the patches stay plain text.
PATCHES=""
for p in "$HERE"/patches/*.patch; do
  [ -f "$p" ] || continue
  for f in $(sed -n 's|^+++ b/||p' "$p"); do sed -i 's/\r$//' "$SRC/$f"; done
  patch -d "$SRC" -p1 --forward --quiet < "$p"
  PATCHES="$PATCHES${PATCHES:+,}\"$(basename "$p" .patch)\""
  echo "Applied $(basename "$p")"
done

GPU=${GPU:-auto}
ARGS=(-S "$SRC/source" -B "$WORK/build" -D_CONFIG="$SRC/config.float.cmake" -DCMAKE_BUILD_TYPE=Release)
if [ "$GPU" = none ] || { [ "$GPU" = auto ] && ! command -v nvcc >/dev/null; }; then
  echo "Building the CPU (OpenMP) solvers"
  ARGS+=(-DCMAKE_CUDA_COMPILER=)
  KIND=cpu
else
  echo "Building with CUDA"
  ARGS+=(-DCMAKE_CUDA_ARCHITECTURES="${CUDA_ARCH:-native}")
  KIND=cuda
fi
rm -rf "$WORK/build"
cmake "${ARGS[@]}"
cmake --build "$WORK/build" -j"$(nproc 2>/dev/null || echo 4)"
cp "$WORK/build/lisflood" "$HERE/bin/lisflood"
printf '{"engine":"LISFLOOD-FP","version":"%s","zenodo_record":%s,"md5":"%s","build":"%s","precision":"single","patches":[%s]}\n' \
  "$VERSION" "$RECORD" "$MD5" "$KIND" "$PATCHES" >"$HERE/bin/lisflood.json"
"$HERE/bin/lisflood" -version | head -2 || echo "(built; it cannot start here without a GPU driver)"
echo "Installed $HERE/bin/lisflood ($KIND)"
