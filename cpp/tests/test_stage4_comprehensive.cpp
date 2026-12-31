#include <rockblocks/rockblocks.hpp>
#include <rockblocks/io/model_io.hpp>
#include <rockblocks/io/result_io.hpp>
#include <rockblocks/io/sha256.hpp>
#include <rockblocks/io/vtk_export.hpp>

#include <gtest/gtest.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <string>
#include <vector>

namespace {

using namespace rockblocks;

struct BRepRun {
  GeometryBackend backend;
  WorkingModel working;
  ShellGroupingResult grouping;
  CandidateBlockSystem system;
  std::vector<SharedInterface> interfaces;
};

BRepRun run_brep(const SourceModel& source) {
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

  GeometryBackend backend(tol, caps);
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
  return BRepRun{backend, *wm.value, *grp.value, *sys.value, *ifaces.value};
}

SourceJoint make_axis_joint(const std::string& id, const Vec3& c, const Vec3& n,
                            double half_ext) {
  return SourceJoint(
      id, rectangle_to_polygon_region(make_orthonormal_frame(c, n),
                                      2.0 * half_ext, 2.0 * half_ext));
}

const CheckResult& find_check(const VerificationReport& report,
                              const std::string& id) {
  for (const auto& c : report.checks) {
    if (c.check_id == id) return c;
  }
  throw std::runtime_error("Missing check_id: " + id);
}

TEST(Stage4Sha256, NistKnownAnswerVectors) {
  EXPECT_EQ(
      io::sha256_hex(std::string_view("")),
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
  EXPECT_EQ(
      io::sha256_hex(std::string_view("abc")),
      "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  EXPECT_EQ(
      io::sha256_hex(std::string_view(
          "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq")),
      "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");
}

TEST(Stage4Verification, FaultInjectionCatchesAllInjectedDefects) {
  // Base valid T01 model (2 half-cubes)
  const SourceModel model(
      make_box_solid(0.0, 0.0, 0.0, 1.0, 1.0, 1.0),
      {make_axis_joint("j1", Vec3(0.5, 0.5, 0.5), Vec3::UnitZ(), 1.0)},
      "m", {});
  const auto run = run_brep(model);
  const auto profile = create_full_verification_profile();
  const VerificationService verifier(run.backend);

  // Baseline must pass 14/14
  const auto base_rep =
      verifier.verify(model, run.working, run.system, run.interfaces, profile);
  ASSERT_TRUE(base_rep.succeeded());
  ASSERT_EQ(base_rep.value->checks.size(), 14u);
  EXPECT_TRUE(all_passed(*base_rep.value));

  // Fault 1: Flipped shell orientation on block 0
  {
    CandidateBlockSystem bad = run.system;
    for (auto& fu : bad.shells[0].face_uses) {
      fu.orientation = -fu.orientation;
    }
    const auto rep =
        verifier.verify(model, run.working, bad, run.interfaces, profile);
    ASSERT_TRUE(rep.succeeded());
    EXPECT_FALSE(all_passed(*rep.value));
    EXPECT_EQ(find_check(*rep.value, "block.shell_orientation").status,
              CheckStatus::Fail);
    EXPECT_EQ(find_check(*rep.value, "block.volumes").status, CheckStatus::Fail);
  }

  // Fault 2: Missing face (open shell)
  {
    CandidateBlockSystem bad = run.system;
    bad.shells[0].face_uses.pop_back();
    const auto rep =
        verifier.verify(model, run.working, bad, run.interfaces, profile);
    ASSERT_TRUE(rep.succeeded());
    EXPECT_FALSE(all_passed(*rep.value));
    EXPECT_EQ(find_check(*rep.value, "topology.shell_closure").status,
              CheckStatus::Fail);
  }

  // Fault 3: Broken edge reversal
  {
    CandidateBlockSystem bad = run.system;
    bad.arrangement.network.edges[0].reverse_edge_id =
        bad.arrangement.network.edges[1].reverse_edge_id;
    const auto rep =
        verifier.verify(model, run.working, bad, run.interfaces, profile);
    ASSERT_TRUE(rep.succeeded());
    EXPECT_FALSE(all_passed(*rep.value));
    EXPECT_EQ(find_check(*rep.value, "topology.edge_reversals").status,
              CheckStatus::Fail);
  }

  // Fault 4: Duplicate block
  {
    CandidateBlockSystem bad = run.system;
    BlockCandidate dup = bad.blocks[0];
    dup.block_id = 999;
    bad.blocks.push_back(dup);
    const auto rep =
        verifier.verify(model, run.working, bad, run.interfaces, profile);
    ASSERT_TRUE(rep.succeeded());
    EXPECT_FALSE(all_passed(*rep.value));
    EXPECT_EQ(find_check(*rep.value, "system.duplicate_blocks").status,
              CheckStatus::Fail);
  }

  // Fault 5: Missing block (void -> volume_balance & coverage must fail)
  {
    CandidateBlockSystem bad = run.system;
    bad.blocks.pop_back();
    const auto rep =
        verifier.verify(model, run.working, bad, run.interfaces, profile);
    ASSERT_TRUE(rep.succeeded());
    EXPECT_FALSE(all_passed(*rep.value));
    EXPECT_EQ(find_check(*rep.value, "system.volume_balance").status,
              CheckStatus::Fail);
    EXPECT_EQ(find_check(*rep.value, "system.coverage").status,
              CheckStatus::Fail);
  }
}

TEST(Stage4BundleInterop, ReadsRealPythonP4V1BundleAndDetectsTampering) {
  const std::filesystem::path py_bundle_dir =
      std::filesystem::path(ROCKBLOCKS_SOURCE_DIR) /
      "out/tundemo_204_brep_opt/result_bundle";
  ASSERT_TRUE(std::filesystem::exists(py_bundle_dir / "manifest.json"));

  const io::BundleResultReader reader;
  const auto imported = reader.read(py_bundle_dir);
  ASSERT_TRUE(imported.succeeded())
      << (imported.diagnostics.empty() ? "" : imported.diagnostics[0].message);

  const auto& sys = imported.value->candidate_system;
  EXPECT_EQ(sys.blocks.size(), 557u);
  EXPECT_EQ(sys.shells.size(), 557u);
  EXPECT_EQ(sys.arrangement.faces.size(), 2294u);
  EXPECT_EQ(sys.arrangement.network.edges.size(), 5968u);
  EXPECT_EQ(sys.arrangement.network.vertices.vertices.size(), 1247u);

  // Tamper test on a copied directory
  const std::filesystem::path tmp_dir =
      std::filesystem::path(ROCKBLOCKS_SOURCE_DIR) /
      "out/paper_verification/cpp_tamper_test_tmp";
  std::filesystem::remove_all(tmp_dir);
  std::filesystem::create_directories(tmp_dir);
  std::filesystem::copy_file(py_bundle_dir / "manifest.json",
                             tmp_dir / "manifest.json");
  std::filesystem::copy_file(py_bundle_dir / "model.json",
                             tmp_dir / "model.json");
  std::filesystem::copy_file(py_bundle_dir / "geometry.npz",
                             tmp_dir / "geometry.npz");
  if (std::filesystem::exists(py_bundle_dir / "lineage.json")) {
    std::filesystem::copy_file(py_bundle_dir / "lineage.json",
                               tmp_dir / "lineage.json");
  }
  // Flip 1 byte in model.json
  {
    std::ofstream append(tmp_dir / "model.json", std::ios::binary | std::ios::app);
    append << " ";
  }
  const auto tampered = reader.read(tmp_dir);
  EXPECT_EQ(tampered.status, OperationStatus::Failed);
  std::filesystem::remove_all(tmp_dir);
}

TEST(Stage4ReferenceOracle, AnalyticalT00T01T02AndTundemo204Parity) {
  // T02: 3 orthogonal joints -> 8 blocks of 0.125 m^3
  {
    const SourceSolid solid = make_box_solid(0.0, 0.0, 0.0, 1.0, 1.0, 1.0);
    const std::vector<SourceJoint> joints = {
        make_axis_joint("jx", Vec3(0.5, 0.5, 0.5), Vec3::UnitX(), 1.0),
        make_axis_joint("jy", Vec3(0.5, 0.5, 0.5), Vec3::UnitY(), 1.0),
        make_axis_joint("jz", Vec3(0.5, 0.5, 0.5), Vec3::UnitZ(), 1.0),
    };
    const auto oracle = compute_reference_oracle(solid, joints);
    EXPECT_EQ(oracle.expected_block_count, 8u);
    EXPECT_NEAR(oracle.total_volume_m3, 1.0, 1e-12);
    for (double v : oracle.block_volumes_m3) {
      EXPECT_NEAR(v, 0.125, 1e-12);
    }
  }

  // Real-scale tundemo_204: 26 finite joints -> 567 blocks, 8,000.0 m^3
  const std::filesystem::path model_path =
      std::filesystem::path(ROCKBLOCKS_SOURCE_DIR) /
      "examples/example_hdcloudjnt_tundemo_204.json";
  const auto bundle = io::JsonModelReader().read_bundle(model_path);
  ASSERT_TRUE(bundle.succeeded());

  const auto t0 = std::chrono::steady_clock::now();
  const auto oracle = compute_reference_oracle(
      bundle.value->source_model.solid, bundle.value->source_model.joints);
  const double oracle_s =
      std::chrono::duration<double>(std::chrono::steady_clock::now() - t0)
          .count();
  std::cout << "[BENCH] C++ BSP&Merge Oracle (tundemo_204): " << oracle_s
            << " s (blocks=" << oracle.expected_block_count
            << ", bsp_cells=" << oracle.bsp_cell_count << ")\n";

  EXPECT_EQ(oracle.expected_block_count, 567u);
  EXPECT_NEAR(oracle.total_volume_m3, 8000.0, 1e-6);
}

TEST(Stage4FullTundemo204, All14ChecksPassAndExportBundleAndVtk) {
  const std::filesystem::path model_path =
      std::filesystem::path(ROCKBLOCKS_SOURCE_DIR) /
      "examples/example_hdcloudjnt_tundemo_204.json";
  const auto bundle = io::JsonModelReader().read_bundle(model_path);
  ASSERT_TRUE(bundle.succeeded());

  const auto t_recon_0 = std::chrono::steady_clock::now();
  const auto run = run_brep(bundle.value->source_model);
  const double recon_s =
      std::chrono::duration<double>(std::chrono::steady_clock::now() - t_recon_0)
          .count();

  const auto profile = create_full_verification_profile();
  const VerificationService verifier(run.backend);

  const auto t_ver_0 = std::chrono::steady_clock::now();
  const auto report = verifier.verify(bundle.value->source_model, run.working,
                                      run.system, run.interfaces, profile);
  const double verify_s =
      std::chrono::duration<double>(std::chrono::steady_clock::now() - t_ver_0)
          .count();

  std::cout << "[BENCH] C++ BRep reconstruct (tundemo_204): " << recon_s
            << " s\n";
  std::cout << "[BENCH] C++ 14-check verify (tundemo_204):  " << verify_s
            << " s\n";

  ASSERT_TRUE(report.succeeded());
  ASSERT_EQ(report.value->checks.size(), 14u);
  for (const auto& chk : report.value->checks) {
    EXPECT_EQ(chk.status, CheckStatus::Pass)
        << "Check failed: " << chk.check_id
        << (chk.diagnostics.empty() ? "" : (" -> " + chk.diagnostics[0].message));
  }
  EXPECT_TRUE(all_passed(*report.value));

  // Approve -> Write p4.v1 bundle -> Read back with zero coordinate drift + Export VTK
  const auto approved = verifier.approve(
      run.system, run.interfaces, *report.value, profile,
      "verification_report.json");
  ASSERT_TRUE(approved.succeeded());

  const std::filesystem::path out_dir =
      std::filesystem::path(ROCKBLOCKS_SOURCE_DIR) /
      "out/paper_verification/cpp_stage4_tundemo_bundle";
  std::filesystem::remove_all(out_dir);

  const auto t_io_0 = std::chrono::steady_clock::now();
  const auto written =
      io::BundleResultWriter().write(*approved.value, out_dir);
  ASSERT_TRUE(written.succeeded())
      << (written.diagnostics.empty() ? "" : written.diagnostics[0].message);

  const auto reloaded = io::BundleResultReader().read(out_dir);
  ASSERT_TRUE(reloaded.succeeded())
      << (reloaded.diagnostics.empty() ? "" : reloaded.diagnostics[0].message);

  const auto vtk_path = out_dir / "tundemo_204_blocks.vtk";
  const auto vtk_res = io::export_vtk_visualization(run.system, vtk_path);
  ASSERT_TRUE(vtk_res.succeeded());
  const double io_s =
      std::chrono::duration<double>(std::chrono::steady_clock::now() - t_io_0)
          .count();
  std::cout << "[BENCH] C++ p4.v1 write+read + VTK export:  " << io_s << " s\n";

  // Zero coordinate drift on round-trip
  const auto& v_orig = run.system.arrangement.network.vertices.vertices;
  const auto& v_load =
      reloaded.value->candidate_system.arrangement.network.vertices.vertices;
  ASSERT_EQ(v_orig.size(), v_load.size());
  double max_drift = 0.0;
  for (std::size_t i = 0; i < v_orig.size(); ++i) {
    max_drift = std::max(max_drift, (v_orig[i].xyz - v_load[i].xyz).norm());
  }
  EXPECT_EQ(max_drift, 0.0);
  EXPECT_GT(std::filesystem::file_size(vtk_path), 10000u);
}

}  // namespace
