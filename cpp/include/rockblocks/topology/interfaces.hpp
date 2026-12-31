#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <map>
#include <optional>
#include <set>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/triangulation.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/geometry/backend.hpp>

namespace rockblocks {

namespace interface_detail {

using Triangle2 = std::array<Vec2, 3>;

ROCKBLOCKS_INLINE std::vector<Vec2> clip_polygon_to_triangle(
    std::vector<Vec2> subject,
    const Triangle2& clip) {
  for (std::size_t edge_index = 0;
       edge_index < clip.size();
       ++edge_index) {
    if (subject.empty()) {
      return {};
    }
    const Vec2 a = clip[edge_index];
    const Vec2 b = clip[(edge_index + 1) % clip.size()];
    const Vec2 edge = b - a;
    const auto inside =
        [&](const Vec2& point) {
          return geometry_detail::cross_2d(
              edge,
              point - a);
        };
    const auto intersect =
        [&](const Vec2& first, const Vec2& second) {
          const Vec2 delta = second - first;
          const double denominator =
              geometry_detail::cross_2d(edge, delta);
          if (std::abs(denominator) <= 1.0e-30) {
            return second;
          }
          const double parameter =
              geometry_detail::cross_2d(
                  edge,
                  a - first) /
              denominator;
          return Vec2(first + parameter * delta);
        };
    std::vector<Vec2> output;
    Vec2 previous = subject.back();
    double previous_value = inside(previous);
    for (const Vec2& current : subject) {
      const double current_value = inside(current);
      if (current_value >= 0.0) {
        if (previous_value < 0.0) {
          output.push_back(intersect(previous, current));
        }
        output.push_back(current);
      } else if (previous_value >= 0.0) {
        output.push_back(intersect(previous, current));
      }
      previous = current;
      previous_value = current_value;
    }
    subject = std::move(output);
  }
  return subject;
}

ROCKBLOCKS_INLINE std::optional<std::vector<Vec2>> face_polygon_2d(
    const FacePatch& face,
    const CuttingSurface& surface,
    const std::map<EdgeId, const DirectedEdge*>& edges,
    const std::map<VertexId, const Vertex*>& vertices,
    double area_tolerance) {
  if (face.outer_loop.edge_ids.size() < 3) {
    return std::nullopt;
  }
  std::vector<const DirectedEdge*> loop_edges;
  for (EdgeId edge_id : face.outer_loop.edge_ids) {
    const auto edge = edges.find(edge_id);
    if (edge == edges.end()) {
      return std::nullopt;
    }
    loop_edges.push_back(edge->second);
  }
  for (std::size_t index = 0; index < loop_edges.size(); ++index) {
    if (loop_edges[index]->end_vertex_id !=
        loop_edges[(index + 1) % loop_edges.size()]
            ->start_vertex_id) {
      return std::nullopt;
    }
  }
  const PolygonRegion* region =
      std::get_if<PolygonRegion>(&surface.region);
  if (region == nullptr) {
    return std::nullopt;
  }
  std::vector<Vec2> points;
  for (const DirectedEdge* edge : loop_edges) {
    const auto vertex = vertices.find(edge->start_vertex_id);
    if (vertex == vertices.end()) {
      return std::nullopt;
    }
    points.push_back(
        project_to_uv(region->frame, vertex->second->xyz));
  }
  double area = polygon_signed_area_2d(points);
  if (std::abs(area) <= area_tolerance) {
    return std::nullopt;
  }
  if (area < 0.0) {
    std::reverse(points.begin(), points.end());
  }
  return points;
}

ROCKBLOCKS_INLINE double overlap_area_2d(
    const std::vector<Vec2>& first,
    const std::vector<Vec2>& second,
    double area_tolerance) {
  if ((std::max_element(
           first.begin(),
           first.end(),
           [](const Vec2& a, const Vec2& b) {
             return a[0] < b[0];
           })->operator[](0)) <
          std::min_element(
              second.begin(),
              second.end(),
              [](const Vec2& a, const Vec2& b) {
                return a[0] < b[0];
              })->operator[](0) ||
      std::max_element(
          second.begin(),
          second.end(),
          [](const Vec2& a, const Vec2& b) {
            return a[0] < b[0];
          })->operator[](0) <
          std::min_element(
              first.begin(),
              first.end(),
              [](const Vec2& a, const Vec2& b) {
                return a[0] < b[0];
              })->operator[](0) ||
      std::max_element(
          first.begin(),
          first.end(),
          [](const Vec2& a, const Vec2& b) {
            return a[1] < b[1];
          })->operator[](1) <
          std::min_element(
              second.begin(),
              second.end(),
              [](const Vec2& a, const Vec2& b) {
                return a[1] < b[1];
              })->operator[](1) ||
      std::max_element(
          second.begin(),
          second.end(),
          [](const Vec2& a, const Vec2& b) {
            return a[1] < b[1];
          })->operator[](1) <
          std::min_element(
              first.begin(),
              first.end(),
              [](const Vec2& a, const Vec2& b) {
                return a[1] < b[1];
              })->operator[](1)) {
    return 0.0;
  }
  const auto first_indices =
      triangulate_polygon_2d(first, area_tolerance);
  const auto second_indices =
      triangulate_polygon_2d(second, area_tolerance);
  if (!first_indices.has_value() ||
      !second_indices.has_value() ||
      first_indices->empty() ||
      second_indices->empty()) {
    return 0.0;
  }
  double total = 0.0;
  for (const TriangleIndices& first_index : *first_indices) {
    const Triangle2 first_triangle{
        first[first_index[0]],
        first[first_index[1]],
        first[first_index[2]]};
    for (const TriangleIndices& second_index :
         *second_indices) {
      const Triangle2 second_triangle{
          second[second_index[0]],
          second[second_index[1]],
          second[second_index[2]]};
      std::vector<Vec2> clipped =
          clip_polygon_to_triangle(
              std::vector<Vec2>{
                  first_triangle[0],
                  first_triangle[1],
                  first_triangle[2]},
              second_triangle);
      if (clipped.size() >= 3) {
        total += std::abs(polygon_signed_area_2d(clipped));
      }
    }
  }
  return total;
}

}  // namespace interface_detail

class InterfaceBuilder {
 public:
  InterfaceBuilder() = default;

