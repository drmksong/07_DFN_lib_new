#include <rockblocks/rockblocks.hpp>
#include <rockblocks/io/model_io.hpp>
#include <rockblocks/io/result_io.hpp>
#include <rockblocks/io/vtk_export.hpp>

#include <gtest/gtest.h>

#include <chrono>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <map>
#include <string>
#include <vector>

namespace {

using namespace rockblocks;

GeometryBackend make_prod_backend() {
  Capabilities caps;
  caps.concave_polygons = true;
  caps.coplanar_overlaps = true;
  caps.multi_surface_vertices = true;
  caps.multi_surface_edges = true;
  caps.faces_with_holes = true;
  caps.multiple_shells = true;
  caps.nonmanifold_contacts = true;
  caps.excavation = true;
  caps.fracture_embedding = true;
#if defined(ROCKBLOCKS_WITH_OCCT) && ROCKBLOCKS_WITH_OCCT
  caps.occt_excavation = true;
#endif

  ToleranceConfig tol;
  tol.position_residual_m = 1e-9;
  tol.angle_rad = 1e-9;
  tol.degenerate_area_m2 = 1e-12;
  tol.degenerate_volume_m3 = 1e-12;
  tol.snap_limit_m = 0.0;
  tol.volume_comparison_abs_m3 = 1e-9;
  tol.volume_comparison_rel = 1e-8;
  return GeometryBackend(tol, caps);
}

struct VerifiedRun {
  GeometryBackend backend;
  WorkingModel working;
  ValidatedBlockSystem validated;
};

VerifiedRun run_verified_brep(const SourceModel& source) {
  const GeometryBackend backend = make_prod_backend();
  const auto wm = NormalizationService(backend).prepare_working_model(
      source, NormalizationPolicy{});
  if (!wm.succeeded()) throw std::runtime_error("prepare_working_model failed");
  const auto si = SurfaceIntersectionService(backend).compute(*wm.value);
  if (!si.succeeded()) throw std::runtime_error("surface_pairs failed");
  const auto tn = TraceNetworkBuilder(backend).build(*wm.value, *si.value);
  if (!tn.succeeded()) throw std::runtime_error("trace_network failed");
  const auto vt = VertexRegistry(backend).build(*wm.value, *tn.value);
  if (!vt.succeeded()) throw std::runtime_error("vertices failed");
  const auto en = EdgeNetworkBuilder(backend).build(*tn.value, *vt.value);
  if (!en.succeeded()) throw std::runtime_error("edges failed");
  const auto av = EdgeCleanupService().build_active_view(*en.value);
  if (!av.succeeded()) throw std::runtime_error("edge_cleanup failed");
  const auto fa = FaceTracer(backend).trace(*av.value, *wm.value);
  if (!fa.succeeded()) throw std::runtime_error("face_tracing failed");
  const auto fc = FaceCleanupService().classify(*fa.value);
  if (!fc.succeeded()) throw std::runtime_error("face_cleanup failed");
  const auto sh = BlockTracer(backend).trace_shells(*fc.value, *wm.value);
  if (!sh.succeeded()) throw std::runtime_error("block_tracing failed");
  const auto grp = ShellGrouper(backend).group(*sh.value, *fa.value, *wm.value);
  if (!grp.succeeded()) throw std::runtime_error("shell_grouping failed");
  const auto sys =
      RegionClassifier(backend).classify(*grp.value, *fa.value, *wm.value);
  if (!sys.succeeded()) throw std::runtime_error("region_classification failed");
  const auto ifaces = InterfaceBuilder(backend).build(*sys.value, *wm.value);
  if (!ifaces.succeeded()) throw std::runtime_error("interfaces failed");

  const auto profile = create_full_verification_profile();
  const VerificationService verifier(backend);
  const auto rep =
      verifier.verify(source, *wm.value, *sys.value, *ifaces.value, profile);
  if (!rep.succeeded() || !all_passed(*rep.value)) {
    throw std::runtime_error("pre-excavation verification failed");
  }
  const auto approved = verifier.approve(
      *sys.value, *ifaces.value, *rep.value, profile,
      "verification_report.json");
  if (!approved.succeeded()) throw std::runtime_error("approval failed");
  return VerifiedRun{backend, *wm.value, *approved.value};
}

TEST(Stage5Embedding, InternalNonSeparatingFracturePreservesExactArea) {
  // SV-M02 style: unit cube [0,1]^3 with a non-separating internal horizontal
  // fracture patch [0.25, 0.75] x [0.25, 1.0] at z = 0.5 -> area = 0.375 m^2
  const LocalFrame jframe =
      make_orthonormal_frame(Vec3(0.5, 0.625, 0.5), Vec3::UnitZ());
  const PolygonRegion jpoly(
      jframe, {{-0.25, -0.375}, {0.25, -0.375}, {0.25, 0.375}, {-0.25, 0.375}});
  const SourceModel source(
      make_box_solid(0.0, 0.0, 0.0, 1.0, 1.0, 1.0),
      {SourceJoint("internal_j1", jpoly)}, "m", {});

  const auto run = run_verified_brep(source);
  ASSERT_EQ(run.validated.candidate_system.blocks.size(), 1u);

  const FractureEmbeddingService embedder(run.backend);
  const auto emb = embedder.embed(source, run.working, run.validated);
  ASSERT_TRUE(emb.succeeded())
      << (emb.diagnostics.empty() ? "" : emb.diagnostics[0].message);

  double internal_area = 0.0;
  for (const auto& patch : emb.value->patches) {
    if (patch.role == FracturePatchRole::Internal &&
        std::holds_alternative<PolygonRegion>(patch.region)) {
      const auto& pr = std::get<PolygonRegion>(patch.region);
      internal_area += std::abs(polygon_signed_area_2d(pr.outer_loop_uv));
    }
  }
  EXPECT_NEAR(internal_area, 0.375, 1e-10);
}

#if defined(ROCKBLOCKS_WITH_OCCT) && ROCKBLOCKS_WITH_OCCT
TEST(Stage5OcctExcavation, Tundemo204MatchesPython557BlocksLineageAnd14Checks) {
  ASSERT_TRUE(occt_available());

  const std::filesystem::path model_path =
      std::filesystem::path(ROCKBLOCKS_SOURCE_DIR) /
      "examples/example_hdcloudjnt_tundemo_204.json";
  const auto bundle = io::JsonModelReader().read_bundle(model_path);
  ASSERT_TRUE(bundle.succeeded());
  ASSERT_EQ(bundle.value->excavation_requests.size(), 1u);

  const auto t0 = std::chrono::steady_clock::now();
  const auto run = run_verified_brep(bundle.value->source_model);
  const double pre_s =
      std::chrono::duration<double>(std::chrono::steady_clock::now() - t0)
          .count();
  ASSERT_EQ(run.validated.candidate_system.blocks.size(), 567u);

  const ExcavationService exc_svc(run.backend);
  const auto profile = create_full_verification_profile();
  const auto t1 = std::chrono::steady_clock::now();
  const auto exc = exc_svc.excavate_and_verify(
      bundle.value->source_model, run.working, run.validated,
      bundle.value->excavation_requests[0], profile);
  const double exc_s =
      std::chrono::duration<double>(std::chrono::steady_clock::now() - t1)
          .count();

  ASSERT_TRUE(exc.succeeded())
      << (exc.diagnostics.empty() ? "" : exc.diagnostics[0].message);

  const auto& post_sys = exc.value->validated_system.candidate_system;
  EXPECT_EQ(post_sys.blocks.size(), 557u);

  // Verify exact lineage counts matching Python: 458 unchanged, 93 modified, 3 split (-> 6 children), 13 removed
  std::map<std::string, int> lineage_counts;
  int split_children = 0;
  for (const auto& entry : exc.value->candidate_result.lineage) {
    lineage_counts[entry.change_type]++;
    if (entry.change_type == "split") {
      split_children += static_cast<int>(entry.child_block_ids.size());
    }
  }
  EXPECT_EQ(lineage_counts["unchanged"], 458);
  EXPECT_EQ(lineage_counts["modified"], 93);
  EXPECT_EQ(lineage_counts["split"], 3);
  EXPECT_EQ(split_children, 6);
  EXPECT_EQ(lineage_counts["removed"], 13);

  // Verify total volume = 6,539.2006 m^3 directly via independent signed volume
  const shell_grouping_detail::ArrangementLookup lookup(post_sys.arrangement);
  std::map<ShellId, const Shell*> shell_map;
  for (const auto& s : post_sys.shells) {
    shell_map[s.shell_id] = &s;
  }
  double total_v = 0.0;
  for (const auto& b : post_sys.blocks) {
    const auto ov = verification_block_detail::independent_signed_volume(
        *shell_map.at(b.outer_shell_id), lookup, 1e-12);
    ASSERT_TRUE(ov.has_value());
    double v = *ov;
    for (ShellId cav : b.cavity_shell_ids) {
      const auto cv = verification_block_detail::independent_signed_volume(
          *shell_map.at(cav), lookup, 1e-12);
      ASSERT_TRUE(cv.has_value());
      v += *cv;
    }
    EXPECT_GT(v, 0.0);
    total_v += v;
  }
  EXPECT_NEAR(total_v, 6539.2006, 1e-3);

  std::cout << "[BENCH] C++ tundemo_204 pre-excav (reconstruct+14-check): "
            << pre_s << " s\n";
  std::cout << "[BENCH] C++ tundemo_204 OCCT carve + 14-check re-verify:  "
            << exc_s << " s\n";
  for (const auto& [stage, dt] : exc.value->candidate_result.stage_durations_s) {
    std::cout << "        - " << stage << ": " << dt << " s\n";
  }

  // Export post-excavation p4.v1 bundle (with lineage.json) and verify round-trip
  const std::filesystem::path out_dir =
      std::filesystem::path(ROCKBLOCKS_SOURCE_DIR) /
      "out/paper_verification/cpp_stage5_tundemo_occt_bundle";
  std::filesystem::remove_all(out_dir);
  const auto written = io::BundleResultWriter().write(
      exc.value->validated_system, out_dir, std::nullopt,
      exc.value->candidate_result.lineage);
  ASSERT_TRUE(written.succeeded());

  const auto reloaded = io::BundleResultReader().read_bundle(out_dir);
  ASSERT_TRUE(reloaded.succeeded());
  EXPECT_EQ(reloaded.value->validated.candidate_system.blocks.size(), 557u);
  EXPECT_EQ(reloaded.value->lineage.size(), 567u);
}
#endif

}  // namespace
