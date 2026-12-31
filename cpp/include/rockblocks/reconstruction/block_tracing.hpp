#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <limits>
#include <map>
#include <set>
#include <string>
#include <tuple>
#include <utility>
#include <variant>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/geometry/backend.hpp>
#include <rockblocks/reconstruction/face_cleanup.hpp>

namespace rockblocks {

namespace block_tracing_detail {

using UseKey = std::pair<FaceId, int>;
using CoordinateKey =
    std::variant<
        std::array<double, 3>,
        std::pair<std::array<std::int64_t, 3>, std::array<double, 3>>>;
using SequenceKey =
    std::variant<
        std::vector<std::array<double, 3>>,
        std::pair<
            std::vector<std::array<std::int64_t, 3>>,
            std::vector<std::array<double, 3>>>>;

struct ArrangementLookup {
  std::map<FaceId, const FacePatch*> faces;
  std::map<EdgeId, const DirectedEdge*> edges;
  std::map<VertexId, Vec3> vertices;

  explicit ArrangementLookup(const FaceArrangement& arrangement) {
    for (const FacePatch& face : arrangement.faces) {
      faces.emplace(face.face_id, &face);
    }
    for (const DirectedEdge& edge : arrangement.network.edges) {
      edges.emplace(edge.edge_id, &edge);
    }
    for (const Vertex& vertex : arrangement.network.vertices.vertices) {
      vertices.emplace(vertex.vertex_id, vertex.xyz);
    }
  }
};

ROCKBLOCKS_INLINE bool use_quantized_keys(
    const FaceArrangement& arrangement,
    double grid_size_m) {
  if (grid_size_m <= 0.0 ||
      1.0 / grid_size_m > static_cast<double>(std::uint64_t{1} << 52)) {
    return false;
  }
  const double limit =
      static_cast<double>(std::uint64_t{1} << 52);
  for (const Vertex& vertex : arrangement.network.vertices.vertices) {
    for (Eigen::Index index = 0; index < 3; ++index) {
      if (std::abs(vertex.xyz[index]) / grid_size_m > limit) {
        return false;
      }
    }
  }
  return true;
}

ROCKBLOCKS_INLINE CoordinateKey coordinate_key(
    const Vec3& point,
    double grid_size_m,
    bool use_quantized) {
  std::array<double, 3> raw{
      point[0] == 0.0 ? 0.0 : point[0],
      point[1] == 0.0 ? 0.0 : point[1],
      point[2] == 0.0 ? 0.0 : point[2]};
  if (!use_quantized) {
    return raw;
  }
  std::array<std::int64_t, 3> quantized{};
  for (std::size_t index = 0; index < 3; ++index) {
    quantized[index] = static_cast<std::int64_t>(
        std::floor(raw[index] / grid_size_m + 0.5));
  }
  return std::pair{quantized, raw};
}

ROCKBLOCKS_INLINE SequenceKey sequence_key(
    const std::vector<Vec3>& points,
    double grid_size_m,
    bool use_quantized) {
  std::vector<CoordinateKey> keys;
  keys.reserve(points.size());
  for (const Vec3& point : points) {
    keys.push_back(
        coordinate_key(point, grid_size_m, use_quantized));
  }
  if (!use_quantized) {
    std::vector<std::array<double, 3>> raw;
    raw.reserve(keys.size());
    for (const CoordinateKey& key : keys) {
      raw.push_back(std::get<std::array<double, 3>>(key));
    }
    return raw;
  }
  std::vector<std::array<std::int64_t, 3>> quantized;
  std::vector<std::array<double, 3>> raw;
  quantized.reserve(keys.size());
  raw.reserve(keys.size());
  for (const CoordinateKey& key : keys) {
    const auto& pair =
        std::get<
            std::pair<
                std::array<std::int64_t, 3>,
                std::array<double, 3>>>(key);
    quantized.push_back(pair.first);
    raw.push_back(pair.second);
  }
  return std::pair{std::move(quantized), std::move(raw)};
}

ROCKBLOCKS_INLINE UseKey use_key(const FaceUse& face_use) {
  return {face_use.face_id, face_use.orientation};
}

ROCKBLOCKS_INLINE std::vector<EdgeId> oriented_edge_ids(
    const FaceUse& face_use,
    const ArrangementLookup& lookup) {
  const auto face = lookup.faces.find(face_use.face_id);
  if (face == lookup.faces.end()) {
    return {};
  }
  if (face_use.orientation == 1) {
    return face->second->outer_loop.edge_ids;
  }
  std::vector<EdgeId> result;
  result.reserve(face->second->outer_loop.edge_ids.size());
  for (auto iterator =
           face->second->outer_loop.edge_ids.rbegin();
       iterator != face->second->outer_loop.edge_ids.rend();
       ++iterator) {
    const auto edge = lookup.edges.find(*iterator);
    if (edge == lookup.edges.end()) {
      return {};
    }
    result.push_back(edge->second->reverse_edge_id);
  }
  return result;
}

ROCKBLOCKS_INLINE std::vector<Vec3> oriented_points(
    const FaceUse& face_use,
    const ArrangementLookup& lookup) {
  std::vector<Vec3> result;
  for (EdgeId edge_id : oriented_edge_ids(face_use, lookup)) {
    const auto edge = lookup.edges.find(edge_id);
    if (edge == lookup.edges.end()) {
      return {};
    }
    const auto vertex = lookup.vertices.find(
        edge->second->start_vertex_id);
    if (vertex == lookup.vertices.end()) {
      return {};
    }
    result.push_back(vertex->second);
  }
  return result;
}

ROCKBLOCKS_INLINE std::optional<Vec3> oriented_normal(
    const FaceUse& face_use,
    const ArrangementLookup& lookup) {
  const std::vector<Vec3> points =
      oriented_points(face_use, lookup);
  if (points.size() < 3) {
    return std::nullopt;
  }
  const Vec3 reference = points.front();
  Vec3 normal = Vec3::Zero();
  for (std::size_t index = 0; index < points.size(); ++index) {
    normal += (points[index] - reference)
                  .cross(
                      points[(index + 1) % points.size()] -
                      reference);
  }
  const double norm = normal.norm();
  if (norm == 0.0) {
    return std::nullopt;
  }
  return normal / norm;
}

ROCKBLOCKS_INLINE bool same_support_plane(
    const FaceUse& first,
    const Vec3& first_normal,
    const FaceUse& second,
    const Vec3& second_normal,
    const ArrangementLookup& lookup) {
  const auto first_face = lookup.faces.find(first.face_id);
  const auto second_face = lookup.faces.find(second.face_id);
  if (first_face != lookup.faces.end() &&
      second_face != lookup.faces.end() &&
      !first_face->second->support_surface_ids.empty() &&
      !second_face->second->support_surface_ids.empty()) {
    for (SurfaceId first_surface :
         first_face->second->support_surface_ids) {
      if (std::find(
              second_face->second->support_surface_ids.begin(),
              second_face->second->support_surface_ids.end(),
              first_surface) !=
          second_face->second->support_surface_ids.end()) {
        return true;
      }
    }
  }
  return first_normal.cross(second_normal).norm() <= 1.0e-15;
}

ROCKBLOCKS_INLINE std::optional<double> candidate_angle(
    const FaceUse& source,
    const FaceUse& candidate,
    EdgeId desired_edge_id,
    const ArrangementLookup& lookup) {
  const std::optional<Vec3> source_normal =
      oriented_normal(source, lookup);
  const std::optional<Vec3> candidate_normal =
      oriented_normal(candidate, lookup);
  const auto edge = lookup.edges.find(desired_edge_id);
  if (!source_normal.has_value() ||
      !candidate_normal.has_value() ||
      edge == lookup.edges.end()) {
    return std::nullopt;
  }
  const Vec3 direction =
      lookup.vertices.at(edge->second->end_vertex_id) -
      lookup.vertices.at(edge->second->start_vertex_id);
  const double norm = direction.norm();
  if (norm == 0.0) {
    return std::nullopt;
  }
  const Vec3 edge_direction = -direction / norm;
  const Vec3 source_tangent =
      source_normal->cross(edge_direction);
  const Vec3 candidate_tangent =
      candidate_normal->cross(-edge_direction);
  double angle = std::atan2(
      edge_direction.dot(
          candidate_tangent.cross(source_tangent)),
      source_tangent.dot(candidate_tangent));
  if (angle < 0.0) {
    angle += 2.0 * 3.1415926535897932384626433832795;
  }
  return angle;
}

ROCKBLOCKS_INLINE bool usable_coordinate_sequence(
    const std::vector<Vec3>& points) {
  if (points.size() < 3) {
    return false;
  }
  for (std::size_t first = 0; first < points.size(); ++first) {
    for (std::size_t second = first + 1;
         second < points.size();
         ++second) {
      if (points[first] == points[second]) {
        return false;
      }
    }
  }
  return true;
}

ROCKBLOCKS_INLINE std::tuple<
    SequenceKey,
    int,
    CoordinateKey>
face_use_key(
    const FaceUse& face_use,
    const ArrangementLookup& lookup,
    double grid_size_m,
    bool use_quantized) {
  std::vector<Vec3> points =
      oriented_points(face_use, lookup);
  if (!usable_coordinate_sequence(points)) {
    return {};
  }
  std::vector<CoordinateKey> point_keys;
  point_keys.reserve(points.size());
  for (const Vec3& point : points) {
    point_keys.push_back(
        coordinate_key(point, grid_size_m, use_quantized));
  }
  const auto minimum =
      std::min_element(point_keys.begin(), point_keys.end());
  const std::size_t index = static_cast<std::size_t>(
      std::distance(point_keys.begin(), minimum));
  std::vector<Vec3> forward(
      points.begin() + static_cast<std::ptrdiff_t>(index),
      points.end());
  forward.insert(
      forward.end(),
      points.begin(),
      points.begin() + static_cast<std::ptrdiff_t>(index));
  std::vector<Vec3> reverse{points[index]};
  reverse.insert(
      reverse.end(),
      points.rbegin(),
      points.rend() - static_cast<std::ptrdiff_t>(index));
  reverse.insert(
      reverse.end(),
      points.rbegin() +
          static_cast<std::ptrdiff_t>(points.size() - index - 1),
      points.rend());
  const SequenceKey forward_key =
      sequence_key(forward, grid_size_m, use_quantized);
  const SequenceKey reverse_key =
      sequence_key(reverse, grid_size_m, use_quantized);
  const int direction =
      forward_key < reverse_key ? 0
                                : reverse_key < forward_key ? 1 : -1;
  if (direction < 0) {
    return {};
  }
  const Vec3 normal =
      oriented_normal(face_use, lookup).value_or(Vec3::Zero());
  if (normal == Vec3::Zero()) {
    return {};
  }
  return {
      direction == 0 ? forward_key : reverse_key,
      direction,
      coordinate_key(normal, grid_size_m, use_quantized)};
}

}  // namespace block_tracing_detail

class EdgeCancellationBucket {
 public:
  EdgeCancellationBucket(
      const EdgeNetwork& network,
      bool allow_multi_pair = false)
      : network_(network),
        allow_multi_pair_(allow_multi_pair) {
    for (const DirectedEdge& edge : network.edges) {
      edges_.emplace(edge.edge_id, &edge);
    }
  }

