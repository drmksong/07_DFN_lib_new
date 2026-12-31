#pragma once

#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <map>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/enums.hpp>
#include <rockblocks/core/ids.hpp>
#include <rockblocks/core/math.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/diagnostics.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/reconstruction/shell_grouping.hpp>

namespace rockblocks::io {

ROCKBLOCKS_INLINE OperationResult<std::filesystem::path>
export_vtk_visualization(
    const CandidateBlockSystem& system,
    const std::filesystem::path& output_vtk) {
  const shell_grouping_detail::ArrangementLookup lookup(system.arrangement);
  std::map<ShellId, const Shell*> shells;
  for (const Shell& shell : system.shells) {
    shells.emplace(shell.shell_id, &shell);
  }

  using PointKey = std::array<std::int64_t, 3>;
  const auto point_key = [](const Vec3& p) -> PointKey {
    return {
        static_cast<std::int64_t>(std::llround(p[0] * 1.0e12)),
        static_cast<std::int64_t>(std::llround(p[1] * 1.0e12)),
        static_cast<std::int64_t>(std::llround(p[2] * 1.0e12))};
  };

  std::vector<Vec3> points;
  std::map<PointKey, std::size_t> point_indices;
  std::vector<std::array<std::size_t, 3>> triangles;
  std::vector<std::int64_t> cell_block_ids;

  const auto add_point = [&](const Vec3& pt) -> std::size_t {
    const PointKey key = point_key(pt);
    const auto it = point_indices.find(key);
    if (it != point_indices.end()) {
      return it->second;
    }
    const std::size_t idx = points.size();
    points.push_back(pt);
    point_indices.emplace(key, idx);
    return idx;
  };

  for (const BlockCandidate& block : system.blocks) {
    std::vector<ShellId> shell_ids{block.outer_shell_id};
    shell_ids.insert(
        shell_ids.end(),
        block.cavity_shell_ids.begin(),
        block.cavity_shell_ids.end());
    for (ShellId sid : shell_ids) {
      const auto s_it = shells.find(sid);
      if (s_it == shells.end()) {
        continue;
      }
      const auto shell_tris =
          shell_grouping_detail::shell_triangles(*s_it->second, lookup);
      for (const auto& tri : shell_tris) {
        if (!is_finite(tri[0]) || !is_finite(tri[1]) || !is_finite(tri[2])) {
          continue;
        }
        const std::size_t i0 = add_point(tri[0]);
        const std::size_t i1 = add_point(tri[1]);
        const std::size_t i2 = add_point(tri[2]);
        if (i0 == i1 || i1 == i2 || i2 == i0) {
          continue;
        }
        triangles.push_back({i0, i1, i2});
        cell_block_ids.push_back(block.block_id);
      }
    }
  }

  try {
    if (output_vtk.has_parent_path()) {
      std::filesystem::create_directories(output_vtk.parent_path());
    }
    std::ofstream out(output_vtk, std::ios::out | std::ios::trunc);
    if (!out) {
      return OperationResult<std::filesystem::path>::fail(
          OperationStatus::Failed,
          {Diagnostic(
              "FAILED",
              Severity::Error,
              "io.vtk_export",
              "Cannot open VTK output path: " + output_vtk.string())});
    }

    out << "# vtk DataFile Version 3.0\n";
    out << "rockblocks visualization (" << system.model_revision << ")\n";
    out << "ASCII\n";
    out << "DATASET POLYDATA\n";
    out << "POINTS " << points.size() << " double\n";
    out << std::setprecision(15);
    for (const Vec3& pt : points) {
      out << pt[0] << ' ' << pt[1] << ' ' << pt[2] << '\n';
    }
    out << "POLYGONS " << triangles.size() << ' ' << (triangles.size() * 4) << '\n';
    for (const auto& tri : triangles) {
      out << "3 " << tri[0] << ' ' << tri[1] << ' ' << tri[2] << '\n';
    }
    out << "CELL_DATA " << cell_block_ids.size() << '\n';
    out << "SCALARS block_id int 1\n";
    out << "LOOKUP_TABLE default\n";
    for (std::int64_t bid : cell_block_ids) {
      out << bid << '\n';
    }
    if (!out) {
      return OperationResult<std::filesystem::path>::fail(
          OperationStatus::Failed,
          {Diagnostic(
              "FAILED",
              Severity::Error,
              "io.vtk_export",
              "Failed writing VTK output: " + output_vtk.string())});
    }
  } catch (const std::exception& exc) {
    return OperationResult<std::filesystem::path>::fail(
        OperationStatus::Failed,
        {Diagnostic(
            "FAILED",
            Severity::Error,
            "io.vtk_export",
            std::string("VTK export failed: ") + exc.what())});
  }

  return OperationResult<std::filesystem::path>::ok(output_vtk);
}

ROCKBLOCKS_INLINE OperationResult<std::filesystem::path>
export_vtk_visualization(
    const ValidatedBlockSystem& validated,
    const std::filesystem::path& output_vtk) {
  return export_vtk_visualization(validated.candidate_system, output_vtk);
}

class VtkVisualizationExporter {
 public:
  ROCKBLOCKS_INLINE OperationResult<std::filesystem::path> export_vtk(
      const CandidateBlockSystem& system,
      const std::filesystem::path& output_vtk) const {
    return export_vtk_visualization(system, output_vtk);
  }

  ROCKBLOCKS_INLINE OperationResult<std::filesystem::path> export_vtk(
      const ValidatedBlockSystem& validated,
      const std::filesystem::path& output_vtk) const {
    return export_vtk_visualization(validated, output_vtk);
  }
};

}  // namespace rockblocks::io
