# LISFLOOD-FP 8.3 with CUDA in a container, for machines without a Linux toolchain (Windows with Docker Desktop).
#
#   docker build -t urbanflood/lisflood:8.3-cuda engine
#   docker build --build-arg CUDA_ARCH=89 -t urbanflood/lisflood:8.3-cuda engine    # another GPU generation
#
# Then set LISFLOOD_DOCKER=urbanflood/lisflood:8.3-cuda; `urbanflood run` mounts the run folder and calls the
# binary inside (see engine/README.md). The GPU driver comes from the host; the image holds no driver.
# The build stage is about 9 GB on disk and can be pruned; the final image is the CUDA base plus the binary.

ARG CUDA=12.6.3
FROM nvidia/cuda:${CUDA}-devel-ubuntu22.04 AS build
ARG CUDA_ARCH=86
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        cmake g++ make libnetcdf-dev libnuma-dev unzip curl ca-certificates patch \
    && rm -rf /var/lib/apt/lists/*
# Zenodo may refuse downloads from inside a container (403): put LISFLOOD-FP-8.3.zip in engine/ first and it is used
# instead (the script still checks its MD5).
COPY build-lisflood.sh LISFLOOD-FP-8.3.zi[p] /src/engine/
COPY patches /src/engine/patches/
RUN mkdir -p /src/engine/.build && { [ ! -f /src/engine/LISFLOOD-FP-8.3.zip ] || mv /src/engine/LISFLOOD-FP-8.3.zip /src/engine/.build/; } \
    && sed -i 's/\r$//' /src/engine/build-lisflood.sh \
    && GPU=cuda CUDA_ARCH=${CUDA_ARCH} bash /src/engine/build-lisflood.sh \
    && mkdir -p /opt/lisflood/lib \
    && cp /src/engine/bin/lisflood /src/engine/bin/lisflood.json /opt/lisflood/ \
    && ldd /opt/lisflood/lisflood | awk '/libcuda[a-z]*\.so|libcu[a-z]+\.so/ && $3 ~ /cuda/ {print $3}' \
         | xargs -r -I{} cp -L {} /opt/lisflood/lib/

FROM nvidia/cuda:${CUDA}-base-ubuntu22.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        libnetcdf19 libnuma1 libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /opt/lisflood /opt/lisflood
ENV PATH=/opt/lisflood:$PATH LD_LIBRARY_PATH=/opt/lisflood/lib:$LD_LIBRARY_PATH
WORKDIR /work
ENTRYPOINT ["lisflood"]