  ROCKBLOCKS_INLINE std::optional<EdgeId> base_edge_id(
      EdgeId edge_id) const {
    const auto edge = edges_.find(edge_id);
    if (edge == edges_.end()) {
      return std::nullopt;
    }
    return std::min(edge_id, edge->second->reverse_edge_id);
  }

  ROCKBLOCKS_INLINE void reset() {
    used_face_uses_.clear();
    positive_sources_.clear();
    negative_sources_.clear();
    balance_.clear();
  }

  ROCKBLOCKS_INLINE OperationResult<std::monostate> add_face_use(
      const FaceUse& face_use,
      const FaceArrangement& arrangement) {
    const auto face_it = std::find_if(
        arrangement.faces.begin(),
        arrangement.faces.end(),
        [&](const FacePatch& face) {
          return face.face_id == face_use.face_id;
        });
    if (face_it == arrangement.faces.end()) {
      return OperationResult<std::monostate>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INVALID_EDGE_INCIDENCE",
              "reconstruction.edge_cancellation",
              "Face use references an unknown face",
              Severity::Error)});
    }
    return add_face_use(face_use, *face_it);
  }

  ROCKBLOCKS_INLINE OperationResult<std::monostate> add_face_use(
      const FaceUse& face_use,
      const FacePatch& face) {
    const block_tracing_detail::UseKey key =
        block_tracing_detail::use_key(face_use);
    if (!used_face_uses_.insert(key).second) {
      return OperationResult<std::monostate>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INVALID_EDGE_INCIDENCE",
              "reconstruction.edge_cancellation",
              "Duplicate FaceUse added to edge cancellation bucket",
              Severity::Error)});
    }
    std::map<EdgeId, std::set<int>> seen_in_face;
    std::vector<std::pair<EdgeId, int>> pending;
    for (EdgeId edge_id : face.outer_loop.edge_ids) {
      const std::optional<EdgeId> base = base_edge_id(edge_id);
      if (!base.has_value()) {
        return OperationResult<std::monostate>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INVALID_EDGE_INCIDENCE",
                "reconstruction.edge_cancellation",
                "Face references an unknown edge: " +
                    std::to_string(edge_id),
                Severity::Error)});
      }
      int sign = face_use.orientation;
      if (edge_id != *base) {
        sign = -sign;
      }
      auto& pos = positive_sources_[*base];
      auto& neg = negative_sources_[*base];
      const bool same_exists =
          sign > 0 ? !pos.empty() : !neg.empty();
      const bool opposite_exists =
          sign > 0 ? !neg.empty() : !pos.empty();
      std::set<int>& in_face = seen_in_face[*base];
      if (allow_multi_pair_) {
        if (in_face.contains(sign)) {
          return OperationResult<std::monostate>::fail(
              OperationStatus::Failed,
              {geometry_detail::diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  "reconstruction.edge_cancellation",
                  "Duplicate same-direction edge use detected",
                  Severity::Error)});
        }
      } else if (same_exists || in_face.contains(sign)) {
        if (opposite_exists || in_face.contains(-sign)) {
          return OperationResult<std::monostate>::fail(
              OperationStatus::Unsupported,
              {geometry_detail::diagnostic(
                  "UNSUPPORTED_MULTI_SURFACE_EVENT",
                  "reconstruction.edge_cancellation",
                  "Non-manifold multi-face use along directed edge is unsupported in P0")});
        }
        return OperationResult<std::monostate>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INVALID_EDGE_INCIDENCE",
                "reconstruction.edge_cancellation",
                "Duplicate same-direction edge use detected",
                Severity::Error)});
      }
      in_face.insert(sign);
      pending.emplace_back(*base, sign);
    }
    for (const auto& [base, sign] : pending) {
      balance_[base] += sign;
      (sign > 0 ? positive_sources_[base]
                : negative_sources_[base])
          .push_back(face_use);
    }
    return OperationResult<std::monostate>::ok({});
  }

  ROCKBLOCKS_INLINE std::map<EdgeId, int> unmatched_uses() const {
    std::map<EdgeId, int> result;
    for (const auto& [edge_id, balance] : balance_) {
      if (balance != 0) {
        result.emplace(edge_id, balance);
      }
    }
    return result;
  }

  ROCKBLOCKS_INLINE bool is_empty() const {
    if (!unmatched_uses().empty()) {
      return false;
    }
    std::set<EdgeId> all;
    for (const auto& [edge_id, uses] : positive_sources_) {
      static_cast<void>(uses);
      all.insert(edge_id);
    }
    for (const auto& [edge_id, uses] : negative_sources_) {
      static_cast<void>(uses);
      all.insert(edge_id);
    }
    for (EdgeId edge_id : all) {
      const auto pos = positive_sources_.find(edge_id);
      const auto neg = negative_sources_.find(edge_id);
      if (pos == positive_sources_.end() ||
          neg == negative_sources_.end() ||
          (allow_multi_pair_
               ? pos->second.empty() || neg->second.empty()
               : pos->second.size() != 1 ||
                     neg->second.size() != 1)) {
        return false;
      }
    }
    return true;
  }

  ROCKBLOCKS_INLINE std::vector<std::pair<FaceUse, int>> sources(
      EdgeId edge_id) const {
    std::vector<std::pair<FaceUse, int>> result;
    const auto positive = positive_sources_.find(edge_id);
    if (positive != positive_sources_.end()) {
      for (const FaceUse& use : positive->second) {
        result.emplace_back(use, 1);
      }
    }
    const auto negative = negative_sources_.find(edge_id);
    if (negative != negative_sources_.end()) {
      for (const FaceUse& use : negative->second) {
        result.emplace_back(use, -1);
      }
    }
    return result;
  }

  ROCKBLOCKS_INLINE std::optional<FaceUse> unmatched_source(
      EdgeId edge_id) const {
    const auto balance = balance_.find(edge_id);
    if (balance == balance_.end()) {
      return std::nullopt;
    }
    const auto& source =
        balance->second > 0 ? positive_sources_.find(edge_id)
                           : negative_sources_.find(edge_id);
    const auto& other =
        balance->second > 0 ? positive_sources_ : negative_sources_;
    if (source == other.end() || source->second.empty()) {
      return std::nullopt;
    }
    return source->second.back();
  }

 private:
  [[maybe_unused]] const EdgeNetwork& network_;
  bool allow_multi_pair_;
  std::map<EdgeId, const DirectedEdge*> edges_;
  std::set<block_tracing_detail::UseKey> used_face_uses_;
  std::map<EdgeId, std::vector<FaceUse>> positive_sources_;
  std::map<EdgeId, std::vector<FaceUse>> negative_sources_;
  std::map<EdgeId, int> balance_;
};

