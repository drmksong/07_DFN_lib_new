#pragma once

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/enums.hpp>
#include <rockblocks/core/ids.hpp>
#include <rockblocks/core/math.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/diagnostics.hpp>
#include <rockblocks/domain/excavation.hpp>
#include <rockblocks/domain/geometry.hpp>
#include <rockblocks/domain/provenance.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/source.hpp>
#include <rockblocks/domain/topology.hpp>
#include <rockblocks/domain/working.hpp>
#include <rockblocks/geometry/backend.hpp>

#if defined(ROCKBLOCKS_WITH_OCCT) && ROCKBLOCKS_WITH_OCCT
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepBndLib.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_MakePolygon.hxx>
#include <BRepBuilderAPI_MakeSolid.hxx>
#include <BRepBuilderAPI_Sewing.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepGProp.hxx>
#include <BRepLib.hxx>
#include <BRepTools.hxx>
#include <BRepTools_WireExplorer.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <GProp_GProps.hxx>
#include <Standard_Failure.hxx>
#include <TopAbs_Orientation.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shape.hxx>
#include <TopoDS_Shell.hxx>
#include <TopoDS_Solid.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Pnt.hxx>
#endif

namespace rockblocks {

struct ExistingFaceSource {
  Vec3 normal;
  Vec3 centroid;
  std::vector<SourceId> source_ids;
  std::vector<std::string> parent_object_refs;
};

ROCKBLOCKS_INLINE bool occt_available() {
#if defined(ROCKBLOCKS_WITH_OCCT) && ROCKBLOCKS_WITH_OCCT
  return true;
#else
  return false;
#endif
}

namespace occt_carving_detail {

struct ChunkFace {
  std::vector<Vec3> points;
  std::vector<SourceId> source_ids;
  std::vector<std::string> parent_object_refs;
  std::vector<std::vector<Vec3>> inner_loops;
};

struct PolyhedronChunk {
  std::vector<ChunkFace> faces;
};

using PointKey = std::array<std::int64_t, 3>;

ROCKBLOCKS_INLINE PointKey make_point_key(const Vec3& p, double tol) {
  const double scale = 1.0 / std::max(tol, 1.0e-12);
  return {
      static_cast<std::int64_t>(std::llround(p[0] * scale)),
      static_cast<std::int64_t>(std::llround(p[1] * scale)),
      static_cast<std::int64_t>(std::llround(p[2] * scale))};
}

ROCKBLOCKS_INLINE std::optional<Vec3> newell_normal(
    const std::vector<Vec3>& points) {
  if (points.size() < 3) {
    return std::nullopt;
  }
  Vec3 normal = Vec3::Zero();
  const std::size_t n = points.size();
  for (std::size_t i = 0; i < n; ++i) {
    normal += points[i].cross(points[(i + 1) % n]);
  }
  const double norm = normal.norm();
  if (norm <= 1.0e-15) {
    return std::nullopt;
  }
  return normal / norm;
}

ROCKBLOCKS_INLINE std::vector<Vec3> clean_polygon_3d(
    const std::vector<Vec3>& points,
    double tol) {
  std::vector<Vec3> cleaned;
  cleaned.reserve(points.size());
  for (const Vec3& p : points) {
    if (!is_finite(p)) {
      continue;
    }
    if (cleaned.empty() || (p - cleaned.back()).norm() > tol) {
      cleaned.push_back(p);
    }
  }
  if (cleaned.size() >= 2 && (cleaned.front() - cleaned.back()).norm() <= tol) {
    cleaned.pop_back();
  }
  return cleaned;
}

ROCKBLOCKS_INLINE std::vector<Vec3> deduplicate_xyz(
    const std::vector<Vec3>& points,
    double tol) {
  std::vector<Vec3> unique;
  unique.reserve(points.size());
  for (const Vec3& p : points) {
    if (!is_finite(p)) {
      continue;
    }
    const bool dup = std::any_of(
        unique.begin(),
        unique.end(),
        [&](const Vec3& e) { return (p - e).norm() <= tol; });
    if (!dup) {
      unique.push_back(p);
    }
  }
  if (unique.size() >= 2 && (unique.front() - unique.back()).norm() <= tol) {
    unique.pop_back();
  }
  return unique;
}

ROCKBLOCKS_INLINE std::vector<PointKey> canonical_polygon_key(
    const std::vector<Vec3>& points,
    double tol) {
  std::vector<PointKey> seq;
  seq.reserve(points.size());
  for (const Vec3& p : points) {
    seq.push_back(make_point_key(p, tol));
  }
  if (seq.empty()) {
    return seq;
  }
  std::vector<PointKey> rev(seq.rbegin(), seq.rend());
  std::vector<PointKey> best = seq;
  const std::size_t n = seq.size();
  for (std::size_t offset = 0; offset < n; ++offset) {
    std::vector<PointKey> rot;
    rot.reserve(n);
    for (std::size_t i = 0; i < n; ++i) {
      rot.push_back(seq[(i + offset) % n]);
    }
    if (rot < best) {
      best = std::move(rot);
    }
    std::vector<PointKey> rev_rot;
    rev_rot.reserve(n);
    for (std::size_t i = 0; i < n; ++i) {
      rev_rot.push_back(rev[(i + offset) % n]);
    }
    if (rev_rot < best) {
      best = std::move(rev_rot);
    }
  }
  return best;
}

ROCKBLOCKS_INLINE std::vector<Vec3> split_polygon_at_vertices(
    const std::vector<Vec3>& polygon,
    const std::vector<Vec3>& all_points,
    double tol) {
  if (polygon.size() < 3) {
    return polygon;
  }
  std::vector<Vec3> result;
  const std::size_t n = polygon.size();
  for (std::size_t i = 0; i < n; ++i) {
    const Vec3& a = polygon[i];
    const Vec3& b = polygon[(i + 1) % n];
    const Vec3 ab = b - a;
    const double len = ab.norm();
    result.push_back(a);
    if (len <= tol) {
      continue;
    }
    const Vec3 dir = ab / len;
    const Vec3 min_bb = a.cwiseMin(b) - Vec3::Constant(tol);
    const Vec3 max_bb = a.cwiseMax(b) + Vec3::Constant(tol);
    std::vector<std::pair<double, Vec3>> splits;
    for (const Vec3& cand : all_points) {
      if ((cand.array() < min_bb.array()).any() ||
          (cand.array() > max_bb.array()).any()) {
        continue;
      }
      const Vec3 ac = cand - a;
      const double proj = ac.dot(dir);
      if (proj <= tol || proj >= len - tol) {
        continue;
      }
      const Vec3 perp = ac - proj * dir;
      if (perp.norm() <= tol) {
        splits.emplace_back(proj, cand);
      }
    }
    if (!splits.empty()) {
      std::sort(
          splits.begin(),
          splits.end(),
          [](const auto& lhs, const auto& rhs) { return lhs.first < rhs.first; });
      for (const auto& [proj, pt] : splits) {
        static_cast<void>(proj);
        if ((pt - result.back()).norm() > tol) {
          result.push_back(pt);
        }
      }
    }
  }
  return clean_polygon_3d(result, tol);
}

ROCKBLOCKS_INLINE CandidateBlockSystem build_candidate_system_from_chunks(
    const std::vector<PolyhedronChunk>& outer_chunks,
    const std::vector<std::vector<PolyhedronChunk>>& cavities_by_block,
    const std::string& model_revision,
    double tolerance,
    std::int64_t initial_surface_id = 1000) {
  std::map<PointKey, Vec3> point_map;
  const auto register_chunk_points = [&](const PolyhedronChunk& chunk) {
    for (const ChunkFace& face : chunk.faces) {
      for (const Vec3& p : face.points) {
        point_map.try_emplace(make_point_key(p, tolerance), p);
      }
      for (const auto& inner : face.inner_loops) {
        for (const Vec3& p : inner) {
          point_map.try_emplace(make_point_key(p, tolerance), p);
        }
      }
    }
  };
  for (const auto& chunk : outer_chunks) {
    register_chunk_points(chunk);
  }
  for (const auto& cavs : cavities_by_block) {
    for (const auto& cav : cavs) {
      register_chunk_points(cav);
    }
  }

  std::vector<Vec3> all_unique_points;
  all_unique_points.reserve(point_map.size());
  std::map<PointKey, VertexId> vertex_id_by_key;
  std::vector<Vec3> vertex_xyz_by_id;
  vertex_xyz_by_id.reserve(point_map.size());
  for (const auto& [key, pt] : point_map) {
    const VertexId vid = static_cast<VertexId>(vertex_xyz_by_id.size());
    vertex_id_by_key.emplace(key, vid);
    vertex_xyz_by_id.push_back(pt);
    all_unique_points.push_back(pt);
  }

  std::vector<std::set<SurfaceId>> incident_surface_ids(vertex_xyz_by_id.size());
  std::map<std::pair<VertexId, VertexId>, std::pair<EdgeId, EdgeId>> edge_pair_to_ids;
  std::vector<DirectedEdge> directed_edges;
  std::vector<FacePatch> faces;
  std::map<std::vector<PointKey>, FaceId> face_id_by_key;
  std::map<std::vector<PointKey>, Vec3> face_normal_by_key;
  SurfaceId next_surface_id = initial_surface_id;

  const auto lookup_vertex = [&](const Vec3& pt) -> VertexId {
    const PointKey key = make_point_key(pt, tolerance);
    const auto it = vertex_id_by_key.find(key);
    if (it != vertex_id_by_key.end()) {
      return it->second;
    }
    VertexId best = 0;
    double best_d = (vertex_xyz_by_id[0] - pt).norm();
    for (std::size_t i = 1; i < vertex_xyz_by_id.size(); ++i) {
      const double d = (vertex_xyz_by_id[i] - pt).norm();
      if (d < best_d) {
        best_d = d;
        best = static_cast<VertexId>(i);
      }
    }
    return best;
  };

  const auto get_or_create_edge = [&](VertexId start_v,
                                      VertexId end_v,
                                      SurfaceId support_surface) -> EdgeId {
    const std::pair<VertexId, VertexId> pair{
        std::min(start_v, end_v), std::max(start_v, end_v)};
    const auto it = edge_pair_to_ids.find(pair);
    if (it == edge_pair_to_ids.end()) {
      const EdgeId fwd_id = static_cast<EdgeId>(directed_edges.size());
      const EdgeId rev_id = fwd_id + 1;
      directed_edges.emplace_back(
          fwd_id, start_v, end_v, rev_id, std::vector<SurfaceId>{support_surface});
      directed_edges.emplace_back(
          rev_id, end_v, start_v, fwd_id, std::vector<SurfaceId>{support_surface});
      edge_pair_to_ids.emplace(pair, std::pair{fwd_id, rev_id});
      return fwd_id;
    }
    const auto [fwd_id, rev_id] = it->second;
    DirectedEdge& fwd = directed_edges[static_cast<std::size_t>(fwd_id)];
    DirectedEdge& rev = directed_edges[static_cast<std::size_t>(rev_id)];
    if (std::find(
            fwd.incident_surface_ids.begin(),
            fwd.incident_surface_ids.end(),
            support_surface) == fwd.incident_surface_ids.end()) {
      fwd.incident_surface_ids.push_back(support_surface);
      rev.incident_surface_ids.push_back(support_surface);
    }
    return (fwd.start_vertex_id == start_v && fwd.end_vertex_id == end_v)
               ? fwd_id
               : rev_id;
  };

  const auto append_chunk_shell = [&](const PolyhedronChunk& chunk,
                                      ShellId shell_id) -> Shell {
    std::vector<FaceUse> face_uses;
    std::set<std::vector<PointKey>> seen_face_keys;
    for (const ChunkFace& face : chunk.faces) {
      std::vector<Vec3> cleaned = clean_polygon_3d(face.points, tolerance);
      if (cleaned.size() < 3) {
        continue;
      }
      cleaned = split_polygon_at_vertices(cleaned, all_unique_points, tolerance);
      if (cleaned.size() < 3) {
        continue;
      }
      const auto face_key = canonical_polygon_key(cleaned, tolerance);
      if (!seen_face_keys.insert(face_key).second) {
        continue;
      }
      const auto cleaned_normal = newell_normal(cleaned);
      if (!cleaned_normal.has_value()) {
        continue;
      }

      const auto existing_it = face_id_by_key.find(face_key);
      if (existing_it != face_id_by_key.end()) {
        const Vec3& stored_normal = face_normal_by_key.at(face_key);
        const int orient =
            stored_normal.dot(*cleaned_normal) < 0.0 ? -1 : 1;
        face_uses.emplace_back(
            static_cast<FaceUseId>(face_uses.size()),
            existing_it->second,
            orient);
        continue;
      }

      const SurfaceId support_surface = next_surface_id++;
      std::vector<VertexId> vids;
      vids.reserve(cleaned.size());
      for (const Vec3& pt : cleaned) {
        const VertexId vid = lookup_vertex(pt);
        if (vids.empty() || vids.back() != vid) {
          vids.push_back(vid);
        }
        incident_surface_ids[static_cast<std::size_t>(vid)].insert(support_surface);
      }
      if (vids.size() >= 2 && vids.front() == vids.back()) {
        vids.pop_back();
      }
      if (vids.size() < 3) {
        continue;
      }

      std::vector<EdgeId> loop_eids;
      loop_eids.reserve(vids.size());
      for (std::size_t i = 0; i < vids.size(); ++i) {
        loop_eids.push_back(
            get_or_create_edge(
                vids[i], vids[(i + 1) % vids.size()], support_surface));
      }

      std::vector<EdgeLoop> inner_loops;
      for (const auto& inner_raw : face.inner_loops) {
        std::vector<Vec3> inner_pts = clean_polygon_3d(inner_raw, tolerance);
        if (inner_pts.size() < 3) {
          continue;
        }
        inner_pts =
            split_polygon_at_vertices(inner_pts, all_unique_points, tolerance);
        if (inner_pts.size() < 3) {
          continue;
        }
        std::vector<VertexId> ivids;
        ivids.reserve(inner_pts.size());
        for (const Vec3& pt : inner_pts) {
          const VertexId vid = lookup_vertex(pt);
          if (ivids.empty() || ivids.back() != vid) {
            ivids.push_back(vid);
          }
          incident_surface_ids[static_cast<std::size_t>(vid)].insert(
              support_surface);
        }
        if (ivids.size() >= 2 && ivids.front() == ivids.back()) {
          ivids.pop_back();
        }
        if (ivids.size() < 3) {
          continue;
        }
        std::vector<EdgeId> ieids;
        ieids.reserve(ivids.size());
        for (std::size_t i = 0; i < ivids.size(); ++i) {
          ieids.push_back(
              get_or_create_edge(
                  ivids[i], ivids[(i + 1) % ivids.size()], support_surface));
        }
        inner_loops.emplace_back(std::move(ieids));
      }

      const FaceId fid = static_cast<FaceId>(faces.size());
      face_id_by_key.emplace(face_key, fid);
      face_normal_by_key.emplace(face_key, *cleaned_normal);
      faces.emplace_back(
          fid,
          std::vector<SurfaceId>{support_surface},
          EdgeLoop(std::move(loop_eids)),
          std::move(inner_loops),
          SourceReference(face.source_ids, face.parent_object_refs));
      face_uses.emplace_back(
          static_cast<FaceUseId>(face_uses.size()), fid, 1);
    }
    return Shell(shell_id, std::move(face_uses));
  };

  std::vector<Shell> shells;
  std::vector<BlockCandidate> blocks;
  for (std::size_t i = 0; i < outer_chunks.size(); ++i) {
    const ShellId outer_sid = static_cast<ShellId>(shells.size());
    shells.push_back(append_chunk_shell(outer_chunks[i], outer_sid));

    std::vector<ShellId> cav_sids;
    if (i < cavities_by_block.size()) {
      for (const auto& cav : cavities_by_block[i]) {
        const ShellId cav_sid = static_cast<ShellId>(shells.size());
        shells.push_back(append_chunk_shell(cav, cav_sid));
        cav_sids.push_back(cav_sid);
      }
    }
    blocks.emplace_back(
        static_cast<BlockId>(i), outer_sid, std::move(cav_sids));
  }

  std::vector<Vertex> vertices;
  vertices.reserve(vertex_xyz_by_id.size());
  for (std::size_t i = 0; i < vertex_xyz_by_id.size(); ++i) {
    const auto& surf_set = incident_surface_ids[i];
    vertices.emplace_back(
        static_cast<VertexId>(i),
        vertex_xyz_by_id[i],
        std::vector<SurfaceId>(surf_set.begin(), surf_set.end()),
        std::vector<TraceId>{});
  }
  VertexTable vtable(std::move(vertices), model_revision);
  EdgeNetwork network(
      std::move(vtable), std::move(directed_edges), {}, model_revision);
  FaceArrangement arrangement(
      std::move(network), std::move(faces), model_revision);
  return CandidateBlockSystem(
      std::move(arrangement),
      std::move(shells),
      std::move(blocks),
      model_revision);
}

ROCKBLOCKS_INLINE std::vector<ExistingFaceSource>
precompute_existing_face_sources(
    const CandidateBlockSystem& candidate,
    const std::map<EdgeId, const DirectedEdge*>& edges_by_id,
    const std::map<VertexId, Vec3>& vertices_by_id) {
  std::vector<ExistingFaceSource> descriptors;
  descriptors.reserve(candidate.arrangement.faces.size());
  for (const FacePatch& face : candidate.arrangement.faces) {
    std::vector<Vec3> pts;
    pts.reserve(face.outer_loop.edge_ids.size());
    for (EdgeId eid : face.outer_loop.edge_ids) {
      const auto e_it = edges_by_id.find(eid);
      if (e_it == edges_by_id.end()) {
        continue;
      }
      const auto v_it = vertices_by_id.find(e_it->second->start_vertex_id);
      if (v_it != vertices_by_id.end()) {
        pts.push_back(v_it->second);
      }
    }
    if (pts.size() < 3) {
      continue;
    }
    const auto normal = newell_normal(pts);
    if (!normal.has_value()) {
      continue;
    }
    Vec3 centroid = Vec3::Zero();
    for (const Vec3& p : pts) {
      centroid += p;
    }
    centroid /= static_cast<double>(pts.size());
    descriptors.push_back(ExistingFaceSource{
        *normal,
        centroid,
        face.source.source_ids,
        face.source.parent_object_refs});
  }
  return descriptors;
}

ROCKBLOCKS_INLINE std::pair<std::vector<SourceId>, std::vector<std::string>>
lookup_existing_face_source(
    const std::vector<Vec3>& points,
    double tolerance,
    const std::vector<ExistingFaceSource>& existing_sources) {
  const auto normal = newell_normal(points);
  if (!normal.has_value()) {
    return {
        {SourceId("EXCAVATION_FREE_FACE")},
        {"P4-02-excavation-free-face"}};
  }
  Vec3 centroid = Vec3::Zero();
  for (const Vec3& p : points) {
    centroid += p;
  }
  centroid /= static_cast<double>(points.size());

  for (const ExistingFaceSource& existing : existing_sources) {
    const double dot = std::abs(normal->dot(existing.normal));
    const double plane_res =
        std::abs(existing.normal.dot(centroid - existing.centroid));
    if (dot >= 1.0 - tolerance && plane_res <= 10.0 * tolerance) {
      return {existing.source_ids, existing.parent_object_refs};
    }
  }
  return {
      {SourceId("EXCAVATION_FREE_FACE")},
      {"P4-02-excavation-free-face"}};
}

ROCKBLOCKS_INLINE std::pair<std::optional<PolyhedronChunk>,
                            std::vector<PolyhedronChunk>>
block_to_chunks(
    const BlockCandidate& block,
    const std::map<ShellId, const Shell*>& shells_by_id,
    const std::map<FaceId, const FacePatch*>& faces_by_id,
    const std::map<EdgeId, const DirectedEdge*>& edges_by_id,
    const std::map<VertexId, Vec3>& vertices_by_id) {
  const auto shell_to_chunk =
      [&](ShellId sid) -> std::optional<PolyhedronChunk> {
    const auto s_it = shells_by_id.find(sid);
    if (s_it == shells_by_id.end()) {
      return std::nullopt;
    }
    PolyhedronChunk chunk;
    for (const FaceUse& fu : s_it->second->face_uses) {
      const auto f_it = faces_by_id.find(fu.face_id);
      if (f_it == faces_by_id.end()) {
        continue;
      }
      const FacePatch& face = *f_it->second;
      std::vector<Vec3> pts;
      pts.reserve(face.outer_loop.edge_ids.size());
      for (EdgeId eid : face.outer_loop.edge_ids) {
        const auto e_it = edges_by_id.find(eid);
        if (e_it == edges_by_id.end()) {
          continue;
        }
        const auto v_it = vertices_by_id.find(e_it->second->start_vertex_id);
        if (v_it != vertices_by_id.end()) {
          pts.push_back(v_it->second);
        }
      }
      if (pts.size() < 3) {
        continue;
      }
      if (fu.orientation < 0) {
        std::reverse(pts.begin(), pts.end());
      }
      std::vector<std::vector<Vec3>> inner_loops;
      for (const EdgeLoop& inner : face.inner_loops) {
        std::vector<Vec3> ipts;
        ipts.reserve(inner.edge_ids.size());
        for (EdgeId eid : inner.edge_ids) {
          const auto e_it = edges_by_id.find(eid);
          if (e_it == edges_by_id.end()) {
            continue;
          }
          const auto v_it = vertices_by_id.find(e_it->second->start_vertex_id);
          if (v_it != vertices_by_id.end()) {
            ipts.push_back(v_it->second);
          }
        }
        if (ipts.size() >= 3) {
          if (fu.orientation < 0) {
            std::reverse(ipts.begin(), ipts.end());
          }
          inner_loops.push_back(std::move(ipts));
        }
      }
      chunk.faces.push_back(ChunkFace{
          std::move(pts),
          face.source.source_ids,
          face.source.parent_object_refs,
          std::move(inner_loops)});
    }
    if (chunk.faces.empty()) {
      return std::nullopt;
    }
    return chunk;
  };

  auto outer = shell_to_chunk(block.outer_shell_id);
  std::vector<PolyhedronChunk> cavs;
  for (ShellId cid : block.cavity_shell_ids) {
    if (auto c = shell_to_chunk(cid)) {
      cavs.push_back(std::move(*c));
    }
  }
  return {std::move(outer), std::move(cavs)};
}

ROCKBLOCKS_INLINE std::optional<AABB3> block_aabb(
    const BlockCandidate& block,
    const std::map<ShellId, const Shell*>& shells_by_id,
    const std::map<FaceId, const FacePatch*>& faces_by_id,
    const std::map<EdgeId, const DirectedEdge*>& edges_by_id,
    const std::map<VertexId, Vec3>& vertices_by_id) {
  const auto s_it = shells_by_id.find(block.outer_shell_id);
  if (s_it == shells_by_id.end()) {
    return std::nullopt;
  }
  std::vector<Vec3> pts;
  for (const FaceUse& fu : s_it->second->face_uses) {
    const auto f_it = faces_by_id.find(fu.face_id);
    if (f_it == faces_by_id.end()) {
      continue;
    }
    for (EdgeId eid : f_it->second->outer_loop.edge_ids) {
      const auto e_it = edges_by_id.find(eid);
      if (e_it == edges_by_id.end()) {
        continue;
      }
      const auto v_it = vertices_by_id.find(e_it->second->start_vertex_id);
      if (v_it != vertices_by_id.end()) {
        pts.push_back(v_it->second);
      }
    }
  }
  if (pts.empty()) {
    return std::nullopt;
  }
  return AABB3::from_points(pts);
}

#if defined(ROCKBLOCKS_WITH_OCCT) && ROCKBLOCKS_WITH_OCCT

ROCKBLOCKS_INLINE TopoDS_Wire make_occt_wire(const std::vector<Vec3>& points) {
  BRepBuilderAPI_MakePolygon poly;
  for (const Vec3& p : points) {
    poly.Add(gp_Pnt(p[0], p[1], p[2]));
  }
  poly.Close();
  if (!poly.IsDone()) {
    throw std::runtime_error("BRepBuilderAPI_MakePolygon failed");
  }
  return poly.Wire();
}

ROCKBLOCKS_INLINE TopoDS_Face make_occt_face(
    const std::vector<Vec3>& outer_points,
    const std::vector<std::vector<Vec3>>& inner_loops) {
  const TopoDS_Wire outer_wire = make_occt_wire(outer_points);
  BRepBuilderAPI_MakeFace face_maker(outer_wire, true);
  if (!face_maker.IsDone()) {
    throw std::runtime_error("BRepBuilderAPI_MakeFace failed");
  }
  for (const auto& hole : inner_loops) {
    if (hole.size() >= 3) {
      face_maker.Add(make_occt_wire(hole));
    }
  }
  if (!face_maker.IsDone()) {
    throw std::runtime_error("BRepBuilderAPI_MakeFace with holes failed");
  }
  return face_maker.Face();
}

ROCKBLOCKS_INLINE TopoDS_Solid sew_faces_to_solid(
    const std::vector<TopoDS_Face>& faces) {
  if (faces.empty()) {
    throw std::runtime_error("Cannot build OCCT solid from empty face list");
  }
  BRepBuilderAPI_Sewing sewing(1.0e-6);
  for (const TopoDS_Face& f : faces) {
    sewing.Add(f);
  }
  sewing.Perform();
  const TopoDS_Shape sewn = sewing.SewedShape();
  TopExp_Explorer shell_exp(sewn, TopAbs_SHELL);
  if (!shell_exp.More()) {
    throw std::runtime_error("BRepBuilderAPI_Sewing produced no shell");
  }
  const TopoDS_Shell shell = TopoDS::Shell(shell_exp.Current());
  BRepBuilderAPI_MakeSolid solid_maker(shell);
  if (!solid_maker.IsDone()) {
    throw std::runtime_error("BRepBuilderAPI_MakeSolid failed");
  }
  TopoDS_Solid solid = solid_maker.Solid();
  BRepLib::OrientClosedSolid(solid);
  if (!BRepCheck_Analyzer(solid).IsValid()) {
    throw std::runtime_error("Constructed OCCT solid failed BRepCheck_Analyzer");
  }
  return solid;
}

ROCKBLOCKS_INLINE TopoDS_Solid source_solid_to_occt(
    const SourceSolid& solid,
    double unit_scale,
    const std::optional<std::array<double, 3>>& origin_shift_xyz) {
  std::vector<TopoDS_Face> faces;
  faces.reserve(solid.boundary_faces.size());
  for (const SourceBoundaryFace& bf : solid.boundary_faces) {
    const PolygonRegion& poly = bf.region;
    std::vector<Vec3> outer_pts;
    outer_pts.reserve(poly.outer_loop_uv.size());
    for (const Vec2& uv : poly.outer_loop_uv) {
      Vec3 p = unproject_from_uv(poly.frame, uv) * unit_scale;
      if (origin_shift_xyz.has_value()) {
        p -= Vec3(
            (*origin_shift_xyz)[0],
            (*origin_shift_xyz)[1],
            (*origin_shift_xyz)[2]);
      }
      outer_pts.push_back(p);
    }
    outer_pts = deduplicate_xyz(outer_pts, 1.0e-12);
    if (outer_pts.size() < 3) {
      throw std::invalid_argument(
          "Source face requires at least three vertices");
    }
    std::vector<std::vector<Vec3>> holes;
    for (const auto& hole_uv : poly.hole_loops_uv) {
      std::vector<Vec3> hpts;
      hpts.reserve(hole_uv.size());
      for (const Vec2& uv : hole_uv) {
        Vec3 p = unproject_from_uv(poly.frame, uv) * unit_scale;
        if (origin_shift_xyz.has_value()) {
          p -= Vec3(
              (*origin_shift_xyz)[0],
              (*origin_shift_xyz)[1],
              (*origin_shift_xyz)[2]);
        }
        hpts.push_back(p);
      }
      hpts = deduplicate_xyz(hpts, 1.0e-12);
      if (hpts.size() >= 3) {
        holes.push_back(std::move(hpts));
      }
    }
    faces.push_back(make_occt_face(outer_pts, holes));
  }
  return sew_faces_to_solid(faces);
}

ROCKBLOCKS_INLINE TopoDS_Solid shell_to_occt_solid(
    ShellId shell_id,
    const std::map<ShellId, const Shell*>& shells_by_id,
    const std::map<FaceId, const FacePatch*>& faces_by_id,
    const std::map<EdgeId, const DirectedEdge*>& edges_by_id,
    const std::map<VertexId, Vec3>& vertices_by_id) {
  const auto s_it = shells_by_id.find(shell_id);
  if (s_it == shells_by_id.end()) {
    throw std::invalid_argument("Unknown shell ID");
  }
  const auto extract_loop = [&](const EdgeLoop& loop,
                                int orientation) -> std::vector<Vec3> {
    std::vector<EdgeId> eids = loop.edge_ids;
    if (orientation == -1) {
      std::reverse(eids.begin(), eids.end());
    }
    std::vector<Vec3> pts;
    pts.reserve(eids.size());
    for (EdgeId eid : eids) {
      const auto e_it = edges_by_id.find(eid);
      if (e_it == edges_by_id.end()) {
        throw std::invalid_argument("Unknown edge ID");
      }
      const VertexId vid = orientation == 1 ? e_it->second->start_vertex_id
                                            : e_it->second->end_vertex_id;
      const auto v_it = vertices_by_id.find(vid);
      if (v_it == vertices_by_id.end()) {
        throw std::invalid_argument("Unknown vertex ID");
      }
      pts.push_back(v_it->second);
    }
    return deduplicate_xyz(pts, 1.0e-12);
  };

  std::vector<TopoDS_Face> cad_faces;
  cad_faces.reserve(s_it->second->face_uses.size());
  for (const FaceUse& fu : s_it->second->face_uses) {
    const auto f_it = faces_by_id.find(fu.face_id);
    if (f_it == faces_by_id.end()) {
      throw std::invalid_argument("Unknown face ID");
    }
    const auto outer_pts =
        extract_loop(f_it->second->outer_loop, fu.orientation);
    if (outer_pts.size() < 3) {
      throw std::invalid_argument("Shell face has fewer than three vertices");
    }
    std::vector<std::vector<Vec3>> inner_loops;
    for (const EdgeLoop& inner : f_it->second->inner_loops) {
      auto ipts = extract_loop(inner, fu.orientation);
      if (ipts.size() >= 3) {
        inner_loops.push_back(std::move(ipts));
      }
    }
    cad_faces.push_back(make_occt_face(outer_pts, inner_loops));
  }
  return sew_faces_to_solid(cad_faces);
}

ROCKBLOCKS_INLINE TopoDS_Shape candidate_block_to_occt(
    const BlockCandidate& block,
    const std::map<ShellId, const Shell*>& shells_by_id,
    const std::map<FaceId, const FacePatch*>& faces_by_id,
    const std::map<EdgeId, const DirectedEdge*>& edges_by_id,
    const std::map<VertexId, Vec3>& vertices_by_id) {
  TopoDS_Shape result = shell_to_occt_solid(
      block.outer_shell_id, shells_by_id, faces_by_id, edges_by_id, vertices_by_id);
  for (ShellId cav_id : block.cavity_shell_ids) {
    const TopoDS_Solid cav = shell_to_occt_solid(
        cav_id, shells_by_id, faces_by_id, edges_by_id, vertices_by_id);
    BRepAlgoAPI_Cut cut(result, cav);
    cut.Build();
    if (!cut.IsDone()) {
      throw std::runtime_error("OCCT cavity cut failed");
    }
    result = cut.Shape();
  }
  if (!BRepCheck_Analyzer(result).IsValid()) {
    throw std::runtime_error("Candidate block produced an invalid OCCT solid");
  }
  return result;
}

ROCKBLOCKS_INLINE double shape_volume(const TopoDS_Shape& shape) {
  GProp_GProps props;
  BRepGProp::VolumeProperties(shape, props);
  return props.Mass();
}

ROCKBLOCKS_INLINE AABB3 occt_shape_aabb(
    const TopoDS_Shape& shape,
    double margin = 1.0e-5) {
  Bnd_Box box;
  BRepBndLib::Add(shape, box);
  double xmin = 0.0, ymin = 0.0, zmin = 0.0;
  double xmax = 0.0, ymax = 0.0, zmax = 0.0;
  box.Get(xmin, ymin, zmin, xmax, ymax, zmax);
  return AABB3{
      Vec3(xmin - margin, ymin - margin, zmin - margin),
      Vec3(xmax + margin, ymax + margin, zmax + margin)};
}

ROCKBLOCKS_INLINE std::vector<Vec3> occt_wire_points(
    const TopoDS_Wire& wire,
    const TopoDS_Face& face,
    double tolerance) {
  std::vector<Vec3> pts;
  BRepTools_WireExplorer explorer(wire, face);
  while (explorer.More()) {
    const gp_Pnt p = BRep_Tool::Pnt(explorer.CurrentVertex());
    pts.emplace_back(p.X(), p.Y(), p.Z());
    explorer.Next();
  }
  return deduplicate_xyz(pts, tolerance);
}

ROCKBLOCKS_INLINE std::vector<ChunkFace> extract_occt_shell_faces(
    const TopoDS_Shape& shape,
    double tolerance,
    const std::vector<ExistingFaceSource>& existing_sources) {
  std::vector<ChunkFace> chunks;
  for (TopExp_Explorer f_exp(shape, TopAbs_FACE); f_exp.More(); f_exp.Next()) {
    const TopoDS_Face face = TopoDS::Face(f_exp.Current());
    const TopoDS_Wire outer_wire = BRepTools::OuterWire(face);
    std::vector<Vec3> outer_pts = occt_wire_points(outer_wire, face, tolerance);
    if (outer_pts.size() < 3) {
      continue;
    }

    std::set<PointKey> outer_key_set;
    for (const Vec3& p : outer_pts) {
      outer_key_set.insert(make_point_key(p, tolerance));
    }

    std::vector<std::vector<Vec3>> inner_loops;
    for (TopExp_Explorer w_exp(face, TopAbs_WIRE); w_exp.More(); w_exp.Next()) {
      const TopoDS_Wire wire = TopoDS::Wire(w_exp.Current());
      std::vector<Vec3> ipts = occt_wire_points(wire, face, tolerance);
      if (ipts.size() < 3) {
        continue;
      }
      std::set<PointKey> inner_key_set;
      for (const Vec3& p : ipts) {
        inner_key_set.insert(make_point_key(p, tolerance));
      }
      if (inner_key_set == outer_key_set) {
        continue;
      }
      inner_loops.push_back(std::move(ipts));
    }

    auto [source_ids, parent_refs] =
        lookup_existing_face_source(outer_pts, tolerance, existing_sources);
    chunks.push_back(ChunkFace{
        std::move(outer_pts),
        std::move(source_ids),
        std::move(parent_refs),
        std::move(inner_loops)});
  }
  return chunks;
}

ROCKBLOCKS_INLINE double chunk_bbox_volume(const PolyhedronChunk& chunk) {
  std::vector<Vec3> pts;
  for (const ChunkFace& f : chunk.faces) {
    pts.insert(pts.end(), f.points.begin(), f.points.end());
  }
  if (pts.empty()) {
    return 0.0;
  }
  const AABB3 bb = AABB3::from_points(pts);
  const Vec3 d = bb.diagonal().cwiseMax(0.0);
  return d[0] * d[1] * d[2];
}

ROCKBLOCKS_INLINE std::pair<std::optional<PolyhedronChunk>,
                            std::vector<PolyhedronChunk>>
extract_occt_residual_shells(
    const TopoDS_Solid& residual_solid,
    double tolerance,
    const std::vector<ExistingFaceSource>& existing_sources) {
  std::vector<PolyhedronChunk> shell_chunks;
  for (TopExp_Explorer s_exp(residual_solid, TopAbs_SHELL);
       s_exp.More();
       s_exp.Next()) {
    const TopoDS_Shell shell = TopoDS::Shell(s_exp.Current());
    auto faces = extract_occt_shell_faces(shell, tolerance, existing_sources);
    if (!faces.empty()) {
      shell_chunks.push_back(PolyhedronChunk{std::move(faces)});
    }
  }
  if (shell_chunks.empty()) {
    auto faces =
        extract_occt_shell_faces(residual_solid, tolerance, existing_sources);
    if (faces.empty()) {
      return {std::nullopt, {}};
    }
    return {PolyhedronChunk{std::move(faces)}, {}};
  }
  if (shell_chunks.size() == 1) {
    return {std::move(shell_chunks[0]), {}};
  }
  std::sort(
      shell_chunks.begin(),
      shell_chunks.end(),
      [](const PolyhedronChunk& a, const PolyhedronChunk& b) {
        return chunk_bbox_volume(a) > chunk_bbox_volume(b);
      });
  PolyhedronChunk outer = std::move(shell_chunks[0]);
  std::vector<PolyhedronChunk> cavities;
  cavities.reserve(shell_chunks.size() - 1);
  for (std::size_t i = 1; i < shell_chunks.size(); ++i) {
    cavities.push_back(std::move(shell_chunks[i]));
  }
  return {std::move(outer), std::move(cavities)};
}

#endif  // ROCKBLOCKS_WITH_OCCT

}  // namespace occt_carving_detail

ROCKBLOCKS_INLINE OperationResult<ExcavationCandidateResult> carve_with_occt(
    const ValidatedBlockSystem& validated,
    const WorkingModel& working,
    const ExcavationRequest& request,
    const GeometryBackend& backend) {
#if !(defined(ROCKBLOCKS_WITH_OCCT) && ROCKBLOCKS_WITH_OCCT)
  static_cast<void>(validated);
  static_cast<void>(working);
  static_cast<void>(request);
  static_cast<void>(backend);
  return OperationResult<ExcavationCandidateResult>::fail(
      OperationStatus::Unsupported,
      {Diagnostic(
          "OCCT_UNAVAILABLE",
          Severity::Warning,
          "geometry.backend.occt_carving",
          "rockblocks was built without OpenCASCADE (ROCKBLOCKS_WITH_OCCT=OFF)")});
#else
  using namespace occt_carving_detail;
  static_cast<void>(working);

  const auto carve_started = std::chrono::steady_clock::now();
  const double tolerance = backend.tolerances().position_residual_m;
  const double volume_tolerance = backend.tolerances().degenerate_volume_m3;
  const double vol_cmp_tol = backend.tolerances().volume_comparison_abs_m3;

  double unit_scale = 1.0;
  if (request.length_unit == "cm") {
    unit_scale = 1.0e-2;
  } else if (request.length_unit == "mm") {
    unit_scale = 1.0e-3;
  } else if (request.length_unit != "m") {
    return OperationResult<ExcavationCandidateResult>::fail(
        OperationStatus::Failed,
        {Diagnostic(
            "OCCT_CARVE_FAILED",
            Severity::Error,
            "geometry.backend.occt_carving",
            "Unsupported length unit: " + request.length_unit)});
  }

  TopoDS_Solid excavation_solid;
  try {
    excavation_solid = source_solid_to_occt(
        request.excavation_solid, unit_scale, request.origin_shift_xyz);
  } catch (const Standard_Failure& exc) {
    return OperationResult<ExcavationCandidateResult>::fail(
        OperationStatus::Failed,
        {Diagnostic(
            "OCCT_EXCAVATION_CONVERSION_FAILED",
            Severity::Error,
            "geometry.backend.occt_carving",
            std::string("Could not convert excavation solid to OCCT: ") +
                (exc.GetMessageString() ? exc.GetMessageString() : "OCCT error"))});
  } catch (const std::exception& exc) {
    return OperationResult<ExcavationCandidateResult>::fail(
        OperationStatus::Failed,
        {Diagnostic(
            "OCCT_EXCAVATION_CONVERSION_FAILED",
            Severity::Error,
            "geometry.backend.occt_carving",
            std::string("Could not convert excavation solid to OCCT: ") +
                exc.what())});
  }

  try {
    const CandidateBlockSystem& candidate = validated.candidate_system;
    const AABB3 exc_aabb = occt_shape_aabb(excavation_solid);

    std::map<ShellId, const Shell*> shells_by_id;
    for (const Shell& s : candidate.shells) {
      shells_by_id.emplace(s.shell_id, &s);
    }
    std::map<FaceId, const FacePatch*> faces_by_id;
    for (const FacePatch& f : candidate.arrangement.faces) {
      faces_by_id.emplace(f.face_id, &f);
    }
    std::map<EdgeId, const DirectedEdge*> edges_by_id;
    for (const DirectedEdge& e : candidate.arrangement.network.edges) {
      edges_by_id.emplace(e.edge_id, &e);
    }
    std::map<VertexId, Vec3> vertices_by_id;
    for (const Vertex& v : candidate.arrangement.network.vertices.vertices) {
      vertices_by_id.emplace(v.vertex_id, v.xyz);
    }

    const auto existing_face_sources =
        precompute_existing_face_sources(candidate, edges_by_id, vertices_by_id);

    std::vector<PolyhedronChunk> outer_chunks;
    std::vector<std::vector<PolyhedronChunk>> cavities_by_block;
    std::vector<BlockLineageEntry> lineage;
    BlockId next_block_id = 0;

    for (const BlockCandidate& block : candidate.blocks) {
      const auto b_aabb = block_aabb(
          block, shells_by_id, faces_by_id, edges_by_id, vertices_by_id);
      if (b_aabb.has_value() && !b_aabb->intersects(exc_aabb)) {
        auto [outer_chunk, cav_chunks] = block_to_chunks(
            block, shells_by_id, faces_by_id, edges_by_id, vertices_by_id);
        if (outer_chunk.has_value()) {
          outer_chunks.push_back(std::move(*outer_chunk));
          cavities_by_block.push_back(std::move(cav_chunks));
          const BlockId child_id = next_block_id++;
          lineage.emplace_back(
              std::vector<BlockId>{block.block_id},
              std::vector<BlockId>{child_id},
              "unchanged");
        }
        continue;
      }

      const TopoDS_Shape block_shape = candidate_block_to_occt(
          block, shells_by_id, faces_by_id, edges_by_id, vertices_by_id);
      BRepAlgoAPI_Cut cut_op(block_shape, excavation_solid);
      cut_op.Build();
      if (!cut_op.IsDone()) {
        return OperationResult<ExcavationCandidateResult>::fail(
            OperationStatus::Failed,
            {Diagnostic(
                "OCCT_CUT_FAILED",
                Severity::Error,
                "geometry.backend.occt_carving",
                "BRepAlgoAPI_Cut did not complete for block " +
                    std::to_string(block.block_id))});
      }
      const TopoDS_Shape cut_shape = cut_op.Shape();
      if (!BRepCheck_Analyzer(cut_shape).IsValid()) {
        return OperationResult<ExcavationCandidateResult>::fail(
            OperationStatus::Failed,
            {Diagnostic(
                "OCCT_CUT_INVALID",
                Severity::Error,
                "geometry.backend.occt_carving",
                "OCCT cut result for block " + std::to_string(block.block_id) +
                    " is invalid")});
      }

      std::vector<TopoDS_Solid> valid_residuals;
      std::vector<double> residual_volumes;
      for (TopExp_Explorer exp(cut_shape, TopAbs_SOLID);
           exp.More();
           exp.Next()) {
        const TopoDS_Solid residual = TopoDS::Solid(exp.Current());
        const double vol = shape_volume(residual);
        if (vol > volume_tolerance) {
          valid_residuals.push_back(residual);
          residual_volumes.push_back(vol);
        }
      }

      if (valid_residuals.empty()) {
        lineage.emplace_back(
            std::vector<BlockId>{block.block_id},
            std::vector<BlockId>{},
            "removed");
        continue;
      }

      const double original_volume = shape_volume(block_shape);
      if (valid_residuals.size() == 1 &&
          std::abs(residual_volumes[0] - original_volume) <=
              std::max(vol_cmp_tol, std::abs(original_volume) * vol_cmp_tol)) {
        auto [outer_chunk, cav_chunks] = block_to_chunks(
            block, shells_by_id, faces_by_id, edges_by_id, vertices_by_id);
        if (outer_chunk.has_value()) {
          outer_chunks.push_back(std::move(*outer_chunk));
          cavities_by_block.push_back(std::move(cav_chunks));
          const BlockId child_id = next_block_id++;
          lineage.emplace_back(
              std::vector<BlockId>{block.block_id},
              std::vector<BlockId>{child_id},
              "unchanged");
          continue;
        }
      }

      const BlockId block_start = next_block_id;
      std::size_t component_count = 0;
      for (const TopoDS_Solid& residual : valid_residuals) {
        auto [outer_chunk, cav_chunks] = extract_occt_residual_shells(
            residual, tolerance, existing_face_sources);
        if (!outer_chunk.has_value()) {
          continue;
        }
        outer_chunks.push_back(std::move(*outer_chunk));
        cavities_by_block.push_back(std::move(cav_chunks));
        ++component_count;
      }

      if (component_count == 0) {
        lineage.emplace_back(
            std::vector<BlockId>{block.block_id},
            std::vector<BlockId>{},
            "removed");
        continue;
      }

      std::vector<BlockId> child_ids;
      child_ids.reserve(component_count);
      for (std::size_t k = 0; k < component_count; ++k) {
        child_ids.push_back(block_start + static_cast<BlockId>(k));
      }
      next_block_id += static_cast<BlockId>(component_count);

      const std::string change_type =
          component_count > 1 ? "split" : "modified";
      lineage.emplace_back(
          std::vector<BlockId>{block.block_id},
          std::move(child_ids),
          change_type);
    }

    if (outer_chunks.empty()) {
      return OperationResult<ExcavationCandidateResult>::fail(
          OperationStatus::Failed,
          {Diagnostic(
              "OCCT_CUT_REMOVED_ALL_BLOCKS",
              Severity::Error,
              "geometry.backend.occt_carving",
              "OCCT cut removed every rock block")});
    }

    CandidateBlockSystem carved_system = build_candidate_system_from_chunks(
        outer_chunks,
        cavities_by_block,
        candidate.model_revision,
        tolerance,
        1000);

    const double elapsed_s =
        std::chrono::duration<double>(
            std::chrono::steady_clock::now() - carve_started)
            .count();

    return OperationResult<ExcavationCandidateResult>::ok(
        ExcavationCandidateResult(
            std::move(carved_system),
            std::move(lineage),
            {{"carve_with_occt", elapsed_s}}));
  } catch (const Standard_Failure& exc) {
    return OperationResult<ExcavationCandidateResult>::fail(
        OperationStatus::Failed,
        {Diagnostic(
            "OCCT_CUT_FAILED",
            Severity::Error,
            "geometry.backend.occt_carving",
            std::string("OCCT carving failed: ") +
                (exc.GetMessageString() ? exc.GetMessageString() : "OCCT error"))});
  } catch (const std::exception& exc) {
    return OperationResult<ExcavationCandidateResult>::fail(
        OperationStatus::Failed,
        {Diagnostic(
            "OCCT_CUT_REVERSE_CONVERSION_FAILED",
            Severity::Error,
            "geometry.backend.occt_carving",
            std::string("OCCT carving failed: ") + exc.what())});
  }
#endif
}

}  // namespace rockblocks