  explicit InterfaceBuilder(GeometryBackend backend)
      : backend_(std::move(backend)) {}

  ROCKBLOCKS_INLINE OperationResult<std::vector<SharedInterface>>
  build(
      const CandidateBlockSystem& system,
      const WorkingModel& working) const;

 private:
  GeometryBackend backend_;
};

ROCKBLOCKS_INLINE OperationResult<std::vector<SharedInterface>>
InterfaceBuilder::build(
    const CandidateBlockSystem& system,
    const WorkingModel& working) const {
  if (system.model_revision != working.model_revision) {
    return OperationResult<std::vector<SharedInterface>>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "REVISION_MISMATCH",
            "topology.interfaces",
            "Candidate system revision differs from working model revision",
            Severity::Error)});
  }
  std::map<ShellId, const Shell*> shells;
  for (const Shell& shell : system.shells) {
    shells.emplace(shell.shell_id, &shell);
  }
  std::map<FaceId, std::vector<std::pair<BlockId, int>>> block_faces;
  for (const BlockCandidate& block : system.blocks) {
    if (!block.cavity_shell_ids.empty() &&
        !backend_.capabilities().multiple_shells) {
      return OperationResult<std::vector<SharedInterface>>::fail(
          OperationStatus::Unsupported,
          {geometry_detail::diagnostic(
              "UNSUPPORTED_MULTIPLE_SHELLS",
              "topology.interfaces",
              "P0 does not support blocks with cavity shells")});
    }
    const auto outer = shells.find(block.outer_shell_id);
    if (outer == shells.end()) {
      return OperationResult<std::vector<SharedInterface>>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INVALID_EDGE_INCIDENCE",
              "topology.interfaces",
              "Block references an unknown outer shell",
              Severity::Error)});
    }
    for (const FaceUse& use : outer->second->face_uses) {
      block_faces[use.face_id].emplace_back(
          block.block_id,
          use.orientation);
    }
    for (ShellId cavity_id : block.cavity_shell_ids) {
      const auto cavity = shells.find(cavity_id);
      if (cavity == shells.end()) {
        return OperationResult<std::vector<SharedInterface>>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INVALID_EDGE_INCIDENCE",
                "topology.interfaces",
                "Block references an unknown cavity shell",
                Severity::Error)});
      }
      for (const FaceUse& use : cavity->second->face_uses) {
        block_faces[use.face_id].emplace_back(
            block.block_id,
            use.orientation);
      }
    }
  }

  std::map<FaceId, const FacePatch*> faces;
  for (const FacePatch& face : system.arrangement.faces) {
    faces.emplace(face.face_id, &face);
  }
  std::map<SurfaceId, const CuttingSurface*> surfaces;
  for (const CuttingSurface& surface : working.surfaces) {
    surfaces.emplace(surface.surface_id, &surface);
  }
  std::map<EdgeId, const DirectedEdge*> edges;
  for (const DirectedEdge& edge :
       system.arrangement.network.edges) {
    edges.emplace(edge.edge_id, &edge);
  }
  std::map<VertexId, const Vertex*> vertices;
  for (const Vertex& vertex :
       system.arrangement.network.vertices.vertices) {
    vertices.emplace(vertex.vertex_id, &vertex);
  }

  std::map<SurfaceId, std::vector<FaceId>>
      faces_by_surface;
  for (const auto& [face_id, uses] : block_faces) {
    static_cast<void>(uses);
    const auto face = faces.find(face_id);
    if (face == faces.end()) {
      continue;
    }
    for (SurfaceId surface_id :
         face->second->support_surface_ids) {
      faces_by_surface[surface_id].push_back(face_id);
    }
  }
  for (const auto& [surface_id, face_ids] :
       faces_by_surface) {
    if (face_ids.size() < 2) {
      continue;
    }
    const auto surface = surfaces.find(surface_id);
    if (surface == surfaces.end()) {
      continue;
    }
    std::vector<std::pair<FaceId, std::vector<Vec2>>>
        polygons;
    for (FaceId face_id : face_ids) {
      const auto polygon =
          interface_detail::face_polygon_2d(
              *faces.at(face_id),
              *surface->second,
              edges,
              vertices,
              backend_.tolerances().degenerate_area_m2);
      if (polygon.has_value()) {
        polygons.emplace_back(face_id, *polygon);
      }
    }
    for (std::size_t first = 0; first < polygons.size();
         ++first) {
      for (std::size_t second = first + 1;
           second < polygons.size();
           ++second) {
        if (interface_detail::overlap_area_2d(
                polygons[first].second,
                polygons[second].second,
                backend_.tolerances().degenerate_area_m2) >
            backend_.tolerances().degenerate_area_m2) {
          return OperationResult<std::vector<SharedInterface>>::fail(
              OperationStatus::Failed,
              {geometry_detail::diagnostic(
                  "INTERFACE_INCONSISTENCY",
                  "topology.interfaces",
                  "Partial sharing detected between faces " +
                      std::to_string(polygons[first].first) +
                      " and " +
                      std::to_string(polygons[second].first) +
                      " on surface " +
                      std::to_string(surface_id),
                  Severity::Error)});
        }
      }
    }
  }

  std::vector<SharedInterface> interfaces;
  for (const auto& [face_id, face_uses] : block_faces) {
    const auto face = faces.find(face_id);
    if (face == faces.end()) {
      return OperationResult<std::vector<SharedInterface>>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INTERFACE_INCONSISTENCY",
              "topology.interfaces",
              "Shell references unknown FaceId " +
                  std::to_string(face_id),
              Severity::Error)});
    }
    if (face->second->support_surface_ids.empty()) {
      return OperationResult<std::vector<SharedInterface>>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INTERFACE_INCONSISTENCY",
              "topology.interfaces",
              "Face " + std::to_string(face_id) +
                  " has no support surface IDs",
              Severity::Error)});
    }
    std::vector<const CuttingSurface*> supports;
    std::set<BoundaryRole> roles;
    std::vector<SourceId> source_ids;
    for (SurfaceId surface_id :
         face->second->support_surface_ids) {
      const auto surface = surfaces.find(surface_id);
      if (surface == surfaces.end()) {
        return OperationResult<std::vector<SharedInterface>>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INTERFACE_INCONSISTENCY",
                "topology.interfaces",
                "Face " + std::to_string(face_id) +
                    " references unknown working surfaces",
                Severity::Error)});
      }
      supports.push_back(surface->second);
      roles.insert(
          surface->second->boundary_roles.begin(),
          surface->second->boundary_roles.end());
      for (const SourceId& source_id :
           surface->second->source.source_ids) {
        if (std::find(
                source_ids.begin(),
                source_ids.end(),
                source_id) == source_ids.end()) {
          source_ids.push_back(source_id);
        }
      }
    }
    for (const SourceId& source_id :
         face->second->source.source_ids) {
      if (std::find(
              source_ids.begin(),
              source_ids.end(),
              source_id) == source_ids.end()) {
        return OperationResult<std::vector<SharedInterface>>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INTERFACE_INCONSISTENCY",
                "topology.interfaces",
                "Face " + std::to_string(face_id) +
                    " provenance does not match its working support surface",
                Severity::Error)});
      }
    }
    const std::vector<SourceId> resolved_source_ids =
        face->second->source.source_ids.empty()
            ? source_ids
            : face->second->source.source_ids;
    if (face_uses.size() == 1) {
      const bool exterior =
          roles.contains(BoundaryRole::OriginalExterior);
      const bool excavation =
          roles.contains(
              BoundaryRole::ExcavationFreeFace);
      if (!exterior && !excavation) {
        return OperationResult<std::vector<SharedInterface>>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INTERFACE_INCONSISTENCY",
                "topology.interfaces",
                "Single-sided face " +
                    std::to_string(face_id) +
                    " lacks ORIGINAL_EXTERIOR or EXCAVATION_FREE_FACE boundary role",
                Severity::Error)});
      }
      if (exterior && excavation) {
        return OperationResult<std::vector<SharedInterface>>::fail(
            OperationStatus::Uncertain,
            {geometry_detail::diagnostic(
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                "topology.interfaces",
                "Single-sided face has conflicting exterior and excavation-free roles")});
      }
      interfaces.emplace_back(
          face_id,
          RegionSide(face_uses.front().first, std::nullopt),
          RegionSide(std::nullopt, "exterior"),
          std::set<BoundaryRole>{
              excavation
                  ? BoundaryRole::ExcavationFreeFace
                  : BoundaryRole::OriginalExterior},
          resolved_source_ids);
      continue;
    }
    if (face_uses.size() == 2) {
      const auto& [first_block, first_orientation] =
          face_uses[0];
      const auto& [second_block, second_orientation] =
          face_uses[1];
      if (first_block == second_block) {
        return OperationResult<std::vector<SharedInterface>>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INTERFACE_INCONSISTENCY",
                "topology.interfaces",
                "Same block uses a face patch twice",
                Severity::Error)});
      }
      if (first_orientation == second_orientation) {
        return OperationResult<std::vector<SharedInterface>>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INTERFACE_INCONSISTENCY",
                "topology.interfaces",
                "Shared face has inconsistent orientations",
                Severity::Error)});
      }
      if (roles.contains(BoundaryRole::OriginalExterior) ||
          roles.contains(BoundaryRole::ExcavationFreeFace)) {
        return OperationResult<std::vector<SharedInterface>>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INTERFACE_INCONSISTENCY",
                "topology.interfaces",
                "Boundary face cannot be shared between two blocks",
                Severity::Error)});
      }
      interfaces.emplace_back(
          face_id,
          RegionSide(first_block, std::nullopt),
          RegionSide(second_block, std::nullopt),
          std::set<BoundaryRole>{
              BoundaryRole::JointInterface},
          resolved_source_ids);
      continue;
    }
    return OperationResult<std::vector<SharedInterface>>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "INTERFACE_INCONSISTENCY",
            "topology.interfaces",
            "Face patch cannot be used by more than two blocks",
            Severity::Error)});
  }
  return OperationResult<std::vector<SharedInterface>>::ok(
      std::move(interfaces));
}

}  // namespace rockblocks