class BlockTracer {
 public:
  BlockTracer() = default;

  explicit BlockTracer(
      GeometryBackend backend,
      std::size_t maximum_trace_steps = 100000)
      : backend_(std::move(backend)),
        maximum_trace_steps_(maximum_trace_steps) {}

  ROCKBLOCKS_INLINE OperationResult<std::vector<Shell>> trace_shells(
      const FaceCleanupResult& cleanup,
      const WorkingModel& working) const;

 private:
  ROCKBLOCKS_INLINE OperationResult<FaceUse> candidate_result(
      const FaceUse& source,
      EdgeId desired_edge_id,
      const std::vector<FaceUse>& candidates,
      const block_tracing_detail::ArrangementLookup& lookup,
      double angle_tolerance,
      bool allow_multi_surface_edges) const;

  ROCKBLOCKS_INLINE std::vector<std::vector<FaceUse>>
  split_pinched_shell_uses(
      const std::vector<FaceUse>& cleaned_uses,
      const block_tracing_detail::ArrangementLookup& lookup,
      double angle_tolerance) const;

  GeometryBackend backend_;
  std::size_t maximum_trace_steps_ = 100000;
};

ROCKBLOCKS_INLINE OperationResult<FaceUse> BlockTracer::candidate_result(
    const FaceUse& source,
    EdgeId desired_edge_id,
    const std::vector<FaceUse>& candidates,
    const block_tracing_detail::ArrangementLookup& lookup,
    double angle_tolerance,
    bool allow_multi_surface_edges) const {
  if (candidates.empty()) {
    return OperationResult<FaceUse>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "BLOCK_TRACE_STALLED",
            "reconstruction.block_tracing",
            "No valid next face candidate",
            Severity::Error)});
  }
  const std::optional<Vec3> source_normal =
      block_tracing_detail::oriented_normal(source, lookup);
  if (!source_normal.has_value()) {
    return OperationResult<FaceUse>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "FACE_TRACE_FAILED",
            "reconstruction.block_tracing",
            "Source face has no valid oriented normal",
            Severity::Error)});
  }
  std::vector<std::tuple<double, FaceUse, Vec3>> angles;
  for (const FaceUse& candidate : candidates) {
    const std::optional<Vec3> candidate_normal =
        block_tracing_detail::oriented_normal(candidate, lookup);
    const std::optional<double> angle =
        block_tracing_detail::candidate_angle(
            source,
            candidate,
            desired_edge_id,
            lookup);
    if (!candidate_normal.has_value() || !angle.has_value()) {
      return OperationResult<FaceUse>::fail(
          OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              "reconstruction.block_tracing",
              "Candidate face angle could not be determined")});
    }
    const bool zero_angle =
        *angle < angle_tolerance ||
        2.0 * 3.1415926535897932384626433832795 - *angle <
            angle_tolerance;
    if (zero_angle) {
      if (block_tracing_detail::same_support_plane(
              source,
              *source_normal,
              candidate,
              *candidate_normal,
              lookup)) {
        if (allow_multi_surface_edges) {
          std::vector<std::pair<
              block_tracing_detail::SequenceKey,
              FaceUse>>
              unique;
          std::map<
              block_tracing_detail::SequenceKey,
              std::size_t>
              counts;
          for (const FaceUse& other : candidates) {
            const auto key =
                block_tracing_detail::face_use_key(
                    other,
                    lookup,
                    1.0e-10,
                    true);
            ++counts[std::get<0>(key)];
            unique.emplace_back(std::get<0>(key), other);
          }
          std::erase_if(
              unique,
              [&](const auto& item) {
                return counts[item.first] != 1;
              });
          if (!unique.empty()) {
            std::sort(
                unique.begin(),
                unique.end(),
                [](const auto& first, const auto& second) {
                  return first.first < second.first;
                });
            return OperationResult<FaceUse>::ok(
                unique.front().second);
          }
        }
        return OperationResult<FaceUse>::fail(
            OperationStatus::Unsupported,
            {geometry_detail::diagnostic(
                "UNSUPPORTED_COPLANAR_OVERLAP",
                "reconstruction.block_tracing",
                "Coplanar zero-angle candidate is unsupported in P0")});
      }
      return OperationResult<FaceUse>::fail(
          OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              "reconstruction.block_tracing",
              "Candidate wedge angle is numerically uncertain")});
    }
    angles.emplace_back(*angle, candidate, *candidate_normal);
  }
  std::sort(
      angles.begin(),
      angles.end(),
      [](const auto& first, const auto& second) {
        return std::tie(
                   std::get<0>(first),
                   std::get<1>(first).face_id,
                   std::get<1>(first).orientation) <
               std::tie(
                   std::get<0>(second),
                   std::get<1>(second).face_id,
                   std::get<1>(second).orientation);
      });
  std::vector<std::tuple<double, FaceUse, Vec3>> tied;
  for (const auto& item : angles) {
    if (std::get<0>(item) -
            std::get<0>(angles.front()) <
        angle_tolerance) {
      tied.push_back(item);
    }
  }
  if (tied.size() > 1) {
    std::vector<std::pair<FaceUse, Vec3>> representatives;
    for (const auto& [angle, candidate, normal] : tied) {
      static_cast<void>(angle);
      const bool duplicate = std::any_of(
          representatives.begin(),
          representatives.end(),
          [&](const auto& representative) {
            return block_tracing_detail::same_support_plane(
                candidate,
                normal,
                representative.first,
                representative.second,
                lookup);
          });
      if (!duplicate) {
        representatives.emplace_back(candidate, normal);
      }
    }
    if (allow_multi_surface_edges) {
      std::vector<
          std::tuple<
              double,
              block_tracing_detail::SequenceKey,
              FaceUse>>
          keyed;
      for (const auto& [angle, candidate, normal] : tied) {
        static_cast<void>(normal);
        keyed.emplace_back(
            angle,
            std::get<0>(
                block_tracing_detail::face_use_key(
                    candidate,
                    lookup,
                    1.0e-10,
                    true)),
            candidate);
      }
      bool all_unique = true;
      for (std::size_t first = 0; first < keyed.size(); ++first) {
        for (std::size_t second = first + 1;
             second < keyed.size();
             ++second) {
          if (std::get<1>(keyed[first]) ==
              std::get<1>(keyed[second])) {
            all_unique = false;
          }
        }
      }
      if (all_unique) {
        return OperationResult<FaceUse>::ok(
            std::get<2>(keyed.front()));
      }
    }
    if (representatives.size() < tied.size() ||
        std::get<0>(angles.front()) ==
            std::get<0>(angles.at(1))) {
      return OperationResult<FaceUse>::fail(
          OperationStatus::Unsupported,
          {geometry_detail::diagnostic(
              "UNSUPPORTED_MULTI_SURFACE_EVENT",
              "reconstruction.block_tracing",
              "Structurally tied next-face candidates are unsupported in P0")});
    }
    return OperationResult<FaceUse>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "reconstruction.block_tracing",
            "Next-face rotation-angle tie is numerically uncertain")});
  }

  std::vector<std::pair<FaceUse, Vec3>> noncoplanar;
  for (const auto& [angle, candidate, normal] : angles) {
    static_cast<void>(angle);
    if (block_tracing_detail::same_support_plane(
            source,
            *source_normal,
            candidate,
            normal,
            lookup)) {
      continue;
    }
    const bool duplicate = std::any_of(
        noncoplanar.begin(),
        noncoplanar.end(),
        [&](const auto& representative) {
          return block_tracing_detail::same_support_plane(
              candidate,
              normal,
              representative.first,
              representative.second,
              lookup);
        });
    if (!duplicate) {
      noncoplanar.emplace_back(candidate, normal);
    }
  }
  if (!allow_multi_surface_edges && noncoplanar.size() > 1) {
    return OperationResult<FaceUse>::fail(
        OperationStatus::Unsupported,
        {geometry_detail::diagnostic(
            "UNSUPPORTED_MULTI_SURFACE_EVENT",
            "reconstruction.block_tracing",
            "P0 base edge is shared by multiple noncoplanar candidate planes")});
  }
  return OperationResult<FaceUse>::ok(
      std::get<1>(angles.front()));
}

