# catalog-builder image: Python 3.13 (uv) + IDTFConverter (U3D) + Mesa for the off-screen poster render.
# Build context: tools/catalog-builder
#   docker build -t catalog-builder tools/catalog-builder                    # production image
#   docker build --target test -t catalog-builder:test tools/catalog-builder # image with dev tools and tests
#   docker run --rm -e CATALOG_GIT_SHA=$(git rev-parse --short=7 HEAD) --user "$(id -u):$(id -g)" \
#       -v "$PWD/out:/out" catalog-builder build --group demo --out /out
#
# Reproducibility: base images are pinned by digest, Python packages by uv.lock, the U3D library by tag
# (its commit is printed in the build log), uv by version and digest. apt packages follow the Ubuntu
# 24.04 repositories at build time (unpinned: security updates win over bit-for-bit reproducibility).

# ---- Stage 1: compile IDTFConverter ---------------------------------------------------------------
# ubuntu:24.04
FROM ubuntu@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391 AS u3d-builder
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates git cmake g++ make zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY native/build.sh native/build.sh
RUN PREFIX=/opt/u3d native/build.sh

# ---- Stage 2: runtime base (system libraries, converter, Python environment without the project) ---
# ubuntu:24.04
FROM ubuntu@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391 AS base
ENV DEBIAN_FRONTEND=noninteractive
# Mesa (EGL + OSMesa) lets VTK render the poster without GPU or X. IDTFConverter calls
# setlocale(LC_CTYPE, "en_US.UTF-8") and exits with code 80000000 when the locale is missing.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates locales \
        libegl1 libegl-mesa0 libgl1 libglx-mesa0 libosmesa6 libx11-6 libxrender1 libxext6 libxcursor1 \
    && rm -rf /var/lib/apt/lists/* \
    && locale-gen en_US.UTF-8
COPY --from=u3d-builder /opt/u3d /opt/u3d
# ghcr.io/astral-sh/uv:0.13.9
COPY --from=ghcr.io/astral-sh/uv@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    CATALOG_IDTF_CONVERTER=/opt/u3d/bin/IDTFConverter \
    PATH=/app/.venv/bin:$PATH
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project --python 3.13

# ---- Stage 3: test image (dev tools + tests); used by CI ------------------------------------------
FROM base AS test
RUN uv sync --frozen --no-install-project --python 3.13
COPY src src
COPY schemas schemas
COPY tests tests
RUN uv sync --frozen
# --user in `docker run` works because the environment and Python live in world-readable paths.
CMD ["pytest"]

# ---- Stage 4: production image (default target) ----------------------------------------------------
FROM base AS runtime
COPY src src
COPY schemas schemas
RUN uv sync --frozen --no-dev
ENTRYPOINT ["catalog-builder"]
CMD ["--help"]
