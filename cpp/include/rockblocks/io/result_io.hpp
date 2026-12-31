#pragma once

#include <cstdint>
#include <filesystem>
#include <fstream>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include <nlohmann/json.hpp>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/enums.hpp>
#include <rockblocks/core/ids.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/diagnostics.hpp>
#include <rockblocks/domain/embedding.hpp>
#include <rockblocks/domain/excavation.hpp>
#include <rockblocks/domain/provenance.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/topology.hpp>
#include <rockblocks/io/npz.hpp>
#include <rockblocks/io/sha256.hpp>

namespace rockblocks::io {

inline constexpr const char* kBundleFormatName = "rockblocks-json-npz";
inline constexpr const char* kBundleFormatVersion = "p4.v1";

struct ExportManifest {
  std::string format_name;
  std::string format_version;
  std::string model_revision;
  std::vector<std::string> file_refs;
  std::vector<std::string> limitations;
};

struct ImportedResultBundle {
  ValidatedBlockSystem validated;
  std::optional<FractureEmbeddingResult> embedding;
  std::vector<BlockLineageEntry> lineage;
  nlohmann::json manifest;
};

namespace result_io_detail {

using Json = nlohmann::json;

template <typename T>
ROCKBLOCKS_INLINE OperationResult<T> failed(
    std::string stage,
    std::string code,
    std::string message) {
  return OperationResult<T>::fail(
      OperationStatus::Failed,
      {Diagnostic(
          std::move(code),
          Severity::Error,
          std::move(stage),
          std::move(message))});
}

ROCKBLOCKS_INLINE void write_json_file(
    const std::filesystem::path& path,
    const Json& payload) {
  const std::string encoded = payload.dump(2);
  std::ofstream out(path, std::ios::binary | std::ios::trunc);
  if (!out) {
    throw std::runtime_error("Cannot open JSON file for writing: " + path.string());
  }
  out.write(encoded.data(), static_cast<std::streamsize>(encoded.size()));
  if (!out) {
    throw std::runtime_error("Failed writing JSON file: " + path.string());
  }
}

ROCKBLOCKS_INLINE Json read_json_file(const std::filesystem::path& path) {
  std::ifstream in(path, std::ios::binary);
  if (!in) {
    throw std::runtime_error("Cannot open JSON file for reading: " + path.string());
  }
  Json payload;
  in >> payload;
  return payload;
}

ROCKBLOCKS_INLINE Json serialize_validated(
    const ValidatedBlockSystem& validated) {
  const CandidateBlockSystem& system = validated.candidate_system;
  const EdgeNetwork& network = system.arrangement.network;

  Json vertices_payload = Json::array();
  for (const Vertex& v : network.vertices.vertices) {
    Json item = {
        {"vertex_id", static_cast<std::int64_t>(v.vertex_id)},
        {"xyz", Json::array({v.xyz[0], v.xyz[1], v.xyz[2]})},
        {"incident_surface_ids", v.incident_surface_ids},
        {"incident_trace_ids", v.incident_trace_ids},
        {"geometry_ref",
         v.geometry_ref.has_value() ? Json(*v.geometry_ref) : Json(nullptr)},
    };
    vertices_payload.push_back(std::move(item));
  }

  Json edges_payload = Json::array();
  for (const DirectedEdge& e : network.edges) {
    edges_payload.push_back({
        {"edge_id", static_cast<std::int64_t>(e.edge_id)},
        {"start_vertex_id", static_cast<std::int64_t>(e.start_vertex_id)},
        {"end_vertex_id", static_cast<std::int64_t>(e.end_vertex_id)},
        {"reverse_edge_id", static_cast<std::int64_t>(e.reverse_edge_id)},
        {"incident_surface_ids", e.incident_surface_ids},
    });
  }

  Json trace_edges_payload = Json::array();
  for (const auto& [trace_id, edge_ids] : network.trace_edge_ids) {
    trace_edges_payload.push_back({
        {"trace_id", static_cast<std::int64_t>(trace_id)},
        {"edge_ids", edge_ids},
    });
  }

  Json faces_payload = Json::array();
  for (const FacePatch& face : system.arrangement.faces) {
    Json inner_loops = Json::array();
    for (const EdgeLoop& loop : face.inner_loops) {
      inner_loops.push_back(loop.edge_ids);
    }
    faces_payload.push_back({
        {"face_id", static_cast<std::int64_t>(face.face_id)},
        {"support_surface_ids", face.support_surface_ids},
        {"outer_loop_edge_ids", face.outer_loop.edge_ids},
        {"inner_loops", std::move(inner_loops)},
        {"source",
         {{"source_ids", face.source.source_ids},
          {"parent_object_refs", face.source.parent_object_refs}}},
    });
  }

  Json shells_payload = Json::array();
  for (const Shell& shell : system.shells) {
    Json face_uses = Json::array();
    for (const FaceUse& fu : shell.face_uses) {
      face_uses.push_back({
          {"face_use_id", static_cast<std::int64_t>(fu.face_use_id)},
          {"face_id", static_cast<std::int64_t>(fu.face_id)},
          {"orientation", fu.orientation},
      });
    }
    shells_payload.push_back({
        {"shell_id", static_cast<std::int64_t>(shell.shell_id)},
        {"face_uses", std::move(face_uses)},
    });
  }

  Json blocks_payload = Json::array();
  for (const BlockCandidate& block : system.blocks) {
    blocks_payload.push_back({
        {"block_id", static_cast<std::int64_t>(block.block_id)},
        {"outer_shell_id", static_cast<std::int64_t>(block.outer_shell_id)},
        {"cavity_shell_ids", block.cavity_shell_ids},
    });
  }

  Json interfaces_payload = Json::array();
  for (const SharedInterface& iface : validated.interfaces) {
    std::vector<std::string> role_strings;
    role_strings.reserve(iface.boundary_roles.size());
    for (BoundaryRole role : iface.boundary_roles) {
      role_strings.emplace_back(to_string(role));
    }
    std::sort(role_strings.begin(), role_strings.end());
    interfaces_payload.push_back({
        {"face_id", static_cast<std::int64_t>(iface.face_id)},
        {"side_a",
         {{"block_id",
           iface.side_a.block_id.has_value()
               ? Json(static_cast<std::int64_t>(*iface.side_a.block_id))
               : Json(nullptr)},
          {"exterior_region_ref",
           iface.side_a.exterior_region_ref.has_value()
               ? Json(*iface.side_a.exterior_region_ref)
               : Json(nullptr)}}},
        {"side_b",
         {{"block_id",
           iface.side_b.block_id.has_value()
               ? Json(static_cast<std::int64_t>(*iface.side_b.block_id))
               : Json(nullptr)},
          {"exterior_region_ref",
           iface.side_b.exterior_region_ref.has_value()
               ? Json(*iface.side_b.exterior_region_ref)
               : Json(nullptr)}}},
        {"boundary_roles", std::move(role_strings)},
        {"source_ids", iface.source_ids},
    });
  }

  return Json{
      {"format_name", kBundleFormatName},
      {"format_version", kBundleFormatVersion},
      {"model_revision", system.model_revision},
      {"candidate",
       {{"model_revision", system.model_revision},
        {"vertex_table_model_revision", network.vertices.model_revision},
        {"edge_network_model_revision", network.model_revision},
        {"face_arrangement_model_revision", system.arrangement.model_revision},
        {"vertices", std::move(vertices_payload)},
        {"edges", std::move(edges_payload)},
        {"trace_edges", std::move(trace_edges_payload)},
        {"faces", std::move(faces_payload)},
        {"shells", std::move(shells_payload)},
        {"blocks", std::move(blocks_payload)}}},
      {"interfaces", std::move(interfaces_payload)},
      {"verification",
       {{"report_ref", validated.verification_report_ref},
        {"profile_id", validated.verification_profile_id}}},
  };
}

ROCKBLOCKS_INLINE std::map<std::string, NpyArray> serialize_geometry_arrays(
    const ValidatedBlockSystem& validated) {
  const CandidateBlockSystem& system = validated.candidate_system;
  const EdgeNetwork& network = system.arrangement.network;
  const auto& vertices = network.vertices.vertices;

  std::vector<double> vertex_xyz;
  vertex_xyz.reserve(vertices.size() * 3);
  std::vector<std::int64_t> vertex_ids;
  vertex_ids.reserve(vertices.size());
  for (const Vertex& v : vertices) {
    vertex_xyz.push_back(v.xyz[0]);
    vertex_xyz.push_back(v.xyz[1]);
    vertex_xyz.push_back(v.xyz[2]);
    vertex_ids.push_back(v.vertex_id);
  }

  std::vector<std::int64_t> edge_ids;
  std::vector<std::int64_t> edge_start_ids;
  std::vector<std::int64_t> edge_end_ids;
  std::vector<std::int64_t> edge_reverse_ids;
  edge_ids.reserve(network.edges.size());
  edge_start_ids.reserve(network.edges.size());
  edge_end_ids.reserve(network.edges.size());
  edge_reverse_ids.reserve(network.edges.size());
  for (const DirectedEdge& e : network.edges) {
    edge_ids.push_back(e.edge_id);
    edge_start_ids.push_back(e.start_vertex_id);
    edge_end_ids.push_back(e.end_vertex_id);
    edge_reverse_ids.push_back(e.reverse_edge_id);
  }

  std::vector<std::int64_t> face_ids;
  std::vector<std::int64_t> outer_loop_edge_ids;
  std::vector<std::int64_t> outer_loop_offsets{0};
  face_ids.reserve(system.arrangement.faces.size());
  for (const FacePatch& face : system.arrangement.faces) {
    face_ids.push_back(face.face_id);
    for (EdgeId eid : face.outer_loop.edge_ids) {
      outer_loop_edge_ids.push_back(eid);
    }
    outer_loop_offsets.push_back(
        static_cast<std::int64_t>(outer_loop_edge_ids.size()));
  }

  std::vector<std::int64_t> shell_ids;
  std::vector<std::int64_t> shell_face_use_face_ids;
  std::vector<std::int64_t> shell_face_use_orientations;
  std::vector<std::int64_t> shell_face_use_offsets{0};
  shell_ids.reserve(system.shells.size());
  for (const Shell& shell : system.shells) {
    shell_ids.push_back(shell.shell_id);
    for (const FaceUse& fu : shell.face_uses) {
      shell_face_use_face_ids.push_back(fu.face_id);
      shell_face_use_orientations.push_back(fu.orientation);
    }
    shell_face_use_offsets.push_back(
        static_cast<std::int64_t>(shell_face_use_face_ids.size()));
  }

  std::vector<std::int64_t> block_ids;
  block_ids.reserve(system.blocks.size());
  for (const BlockCandidate& b : system.blocks) {
    block_ids.push_back(b.block_id);
  }

  std::map<std::string, NpyArray> arrays;
  arrays.emplace("vertex_xyz", NpyArray::from_float64(vertex_xyz, {vertices.size(), 3}));
  arrays.emplace("vertex_ids", NpyArray::from_int64(vertex_ids, {vertex_ids.size()}));
  arrays.emplace("edge_ids", NpyArray::from_int64(edge_ids, {edge_ids.size()}));
  arrays.emplace(
      "edge_start_vertex_ids",
      NpyArray::from_int64(edge_start_ids, {edge_start_ids.size()}));
  arrays.emplace(
      "edge_end_vertex_ids",
      NpyArray::from_int64(edge_end_ids, {edge_end_ids.size()}));
  arrays.emplace(
      "edge_reverse_ids",
      NpyArray::from_int64(edge_reverse_ids, {edge_reverse_ids.size()}));
  arrays.emplace("face_ids", NpyArray::from_int64(face_ids, {face_ids.size()}));
  arrays.emplace(
      "outer_loop_edge_ids",
      NpyArray::from_int64(outer_loop_edge_ids, {outer_loop_edge_ids.size()}));
  arrays.emplace(
      "outer_loop_offsets",
      NpyArray::from_int64(outer_loop_offsets, {outer_loop_offsets.size()}));
  arrays.emplace("shell_ids", NpyArray::from_int64(shell_ids, {shell_ids.size()}));
  arrays.emplace(
      "shell_face_use_face_ids",
      NpyArray::from_int64(shell_face_use_face_ids, {shell_face_use_face_ids.size()}));
  arrays.emplace(
      "shell_face_use_orientations",
      NpyArray::from_int64(
          shell_face_use_orientations, {shell_face_use_orientations.size()}));
  arrays.emplace(
      "shell_face_use_offsets",
      NpyArray::from_int64(shell_face_use_offsets, {shell_face_use_offsets.size()}));
  arrays.emplace("block_ids", NpyArray::from_int64(block_ids, {block_ids.size()}));
  return arrays;
}

ROCKBLOCKS_INLINE ValidatedBlockSystem deserialize_validated(
    const Json& payload) {
  const Json& cand = payload.at("candidate");
  const std::string cand_rev = cand.at("model_revision").get<std::string>();

  std::vector<Vertex> vertices;
  for (const Json& item : cand.at("vertices")) {
    const auto& xyz_json = item.at("xyz");
    const Vec3 xyz(
        xyz_json.at(0).get<double>(),
        xyz_json.at(1).get<double>(),
        xyz_json.at(2).get<double>());
    std::vector<SurfaceId> inc_surfs;
    if (item.contains("incident_surface_ids")) {
      inc_surfs = item.at("incident_surface_ids").get<std::vector<SurfaceId>>();
    }
    std::vector<TraceId> inc_traces;
    if (item.contains("incident_trace_ids")) {
      inc_traces = item.at("incident_trace_ids").get<std::vector<TraceId>>();
    }
    std::optional<GeometryRef> geom_ref;
    if (item.contains("geometry_ref") && !item.at("geometry_ref").is_null()) {
      geom_ref = item.at("geometry_ref").get<std::string>();
    }
    vertices.emplace_back(
        item.at("vertex_id").get<VertexId>(),
        xyz,
        std::move(inc_surfs),
        std::move(inc_traces),
        std::move(geom_ref));
  }
  VertexTable vertex_table(
      std::move(vertices),
      cand.value("vertex_table_model_revision", cand_rev));

  std::vector<DirectedEdge> edges;
  for (const Json& item : cand.at("edges")) {
    std::vector<SurfaceId> inc_surfs;
    if (item.contains("incident_surface_ids")) {
      inc_surfs = item.at("incident_surface_ids").get<std::vector<SurfaceId>>();
    }
    edges.emplace_back(
        item.at("edge_id").get<EdgeId>(),
        item.at("start_vertex_id").get<VertexId>(),
        item.at("end_vertex_id").get<VertexId>(),
        item.at("reverse_edge_id").get<EdgeId>(),
        std::move(inc_surfs));
  }

  std::map<TraceId, std::vector<EdgeId>> trace_edges;
  if (cand.contains("trace_edges")) {
    for (const Json& item : cand.at("trace_edges")) {
      trace_edges.emplace(
          item.at("trace_id").get<TraceId>(),
          item.at("edge_ids").get<std::vector<EdgeId>>());
    }
  }
  EdgeNetwork network(
      std::move(vertex_table),
      std::move(edges),
      std::move(trace_edges),
      cand.value("edge_network_model_revision", cand_rev));

  std::vector<FacePatch> faces;
  for (const Json& item : cand.at("faces")) {
    std::vector<EdgeLoop> inner_loops;
    if (item.contains("inner_loops")) {
      for (const Json& loop_json : item.at("inner_loops")) {
        inner_loops.emplace_back(loop_json.get<std::vector<EdgeId>>());
      }
    }
    const Json& src = item.at("source");
    SourceReference ref(
        src.at("source_ids").get<std::vector<SourceId>>(),
        src.value("parent_object_refs", std::vector<std::string>{}));
    faces.emplace_back(
        item.at("face_id").get<FaceId>(),
        item.at("support_surface_ids").get<std::vector<SurfaceId>>(),
        EdgeLoop(item.at("outer_loop_edge_ids").get<std::vector<EdgeId>>()),
        std::move(inner_loops),
        std::move(ref));
  }
  FaceArrangement arrangement(
      std::move(network),
      std::move(faces),
      cand.value("face_arrangement_model_revision", cand_rev));

  std::vector<Shell> shells;
  for (const Json& item : cand.at("shells")) {
    std::vector<FaceUse> uses;
    for (const Json& fu : item.at("face_uses")) {
      uses.emplace_back(
          fu.at("face_use_id").get<FaceUseId>(),
          fu.at("face_id").get<FaceId>(),
          fu.at("orientation").get<int>());
    }
    shells.emplace_back(item.at("shell_id").get<ShellId>(), std::move(uses));
  }

  std::vector<BlockCandidate> blocks;
  for (const Json& item : cand.at("blocks")) {
    blocks.emplace_back(
        item.at("block_id").get<BlockId>(),
        item.at("outer_shell_id").get<ShellId>(),
        item.at("cavity_shell_ids").get<std::vector<ShellId>>());
  }

  CandidateBlockSystem candidate_system(
      std::move(arrangement),
      std::move(shells),
      std::move(blocks),
      cand_rev);

  std::vector<SharedInterface> interfaces;
  for (const Json& item : payload.at("interfaces")) {
    const auto parse_side = [](const Json& side_json) -> RegionSide {
      std::optional<BlockId> bid;
      if (side_json.contains("block_id") && !side_json.at("block_id").is_null()) {
        bid = side_json.at("block_id").get<BlockId>();
      }
      std::optional<std::string> ext;
      if (side_json.contains("exterior_region_ref") &&
          !side_json.at("exterior_region_ref").is_null()) {
        ext = side_json.at("exterior_region_ref").get<std::string>();
      }
      return RegionSide(bid, std::move(ext));
    };
    std::set<BoundaryRole> roles;
    for (const Json& role_json : item.at("boundary_roles")) {
      roles.insert(from_string<BoundaryRole>(role_json.get<std::string>()));
    }
    interfaces.emplace_back(
        item.at("face_id").get<FaceId>(),
        parse_side(item.at("side_a")),
        parse_side(item.at("side_b")),
        std::move(roles),
        item.at("source_ids").get<std::vector<SourceId>>());
  }

  const Json& verification = payload.at("verification");
  return ValidatedBlockSystem(
      std::move(candidate_system),
      std::move(interfaces),
      verification.at("report_ref").get<std::string>(),
      verification.at("profile_id").get<std::string>());
}

ROCKBLOCKS_INLINE Json serialize_surface_region(const SurfaceRegion& region) {
  if (const auto* poly = std::get_if<PolygonRegion>(&region)) {
    Json basis = Json::array();
    for (int r = 0; r < 3; ++r) {
      basis.push_back(Json::array({poly->frame.basis_xyz(r, 0),
                                   poly->frame.basis_xyz(r, 1),
                                   poly->frame.basis_xyz(r, 2)}));
    }
    Json outer = Json::array();
    for (const Vec2& uv : poly->outer_loop_uv) {
      outer.push_back(Json::array({uv[0], uv[1]}));
    }
    Json holes = Json::array();
    for (const auto& hole : poly->hole_loops_uv) {
      Json h = Json::array();
      for (const Vec2& uv : hole) {
        h.push_back(Json::array({uv[0], uv[1]}));
      }
      holes.push_back(std::move(h));
    }
    return Json{
        {"type", "polygon"},
        {"origin_xyz",
         Json::array({poly->frame.origin_xyz[0],
                      poly->frame.origin_xyz[1],
                      poly->frame.origin_xyz[2]})},
        {"basis_xyz", std::move(basis)},
        {"outer_loop_uv", std::move(outer)},
        {"hole_loops_uv", std::move(holes)},
        {"geometry_ref",
         poly->geometry_ref.has_value() ? Json(*poly->geometry_ref) : Json(nullptr)},
    };
  }
  const auto& ellipse = std::get<EllipseRegion>(region);
  Json basis = Json::array();
  for (int r = 0; r < 3; ++r) {
    basis.push_back(Json::array({ellipse.frame.basis_xyz(r, 0),
                                 ellipse.frame.basis_xyz(r, 1),
                                 ellipse.frame.basis_xyz(r, 2)}));
  }
  return Json{
      {"type", "ellipse"},
      {"origin_xyz",
       Json::array({ellipse.frame.origin_xyz[0],
                    ellipse.frame.origin_xyz[1],
                    ellipse.frame.origin_xyz[2]})},
      {"basis_xyz", std::move(basis)},
      {"semi_major_m", ellipse.semi_major_m},
      {"semi_minor_m", ellipse.semi_minor_m},
      {"geometry_ref",
       ellipse.geometry_ref.has_value() ? Json(*ellipse.geometry_ref) : Json(nullptr)},
  };
}

ROCKBLOCKS_INLINE SurfaceRegion deserialize_surface_region(const Json& payload) {
  const auto& o = payload.at("origin_xyz");
  const Vec3 origin(o.at(0).get<double>(), o.at(1).get<double>(), o.at(2).get<double>());
  Mat3 basis;
  const auto& b = payload.at("basis_xyz");
  for (int r = 0; r < 3; ++r) {
    for (int c = 0; c < 3; ++c) {
      basis(r, c) = b.at(static_cast<std::size_t>(r)).at(static_cast<std::size_t>(c)).get<double>();
    }
  }
  LocalFrame frame(origin, basis);
  std::optional<GeometryRef> geom_ref;
  if (payload.contains("geometry_ref") && !payload.at("geometry_ref").is_null()) {
    geom_ref = payload.at("geometry_ref").get<std::string>();
  }
  const std::string type = payload.at("type").get<std::string>();
  if (type == "polygon") {
    std::vector<Vec2> outer;
    for (const Json& pt : payload.at("outer_loop_uv")) {
      outer.emplace_back(pt.at(0).get<double>(), pt.at(1).get<double>());
    }
    std::vector<std::vector<Vec2>> holes;
    if (payload.contains("hole_loops_uv")) {
      for (const Json& h_json : payload.at("hole_loops_uv")) {
        std::vector<Vec2> hole;
        for (const Json& pt : h_json) {
          hole.emplace_back(pt.at(0).get<double>(), pt.at(1).get<double>());
        }
        holes.push_back(std::move(hole));
      }
    }
    return PolygonRegion(
        std::move(frame), std::move(outer), std::move(holes), std::move(geom_ref));
  }
  if (type == "ellipse") {
    return EllipseRegion(
        std::move(frame),
        payload.at("semi_major_m").get<double>(),
        payload.at("semi_minor_m").get<double>(),
        std::move(geom_ref));
  }
  throw std::invalid_argument("Unsupported bundled surface region type: " + type);
}

ROCKBLOCKS_INLINE Json serialize_lineage(
    const std::vector<BlockLineageEntry>& lineage) {
  Json entries = Json::array();
  for (const BlockLineageEntry& entry : lineage) {
    entries.push_back({
        {"parent_block_ids", entry.parent_block_ids},
        {"child_block_ids", entry.child_block_ids},
        {"change_type", entry.change_type},
    });
  }
  return Json{{"entries", std::move(entries)}};
}

ROCKBLOCKS_INLINE std::vector<BlockLineageEntry> deserialize_lineage(
    const Json& payload) {
  std::vector<BlockLineageEntry> entries;
  for (const Json& item : payload.at("entries")) {
    entries.emplace_back(
        item.at("parent_block_ids").get<std::vector<BlockId>>(),
        item.at("child_block_ids").get<std::vector<BlockId>>(),
        item.at("change_type").get<std::string>());
  }
  return entries;
}

ROCKBLOCKS_INLINE Json serialize_embedding(
    const FractureEmbeddingResult& embedding) {
  Json patches = Json::array();
  for (const EmbeddedFracturePatch& patch : embedding.patches) {
    patches.push_back({
        {"patch_ref", patch.patch_ref},
        {"block_id", static_cast<std::int64_t>(patch.block_id)},
        {"source_joint_id", patch.source_joint_id},
        {"region", serialize_surface_region(patch.region)},
        {"role", std::string(to_string(patch.role))},
        {"interface_face_id",
         patch.interface_face_id.has_value()
             ? Json(static_cast<std::int64_t>(*patch.interface_face_id))
             : Json(nullptr)},
    });
  }
  return Json{
      {"model_revision", embedding.model_revision},
      {"patches", std::move(patches)},
      {"lower_dimensional_contact_refs",
       embedding.lower_dimensional_contact_refs},
  };
}

ROCKBLOCKS_INLINE FractureEmbeddingResult deserialize_embedding(
    const Json& payload) {
  std::vector<EmbeddedFracturePatch> patches;
  for (const Json& item : payload.at("patches")) {
    std::optional<FaceId> iface_id;
    if (item.contains("interface_face_id") &&
        !item.at("interface_face_id").is_null()) {
      iface_id = item.at("interface_face_id").get<FaceId>();
    }
    patches.emplace_back(
        item.at("patch_ref").get<std::string>(),
        item.at("block_id").get<BlockId>(),
        item.at("source_joint_id").get<SourceId>(),
        deserialize_surface_region(item.at("region")),
        from_string<FracturePatchRole>(item.at("role").get<std::string>()),
        iface_id);
  }
  return FractureEmbeddingResult(
      payload.at("model_revision").get<std::string>(),
      std::move(patches),
      payload.at("lower_dimensional_contact_refs")
          .get<std::vector<std::string>>());
}

}  // namespace result_io_detail

class BundleResultWriter {
 public:
  ROCKBLOCKS_INLINE OperationResult<ExportManifest> write(
      const ValidatedBlockSystem& validated,
      const std::filesystem::path& destination,
      const std::optional<FractureEmbeddingResult>& embedding = std::nullopt,
      const std::vector<BlockLineageEntry>& lineage = {}) const {
    using namespace result_io_detail;

    if (std::filesystem::exists(destination)) {
      return failed<ExportManifest>(
          "result_io.writer",
          "INVALID_CONFIGURATION",
          "Result bundle destination already exists: " + destination.string());
    }
    std::error_code ec;
    if (!std::filesystem::create_directories(destination, ec) || ec) {
      return failed<ExportManifest>(
          "result_io.writer",
          "INVALID_CONFIGURATION",
          "Could not create result bundle destination: " + destination.string());
    }

    const std::string& model_revision = validated.candidate_system.model_revision;
    std::vector<std::string> optional_sections;
    try {
      const auto model_path = destination / "model.json";
      write_json_file(model_path, serialize_validated(validated));

      const auto geometry_path = destination / "geometry.npz";
      write_npz(geometry_path, serialize_geometry_arrays(validated), false);

      if (embedding.has_value()) {
        write_json_file(
            destination / "embedding.json", serialize_embedding(*embedding));
        optional_sections.emplace_back("embedding");
      }
      if (!lineage.empty()) {
        write_json_file(
            destination / "lineage.json", serialize_lineage(lineage));
        optional_sections.emplace_back("lineage");
      }

      std::vector<std::string> file_refs{"model.json", "geometry.npz"};
      for (const std::string& section : optional_sections) {
        file_refs.push_back(section + ".json");
      }
      Json sha256_map = Json::object();
      for (const std::string& ref : file_refs) {
        sha256_map[ref] = sha256_file(destination / ref);
      }

      const std::vector<std::string> limitations{
          "Restored validated systems preserve stored approval metadata",
          "Reading a bundle is not equivalent to rerunning verification",
      };
      Json manifest_payload{
          {"format_name", kBundleFormatName},
          {"format_version", kBundleFormatVersion},
          {"model_revision", model_revision},
          {"verification_profile_id", validated.verification_profile_id},
          {"verification_report_ref", validated.verification_report_ref},
          {"file_refs", file_refs},
          {"sha256", std::move(sha256_map)},
          {"optional_sections", optional_sections},
          {"limitations", limitations},
      };
      write_json_file(destination / "manifest.json", manifest_payload);

      ExportManifest manifest;
      manifest.format_name = kBundleFormatName;
      manifest.format_version = kBundleFormatVersion;
      manifest.model_revision = model_revision;
      manifest.file_refs = file_refs;
      manifest.file_refs.emplace_back("manifest.json");
      manifest.limitations = limitations;
      return OperationResult<ExportManifest>::ok(std::move(manifest));
    } catch (const std::exception& exc) {
      return failed<ExportManifest>(
          "result_io.writer",
          "FAILED",
          std::string("Could not write result bundle: ") + exc.what());
    }
  }
};

class BundleResultReader {
 public:
  ROCKBLOCKS_INLINE OperationResult<ImportedResultBundle> read_bundle(
      const std::filesystem::path& source) const {
    using namespace result_io_detail;

    if (!std::filesystem::exists(source)) {
      return failed<ImportedResultBundle>(
          "result_io.reader",
          "FAILED",
          "Result bundle does not exist: " + source.string());
    }
    if (!std::filesystem::is_directory(source)) {
      return failed<ImportedResultBundle>(
          "result_io.reader",
          "FAILED",
          "Result bundle source must be a directory: " + source.string());
    }

    const auto manifest_path = source / "manifest.json";
    const auto model_path = source / "model.json";
    const auto geometry_path = source / "geometry.npz";
    if (!std::filesystem::is_regular_file(manifest_path)) {
      return failed<ImportedResultBundle>(
          "result_io.reader", "FAILED", "Result bundle is missing manifest.json");
    }
    if (!std::filesystem::is_regular_file(model_path)) {
      return failed<ImportedResultBundle>(
          "result_io.reader", "FAILED", "Result bundle is missing model.json");
    }
    if (!std::filesystem::is_regular_file(geometry_path)) {
      return failed<ImportedResultBundle>(
          "result_io.reader", "FAILED", "Result bundle is missing geometry.npz");
    }

    Json manifest;
    try {
      manifest = read_json_file(manifest_path);
    } catch (const std::exception& exc) {
      return failed<ImportedResultBundle>(
          "result_io.reader",
          "FAILED",
          std::string("Could not read result bundle manifest: ") + exc.what());
    }

    if (!manifest.is_object() ||
        manifest.value("format_name", std::string{}) != kBundleFormatName) {
      return failed<ImportedResultBundle>(
          "result_io.reader",
          "FORMAT_MISMATCH",
          "Result bundle format_name is unsupported");
    }
    if (manifest.value("format_version", std::string{}) != kBundleFormatVersion) {
      return failed<ImportedResultBundle>(
          "result_io.reader",
          "FORMAT_MISMATCH",
          "Result bundle format_version is unsupported");
    }
    if (!manifest.contains("sha256") || !manifest.at("sha256").is_object()) {
      return failed<ImportedResultBundle>(
          "result_io.reader",
          "FAILED",
          "Result bundle manifest is missing sha256 checksums");
    }

    std::vector<std::string> optional_sections;
    std::vector<std::string> required_files{"model.json", "geometry.npz"};
    if (manifest.contains("optional_sections") &&
        manifest.at("optional_sections").is_array()) {
      for (const Json& sec : manifest.at("optional_sections")) {
        if (sec.is_string()) {
          const std::string name = sec.get<std::string>();
          optional_sections.push_back(name);
          required_files.push_back(name + ".json");
        }
      }
    }

    const Json& sha256_map = manifest.at("sha256");
    for (const std::string& file_ref : required_files) {
      const auto file_path = source / file_ref;
      if (!std::filesystem::is_regular_file(file_path)) {
        return failed<ImportedResultBundle>(
            "result_io.reader",
            "FAILED",
            "Result bundle is missing " + file_ref);
      }
      if (!sha256_map.contains(file_ref) || !sha256_map.at(file_ref).is_string()) {
        return failed<ImportedResultBundle>(
            "result_io.reader",
            "FAILED",
            "Result bundle manifest is missing checksum for " + file_ref);
      }
      const std::string expected = sha256_map.at(file_ref).get<std::string>();
      const std::string actual = sha256_file(file_path);
      if (actual != expected) {
        return failed<ImportedResultBundle>(
            "result_io.reader",
            "CHECKSUM_MISMATCH",
            "SHA-256 checksum mismatch for " + file_ref);
      }
    }

    try {
      const Json model_payload = read_json_file(model_path);
      if (model_payload.value("format_name", std::string{}) != kBundleFormatName) {
        return failed<ImportedResultBundle>(
            "result_io.reader",
            "FORMAT_MISMATCH",
            "Bundled model format_name is unsupported");
      }
      if (model_payload.value("format_version", std::string{}) !=
          kBundleFormatVersion) {
        return failed<ImportedResultBundle>(
            "result_io.reader",
            "FORMAT_MISMATCH",
            "Bundled model format_version is unsupported");
      }
      if (model_payload.value("model_revision", std::string{}) !=
          manifest.value("model_revision", std::string{})) {
        return failed<ImportedResultBundle>(
            "result_io.reader",
            "REVISION_MISMATCH",
            "Bundled model revision differs from manifest revision");
      }

      const auto arrays = read_npz(geometry_path);
      const std::vector<std::string> required_arrays{
          "vertex_xyz",
          "vertex_ids",
          "edge_ids",
          "edge_start_vertex_ids",
          "edge_end_vertex_ids",
          "edge_reverse_ids",
          "face_ids",
          "shell_ids",
          "block_ids",
      };
      for (const std::string& key : required_arrays) {
        if (!arrays.contains(key)) {
          return failed<ImportedResultBundle>(
              "result_io.reader",
              "FAILED",
              "Bundled geometry NPZ is missing required array: " + key);
        }
      }

      ValidatedBlockSystem validated = deserialize_validated(model_payload);
      std::optional<FractureEmbeddingResult> embedding;
      if (std::find(
              optional_sections.begin(),
              optional_sections.end(),
              "embedding") != optional_sections.end()) {
        embedding = deserialize_embedding(
            read_json_file(source / "embedding.json"));
      }
      std::vector<BlockLineageEntry> lineage;
      if (std::find(
              optional_sections.begin(),
              optional_sections.end(),
              "lineage") != optional_sections.end()) {
        lineage = deserialize_lineage(read_json_file(source / "lineage.json"));
      }
      return OperationResult<ImportedResultBundle>::ok(ImportedResultBundle{
          std::move(validated),
          std::move(embedding),
          std::move(lineage),
          std::move(manifest)});
    } catch (const std::exception& exc) {
      return failed<ImportedResultBundle>(
          "result_io.reader",
          "FAILED",
          std::string("Could not restore result bundle: ") + exc.what());
    }
  }

  ROCKBLOCKS_INLINE OperationResult<ValidatedBlockSystem> read(
      const std::filesystem::path& source) const {
    auto bundle = read_bundle(source);
    if (!bundle.succeeded() || !bundle.value.has_value()) {
      return OperationResult<ValidatedBlockSystem>::fail(
          bundle.status, bundle.diagnostics);
    }
    return OperationResult<ValidatedBlockSystem>::ok(
        std::move(bundle.value->validated));
  }
};

}  // namespace rockblocks::io
