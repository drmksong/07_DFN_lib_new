#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <limits>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/triangulation.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/geometry/backend.hpp>

namespace rockblocks {

struct ShellGroupingResult {
  std::vector<Shell> shells;
  std::map<ShellId, double> signed_volume_m3_by_shell;
  std::map<ShellId, std::vector<ShellId>> contained_shell_ids_by_shell;
  std::map<ShellId, Vec3> interior_point_xyz_by_shell;
  std::string model_revision;

  ShellGroupingResult(
      std::vector<Shell> grouped_shells,
      std::map<ShellId, double> volumes,
      std::map<ShellId, std::vector<ShellId>> contained,
      std::map<ShellId, Vec3> interior_points,
      std::string revision)
      : shells(std::move(grouped_shells)),
        signed_volume_m3_by_shell(std::move(volumes)),
        contained_shell_ids_by_shell(std::move(contained)),
        interior_point_xyz_by_shell(std::move(interior_points)),
        model_revision(std::move(revision)) {}
};

namespace shell_grouping_detail {

using Triangle3 = std::array<Vec3, 3>;

struct ArrangementLookup {
  std::map<FaceId, const FacePatch*> faces;
  std::map<EdgeId, const DirectedEdge*> edges;
  std::map<VertexId, const Vertex*> vertices;

