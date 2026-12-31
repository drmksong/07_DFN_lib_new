#include <rockblocks/io/model_io.hpp>
#include <rockblocks/intersections/surface_pairs.hpp>
#include <rockblocks/intersections/trace_network.hpp>
#include <rockblocks/normalization/service.hpp>
#include <rockblocks/reconstruction/block_tracing.hpp>
#include <rockblocks/reconstruction/edge_cleanup.hpp>
#include <rockblocks/reconstruction/face_cleanup.hpp>
#include <rockblocks/reconstruction/face_tracing.hpp>
#include <rockblocks/reconstruction/region_classification.hpp>
#include <rockblocks/reconstruction/shell_grouping.hpp>
#include <rockblocks/topology/edges.hpp>
#include <rockblocks/topology/interfaces.hpp>
#include <rockblocks/topology/vertices.hpp>

#include <gtest/gtest.h>
#include <nlohmann/json.hpp>

#include <cmath>
#include <filesystem>
#include <fstream>
#include <numeric>
#include <set>
#include <string>
#include <vector>

namespace {

using namespace rockblocks;

struct FullBRepOutputs {
  WorkingModel working;
  SurfaceEdgeView active_view;
  FaceArrangement arrangement;
  FaceCleanupResult cleanup;
  std::vector<Shell> traced_shells;
  ShellGroupingResult grouping;
  CandidateBlockSystem candidate_system;
  std::vector<SharedInterface> interfaces;
};

FullBRepOutputs run_brep_pipeline(const SourceModel& source) {
  Capabilities caps;
  caps.concave_polygons = true;
  caps.coplanar_overlaps = true;
  caps.multi_surface_vertices = true;
  caps.multi_surface_edges = true;
  caps.faces_with_holes = true;
  caps.multiple_shells = true;
  caps.nonmanifold_contacts = true;
  ToleranceConfig tol;
  tol.position_residual_m = 1e-9;
  tol.angle_rad = 1e-9;
  tol.degenerate_area_m2 = 1e-12;
  tol.degenerate_volume_m3 = 1e-12;
  tol.snap_limit_m = 0.0;
  tol.volume_comparison_abs_m3 = 1e-9;
  tol.volume_comparison_rel = 1e-8;
  const GeometryBackend backend(tol, caps);

  const NormalizationService norm(backend);
  const auto wm = norm.prepare_working_model(source, NormalizationPolicy{});
  EXPECT_TRUE(wm.succeeded());

  const auto si = SurfaceIntersectionService(backend).compute(*wm.value);
  EXPECT_TRUE(si.succeeded());

  const auto tn = TraceNetworkBuilder(backend).build(*wm.value, *si.value);
  EXPECT_TRUE(tn.succeeded());

  const auto vt = VertexRegistry(backend).build(*wm.value, *tn.value);
  EXPECT_TRUE(vt.succeeded());

  const auto en = EdgeNetworkBuilder(backend).build(*tn.value, *vt.value);
  EXPECT_TRUE(en.succeeded());

  const auto av = EdgeCleanupService().build_active_view(*en.value);
  EXPECT_TRUE(av.succeeded());

  const auto fa = FaceTracer(backend).trace(*av.value, *wm.value);
  EXPECT_TRUE(fa.succeeded());

  const auto fc = FaceCleanupService().classify(*fa.value);
  EXPECT_TRUE(fc.succeeded());

  const auto shells = BlockTracer(backend).trace_shells(*fc.value, *wm.value);
  if (!shells.succeeded()) {
    std::string diag_msg = "status=" + std::string(to_string(shells.status));
    for (const auto& d : shells.diagnostics) {
      diag_msg += " [" + d.code + " @ " + d.stage + "]: " + d.message;
    }
    throw std::runtime_error("BlockTracer::trace_shells failed: " + diag_msg);
  }

  const auto grp =
      ShellGrouper(backend).group(*shells.value, *fa.value, *wm.value);
  EXPECT_TRUE(grp.succeeded());

  const auto sys =
      RegionClassifier(backend).classify(*grp.value, *fa.value, *wm.value);
  EXPECT_TRUE(sys.succeeded());

  const auto ifaces = InterfaceBuilder(backend).build(*sys.value, *wm.value);
  if (!ifaces.succeeded()) {
    std::string diag_msg = "status=" + std::string(to_string(ifaces.status)) +
        " blocks=" + std::to_string(sys.value->blocks.size()) +
        " shells=" + std::to_string(shells.value->size()) +
        " faces=" + std::to_string(fa.value->faces.size());
    for (const auto& d : ifaces.diagnostics) {
      diag_msg += " [" + d.code + " @ " + d.stage + "]: " + d.message;
    }
    throw std::runtime_error("InterfaceBuilder::build failed: " + diag_msg);
  }

  return FullBRepOutputs{
      *wm.value,     *av.value,  *fa.value,  *fc.value,
      *shells.value, *grp.value, *sys.value, *ifaces.value,
  };
}

SourceJoint make_axis_plane_joint(
    const std::string& id,
    const Vec3& center,
    const Vec3& normal,
    double half_extent) {
  return SourceJoint(
      id,
      rectangle_to_polygon_region(
          make_orthonormal_frame(center, normal),
          2.0 * half_extent,
          2.0 * half_extent));
}

nlohmann::json load_stage3_golden() {
  const std::string path =
      std::string(ROCKBLOCKS_TEST_FIXTURE_DIR) + "/stage3_golden.json";
  std::ifstream in(path);
  if (!in.is_open()) {
    throw std::runtime_error("Failed to open Stage 3 golden fixture: " + path);
  }
  nlohmann::json data;
  in >> data;
  return data;
}

TEST(Stage3Analytical, T00EmptyUnitCube) {
  const SourceModel model(
      make_box_solid(0.0, 0.0, 0.0, 1.0, 1.0, 1.0), {}, "m", {});
  const auto out = run_brep_pipeline(model);
  ASSERT_EQ(out.candidate_system.blocks.size(), 1u);
  const ShellId sid = out.candidate_system.blocks[0].outer_shell_id;
  EXPECT_NEAR(out.grouping.signed_volume_m3_by_shell.at(sid), 1.0, 1e-12);
  EXPECT_EQ(out.interfaces.size(), 6u);
  for (const auto& iface : out.interfaces) {
    EXPECT_TRUE(iface.boundary_roles.contains(BoundaryRole::OriginalExterior));
  }
}

TEST(Stage3Analytical, T01SingleThroughJointGivesTwoHalves) {
  const std::vector<SourceJoint> joints = {
      make_axis_plane_joint("j1", Vec3(0.5, 0.5, 0.5), Vec3::UnitZ(), 1.0),
  };
  const SourceModel model(
      make_box_solid(0.0, 0.0, 0.0, 1.0, 1.0, 1.0), joints, "m", {});
  const auto out = run_brep_pipeline(model);
  ASSERT_EQ(out.candidate_system.blocks.size(), 2u);
  double total_v = 0.0;
  for (const auto& b : out.candidate_system.blocks) {
    const double v = out.grouping.signed_volume_m3_by_shell.at(b.outer_shell_id);
    EXPECT_NEAR(v, 0.5, 1e-12);
    total_v += v;
  }
  EXPECT_NEAR(total_v, 1.0, 1e-12);

  int joint_ifaces = 0;
  for (const auto& iface : out.interfaces) {
    if (iface.boundary_roles.contains(BoundaryRole::JointInterface)) {
      ++joint_ifaces;
      EXPECT_TRUE(iface.side_a.block_id.has_value());
      EXPECT_TRUE(iface.side_b.block_id.has_value());
    }
  }
  EXPECT_EQ(joint_ifaces, 1);
}

TEST(Stage3Analytical, T02ThreeOrthogonalJointsGiveEightOctants) {
  const std::vector<SourceJoint> joints = {
      make_axis_plane_joint("jx", Vec3(0.5, 0.5, 0.5), Vec3::UnitX(), 1.0),
      make_axis_plane_joint("jy", Vec3(0.5, 0.5, 0.5), Vec3::UnitY(), 1.0),
      make_axis_plane_joint("jz", Vec3(0.5, 0.5, 0.5), Vec3::UnitZ(), 1.0),
  };
  const SourceModel model(
      make_box_solid(0.0, 0.0, 0.0, 1.0, 1.0, 1.0), joints, "m", {});
  const auto out = run_brep_pipeline(model);
  ASSERT_EQ(out.candidate_system.blocks.size(), 8u);
  double total_v = 0.0;
  for (const auto& b : out.candidate_system.blocks) {
    const double v = out.grouping.signed_volume_m3_by_shell.at(b.outer_shell_id);
    EXPECT_NEAR(v, 0.125, 1e-12);
    total_v += v;
  }
  EXPECT_NEAR(total_v, 1.0, 1e-12);

  int joint_ifaces = 0;
  for (const auto& iface : out.interfaces) {
    if (iface.boundary_roles.contains(BoundaryRole::JointInterface)) {
      ++joint_ifaces;
    }
  }
  EXPECT_EQ(joint_ifaces, 12);
}

TEST(Stage3Differential, Tundemo204MatchesPython567BlocksAndInterfaces) {
  const nlohmann::json g = load_stage3_golden().at("tundemo_204");

  const std::filesystem::path model_path =
      std::filesystem::path(ROCKBLOCKS_SOURCE_DIR) /
      "examples/example_hdcloudjnt_tundemo_204.json";
  const io::JsonModelReader reader;
  const auto bundle = reader.read_bundle(model_path);
  ASSERT_TRUE(bundle.succeeded());

  const auto out = run_brep_pipeline(bundle.value->source_model);

  // Stage-by-stage exact count parity against Python checkpoints
  EXPECT_EQ(out.arrangement.faces.size(),
            g.at("face_tracing").at("faces").get<std::size_t>());
  EXPECT_EQ(out.cleanup.active_face_ids.size(),
            g.at("face_cleanup").at("active_face_ids").get<std::size_t>());
  EXPECT_EQ(out.cleanup.excluded_face_ids.size(),
            g.at("face_cleanup").at("excluded_face_ids").get<std::size_t>());
  EXPECT_EQ(out.cleanup.unresolved_face_ids.size(),
            g.at("face_cleanup").at("unresolved_face_ids").get<std::size_t>());
  EXPECT_EQ(out.traced_shells.size(),
            g.at("block_tracing").at("items").get<std::size_t>());
  EXPECT_EQ(out.grouping.shells.size(),
            g.at("shell_grouping").at("shells").get<std::size_t>());
  ASSERT_EQ(out.candidate_system.blocks.size(),
            g.at("region_classification").at("blocks").get<std::size_t>());
  EXPECT_EQ(out.interfaces.size(),
            g.at("interfaces").at("items").get<std::size_t>());

  // Volume conservation: 20 x 20 x 20 = 8,000.0 m^3
  double total_v = 0.0;
  std::set<BlockId> seen_ids;
  for (const auto& b : out.candidate_system.blocks) {
    EXPECT_TRUE(seen_ids.insert(b.block_id).second);
    double v = out.grouping.signed_volume_m3_by_shell.at(b.outer_shell_id);
    for (ShellId cav : b.cavity_shell_ids) {
      v += out.grouping.signed_volume_m3_by_shell.at(cav);
    }
    EXPECT_GT(v, 0.0) << "Non-positive volume on block " << b.block_id;
    total_v += v;
  }
  EXPECT_NEAR(total_v, 8000.0, 1e-8);
}

}  // namespace
