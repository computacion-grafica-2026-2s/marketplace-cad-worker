#!/bin/sh
# Build IDTFConverter (IDTF -> U3D) from the U3D library maintained for MeshLab
# (alemuntoni/u3d, Apache-2.0) into native/install/bin. U3D is the only production format.
# Needs: git, cmake >= 3.27, a C++17 compiler, zlib headers. The network is needed only for the clone.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
SRC="$HERE/src"
PREFIX="${PREFIX:-$HERE/install}"
JOBS=${JOBS:-$(nproc 2>/dev/null || echo 4)}

# Pinned release (tag 1.5.2). The commit is checked after the clone so a moved tag cannot slip in.
U3D_TAG=1.5.2

mkdir -p "$SRC"
if [ ! -d "$SRC/u3d" ]; then
  git clone --quiet --depth 1 --branch "$U3D_TAG" https://github.com/alemuntoni/u3d.git "$SRC/u3d"
fi
echo "u3d commit: $(git -C "$SRC/u3d" rev-parse HEAD)"

# The U3D libraries are installed next to the binary; the rpath lets IDTFConverter find them.
cmake -S "$SRC/u3d" -B "$SRC/u3d/build" -DCMAKE_BUILD_TYPE=Release \
  -DU3D_BUILD_IDTF_TO_U3D_BIN=ON -DU3D_BUILD_LIBIDTF_TEST=OFF \
  -DCMAKE_INSTALL_PREFIX="$PREFIX" -DCMAKE_INSTALL_RPATH='$ORIGIN/../lib' > /dev/null
cmake --build "$SRC/u3d/build" -j "$JOBS" > /dev/null
cmake --install "$SRC/u3d/build" > /dev/null
echo "built: $PREFIX/bin/IDTFConverter"