  explicit ArrangementLookup(const FaceArrangement& arrangement) {
    for (const FacePatch& face : arrangement.faces) {
      faces.emplace(face.face_id, &face);
    }
    for (const DirectedEdge& edge : arrangement.network.edges) {
      edges.emplace(edge.edge_id, &edge);
    }
    for (const Vertex& vertex : arrangement.network.vertices.vertices) {
      vertices.emplace(vertex.vertex_id, &vertex);
    }
  }
};

ROCKBLOCKS_INLINE std::vector<Vec3> loop_coordinates(
    const EdgeLoop& loop,
    int orientation,
    const ArrangementLookup& lookup) {
  std::vector<EdgeId> edge_ids = loop.edge_ids;
  if (orientation == -1) {
    std::reverse(edge_ids.begin(), edge_ids.end());
  }
  std::vector<Vec3> points;
  points.reserve(edge_ids.size());
  for (EdgeId edge_id : edge_ids) {
    const auto edge_it = lookup.edges.find(edge_id);
    if (edge_it == lookup.edges.end()) {
      continue;
    }
    const DirectedEdge& edge = *edge_it->second;
    const VertexId vertex_id =
        orientation == 1
            ? edge.start_vertex_id
            : edge.end_vertex_id;
    const auto vertex = lookup.vertices.find(vertex_id);
    if (vertex != lookup.vertices.end()) {
      points.push_back(vertex->second->xyz);
    }
  }
  return points;
}

ROCKBLOCKS_INLINE std::optional<std::array<Vec3, 3>>
projection_frame(const std::vector<Vec3>& outer) {
  if (outer.size() < 3) {
    return std::nullopt;
  }
  const Vec3 anchor = outer.front();
  Vec3 normal = Vec3::Zero();
  for (std::size_t index = 0; index < outer.size(); ++index) {
    normal += (outer[index] - anchor)
                  .cross(
                      outer[(index + 1) % outer.size()] -
                      anchor);
  }
  const double normal_norm = normal.norm();
  if (normal_norm == 0.0) {
    return std::nullopt;
  }
  normal /= normal_norm;
  const std::array<Vec3, 3> axes{
      Vec3::UnitX(),
      Vec3::UnitY(),
      Vec3::UnitZ()};
  const Vec3* best = nullptr;
  double best_norm = -1.0;
  for (const Vec3& axis : axes) {
    const double norm = axis.cross(normal).norm();
    if (norm > best_norm) {
      best_norm = norm;
      best = &axis;
    }
  }
  if (best == nullptr || best_norm == 0.0) {
    return std::nullopt;
  }
  Vec3 u = *best - best->dot(normal) * normal;
  u.normalize();
  const Vec3 v = normal.cross(u);
  return std::array<Vec3, 3>{anchor, u, v};
}

ROCKBLOCKS_INLINE std::vector<Triangle3> triangulate_3d(
    const std::vector<Vec3>& outer,
    const std::vector<std::vector<Vec3>>& holes,
    std::optional<double> area_tolerance = std::nullopt) {
  if (outer.size() < 3) {
    return {};
  }
  if (outer.size() == 3 && holes.empty()) {
    return {{outer[0], outer[1], outer[2]}};
  }
  const auto frame = projection_frame(outer);
  if (!frame.has_value()) {
    return {};
  }
  const auto to_2d =
      [&](const std::vector<Vec3>& points) {
        std::vector<Vec2> result;
        result.reserve(points.size());
        for (const Vec3& point : points) {
          const Vec3 delta = point - (*frame)[0];
          result.emplace_back(
              delta.dot((*frame)[1]),
              delta.dot((*frame)[2]));
        }
        return result;
      };
  const std::vector<Vec2> outer_2d = to_2d(outer);
  std::vector<std::vector<Vec2>> holes_2d;
  holes_2d.reserve(holes.size());
  for (const std::vector<Vec3>& hole : holes) {
    holes_2d.push_back(to_2d(hole));
  }
  std::vector<std::span<const Vec2>> hole_spans;
  for (const std::vector<Vec2>& hole : holes_2d) {
    hole_spans.emplace_back(hole);
  }
  std::vector<Vec3> all_3d = outer;
  for (const std::vector<Vec3>& hole : holes) {
    all_3d.insert(all_3d.end(), hole.begin(), hole.end());
  }
  const auto triangles =
      triangulate_polygon_with_holes_2d(
          outer_2d,
          hole_spans,
          area_tolerance);
  if (!triangles.has_value()) {
    return {};
  }
  std::vector<Triangle3> result;
  result.reserve(triangles->size());
  for (const TriangleIndices& triangle : *triangles) {
    result.push_back(
        {all_3d[triangle[0]],
         all_3d[triangle[1]],
         all_3d[triangle[2]]});
  }
  return result;
}

ROCKBLOCKS_INLINE std::vector<Triangle3> shell_triangles(
    const Shell& shell,
    const ArrangementLookup& lookup,
    std::optional<double> area_tolerance = std::nullopt) {
  std::vector<Triangle3> result;
  for (const FaceUse& face_use : shell.face_uses) {
    const auto face_it = lookup.faces.find(face_use.face_id);
    if (face_it == lookup.faces.end()) {
      continue;
    }
    const FacePatch& face = *face_it->second;
    const std::vector<Vec3> outer =
        loop_coordinates(
            face.outer_loop,
            face_use.orientation,
            lookup);
    std::vector<std::vector<Vec3>> holes;
    for (const EdgeLoop& hole : face.inner_loops) {
      holes.push_back(
          loop_coordinates(
              hole,
              face_use.orientation,
              lookup));
    }
    const std::vector<Triangle3> triangles =
        triangulate_3d(outer, holes, area_tolerance);
    result.insert(
        result.end(),
        triangles.begin(),
        triangles.end());
  }
  return result;
}

ROCKBLOCKS_INLINE double signed_volume(
    const Shell& shell,
    const ArrangementLookup& lookup,
    double area_tolerance) {
  const std::vector<Triangle3> triangles =
      shell_triangles(shell, lookup, area_tolerance);
  if (triangles.empty()) {
    return 0.0;
  }
  const Vec3 reference = triangles.front()[0];
  double volume = 0.0;
  for (const Triangle3& triangle : triangles) {
    volume += (triangle[0] - reference)
                  .dot(
                      (triangle[1] - reference)
                          .cross(
                              triangle[2] - reference)) /
              6.0;
  }
  return volume;
}

ROCKBLOCKS_INLINE bool point_on_triangle(
    const Vec3& point,
    const Triangle3& triangle,
    double tolerance) {
  const Vec3 normal =
      (triangle[1] - triangle[0])
          .cross(triangle[2] - triangle[0]);
  const double norm = normal.norm();
  if (norm <= tolerance) {
    return false;
  }
  const Vec3 normal_unit = normal / norm;
  if (std::abs((point - triangle[0]).dot(normal_unit)) >
      tolerance) {
    return false;
  }
  const std::array<double, 3> signs{
      (triangle[1] - triangle[0])
          .cross(point - triangle[0])
          .dot(normal_unit),
      (triangle[2] - triangle[1])
          .cross(point - triangle[1])
          .dot(normal_unit),
      (triangle[0] - triangle[2])
          .cross(point - triangle[2])
          .dot(normal_unit)};
  return std::all_of(
             signs.begin(),
             signs.end(),
             [tolerance](double value) {
               return value >= -tolerance;
             }) ||
         std::all_of(
             signs.begin(),
             signs.end(),
             [tolerance](double value) {
               return value <= tolerance;
             });
}

ROCKBLOCKS_INLINE bool ray_intersects_triangle(
    const Vec3& origin,
    const Vec3& direction,
    const Triangle3& triangle,
    double tolerance) {
  const Vec3 edge_a = triangle[1] - triangle[0];
  const Vec3 edge_b = triangle[2] - triangle[0];
  const Vec3 direction_cross_b = direction.cross(edge_b);
  const double determinant =
      edge_a.dot(direction_cross_b);
  if (std::abs(determinant) <= tolerance) {
    return false;
  }
  const double inverse = 1.0 / determinant;
  const Vec3 from_first = origin - triangle[0];
  const double u =
      inverse * from_first.dot(direction_cross_b);
  if (u < -tolerance || u > 1.0 + tolerance) {
    return false;
  }
  const Vec3 from_first_cross_a =
      from_first.cross(edge_a);
  const double v =
      inverse * direction.dot(from_first_cross_a);
  if (v < -tolerance || u + v > 1.0 + tolerance) {
    return false;
  }
  const double distance =
      inverse * edge_b.dot(from_first_cross_a);
  return distance > tolerance;
}

ROCKBLOCKS_INLINE int point_in_triangles(
    const Vec3& point,
    const std::vector<Triangle3>& triangles,
    double tolerance) {
  if (triangles.empty()) {
    return -1;
  }
  for (const Triangle3& triangle : triangles) {
    if (point_on_triangle(point, triangle, tolerance)) {
      return 0;
    }
  }
  Vec3 minimum =
      triangles.front()[0];
  Vec3 maximum =
      triangles.front()[0];
  for (const Triangle3& triangle : triangles) {
    for (const Vec3& vertex : triangle) {
      minimum = minimum.cwiseMin(vertex);
      maximum = maximum.cwiseMax(vertex);
    }
  }
  if ((point.array() < minimum.array() - tolerance).any() ||
      (point.array() > maximum.array() + tolerance).any()) {
    return -1;
  }
  const std::array<Vec3, 3> directions{
      Vec3(
          0.8944271909999159,
          0.35777087639996635,
          0.26832815729997476),
      Vec3(
          0.26832815729997476,
          0.8944271909999159,
          0.35777087639996635),
      Vec3(
          0.35777087639996635,
          0.26832815729997476,
          0.8944271909999159)};
  std::size_t votes = 0;
  for (const Vec3& direction : directions) {
    std::size_t crossings = 0;
    for (const Triangle3& triangle : triangles) {
      if (ray_intersects_triangle(
              point,
              direction,
              triangle,
              tolerance)) {
        ++crossings;
      }
    }
    if (crossings % 2 == 1) {
      ++votes;
    }
  }
  return votes >= 2 ? 1 : -1;
}

ROCKBLOCKS_INLINE std::vector<Triangle3> original_solid_triangles(
    const WorkingModel& working,
    double area_tolerance) {
  std::vector<Triangle3> triangles;
  for (const CuttingSurface& surface : working.surfaces) {
    if (!surface.boundary_roles.contains(
            BoundaryRole::OriginalExterior)) {
      continue;
    }
    const PolygonRegion* region =
        std::get_if<PolygonRegion>(&surface.region);
    if (region == nullptr) {
      continue;
    }
    std::vector<Vec3> outer;
    for (const Vec2& point : region->outer_loop_uv) {
      outer.push_back(
          unproject_from_uv(region->frame, point));
    }
    std::vector<std::vector<Vec3>> holes;
    for (const std::vector<Vec2>& hole : region->hole_loops_uv) {
      std::vector<Vec3> coordinates;
      for (const Vec2& point : hole) {
        coordinates.push_back(
            unproject_from_uv(region->frame, point));
      }
      holes.push_back(std::move(coordinates));
    }
    const std::vector<Triangle3> face_triangles =
        triangulate_3d(outer, holes, area_tolerance);
    triangles.insert(
        triangles.end(),
        face_triangles.begin(),
        face_triangles.end());
  }
  return triangles;
}

ROCKBLOCKS_INLINE std::optional<std::array<double, 3>> coordinate_bounds(
    const std::vector<Vec3>& coordinates) {
  if (coordinates.empty()) {
    return std::nullopt;
  }
  std::array<double, 3> extent{};
  const AABB3 bounds = AABB3::from_points(coordinates);
  const Vec3 diagonal = bounds.diagonal();
  for (Eigen::Index index = 0; index < 3; ++index) {
    extent[static_cast<std::size_t>(index)] =
        diagonal[index];
  }
  return extent;
}

ROCKBLOCKS_INLINE std::optional<Vec3> find_interior_point(
    const Shell& shell,
    const ArrangementLookup& lookup,
    double position_tolerance,
    double area_tolerance) {
  std::set<std::tuple<double, double, double>> unique;
  std::vector<Vec3> coordinates;
  for (const FaceUse& face_use : shell.face_uses) {
    const auto face = lookup.faces.find(face_use.face_id);
    if (face == lookup.faces.end()) {
      continue;
    }
    for (const Vec3& point : loop_coordinates(
             face->second->outer_loop,
             face_use.orientation,
             lookup)) {
      const auto key =
          std::tuple{point[0], point[1], point[2]};
      if (unique.insert(key).second) {
        coordinates.push_back(point);
      }
    }
  }
  const auto extent = coordinate_bounds(coordinates);
  if (!extent.has_value()) {
    return std::nullopt;
  }
  const double minimum_extent =
      *std::min_element(extent->begin(), extent->end());
  if (minimum_extent <= 0.0) {
    return std::nullopt;
  }
  const std::vector<Triangle3> triangles =
      shell_triangles(shell, lookup, area_tolerance);
  struct CandidateTriangle {
    double area;
    std::array<std::array<double, 3>, 3> points;
    Vec3 centroid;
    Vec3 normal;
    double inradius;
  };
  std::vector<CandidateTriangle> candidates;
  for (const Triangle3& triangle : triangles) {
    const Vec3 normal =
        (triangle[1] - triangle[0])
            .cross(triangle[2] - triangle[0]);
    const double norm = normal.norm();
    const double area = 0.5 * norm;
    if (area <= area_tolerance) {
      continue;
    }
    const double perimeter =
        (triangle[1] - triangle[0]).norm() +
        (triangle[2] - triangle[1]).norm() +
        (triangle[0] - triangle[2]).norm();
    if (perimeter <= 0.0) {
      continue;
    }
    std::array<std::array<double, 3>, 3> points{};
    for (std::size_t vertex = 0; vertex < 3; ++vertex) {
      for (std::size_t axis = 0; axis < 3; ++axis) {
        points[vertex][axis] =
            triangle[vertex][static_cast<Eigen::Index>(axis)];
      }
    }
    std::sort(points.begin(), points.end());
    candidates.push_back(
        {area,
         points,
         (triangle[0] + triangle[1] + triangle[2]) /
             3.0,
         normal / norm,
         2.0 * area / perimeter});
  }
  std::sort(
      candidates.begin(),
      candidates.end(),
      [](const CandidateTriangle& first,
         const CandidateTriangle& second) {
        return std::tie(first.area, first.points) >
               std::tie(second.area, second.points);
      });
  for (const CandidateTriangle& candidate : candidates) {
    const double initial_offset =
        std::min(
            0.25 * candidate.inradius,
            0.25 * minimum_extent);
    for (std::size_t attempt = 0; attempt < 41; ++attempt) {
      const double offset =
          initial_offset * std::pow(2.0, -static_cast<double>(attempt));
      if (position_tolerance > 0.0 &&
          offset < 10.0 * position_tolerance) {
        break;
      }
      const Vec3 trial =
          candidate.centroid - offset * candidate.normal;
      if (point_in_triangles(
              trial,
              triangles,
              std::max(position_tolerance, 1.0e-12)) ==
          1) {
        return trial;
      }
    }
  }
  return std::nullopt;
}

}  // namespace shell_grouping_detail

class ShellGrouper {
 public:
  ShellGrouper() = default;

