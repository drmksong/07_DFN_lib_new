#include <gtest/gtest.h>

#include <cmath>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

#include <rockblocks/io/npz.hpp>
#include <rockblocks/io/result_io.hpp>
#include <rockblocks/io/sha256.hpp>
#include <rockblocks/io/vtk_export.hpp>
#include <rockblocks/rockblocks.hpp>

namespace {

using namespace rockblocks;

SourceBoundaryFace make_box_face(
    const std::string& id,
    const std::vector<Vec3>& pts,
    const Vec3& outward_hint) {
  Vec3 normal = Vec3::Zero();
  for (std::size_t i = 0; i < pts.size(); ++i) {
    normal += pts[i].cross(pts[(i + 1) % pts.size()]);
  }
  normal.normalize();
  std::vector<Vec3> ordered = pts;
  if (normal.dot(outward_hint) < 0.0) {
    std::reverse(ordered.begin(), ordered.end());
    normal = -normal;
  }
  const LocalFrame frame = make_orthonormal_frame(ordered.front(), normal);
  std::vector<Vec2> uv;
  uv.reserve(ordered.size());
  for (const Vec3& p : ordered) {
    uv.push_back(project_to_uv(frame, p));
  }
  return SourceBoundaryFace(id, PolygonRegion(frame, std::move(uv)));
}

SourceModel make_two_block_box() {
  SourceSolid solid({
      make_box_face("B0", {{0, 0, 0}, {0, 0, 2}, {0, 2, 2}, {0, 2, 0}}, {-1, 0, 0}),
      make_box_face("B1", {{2, 0, 0}, {2, 2, 0}, {2, 2, 2}, {2, 0, 2}}, {1, 0, 0}),
      make_box_face("B2", {{0, 0, 0}, {2, 0, 0}, {2, 0, 2}, {0, 0, 2}}, {0, -1, 0}),
      make_box_face("B3", {{0, 2, 0}, {0, 2, 2}, {2, 2, 2}, {2, 2, 0}}, {0, 1, 0}),
      make_box_face("B4", {{0, 0, 0}, {0, 2, 0}, {2, 2, 0}, {2, 0, 0}}, {0, 0, -1}),
      make_box_face("B5", {{0, 0, 2}, {2, 0, 2}, {2, 2, 2}, {0, 2, 2}}, {0, 0, 1}),
  });
  const LocalFrame joint_frame =
      make_orthonormal_frame(Vec3(1.0, 1.0, 1.0), Vec3(1.0, 0.0, 0.0));
  const std::vector<Vec2> joint_uv{{-2, -2}, {2, -2}, {2, 2}, {-2, 2}};
  std::vector<SourceJoint> joints{
      SourceJoint("J0", PolygonRegion(joint_frame, joint_uv))};
  return SourceModel(std::move(solid), std::move(joints), "m", {});
}

}  // namespace

TEST(Stage4Smoke, Sha256AndNpzRoundTrip) {
  EXPECT_EQ(
      io::sha256_hex("abc"),
      "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");

  const auto tmp_dir =
      std::filesystem::temp_directory_path() / "rockblocks_stage4_smoke_npz";
  std::filesystem::remove_all(tmp_dir);
  std::filesystem::create_directories(tmp_dir);

  const std::vector<double> fvals{1.0, 2.5, -3.25, 4.0, 5.0, 6.0};
  const std::vector<std::int64_t> ivals{10, 20, 30};
  std::map<std::string, io::NpyArray> arrays;
  arrays.emplace("pts", io::NpyArray::from_float64(fvals, {2, 3}));
  arrays.emplace("ids", io::NpyArray::from_int64(ivals, {3}));

  for (bool compress : {false, true}) {
    const auto npz_path = tmp_dir / (compress ? "c.npz" : "s.npz");
    io::write_npz(npz_path, arrays, compress);
    const auto loaded = io::read_npz(npz_path);
    ASSERT_EQ(loaded.size(), 2u);
    EXPECT_EQ(loaded.at("pts").as_float64(), fvals);
    EXPECT_EQ(loaded.at("ids").as_int64(), ivals);
  }
  std::filesystem::remove_all(tmp_dir);
}

