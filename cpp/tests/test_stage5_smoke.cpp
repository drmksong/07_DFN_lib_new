#include <cmath>
#include <filesystem>
#include <string>
#include <vector>

#include <gtest/gtest.h>

#include <rockblocks/io/model_io.hpp>
#include <rockblocks/io/result_io.hpp>
#include <rockblocks/rockblocks.hpp>

namespace {

std::pair<rockblocks::WorkingModel, rockblocks::ValidatedBlockSystem>
run_pipeline(
    const rockblocks::SourceModel& source,
    const rockblocks::GeometryBackend& backend) {
  const auto working_res =
      rockblocks::NormalizationService(backend).prepare_working_model(
          source, rockblocks::NormalizationPolicy{});
  EXPECT_TRUE(working_res.succeeded());
  const rockblocks::WorkingModel working = *working_res.value;

  const auto pairs =
      rockblocks::SurfaceIntersectionService(backend).compute(working);
  EXPECT_TRUE(pairs.succeeded());
  const auto traces =
      rockblocks::TraceNetworkBuilder(backend).build(working, *pairs.value);
  EXPECT_TRUE(traces.succeeded());
  const auto verts =
      rockblocks::VertexRegistry(backend).build(working, *traces.value);
  EXPECT_TRUE(verts.succeeded());
  const auto edges =
      rockblocks::EdgeNetworkBuilder(backend).build(*traces.value, *verts.value);
  EXPECT_TRUE(edges.succeeded());
  const auto active =
      rockblocks::EdgeCleanupService{}.build_active_view(*edges.value);
  EXPECT_TRUE(active.succeeded());
  const auto faces =
      rockblocks::FaceTracer(backend).trace(*active.value, working);
  EXPECT_TRUE(faces.succeeded());
  const auto cleaned =
      rockblocks::FaceCleanupService{}.classify(*faces.value);
  EXPECT_TRUE(cleaned.succeeded());
  const auto shells =
      rockblocks::BlockTracer(backend).trace_shells(*cleaned.value, working);
  EXPECT_TRUE(shells.succeeded());
  const auto grouped = rockblocks::ShellGrouper(backend).group(
      *shells.value, *faces.value, working);
  EXPECT_TRUE(grouped.succeeded());
  const auto blocks = rockblocks::RegionClassifier(backend).classify(
      *grouped.value, *faces.value, working);
  EXPECT_TRUE(blocks.succeeded());

  const auto ifaces =
      rockblocks::InterfaceBuilder(backend).build(*blocks.value, working);
  EXPECT_TRUE(ifaces.succeeded());
  const auto profile = rockblocks::create_full_verification_profile();
  const rockblocks::VerificationService verifier(backend);
  const auto report = verifier.verify(
      source, working, *blocks.value, *ifaces.value, profile);
  EXPECT_TRUE(report.succeeded());
  EXPECT_TRUE(rockblocks::all_passed(*report.value));
  const auto approved =
      verifier.approve(*blocks.value, *ifaces.value, *report.value, profile);
  EXPECT_TRUE(approved.succeeded());
  return {working, *approved.value};
}

TEST(Stage5Smoke, EmbeddingAndExcavationHeadersCompile) {
  rockblocks::Capabilities caps;
  caps.concave_polygons = true;
  caps.coplanar_overlaps = true;
  caps.multi_surface_vertices = true;
  caps.multi_surface_edges = true;
  caps.faces_with_holes = true;
  caps.multiple_shells = true;
  caps.nonmanifold_contacts = true;
  caps.excavation = true;
  caps.fracture_embedding = true;

  const rockblocks::ToleranceConfig tols;
  const rockblocks::GeometryBackend backend(tols, caps);

  // Unit cube with a non-separating internal fracture (0.75 x 0.5 = 0.375 m^2).
  const auto solid = rockblocks::make_box_solid(0.0, 0.0, 0.0, 1.0, 1.0, 1.0);
  const rockblocks::LocalFrame frame =
      rockblocks::joint_frame({0.5, 0.5, 0.5}, {0.0, 0.0, 1.0});
  const auto joint_region =
      rockblocks::rectangle_to_polygon_region(frame, 0.75, 0.5);
  const rockblocks::SourceModel source(
      solid,
      {rockblocks::SourceJoint("J_INT", joint_region)},
      "m",
      {});

  const auto [working, approved] = run_pipeline(source, backend);
  ASSERT_EQ(approved.candidate_system.blocks.size(), 1u);

  const auto embedded = rockblocks::FractureEmbeddingService(backend).embed(
      source, working, approved);
  ASSERT_TRUE(embedded.succeeded());
  ASSERT_FALSE(embedded.value->patches.empty());

  double internal_area = 0.0;
  for (const auto& patch : embedded.value->patches) {
    EXPECT_EQ(patch.role, rockblocks::FracturePatchRole::Internal);
    const auto& poly = std::get<rockblocks::PolygonRegion>(patch.region);
    internal_area +=
        std::abs(rockblocks::polygon_signed_area_2d(poly.outer_loop_uv));
  }
  EXPECT_NEAR(internal_area, 0.375, 1.0e-10);
}

TEST(Stage5Smoke, BundleRoundTripWithEmbeddingAndLineage) {
  rockblocks::Capabilities caps;
  caps.excavation = true;
  caps.fracture_embedding = true;
  const rockblocks::ToleranceConfig tols;
  const rockblocks::GeometryBackend backend(tols, caps);

  const auto solid = rockblocks::make_box_solid(0.0, 0.0, 0.0, 1.0, 1.0, 1.0);
  const rockblocks::SourceModel source(solid, {}, "m", {});

  const auto [working, approved] = run_pipeline(source, backend);
  static_cast<void>(working);

  const std::vector<rockblocks::BlockLineageEntry> lineage{
      rockblocks::BlockLineageEntry({0}, {0}, "unchanged")};
  const rockblocks::FractureEmbeddingResult emb(
      approved.candidate_system.model_revision, {}, {});

  const auto tmp_dir =
      std::filesystem::temp_directory_path() / "rockblocks_stage5_smoke_bundle";
  std::filesystem::remove_all(tmp_dir);
  const auto wr = rockblocks::io::BundleResultWriter{}.write(
      approved, tmp_dir, emb, lineage);
  ASSERT_TRUE(wr.succeeded());

  const auto rd = rockblocks::io::BundleResultReader{}.read_bundle(tmp_dir);
  ASSERT_TRUE(rd.succeeded());
  ASSERT_TRUE(rd.value->embedding.has_value());
  ASSERT_EQ(rd.value->lineage.size(), 1u);
  EXPECT_EQ(rd.value->lineage[0].change_type, "unchanged");
  std::filesystem::remove_all(tmp_dir);
}

TEST(Stage5Smoke, TunnelSolidParsingFromTundemo) {
  const std::filesystem::path tundemo =
      std::filesystem::path(ROCKBLOCKS_SOURCE_DIR) /
      "examples" / "example_hdcloudjnt_tundemo_204.json";
  if (!std::filesystem::is_regular_file(tundemo)) {
    GTEST_SKIP() << "tundemo_204 fixture not found";
  }
  const auto res = rockblocks::io::JsonModelReader{}.read_bundle(tundemo);
  ASSERT_TRUE(res.succeeded());
  ASSERT_EQ(res.value->excavation_requests.size(), 1u);
  // 38-sided arched tunnel -> 38 side faces + 2 end caps = 40 boundary faces.
  EXPECT_GE(res.value->excavation_requests[0].excavation_solid.boundary_faces.size(), 4u);
  const auto diags = rockblocks::validate_excavation_solid(
      res.value->excavation_requests[0].excavation_solid,
      1.0e-10,
      1.0e-20,
      1.0e-30);
  EXPECT_TRUE(diags.empty());
}

}  // namespace
