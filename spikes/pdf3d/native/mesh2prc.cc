// mesh2prc: convert a simple binary mesh file (written by pdf3d/prc.py) to a PRC file
// using the PRC writer from Asymptote (prc/, LGPL-3.0-or-later).
//
// Input format (little endian):
//   "M2P1"
//   u32 len, bytes            root (model) name
//   u32 n_groups, then n_groups x (u32 len, bytes)
//   u32 n_parts, then per part:
//     u32 len, bytes          part name
//     i32 group               index into groups, -1 = directly under the root
//     f32 rgba[4]
//     u32 flags               bit 0: per-vertex normals present
//     f32 crease_deg          used by the viewer when normals are absent
//     u32 n_vertices, u32 n_triangles
//     f64 positions[3 * n_vertices]
//     f64 normals[3 * n_vertices]   (only if flags & 1)
//     u32 indices[3 * n_triangles]
// Parts of the same group must be contiguous.

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

#include "prc/oPRCFile.h"

using namespace prc;

namespace {

struct Reader {
  std::ifstream in;
  explicit Reader(const char* path) : in(path, std::ios::binary) {
    if (!in) throw std::runtime_error("cannot open input");
  }
  template <class T>
  T get() {
    T v;
    in.read(reinterpret_cast<char*>(&v), sizeof(T));
    if (!in) throw std::runtime_error("truncated input");
    return v;
  }
  std::string str() {
    uint32_t n = get<uint32_t>();
    std::string s(n, '\0');
    in.read(&s[0], n);
    if (!in) throw std::runtime_error("truncated input");
    return s;
  }
  template <class T>
  void array(std::vector<T>& v, size_t n) {
    v.resize(n);
    in.read(reinterpret_cast<char*>(v.data()), n * sizeof(T));
    if (!in) throw std::runtime_error("truncated input");
  }
};

}  // namespace

int main(int argc, char** argv) {
  if (argc != 3) {
    std::cerr << "usage: mesh2prc input.m2p output.prc\n";
    return 2;
  }
  try {
    Reader r(argv[1]);
    char magic[4];
    r.in.read(magic, 4);
    if (std::memcmp(magic, "M2P1", 4) != 0) throw std::runtime_error("bad magic");
    const std::string root = r.str();
    const uint32_t n_groups = r.get<uint32_t>();
    std::vector<std::string> groups;
    for (uint32_t i = 0; i < n_groups; ++i) groups.push_back(r.str());

    oPRCFile file(argv[2], 1.0);  // unit = 1 mm
    file.begingroup(root.c_str());
    int32_t open_group = -1;
    const uint32_t n_parts = r.get<uint32_t>();
    for (uint32_t p = 0; p < n_parts; ++p) {
      const std::string name = r.str();
      const int32_t group = r.get<int32_t>();
      float rgba[4];
      for (float& c : rgba) c = r.get<float>();
      const uint32_t flags = r.get<uint32_t>();
      const float crease = r.get<float>();
      const uint32_t nv = r.get<uint32_t>();
      const uint32_t nt = r.get<uint32_t>();
      std::vector<double> pos, nrm;
      std::vector<uint32_t> idx;
      r.array(pos, 3 * static_cast<size_t>(nv));
      if (flags & 1u) r.array(nrm, 3 * static_cast<size_t>(nv));
      r.array(idx, 3 * static_cast<size_t>(nt));

      if (group != open_group) {
        if (open_group >= 0) file.endgroup();
        if (group >= 0) file.begingroup(groups.at(group).c_str());
        open_group = group;
      }
      const RGBAColour diffuse(rgba[0], rgba[1], rgba[2], rgba[3]);
      const RGBAColour ambient(0.25 * rgba[0], 0.25 * rgba[1], 0.25 * rgba[2], rgba[3]);
      const RGBAColour emissive(0, 0, 0, 1);
      const RGBAColour specular(0.15, 0.15, 0.15, 1);
      const PRCmaterial mat(ambient, diffuse, emissive, specular, rgba[3], 0.1);

      const auto* P = reinterpret_cast<const double(*)[3]>(pos.data());
      const auto* PI = reinterpret_cast<const uint32_t(*)[3]>(idx.data());
      const auto* N = (flags & 1u) ? reinterpret_cast<const double(*)[3]>(nrm.data()) : nullptr;
      file.begingroup(name.c_str());
      file.addTriangles(nv, P, nt, PI, mat, (flags & 1u) ? nv : 0, N, (flags & 1u) ? PI : nullptr, 0,
                        nullptr, nullptr, 0, nullptr, nullptr, 0, nullptr, nullptr, crease);
      file.endgroup();
    }
    if (open_group >= 0) file.endgroup();
    file.endgroup();
    if (!file.finish()) throw std::runtime_error("PRC finish failed");
  } catch (const std::exception& e) {
    std::cerr << "mesh2prc: " << e.what() << "\n";
    return 1;
  }
  return 0;
}
