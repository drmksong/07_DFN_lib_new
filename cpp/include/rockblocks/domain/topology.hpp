#pragma once

#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/ids.hpp>
#include <rockblocks/core/math.hpp>
#include <rockblocks/domain/provenance.hpp>

namespace rockblocks {

struct Vertex {
  VertexId vertex_id;
  Vec3 xyz;
  std::vector<SurfaceId> incident_surface_ids;
  std::vector<TraceId> incident_trace_ids;
  std::optional<GeometryRef> geometry_ref;

  Vertex(
      VertexId id,
      Vec3 coordinates,
      std::vector<SurfaceId> surfaces,
      std::vector<TraceId> traces,
      std::optional<GeometryRef> geometry = std::nullopt)
      : vertex_id(id),
        xyz(std::move(coordinates)),
        incident_surface_ids(std::move(surfaces)),
        incident_trace_ids(std::move(traces)),
        geometry_ref(std::move(geometry)) {
    if (!is_finite(xyz)) {
      throw std::invalid_argument("Vertex coordinates must be finite");
    }
  }
};

struct VertexTable {
  std::vector<Vertex> vertices;
  std::string model_revision;

  VertexTable(std::vector<Vertex> table_vertices, std::string revision)
      : vertices(std::move(table_vertices)),
        model_revision(std::move(revision)) {}
};

struct DirectedEdge {
  EdgeId edge_id;
  VertexId start_vertex_id;
  VertexId end_vertex_id;
  EdgeId reverse_edge_id;
  std::vector<SurfaceId> incident_surface_ids;

  DirectedEdge(
      EdgeId id,
      VertexId start,
      VertexId end,
      EdgeId reverse,
      std::vector<SurfaceId> surfaces)
      : edge_id(id),
        start_vertex_id(start),
        end_vertex_id(end),
        reverse_edge_id(reverse),
        incident_surface_ids(std::move(surfaces)) {
    if (start_vertex_id == end_vertex_id) {
      throw std::invalid_argument(
          "DirectedEdge start and end vertices must differ");
    }
    if (edge_id == reverse_edge_id) {
      throw std::invalid_argument(
          "DirectedEdge reverse_edge_id must differ from edge_id");
    }
  }
};

struct EdgeLoop {
  std::vector<EdgeId> edge_ids;

  explicit EdgeLoop(std::vector<EdgeId> edges = {})
      : edge_ids(std::move(edges)) {}
};

struct FacePatch {
  FaceId face_id;
  std::vector<SurfaceId> support_surface_ids;
  EdgeLoop outer_loop;
  std::vector<EdgeLoop> inner_loops;
  SourceReference source;

  FacePatch(
      FaceId id,
      std::vector<SurfaceId> support_surfaces,
      EdgeLoop outer,
      std::vector<EdgeLoop> inner,
      SourceReference reference)
      : face_id(id),
        support_surface_ids(std::move(support_surfaces)),
        outer_loop(std::move(outer)),
        inner_loops(std::move(inner)),
        source(std::move(reference)) {}
};

struct FaceUse {
  FaceUseId face_use_id;
  FaceId face_id;
  int orientation;

  FaceUse(FaceUseId use_id, FaceId id, int face_orientation)
      : face_use_id(use_id),
        face_id(id),
        orientation(face_orientation) {
    if (orientation != -1 && orientation != 1) {
      throw std::invalid_argument("FaceUse.orientation must be -1 or 1");
    }
  }

  FaceUse(FaceUseId, FaceId, bool) = delete;
};

struct EdgeNetwork {
  VertexTable vertices;
  std::vector<DirectedEdge> edges;
  std::map<TraceId, std::vector<EdgeId>> trace_edge_ids;
  std::string model_revision;

  EdgeNetwork(
      VertexTable vertex_table,
      std::vector<DirectedEdge> network_edges,
      std::map<TraceId, std::vector<EdgeId>> trace_edges,
      std::string revision)
      : vertices(std::move(vertex_table)),
        edges(std::move(network_edges)),
        trace_edge_ids(std::move(trace_edges)),
        model_revision(std::move(revision)) {}
};

struct SurfaceEdgeView {
  EdgeNetwork network;
  std::map<SurfaceId, std::vector<EdgeId>> active_edge_ids_by_surface;
  std::map<SurfaceId, std::vector<EdgeId>> excluded_edge_ids_by_surface;

  SurfaceEdgeView(
      EdgeNetwork edge_network,
      std::map<SurfaceId, std::vector<EdgeId>> active_edges,
      std::map<SurfaceId, std::vector<EdgeId>> excluded_edges)
      : network(std::move(edge_network)),
        active_edge_ids_by_surface(std::move(active_edges)),
        excluded_edge_ids_by_surface(std::move(excluded_edges)) {}
};

struct FaceArrangement {
  EdgeNetwork network;
  std::vector<FacePatch> faces;
  std::string model_revision;

  FaceArrangement(
      EdgeNetwork edge_network,
      std::vector<FacePatch> face_patches,
      std::string revision)
      : network(std::move(edge_network)),
        faces(std::move(face_patches)),
        model_revision(std::move(revision)) {}
};

}  // namespace rockblocks
