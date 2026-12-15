# catalog-builder image: Python 3.13 (uv) + IDTFConverter (U3D) + Mesa for the off-screen poster render.
# Build context: tools/ (the image also needs tools/model-generators/exterior and interior, path dependencies)
#   docker build -f tools/catalog-builder/Dockerfile -t catalog-builder tools                    # production image
#   docker build -f tools/catalog-builder/Dockerfile --target test -t catalog-builder:test tools # dev tools and tests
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
COPY catalog-builder/native/build.sh native/build.sh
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
    PATH=/work/catalog-builder/.venv/bin:$PATH
# The layout mirrors the repository: pyproject.toml refers to ../model-generators/exterior and ../model-generators/interior.
WORKDIR /work/catalog-builder
COPY model-generators/exterior/pyproject.toml ../model-generators/exterior/pyproject.toml
COPY model-generators/exterior/src ../model-generators/exterior/src
COPY model-generators/interior/pyproject.toml ../model-generators/interior/pyproject.toml
COPY model-generators/interior/src ../model-generators/interior/src
COPY catalog-builder/pyproject.toml catalog-builder/uv.lock catalog-builder/.python-version ./
RUN uv sync --frozen --no-dev --no-install-project --python 3.13

# ---- Stage 3: test image (dev tools + tests); used by CI ------------------------------------------
FROM base AS test
RUN uv sync --frozen --no-install-project --python 3.13
COPY catalog-builder/src src
COPY catalog-builder/schemas schemas
COPY catalog-builder/tests tests
RUN uv sync --frozen
# --user in `docker run` works because the environment and Python live in world-readable paths.
CMD ["pytest"]

# ---- Stage 4: on-demand HTTP service (Railway target) ---------------------------------------------
# Same code and Python environment as `runtime`, but the entrypoint starts the FastAPI service instead
# of the batch CLI. Build with `--target ondemand` and run it on a PaaS (Railway): it binds to PORT
# (see service/__main__.py) and exposes GET /health (no auth) and POST /ondemand/model (Bearer).
# This stage must NOT be last: the default build target is the final stage, and the CI job
# (docker run catalog-builder:ci list --group all) needs the catalog-builder CLI, not this service
# (whose entrypoint requires ONDEMAND_API_KEY and would abort the CI build).
FROM base AS ondemand
COPY catalog-builder/src src
COPY catalog-builder/schemas schemas
RUN uv sync --frozen --no-dev
ENTRYPOINT ["catalog-ondemand-service"]

# ---- Stage 5: production image (default target) ----------------------------------------------------
# Kept last on purpose so `docker build` without --target produces the CLI image, matching CI's
# expectation (docker run catalog-builder:ci list --group all).
FROM base AS runtime
COPY catalog-builder/src src
COPY catalog-builder/schemas schemas
RUN uv sync --frozen --no-dev
ENTRYPOINT ["catalog-builder"]
CMD ["--help"]