ROCKBLOCKS_INLINE std::vector<std::vector<FaceUse>>
BlockTracer::split_pinched_shell_uses(
    const std::vector<FaceUse>& cleaned_uses,
    const block_tracing_detail::ArrangementLookup& lookup,
    double angle_tolerance) const {
  std::map<EdgeId, std::vector<std::pair<FaceUse, int>>>
      uses_by_base_edge;
  for (const FaceUse& use : cleaned_uses) {
    const auto face = lookup.faces.find(use.face_id);
    if (face == lookup.faces.end()) {
      continue;
    }
    for (EdgeId edge_id : face->second->outer_loop.edge_ids) {
      const auto edge = lookup.edges.find(edge_id);
      if (edge == lookup.edges.end()) {
        continue;
      }
      const EdgeId base =
          std::min(edge_id, edge->second->reverse_edge_id);
      const int sign =
          edge_id == base ? use.orientation : -use.orientation;
      uses_by_base_edge[base].emplace_back(use, sign);
    }
  }
  std::map<block_tracing_detail::UseKey,
           block_tracing_detail::UseKey>
      parent;
  for (const FaceUse& use : cleaned_uses) {
    parent.emplace(
        block_tracing_detail::use_key(use),
        block_tracing_detail::use_key(use));
  }
  const std::function<block_tracing_detail::UseKey(
      block_tracing_detail::UseKey)>
      find = [&](block_tracing_detail::UseKey key) {
        block_tracing_detail::UseKey root = key;
        while (parent.at(root) != root) {
          root = parent.at(root);
        }
        while (parent.at(key) != root) {
          const block_tracing_detail::UseKey next =
              parent.at(key);
          parent[key] = root;
          key = next;
        }
        return root;
      };
  const auto unite =
      [&](block_tracing_detail::UseKey first,
          block_tracing_detail::UseKey second) {
        const auto first_root = find(first);
        const auto second_root = find(second);
        if (first_root != second_root) {
          parent[second_root] = first_root;
        }
      };

  std::vector<std::tuple<EdgeId, std::vector<FaceUse>, std::vector<FaceUse>>>
      pinch_edges;
  for (const auto& [base, entries] : uses_by_base_edge) {
    std::vector<FaceUse> positives;
    std::vector<FaceUse> negatives;
    for (const auto& [use, sign] : entries) {
      (sign > 0 ? positives : negatives).push_back(use);
    }
    if (positives.size() <= 1 && negatives.size() <= 1) {
      for (const FaceUse& positive : positives) {
        for (const FaceUse& negative : negatives) {
          unite(
              block_tracing_detail::use_key(positive),
              block_tracing_detail::use_key(negative));
        }
      }
    } else {
      pinch_edges.emplace_back(
          base,
          std::move(positives),
          std::move(negatives));
    }
  }

  constexpr double two_pi =
      2.0 * 3.1415926535897932384626433832795;
  for (const auto& [base, positives, negatives] : pinch_edges) {
    const EdgeId desired =
        lookup.edges.at(base)->reverse_edge_id;
    std::vector<std::tuple<double, FaceUse, FaceUse>> pairs;
    for (const FaceUse& positive : positives) {
      for (const FaceUse& negative : negatives) {
        if (positive.face_id == negative.face_id) {
          continue;
        }
        const std::optional<double> angle =
            block_tracing_detail::candidate_angle(
                positive,
                negative,
                desired,
                lookup);
        if (angle.has_value() &&
            *angle > angle_tolerance &&
            two_pi - *angle > angle_tolerance) {
          pairs.emplace_back(*angle, positive, negative);
        }
      }
    }
    std::sort(
        pairs.begin(),
        pairs.end(),
        [&](const auto& first, const auto& second) {
          const int first_same =
              find(block_tracing_detail::use_key(
                  std::get<1>(first))) ==
                      find(block_tracing_detail::use_key(
                          std::get<2>(first)))
                  ? 0
                  : 1;
          const int second_same =
              find(block_tracing_detail::use_key(
                  std::get<1>(second))) ==
                      find(block_tracing_detail::use_key(
                          std::get<2>(second)))
                  ? 0
                  : 1;
          return std::tie(
                     first_same,
                     std::get<0>(first),
                     std::get<1>(first).face_id,
                     std::get<1>(first).orientation,
                     std::get<2>(first).face_id,
                     std::get<2>(first).orientation) <
                 std::tie(
                     second_same,
                     std::get<0>(second),
                     std::get<1>(second).face_id,
                     std::get<1>(second).orientation,
                     std::get<2>(second).face_id,
                     std::get<2>(second).orientation);
        });
    std::set<block_tracing_detail::UseKey> matched_positive;
    std::set<block_tracing_detail::UseKey> matched_negative;
    for (const auto& [angle, positive, negative] : pairs) {
      static_cast<void>(angle);
      const auto positive_key =
          block_tracing_detail::use_key(positive);
      const auto negative_key =
          block_tracing_detail::use_key(negative);
      if (matched_positive.contains(positive_key) ||
          matched_negative.contains(negative_key)) {
        continue;
      }
      matched_positive.insert(positive_key);
      matched_negative.insert(negative_key);
      unite(positive_key, negative_key);
    }
    for (const FaceUse& positive : positives) {
      const auto key = block_tracing_detail::use_key(positive);
      if (!matched_positive.contains(key) && !negatives.empty()) {
        unite(
            key,
            block_tracing_detail::use_key(negatives.front()));
      }
    }
    for (const FaceUse& negative : negatives) {
      const auto key = block_tracing_detail::use_key(negative);
      if (!matched_negative.contains(key) && !positives.empty()) {
        unite(
            block_tracing_detail::use_key(positives.front()),
            key);
      }
    }
  }

  std::map<block_tracing_detail::UseKey, std::vector<FaceUse>>
      components;
  for (const FaceUse& use : cleaned_uses) {
    components[find(block_tracing_detail::use_key(use))].push_back(use);
  }
  std::vector<std::vector<FaceUse>> result;
  std::vector<
      std::pair<block_tracing_detail::UseKey, std::vector<FaceUse>>>
      ordered(components.begin(), components.end());
  std::sort(
      ordered.begin(),
      ordered.end(),
      [](const auto& first, const auto& second) {
        return first.first < second.first;
      });
  for (auto& [key, uses] : ordered) {
    static_cast<void>(key);
    result.push_back(std::move(uses));
  }
  return result;
}

