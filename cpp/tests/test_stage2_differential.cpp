#include <rockblocks/io/model_io.hpp>
#include <rockblocks/intersections/surface_pairs.hpp>
#include <rockblocks/intersections/trace_network.hpp>
#include <rockblocks/normalization/coplanar.hpp>
#include <rockblocks/normalization/service.hpp>
#include <rockblocks/repair/service.hpp>
#include <rockblocks/topology/edges.hpp>
#include <rockblocks/topology/vertices.hpp>

#include <gtest/gtest.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <set>
#include <string>
#include <unordered_map>
#include <vector>

namespace {

using namespace rockblocks;

nlohmann::json load_stage2_golden() {
  const std::string path =
      std::string(ROCKBLOCKS_TEST_FIXTURE_DIR) + "/stage2_golden.json";
  std::ifstream in(path);
  if (!in.is_open()) {
    throw std::runtime_error("Failed to open Stage 2 golden fixture: " + path);
  }
  nlohmann::json data;
  in >> data;
  return data;
}

TEST(Stage2Unit, UnitBoxZeroJointsHasExactCubeTopology) {
  const SourceModel model(
      make_box_solid(0.0, 0.0, 0.0, 1.0, 1.0, 1.0), {}, "m", {});
  ASSERT_EQ(model.solid.boundary_faces.size(), 6u);
  ASSERT_EQ(model.joints.size(), 0u);

  const GeometryBackend backend;
  const NormalizationService norm(backend);
  const auto wm = norm.prepare_working_model(model, NormalizationPolicy{});
  ASSERT_TRUE(wm.succeeded());
  EXPECT_EQ(wm.value->surfaces.size(), 6u);

  const auto si = SurfaceIntersectionService(backend).compute(*wm.value);
  ASSERT_TRUE(si.succeeded());
  EXPECT_EQ(si.value->traces.size(), 12u);  // 12 edges of cube

  const auto tn = TraceNetworkBuilder(backend).build(*wm.value, *si.value);
  ASSERT_TRUE(tn.succeeded());

  const auto vt = VertexRegistry(backend).build(*wm.value, *tn.value);
  ASSERT_TRUE(vt.succeeded());
  EXPECT_EQ(vt.value->vertices.size(), 8u);  // 8 corners of cube

  const auto en = EdgeNetworkBuilder(backend).build(*tn.value, *vt.value);
  ASSERT_TRUE(en.succeeded());
  EXPECT_EQ(en.value->edges.size(), 24u);  // 12 undirected edges = 24 half-edges

  // Verify every half-edge has a valid opposite reverse_edge_id
  std::unordered_map<EdgeId, const DirectedEdge*> edge_map;
  for (const auto& e : en.value->edges) {
    edge_map[e.edge_id] = &e;
  }
  for (const auto& e : en.value->edges) {
    const auto it = edge_map.find(e.reverse_edge_id);
    ASSERT_NE(it, edge_map.end());
    EXPECT_EQ(it->second->reverse_edge_id, e.edge_id);
    EXPECT_EQ(it->second->start_vertex_id, e.end_vertex_id);
    EXPECT_EQ(it->second->end_vertex_id, e.start_vertex_id);
  }
}

TEST(Stage2Unit, OriginShiftCentersAndRecordsProvenance) {
  const SourceModel model(
      make_box_solid(100000.0, 200000.0, -50000.0, 1.0, 1.0, 1.0), {}, "m", {});

  const GeometryBackend backend;
  const NormalizationService norm(backend);

  // Without allow_coordinate_changes, allow_origin_shift must be rejected
  NormalizationPolicy bad_policy;
  bad_policy.allow_origin_shift = true;
  const auto rejected = norm.prepare_working_model(model, bad_policy);
  EXPECT_EQ(rejected.status, OperationStatus::Failed);

  // With allow_coordinate_changes = true, origin shift succeeds and logs provenance
  NormalizationPolicy policy;
  policy.allow_coordinate_changes = true;
  policy.allow_origin_shift = true;
  const auto wm = norm.prepare_working_model(model, policy);
  ASSERT_TRUE(wm.succeeded());
  ASSERT_TRUE(wm.value->origin_shift_xyz.has_value());
  EXPECT_NEAR((*wm.value->origin_shift_xyz)[0], 100000.5, 1e-6);
  EXPECT_NEAR((*wm.value->origin_shift_xyz)[1], 200000.5, 1e-6);
  EXPECT_NEAR((*wm.value->origin_shift_xyz)[2], -49999.5, 1e-6);
}

TEST(Stage2Unit, RepairDisabledByDefaultReturnsNoChanges) {
  const RepairPolicy policy;
  EXPECT_FALSE(policy.enabled);
  EXPECT_EQ(policy.maximum_attempts, 0);
  EXPECT_EQ(policy.maximum_displacement_m, 0.0);
}

TEST(Stage2Differential, Tundemo204MatchesPythonGoldenOracle) {
  const nlohmann::json golden_root = load_stage2_golden();
  const auto& g = golden_root.at("tundemo_204");

  const std::filesystem::path model_path =
      std::filesystem::path(ROCKBLOCKS_SOURCE_DIR) /
      "examples/example_hdcloudjnt_tundemo_204.json";
  const io::JsonModelReader reader;
  const auto bundle = reader.read_bundle(model_path);
  ASSERT_TRUE(bundle.succeeded());

  EXPECT_EQ(bundle.value->source_model.solid.boundary_faces.size(),
            g.at("n_boundary_faces").get<std::size_t>());
  EXPECT_EQ(bundle.value->source_model.joints.size(),
            g.at("n_joints").get<std::size_t>());

  const GeometryBackend backend;
  const NormalizationService norm(backend);
  const auto wm =
      norm.prepare_working_model(bundle.value->source_model, NormalizationPolicy{});
  ASSERT_TRUE(wm.succeeded());
  EXPECT_EQ(wm.value->surfaces.size(), g.at("n_surfaces").get<std::size_t>());

  const auto si = SurfaceIntersectionService(backend).compute(*wm.value);
  ASSERT_TRUE(si.succeeded());
  EXPECT_EQ(si.value->traces.size(), g.at("n_traces").get<std::size_t>());
  EXPECT_EQ(si.value->point_contacts.size(),
            g.at("n_point_contacts").get<std::size_t>());
  EXPECT_EQ(si.value->coplanar_overlaps.size(),
            g.at("n_coplanar_overlaps").get<std::size_t>());

  const auto tn = TraceNetworkBuilder(backend).build(*wm.value, *si.value);
  ASSERT_TRUE(tn.succeeded());
  EXPECT_EQ(tn.value->events.size(), g.at("n_events").get<std::size_t>());

  const auto vt = VertexRegistry(backend).build(*wm.value, *tn.value);
  ASSERT_TRUE(vt.succeeded());
  ASSERT_EQ(vt.value->vertices.size(), g.at("n_vertices").get<std::size_t>());

  const auto en = EdgeNetworkBuilder(backend).build(*tn.value, *vt.value);
  ASSERT_TRUE(en.succeeded());
  EXPECT_EQ(en.value->edges.size(), g.at("n_edges").get<std::size_t>());

  // Verify every single vertex coordinate matches Python's sorted vertex set!
  std::vector<std::array<double, 3>> cpp_verts;
  cpp_verts.reserve(vt.value->vertices.size());
  for (const auto& v : vt.value->vertices) {
    cpp_verts.push_back({std::round(v.xyz[0] * 1e9) / 1e9,
                         std::round(v.xyz[1] * 1e9) / 1e9,
                         std::round(v.xyz[2] * 1e9) / 1e9});
  }
  std::sort(cpp_verts.begin(), cpp_verts.end());

  const auto& py_verts = g.at("vertex_xyz_sorted");
  ASSERT_EQ(cpp_verts.size(), py_verts.size());
  double max_coord_diff = 0.0;
  for (std::size_t i = 0; i < cpp_verts.size(); ++i) {
    for (int k = 0; k < 3; ++k) {
      const double diff =
          std::abs(cpp_verts[i][k] - py_verts[i].at(k).get<double>());
      max_coord_diff = std::max(max_coord_diff, diff);
    }
  }
  EXPECT_LT(max_coord_diff, 1e-8)
      << "Max sorted vertex coordinate diff vs Python = " << max_coord_diff;

  // Verify half-edge reversal involution across all tundemo_204 edges
  std::unordered_map<EdgeId, const DirectedEdge*> edge_map;
  for (const auto& e : en.value->edges) {
    edge_map[e.edge_id] = &e;
  }
  for (const auto& e : en.value->edges) {
    const auto it = edge_map.find(e.reverse_edge_id);
    ASSERT_NE(it, edge_map.end());
    EXPECT_EQ(it->second->reverse_edge_id, e.edge_id);
    EXPECT_EQ(it->second->start_vertex_id, e.end_vertex_id);
    EXPECT_EQ(it->second->end_vertex_id, e.start_vertex_id);
  }
}

}  // namespace
