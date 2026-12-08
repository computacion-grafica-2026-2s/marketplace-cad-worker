#!/bin/sh
# Build the two native converters used by the spike into native/install/bin:
#   IDTFConverter  from the U3D library maintained for MeshLab (alemuntoni/u3d, Apache-2.0)
#   mesh2prc       our small CLI on top of Asymptote's PRC writer (prc/, LGPL-3.0-or-later)
# Needs: git, cmake >= 3.27, a C++17 compiler, zlib headers. No network after the clone.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
SRC="$HERE/src"
PREFIX="$HERE/install"
JOBS=${JOBS:-$(nproc 2>/dev/null || echo 4)}

U3D_TAG=1.5.2
ASY_COMMIT=33a3dbabcc9e184d3735cb63daed798dc23519e8

mkdir -p "$SRC"

if [ ! -d "$SRC/u3d" ]; then
  git clone --quiet --depth 1 --branch "$U3D_TAG" https://github.com/alemuntoni/u3d.git "$SRC/u3d"
fi
if [ ! -d "$SRC/asymptote" ]; then
  git clone --quiet --filter=blob:none --sparse https://github.com/vectorgraphics/asymptote.git "$SRC/asymptote"
  git -C "$SRC/asymptote" sparse-checkout set prc
  git -C "$SRC/asymptote" checkout --quiet "$ASY_COMMIT"
fi

# The U3D libraries are installed next to the binary; the rpath lets IDTFConverter find them.
cmake -S "$SRC/u3d" -B "$SRC/u3d/build" -DCMAKE_BUILD_TYPE=Release \
  -DU3D_BUILD_IDTF_TO_U3D_BIN=ON -DU3D_BUILD_LIBIDTF_TEST=OFF \
  -DCMAKE_INSTALL_PREFIX="$PREFIX" -DCMAKE_INSTALL_RPATH='$ORIGIN/../lib' > /dev/null
cmake --build "$SRC/u3d/build" -j "$JOBS" > /dev/null
cmake --install "$SRC/u3d/build" > /dev/null

cmake -S "$HERE" -B "$HERE/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PREFIX" > /dev/null
cmake --build "$HERE/build" -j "$JOBS" > /dev/null
cmake --install "$HERE/build" > /dev/null

echo "built: $PREFIX/bin/IDTFConverter $PREFIX/bin/mesh2prc"