ROCKBLOCKS_INLINE OperationResult<std::vector<Shell>>
BlockTracer::trace_shells(
    const FaceCleanupResult& cleanup,
    const WorkingModel& working) const {
  if (cleanup.arrangement.model_revision !=
      working.model_revision) {
    return OperationResult<std::vector<Shell>>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "REVISION_MISMATCH",
            "reconstruction.block_tracing",
            "Face arrangement revision differs from working model",
            Severity::Error)});
  }
  const block_tracing_detail::ArrangementLookup lookup(
      cleanup.arrangement);
  std::set<FaceId> active_ids(
      cleanup.active_face_ids.begin(),
      cleanup.active_face_ids.end());
  std::vector<const FacePatch*> active_faces;
  for (const FacePatch& face : cleanup.arrangement.faces) {
    if (active_ids.contains(face.face_id)) {
      active_faces.push_back(&face);
    }
  }

  std::map<SurfaceId, const CuttingSurface*> surfaces;
  std::set<SurfaceId> exterior_surfaces;
  for (const CuttingSurface& surface : working.surfaces) {
    surfaces.emplace(surface.surface_id, &surface);
    if (surface.boundary_roles.contains(
            BoundaryRole::OriginalExterior)) {
      exterior_surfaces.insert(surface.surface_id);
    }
  }
  if (!exterior_surfaces.empty()) {
    std::vector<Vec3> exterior_points;
    for (const FacePatch* face : active_faces) {
      const bool exterior = std::any_of(
          face->support_surface_ids.begin(),
          face->support_surface_ids.end(),
          [&](SurfaceId surface_id) {
            return exterior_surfaces.contains(surface_id);
          });
      if (!exterior) {
        continue;
      }
      for (EdgeId edge_id : face->outer_loop.edge_ids) {
        const auto edge = lookup.edges.find(edge_id);
        if (edge != lookup.edges.end()) {
          const auto vertex =
              lookup.vertices.find(
                  edge->second->start_vertex_id);
          if (vertex != lookup.vertices.end()) {
            exterior_points.push_back(vertex->second);
          }
        }
      }
    }
    if (!exterior_points.empty()) {
      const AABB3 bounds =
          AABB3::from_points(exterior_points);
      const Vec3 minimum = bounds.min_xyz - Vec3::Constant(1.0e-5);
      const Vec3 maximum = bounds.max_xyz + Vec3::Constant(1.0e-5);
      std::vector<const FacePatch*> kept;
      for (const FacePatch* face : active_faces) {
        const bool exterior = std::any_of(
            face->support_surface_ids.begin(),
            face->support_surface_ids.end(),
            [&](SurfaceId surface_id) {
              return exterior_surfaces.contains(surface_id);
            });
        if (exterior) {
          kept.push_back(face);
          continue;
        }
        std::vector<Vec3> points;
        for (EdgeId edge_id : face->outer_loop.edge_ids) {
          const auto edge = lookup.edges.find(edge_id);
          if (edge == lookup.edges.end()) {
            continue;
          }
          const auto vertex =
              lookup.vertices.find(
                  edge->second->start_vertex_id);
          if (vertex != lookup.vertices.end()) {
            points.push_back(vertex->second);
          }
        }
        if (points.empty()) {
          kept.push_back(face);
          continue;
        }
        Vec3 centroid = Vec3::Zero();
        for (const Vec3& point : points) {
          centroid += point;
        }
        centroid /=
            static_cast<double>(points.size());
        if ((centroid.array() >= minimum.array()).all() &&
            (centroid.array() <= maximum.array()).all()) {
          kept.push_back(face);
        }
      }
      if (!kept.empty()) {
        active_faces = std::move(kept);
      }
    }
  }
  if (active_faces.empty()) {
    return OperationResult<std::vector<Shell>>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "FACE_TRACE_FAILED",
            "reconstruction.block_tracing",
            "No active faces are available for shell tracing",
            Severity::Error)});
  }

  const bool allow_multi_pair =
      backend_.capabilities().multi_surface_edges ||
      backend_.capabilities().concave_polygons ||
      backend_.capabilities().multiple_shells;
  const bool allow_multi_edges =
      backend_.capabilities().multi_surface_edges;
  std::optional<Vec3> solid_center;
  if (allow_multi_pair && !exterior_surfaces.empty()) {
    std::vector<Vec3> points;
    for (const FacePatch* face : active_faces) {
      if (!std::any_of(
              face->support_surface_ids.begin(),
              face->support_surface_ids.end(),
              [&](SurfaceId id) {
                return exterior_surfaces.contains(id);
              })) {
        continue;
      }
      for (EdgeId edge_id : face->outer_loop.edge_ids) {
        const auto edge = lookup.edges.find(edge_id);
        if (edge != lookup.edges.end()) {
          points.push_back(
              lookup.vertices.at(
                  edge->second->start_vertex_id));
        }
      }
    }
    if (!points.empty()) {
      Vec3 center = Vec3::Zero();
      for (const Vec3& point : points) {
        center += point;
      }
      center /= static_cast<double>(points.size());
      solid_center = center;
    }
  }

  std::map<block_tracing_detail::UseKey, FaceUse> remaining;
  FaceUseId use_index = 0;
  for (const FacePatch* face : active_faces) {
    const bool is_exterior = std::any_of(
        face->support_surface_ids.begin(),
        face->support_surface_ids.end(),
        [&](SurfaceId id) {
          return exterior_surfaces.contains(id);
        });
    std::optional<Vec3> first_point;
    if (solid_center.has_value() &&
        is_exterior &&
        !face->outer_loop.edge_ids.empty()) {
      const auto edge =
          lookup.edges.find(
              face->outer_loop.edge_ids.front());
      if (edge != lookup.edges.end()) {
        first_point =
            lookup.vertices.at(
                edge->second->start_vertex_id);
      }
    }
    for (int orientation : {-1, 1}) {
      FaceUse use(
          use_index,
          face->face_id,
          orientation);
      if (first_point.has_value()) {
        const std::optional<Vec3> normal =
            block_tracing_detail::oriented_normal(
                use,
                lookup);
        if (normal.has_value() &&
            (*first_point - *solid_center).dot(*normal) <
                0.0) {
          continue;
        }
      }
      ++use_index;
      remaining.emplace(
          block_tracing_detail::use_key(use),
          use);
    }
  }

  std::map<EdgeId, std::vector<FaceUse>> candidates_by_edge;
  for (const auto& [key, use] : remaining) {
    static_cast<void>(key);
    for (EdgeId edge_id :
         block_tracing_detail::oriented_edge_ids(
             use,
             lookup)) {
      candidates_by_edge[edge_id].push_back(use);
    }
  }
  const double grid_size =
      backend_.tolerances().position_residual_m;
  const double angle_tolerance =
      backend_.tolerances().angle_rad;
  const bool quantized =
      block_tracing_detail::use_quantized_keys(
          cleanup.arrangement,
          grid_size);
  std::vector<Shell> shells;
  std::size_t output_face_use_id = 0;

  // Precompute and sort all face-use geometry keys once (O(F log F) instead of O(shells * F log F)).
  using FaceUseGeometryKey = std::tuple<
      block_tracing_detail::SequenceKey,
      int,
      block_tracing_detail::CoordinateKey>;
  std::vector<std::pair<FaceUseGeometryKey, FaceUse>> sorted_keyed;
  sorted_keyed.reserve(remaining.size());
  for (const auto& [key, use] : remaining) {
    static_cast<void>(key);
    const FaceUseGeometryKey geometry =
        block_tracing_detail::face_use_key(
            use,
            lookup,
            grid_size,
            quantized);
    if (std::get<0>(geometry).index() > 1) {
      return OperationResult<std::vector<Shell>>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INVALID_EDGE_INCIDENCE",
              "reconstruction.block_tracing",
              "Face use has degenerate key or repeated vertex",
              Severity::Error)});
    }
    sorted_keyed.emplace_back(geometry, use);
  }
  std::sort(sorted_keyed.begin(), sorted_keyed.end(),
            [](const auto& first, const auto& second) {
              return first.first < second.first;
            });

  // Construct EdgeCancellationBucket once outside the shell loop (O(E) instead of O(shells * E)).
  EdgeCancellationBucket bucket(
      cleanup.arrangement.network,
      allow_multi_pair);

  std::size_t seed_cursor = 0;
  while (!remaining.empty()) {
    while (seed_cursor < sorted_keyed.size() &&
           !remaining.contains(
               block_tracing_detail::use_key(sorted_keyed[seed_cursor].second))) {
      ++seed_cursor;
    }
    if (seed_cursor >= sorted_keyed.size()) {
      break;
    }
    const auto& minimum = sorted_keyed[seed_cursor].first;
    std::vector<FaceUse> minimum_uses;
    for (std::size_t k = seed_cursor;
         k < sorted_keyed.size() && sorted_keyed[k].first == minimum;
         ++k) {
      if (remaining.contains(
              block_tracing_detail::use_key(sorted_keyed[k].second))) {
        minimum_uses.push_back(sorted_keyed[k].second);
      }
    }
    if (minimum_uses.size() != 1) {
      std::set<std::vector<SourceId>> sources;
      for (const FaceUse& use : minimum_uses) {
        std::vector<SourceId> values =
            lookup.faces.at(use.face_id)->source.source_ids;
        std::sort(values.begin(), values.end());
        sources.insert(values);
      }
      return OperationResult<std::vector<Shell>>::fail(
          sources.size() > 1
              ? OperationStatus::Unsupported
              : OperationStatus::Failed,
          {geometry_detail::diagnostic(
              sources.size() > 1
                  ? "UNSUPPORTED_MULTI_SURFACE_EVENT"
                  : "INVALID_EDGE_INCIDENCE",
              "reconstruction.block_tracing",
              sources.size() > 1
                  ? "Complete FaceUse geometric tie has multiple sources"
                  : "Complete FaceUse geometric tie indicates an internal duplicate",
              sources.size() > 1
                  ? Severity::Warning
                  : Severity::Error)});
    }
    FaceUse current = minimum_uses.front();
    bucket.reset();
    std::vector<FaceUse> shell_uses;
    std::set<block_tracing_detail::UseKey> used;
    std::set<FaceId> used_face_ids;
    std::map<block_tracing_detail::UseKey, EdgeId>
        entry_edge_by_use;
    for (std::size_t step = 1;; ++step) {
      if (step > maximum_trace_steps_) {
        return OperationResult<std::vector<Shell>>::fail(
            OperationStatus::ResourceLimit,
            {geometry_detail::diagnostic(
                "BLOCK_TRACE_STALLED",
                "reconstruction.block_tracing",
                "Shell tracing exceeded maximum_trace_steps",
                Severity::Error)});
      }
      const auto current_key =
          block_tracing_detail::use_key(current);
      used.insert(current_key);
      used_face_ids.insert(current.face_id);
      shell_uses.push_back(current);
      const auto face_ptr_it = lookup.faces.find(current.face_id);
      if (face_ptr_it == lookup.faces.end()) {
        return OperationResult<std::vector<Shell>>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INVALID_EDGE_INCIDENCE",
                "reconstruction.edge_cancellation",
                "Face use references an unknown face",
                Severity::Error)});
      }
      const auto added =
          bucket.add_face_use(
              current,
              *face_ptr_it->second);
      if (!added.succeeded()) {
        return OperationResult<std::vector<Shell>>::fail(
            added.status,
            added.diagnostics);
      }
      if (bucket.is_empty()) {
        break;
      }

      const std::map<EdgeId, int> unmatched =
          bucket.unmatched_uses();
      std::map<EdgeId,
               std::tuple<EdgeId, FaceUse,
                          std::vector<FaceUse>,
                          OperationResult<FaceUse>>>
          options;
      for (const auto& [base, balance] : unmatched) {
        if (!allow_multi_pair && std::abs(balance) != 1) {
          return OperationResult<std::vector<Shell>>::fail(
              OperationStatus::Unsupported,
              {geometry_detail::diagnostic(
                  "UNSUPPORTED_MULTI_SURFACE_EVENT",
                  "reconstruction.block_tracing",
                  "P0 edge use multiplicity is not one")});
        }
        const DirectedEdge& current_edge =
            *lookup.edges.at(base);
        const EdgeId desired =
            balance > 0 ? current_edge.reverse_edge_id : base;
        FaceUse source = bucket.unmatched_source(base)
                             .value_or(current);
        std::vector<FaceUse> candidates;
        for (const FaceUse& candidate :
             candidates_by_edge[desired]) {
          const auto candidate_key =
              block_tracing_detail::use_key(candidate);
          if (!remaining.contains(candidate_key) ||
              used.contains(candidate_key) ||
              (!allow_multi_pair &&
               used_face_ids.contains(candidate.face_id)) ||
              candidate_key ==
                  block_tracing_detail::UseKey{
                      current.face_id,
                      -current.orientation} ||
              candidate_key ==
                  block_tracing_detail::UseKey{
                      source.face_id,
                      -source.orientation}) {
            continue;
          }
          candidates.push_back(candidate);
        }
        if (allow_multi_pair && candidates.empty()) {
          const std::set<block_tracing_detail::UseKey>
              reverse_uses{
                  {current.face_id, -current.orientation},
                  {source.face_id, -source.orientation}};
          for (const FaceUse& candidate :
               candidates_by_edge[desired]) {
            const auto key =
                block_tracing_detail::use_key(candidate);
            if (remaining.contains(key) &&
                !used.contains(key) &&
                reverse_uses.contains(key)) {
              candidates.push_back(candidate);
            }
          }
        }
        if (candidates.empty()) {
          return OperationResult<std::vector<Shell>>::fail(
              OperationStatus::Failed,
              {geometry_detail::diagnostic(
                  "BLOCK_TRACE_STALLED",
                  "reconstruction.block_tracing",
                  "No next face can cancel an unmatched edge",
                  Severity::Error)});
        }
        options.emplace(
            base,
            std::tuple{
                desired,
                source,
                candidates,
                candidate_result(
                    source,
                    desired,
                    candidates,
                    lookup,
                    angle_tolerance,
                    allow_multi_edges)});
      }

      std::vector<EdgeId> ordered_edges;
      std::vector<FaceUse> frontier{current};
      for (const FaceUse& use : shell_uses) {
        if (use.face_id != current.face_id ||
            use.orientation != current.orientation) {
          frontier.push_back(use);
        }
      }
      std::set<EdgeId> unmatched_edges;
      for (const auto& [base, balance] : unmatched) {
        static_cast<void>(balance);
        unmatched_edges.insert(base);
      }
      for (const FaceUse& use : frontier) {
        std::vector<EdgeId> oriented =
            block_tracing_detail::oriented_edge_ids(
                use,
                lookup);
        const auto entry =
            entry_edge_by_use.find(
                block_tracing_detail::use_key(use));
        if (entry != entry_edge_by_use.end()) {
          const auto position = std::find(
              oriented.begin(),
              oriented.end(),
              entry->second);
          if (position != oriented.end()) {
            const std::size_t offset =
                static_cast<std::size_t>(
                    std::distance(
                        oriented.begin(),
                        position)) +
                1;
            std::rotate(
                oriented.begin(),
                oriented.begin() +
                    static_cast<std::ptrdiff_t>(offset),
                oriented.end());
          }
        } else {
          std::vector<Vec3> points =
              block_tracing_detail::oriented_points(
                  use,
                  lookup);
          if (points.size() != oriented.size() ||
              points.empty()) {
            return OperationResult<std::vector<Shell>>::fail(
                OperationStatus::Failed,
                {geometry_detail::diagnostic(
                    "INVALID_EDGE_INCIDENCE",
                    "reconstruction.block_tracing",
                    "Face loop edges and points are inconsistent",
                    Severity::Error)});
          }
          std::vector<block_tracing_detail::CoordinateKey>
              point_keys;
          for (const Vec3& point : points) {
            point_keys.push_back(
                block_tracing_detail::coordinate_key(
                    point,
                    grid_size,
                    quantized));
          }
          const auto minimum_point =
              std::min_element(
                  point_keys.begin(),
                  point_keys.end());
          const std::size_t offset = static_cast<std::size_t>(
              std::distance(
                  point_keys.begin(),
                  minimum_point));
          std::rotate(
              oriented.begin(),
              oriented.begin() +
                  static_cast<std::ptrdiff_t>(offset),
              oriented.end());
        }
        for (EdgeId edge_id : oriented) {
          const std::optional<EdgeId> base =
              bucket.base_edge_id(edge_id);
          if (!base.has_value()) {
            return OperationResult<std::vector<Shell>>::fail(
                OperationStatus::Failed,
                {geometry_detail::diagnostic(
                    "INVALID_EDGE_INCIDENCE",
                    "reconstruction.block_tracing",
                    "Face references an unknown edge",
                    Severity::Error)});
          }
          if (unmatched_edges.contains(*base) &&
              options.contains(*base) &&
              std::find(
                  ordered_edges.begin(),
                  ordered_edges.end(),
                  *base) == ordered_edges.end()) {
            ordered_edges.push_back(*base);
          }
        }
      }
      std::vector<
          std::pair<
              std::pair<
                  block_tracing_detail::CoordinateKey,
                  block_tracing_detail::CoordinateKey>,
              EdgeId>>
          remaining_unmatched;
      for (const auto& [base, option] : options) {
        static_cast<void>(option);
        if (std::find(
                ordered_edges.begin(),
                ordered_edges.end(),
                base) == ordered_edges.end()) {
          const DirectedEdge& edge =
              *lookup.edges.at(base);
          auto start_key =
              block_tracing_detail::coordinate_key(
                  lookup.vertices.at(edge.start_vertex_id),
                  grid_size,
                  quantized);
          auto end_key =
              block_tracing_detail::coordinate_key(
                  lookup.vertices.at(edge.end_vertex_id),
                  grid_size,
                  quantized);
          if (end_key < start_key) {
            std::swap(start_key, end_key);
          }
          remaining_unmatched.emplace_back(
              std::pair{start_key, end_key},
              base);
        }
      }
      std::sort(
          remaining_unmatched.begin(),
          remaining_unmatched.end());
      for (const auto& [key, base] : remaining_unmatched) {
        static_cast<void>(key);
        ordered_edges.push_back(base);
      }
      for (EdgeId edge_id : ordered_edges) {
        const auto& result = std::get<3>(options.at(edge_id));
        if (!result.succeeded()) {
          return OperationResult<std::vector<Shell>>::fail(
              result.status,
              result.diagnostics);
        }
      }
      EdgeId selected_edge = ordered_edges.front();
      for (EdgeId edge_id : ordered_edges) {
        if (std::get<2>(options.at(edge_id)).size() == 1) {
          selected_edge = edge_id;
          break;
        }
      }
      const EdgeId desired =
          std::get<0>(options.at(selected_edge));
      FaceUse next = *std::get<3>(
          options.at(selected_edge)).value;
      entry_edge_by_use[
          block_tracing_detail::use_key(next)] = desired;
      current = next;
    }

    for (const FaceUse& use : shell_uses) {
      remaining.erase(
          block_tracing_detail::use_key(use));
    }
    auto components =
        allow_multi_pair
            ? split_pinched_shell_uses(
                  shell_uses,
                  lookup,
                  angle_tolerance)
            : std::vector<std::vector<FaceUse>>{shell_uses};
    for (std::vector<FaceUse>& component : components) {
      std::map<FaceId, std::set<int>> orientations;
      for (const FaceUse& use : component) {
        orientations[use.face_id].insert(use.orientation);
      }
      std::set<FaceId> slit_faces;
      for (const auto& [face_id, values] : orientations) {
        if (values.contains(-1) && values.contains(1)) {
          slit_faces.insert(face_id);
        }
      }
      std::erase_if(
          component,
          [&](const FaceUse& use) {
            return slit_faces.contains(use.face_id);
          });
      if (component.empty()) {
        continue;
      }
      std::vector<FaceUse> output_uses;
      output_uses.reserve(component.size());
      for (FaceUse use : component) {
        output_uses.emplace_back(
            static_cast<FaceUseId>(output_face_use_id++),
            use.face_id,
            use.orientation);
      }
      shells.emplace_back(
          static_cast<ShellId>(shells.size()),
          std::move(output_uses));
    }
  }
  return OperationResult<std::vector<Shell>>::ok(
      std::move(shells));
}

}  // namespace rockblocks