  explicit ShellGrouper(GeometryBackend backend)
      : backend_(std::move(backend)) {}

  ROCKBLOCKS_INLINE OperationResult<ShellGroupingResult> group(
      const std::vector<Shell>& shells,
      const FaceArrangement& arrangement,
      const WorkingModel& working) const;

  ROCKBLOCKS_INLINE double signed_volume_m3(
      const Shell& shell,
      const FaceArrangement& arrangement) const {
    return shell_grouping_detail::signed_volume(
        shell,
        shell_grouping_detail::ArrangementLookup(arrangement),
        backend_.tolerances().degenerate_area_m2);
  }

 private:
  GeometryBackend backend_;
};

ROCKBLOCKS_INLINE OperationResult<ShellGroupingResult>
ShellGrouper::group(
    const std::vector<Shell>& shells,
    const FaceArrangement& arrangement,
    const WorkingModel& working) const {
  if (arrangement.model_revision != working.model_revision) {
    return OperationResult<ShellGroupingResult>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "REVISION_MISMATCH",
            "reconstruction.shell_grouping",
            "Face arrangement revision differs from working model",
            Severity::Error)});
  }
  const double position_tolerance =
      backend_.tolerances().position_residual_m;
  const double area_tolerance =
      backend_.tolerances().degenerate_area_m2;
  const double volume_tolerance =
      backend_.tolerances().degenerate_volume_m3;
  const shell_grouping_detail::ArrangementLookup lookup(
      arrangement);
  const std::vector<shell_grouping_detail::Triangle3>
      original_triangles =
          shell_grouping_detail::original_solid_triangles(
              working,
              area_tolerance);
  std::map<ShellId, double> volumes;
  std::map<ShellId, Vec3> interior_points;
  std::map<ShellId, std::vector<ShellId>> contained;
  std::vector<Shell> kept;
  for (const Shell& shell : shells) {
    const double volume =
        shell_grouping_detail::signed_volume(
            shell,
            lookup,
            area_tolerance);
    if (std::abs(volume) <= volume_tolerance) {
      const bool has_valid =
          std::any_of(
              volumes.begin(),
              volumes.end(),
              [volume_tolerance](const auto& entry) {
                return std::abs(entry.second) >
                       volume_tolerance;
              });
      if (has_valid) {
        continue;
      }
      return OperationResult<ShellGroupingResult>::fail(
          OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              "reconstruction.shell_grouping",
              "Shell signed volume is degenerate")});
    }
    Shell target = shell;
    if (volume < 0.0) {
      std::vector<FaceUse> reversed;
      reversed.reserve(shell.face_uses.size());
      for (const FaceUse& use : shell.face_uses) {
        reversed.emplace_back(
            use.face_use_id,
            use.face_id,
            -use.orientation);
      }
      target = Shell(shell.shell_id, std::move(reversed));
    }
    const std::optional<Vec3> point =
        shell_grouping_detail::find_interior_point(
            target,
            lookup,
            position_tolerance,
            area_tolerance);
    if (!point.has_value()) {
      return OperationResult<ShellGroupingResult>::fail(
          OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              "reconstruction.shell_grouping",
              "A stable shell interior point could not be verified")});
    }
    if (!original_triangles.empty() &&
        shell_grouping_detail::point_in_triangles(
            *point,
            original_triangles,
            std::max(position_tolerance, 1.0e-12)) <
            0) {
      continue;
    }
    kept.push_back(shell);
    volumes.emplace(shell.shell_id, volume);
    interior_points.emplace(shell.shell_id, *point);
    contained.emplace(shell.shell_id, std::vector<ShellId>{});
  }

  const double aabb_margin =
      std::max(position_tolerance, 1.0e-9);
  std::map<ShellId, AABB3> shell_aabbs;
  for (const Shell& shell : kept) {
    std::vector<Vec3> points;
    for (const FaceUse& use : shell.face_uses) {
      const auto face = lookup.faces.find(use.face_id);
      if (face == lookup.faces.end()) {
        continue;
      }
      const std::vector<Vec3> coordinates =
          shell_grouping_detail::loop_coordinates(
              face->second->outer_loop,
              use.orientation,
              lookup);
      points.insert(
          points.end(),
          coordinates.begin(),
          coordinates.end());
    }
    if (!points.empty()) {
      shell_aabbs.emplace(
          shell.shell_id,
          AABB3::from_points(points));
    }
  }
  for (const Shell& outer : kept) {
    if (volumes.at(outer.shell_id) <= 0.0) {
      continue;
    }
    const auto outer_bounds =
        shell_aabbs.find(outer.shell_id);
    const std::vector<shell_grouping_detail::Triangle3>
        outer_triangles =
            shell_grouping_detail::shell_triangles(
                outer,
                lookup,
                area_tolerance);
    std::set<FaceId> outer_faces;
    std::map<FaceId, int> outer_orientations;
    for (const FaceUse& use : outer.face_uses) {
      outer_faces.insert(use.face_id);
      outer_orientations.emplace(
          use.face_id,
          use.orientation);
    }
    std::vector<ShellId> contained_ids;
    for (const Shell& inner : kept) {
      if (inner.shell_id == outer.shell_id) {
        continue;
      }
      const Vec3 point =
          interior_points.at(inner.shell_id);
      if (outer_bounds != shell_aabbs.end() &&
          ((point.array() <
                (outer_bounds->second.min_xyz.array() -
                 aabb_margin)).any() ||
           (point.array() >
                (outer_bounds->second.max_xyz.array() +
                 aabb_margin)).any())) {
        continue;
      }
      std::set<FaceId> inner_faces;
      std::map<FaceId, int> inner_orientations;
      for (const FaceUse& use : inner.face_uses) {
        inner_faces.insert(use.face_id);
        inner_orientations.emplace(
            use.face_id,
            use.orientation);
      }
      bool exact_inverse = outer_faces == inner_faces;
      if (exact_inverse) {
        for (FaceId face_id : outer_faces) {
          if (outer_orientations.at(face_id) !=
              -inner_orientations.at(face_id)) {
            exact_inverse = false;
            break;
          }
        }
      }
      if (exact_inverse) {
        continue;
      }
      if (std::abs(volumes.at(inner.shell_id)) >=
          std::abs(volumes.at(outer.shell_id)) -
              volume_tolerance) {
        continue;
      }
      const int location =
          shell_grouping_detail::point_in_triangles(
              point,
              outer_triangles,
              std::max(position_tolerance, 1.0e-12));
      if (location == 0) {
        return OperationResult<ShellGroupingResult>::fail(
            backend_.capabilities().multiple_shells
                ? OperationStatus::Uncertain
                : OperationStatus::Unsupported,
            {geometry_detail::diagnostic(
                backend_.capabilities().multiple_shells
                    ? "UNCERTAIN_GEOMETRIC_PREDICATE"
                    : "UNSUPPORTED_MULTIPLE_SHELLS",
                "reconstruction.shell_grouping",
                backend_.capabilities().multiple_shells
                    ? "Nested shell containment probe lies on boundary"
                    : "Ambiguous boundary contact between nested shells in P0")});
      }
      if (location == 1) {
        contained_ids.push_back(inner.shell_id);
      }
    }
    std::sort(contained_ids.begin(), contained_ids.end());
    contained[outer.shell_id] = std::move(contained_ids);
  }
  if (!backend_.capabilities().multiple_shells) {
    for (const auto& [shell_id, inner] : contained) {
      static_cast<void>(shell_id);
      if (!inner.empty()) {
        return OperationResult<ShellGroupingResult>::fail(
            OperationStatus::Unsupported,
            {geometry_detail::diagnostic(
                "UNSUPPORTED_MULTIPLE_SHELLS",
                "reconstruction.shell_grouping",
                "P0 does not support cavity or multiple-shell blocks")});
      }
    }
  }
  return OperationResult<ShellGroupingResult>::ok(
      ShellGroupingResult(
          std::move(kept),
          std::move(volumes),
          std::move(contained),
          std::move(interior_points),
          working.model_revision));
}

}  // namespace rockblocks
