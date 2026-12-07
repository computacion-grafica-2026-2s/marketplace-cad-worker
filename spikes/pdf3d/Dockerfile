# Clean, headless reproduction of the spike (no GPU, no X server): the same setup a CI runner has.
#   docker build -t pdf3d-spike spikes/pdf3d
#   docker run --rm -v /path/to/planos:/planos:ro -v "$PWD/out:/out" pdf3d-spike \
#       build /planos/cajas_musicales/Caja_v2_Mandala_Pequena_110x80x65.step -o /out/mandala.pdf -f u3d
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
# Build tools for the native converters; Mesa (EGL + OSMesa) for VTK's off-screen fallback render.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates git cmake g++ make zlib1g-dev locales \
        libegl1 libegl-mesa0 libgl1 libglx-mesa0 libosmesa6 libx11-6 libxrender1 libxext6 libxcursor1 \
    && rm -rf /var/lib/apt/lists/* \
    && locale-gen en_US.UTF-8
# IDTFConverter calls setlocale(LC_CTYPE, "en_US.UTF-8") and exits with code 80000000 if it is missing.
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv

WORKDIR /spike
COPY native/build.sh native/CMakeLists.txt native/mesh2prc.cc native/
RUN native/build.sh
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --python 3.13
COPY src src
COPY scripts scripts
COPY bench bench
RUN uv sync --frozen --no-dev --python 3.13

ENTRYPOINT ["uv", "run", "--frozen", "--no-dev", "pdf3d"]