TEST(Stage4Smoke, VerifyOracleBundleAndVtk) {
  const SourceModel source = make_two_block_box();

  const ReferenceOracleResult oracle =
      compute_reference_oracle(source.solid, source.joints);
  EXPECT_EQ(oracle.expected_block_count, 2u);
  EXPECT_NEAR(oracle.total_volume_m3, 8.0, 1.0e-9);

  GeometryBackend backend;
  NormalizationService norm(backend);
  const auto working_res =
      norm.prepare_working_model(source, NormalizationPolicy{});
  ASSERT_TRUE(working_res.succeeded());
  const WorkingModel& working = *working_res.value;

  const auto pair_res = SurfaceIntersectionService(backend).compute(working);
  ASSERT_TRUE(pair_res.succeeded());
  const auto trace_res =
      TraceNetworkBuilder(backend).build(working, *pair_res.value);
  ASSERT_TRUE(trace_res.succeeded());
  const auto vert_res =
      VertexRegistry(backend).build(working, *trace_res.value);
  ASSERT_TRUE(vert_res.succeeded());
  const auto edge_res =
      EdgeNetworkBuilder(backend).build(*trace_res.value, *vert_res.value);
  ASSERT_TRUE(edge_res.succeeded());
  const auto active_res = EdgeCleanupService().build_active_view(*edge_res.value);
  ASSERT_TRUE(active_res.succeeded());
  const auto face_res = FaceTracer(backend).trace(*active_res.value, working);
  ASSERT_TRUE(face_res.succeeded());
  const auto clean_res = FaceCleanupService().classify(*face_res.value);
  ASSERT_TRUE(clean_res.succeeded());
  const auto shells_res =
      BlockTracer(backend).trace_shells(*clean_res.value, working);
  ASSERT_TRUE(shells_res.succeeded());
  const auto group_res =
      ShellGrouper(backend).group(*shells_res.value, *face_res.value, working);
  ASSERT_TRUE(group_res.succeeded());
  const auto cand_res =
      RegionClassifier(backend).classify(*group_res.value, *face_res.value, working);
  ASSERT_TRUE(cand_res.succeeded());
  const auto iface_res =
      InterfaceBuilder(backend).build(*cand_res.value, working);
  ASSERT_TRUE(iface_res.succeeded());

  VerificationService verifier(backend);
  const VerificationProfile full_profile = create_full_verification_profile();
  EXPECT_EQ(full_profile.required_check_ids.size(), 14u);
  const VerificationProfile fast_profile = create_fast_verification_profile();
  EXPECT_EQ(fast_profile.required_check_ids.size(), 11u);

  const auto report_res = verifier.verify(
      source, working, *cand_res.value, *iface_res.value, full_profile);
  ASSERT_TRUE(report_res.succeeded());
  EXPECT_TRUE(all_passed(*report_res.value));

  const auto validated_res = verifier.approve(
      *cand_res.value, *iface_res.value, *report_res.value, full_profile);
  ASSERT_TRUE(validated_res.succeeded());

  const auto tmp_dir =
      std::filesystem::temp_directory_path() / "rockblocks_stage4_smoke_bundle";
  std::filesystem::remove_all(tmp_dir);

  io::BundleResultWriter writer;
  const auto write_res = writer.write(*validated_res.value, tmp_dir);
  ASSERT_TRUE(write_res.succeeded());

  io::BundleResultReader reader;
  const auto read_res = reader.read(tmp_dir);
  ASSERT_TRUE(read_res.succeeded());
  EXPECT_EQ(read_res.value->candidate_system.blocks.size(), 2u);

  const auto vtk_path = tmp_dir / "blocks.vtk";
  const auto vtk_res =
      io::export_vtk_visualization(*cand_res.value, vtk_path);
  ASSERT_TRUE(vtk_res.succeeded());
  EXPECT_TRUE(std::filesystem::is_regular_file(vtk_path));

  std::filesystem::remove_all(tmp_dir);
}
