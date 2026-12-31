#include <chrono>
#include <filesystem>
#include <iomanip>
#include <iostream>
#include <optional>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include <rockblocks/io/model_io.hpp>
#include <rockblocks/io/result_io.hpp>
#include <rockblocks/io/vtk_export.hpp>
#include <rockblocks/rockblocks.hpp>

namespace {

void print_usage(std::ostream& out) {
  out << "Usage: rockblocks_cli --input <model.json> [options]\n"
      << "\nOptions:\n"
      << "  --input <path>        Input JSON model file (required)\n"
      << "  --output-dir <path>   Output directory for p4.v1 bundle and artifacts\n"
      << "  --verify              Run independent 14-check verification gate\n"
      << "  --oracle              Run independent BSP&Merge reference oracle\n"
      << "  --embed               Run post-reconstruction fracture embedding\n"
      << "  --occt                Run OpenCASCADE tunnel excavation (if built with OCCT)\n"
      << "  --vtk                 Export VTK visualization mesh to output-dir/blocks.vtk\n"
      << "  --help, -h            Show this help message\n";
}

double compute_total_volume(
    const rockblocks::CandidateBlockSystem& system,
    double area_tol) {
  const rockblocks::shell_grouping_detail::ArrangementLookup lookup(
      system.arrangement);
  std::map<rockblocks::ShellId, const rockblocks::Shell*> shells;
  for (const rockblocks::Shell& sh : system.shells) {
    shells.emplace(sh.shell_id, &sh);
  }
  double total = 0.0;
  for (const rockblocks::BlockCandidate& blk : system.blocks) {
    const auto o_it = shells.find(blk.outer_shell_id);
    if (o_it == shells.end()) {
      continue;
    }
    const auto ov =
        rockblocks::verification_block_detail::independent_signed_volume(
            *o_it->second, lookup, area_tol);
    if (ov.has_value()) {
      total += *ov;
    }
    for (rockblocks::ShellId cid : blk.cavity_shell_ids) {
      const auto c_it = shells.find(cid);
      if (c_it == shells.end()) {
        continue;
      }
      const auto cv =
          rockblocks::verification_block_detail::independent_signed_volume(
              *c_it->second, lookup, area_tol);
      if (cv.has_value()) {
        total += *cv;
      }
    }
  }
  return total;
}

}  // namespace

int main(int argc, char** argv) {
  std::filesystem::path input_path;
  std::optional<std::filesystem::path> output_dir;
  bool run_verify = false;
  bool run_oracle = false;
  bool run_embed = false;
  bool run_occt = false;
  bool run_vtk = false;

  for (int i = 1; i < argc; ++i) {
    const std::string arg = argv[i];
    if (arg == "--help" || arg == "-h") {
      print_usage(std::cout);
      return 0;
    }
    if (arg == "--input" && i + 1 < argc) {
      input_path = argv[++i];
    } else if (arg == "--output-dir" && i + 1 < argc) {
      output_dir = std::filesystem::path(argv[++i]);
    } else if (arg == "--verify") {
      run_verify = true;
    } else if (arg == "--oracle") {
      run_oracle = true;
    } else if (arg == "--embed") {
      run_embed = true;
    } else if (arg == "--occt") {
      run_occt = true;
    } else if (arg == "--vtk") {
      run_vtk = true;
    } else {
      std::cerr << "Unknown or incomplete argument: " << arg << "\n";
      print_usage(std::cerr);
      return 2;
    }
  }

  if (input_path.empty()) {
    std::cerr << "Error: --input <path> is required.\n";
    print_usage(std::cerr);
    return 2;
  }

  using Clock = std::chrono::steady_clock;
  const auto t_total_start = Clock::now();
  nlohmann::json timings = nlohmann::json::object();

  // 1. Read input model bundle.
  const auto t_io = Clock::now();
  const auto bundle_res = rockblocks::io::JsonModelReader{}.read_bundle(input_path);
  timings["read_input_s"] =
      std::chrono::duration<double>(Clock::now() - t_io).count();
  if (!bundle_res.succeeded() || !bundle_res.value.has_value()) {
    std::cerr << "Failed to read input model: " << input_path << "\n";
    for (const auto& d : bundle_res.diagnostics) {
      std::cerr << "  [" << d.code << "] " << d.message << "\n";
    }
    return 1;
  }
  const auto& bundle = *bundle_res.value;
  const auto& source = bundle.source_model;

  // 2. Configure capabilities and backend.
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
  caps.occt_excavation = run_occt;

  rockblocks::ToleranceConfig tols;
  tols.position_residual_m = 1.0e-9;
  tols.angle_rad = 1.0e-9;
  tols.degenerate_area_m2 = 1.0e-12;
  tols.degenerate_volume_m3 = 1.0e-12;
  tols.snap_limit_m = 0.0;
  tols.volume_comparison_abs_m3 = 1.0e-9;
  tols.volume_comparison_rel = 1.0e-8;
  const rockblocks::GeometryBackend backend(tols, caps);

  // 3. Normalize -> Intersections -> Topology -> Reconstruction.
  const auto t_norm = Clock::now();
  const auto norm_res =
      rockblocks::NormalizationService(backend).prepare_working_model(
          source, rockblocks::NormalizationPolicy{});
  timings["normalize_s"] =
      std::chrono::duration<double>(Clock::now() - t_norm).count();
  if (!norm_res.succeeded() || !norm_res.value.has_value()) {
    std::cerr << "Normalization failed.\n";
    return 1;
  }
  rockblocks::WorkingModel working = *norm_res.value;

  const auto t_inter = Clock::now();
  const auto pair_res =
      rockblocks::SurfaceIntersectionService(backend).compute(working);
  if (!pair_res.succeeded() || !pair_res.value.has_value()) {
    std::cerr << "Surface pair intersection failed.\n";
    return 1;
  }
  const auto trace_res =
      rockblocks::TraceNetworkBuilder(backend).build(working, *pair_res.value);
  timings["intersections_s"] =
      std::chrono::duration<double>(Clock::now() - t_inter).count();
  if (!trace_res.succeeded() || !trace_res.value.has_value()) {
    std::cerr << "Trace network construction failed.\n";
    return 1;
  }

  const auto t_topo = Clock::now();
  const auto vtable_res =
      rockblocks::VertexRegistry(backend).build(working, *trace_res.value);
  if (!vtable_res.succeeded() || !vtable_res.value.has_value()) {
    std::cerr << "Vertex table construction failed.\n";
    return 1;
  }
  const auto enet_res = rockblocks::EdgeNetworkBuilder(backend).build(
      *trace_res.value, *vtable_res.value);
  timings["topology_s"] =
      std::chrono::duration<double>(Clock::now() - t_topo).count();
  if (!enet_res.succeeded() || !enet_res.value.has_value()) {
    std::cerr << "Edge network construction failed.\n";
    return 1;
  }

  const auto t_recon = Clock::now();
  const auto active_res =
      rockblocks::EdgeCleanupService{}.build_active_view(*enet_res.value);
  if (!active_res.succeeded() || !active_res.value.has_value()) {
    std::cerr << "Edge cleanup failed.\n";
    return 1;
  }
  const auto faces_res =
      rockblocks::FaceTracer(backend).trace(*active_res.value, working);
  if (!faces_res.succeeded() || !faces_res.value.has_value()) {
    std::cerr << "Face tracing failed.\n";
    return 1;
  }
  const auto clean_res =
      rockblocks::FaceCleanupService{}.classify(*faces_res.value);
  if (!clean_res.succeeded() || !clean_res.value.has_value()) {
    std::cerr << "Face cleanup failed.\n";
    return 1;
  }
  const auto shells_res =
      rockblocks::BlockTracer(backend).trace_shells(*clean_res.value, working);
  if (!shells_res.succeeded() || !shells_res.value.has_value()) {
    std::cerr << "Shell tracing failed.\n";
    return 1;
  }
  const auto group_res = rockblocks::ShellGrouper(backend).group(
      *shells_res.value, *faces_res.value, working);
  if (!group_res.succeeded() || !group_res.value.has_value()) {
    std::cerr << "Shell grouping failed.\n";
    return 1;
  }
  const auto blocks_res = rockblocks::RegionClassifier(backend).classify(
      *group_res.value, *faces_res.value, working);
  timings["reconstruction_s"] =
      std::chrono::duration<double>(Clock::now() - t_recon).count();
  if (!blocks_res.succeeded() || !blocks_res.value.has_value()) {
    std::cerr << "Region classification failed.\n";
    return 1;
  }

  rockblocks::CandidateBlockSystem candidate = *blocks_res.value;
  std::optional<rockblocks::ValidatedBlockSystem> validated;
  std::vector<rockblocks::BlockLineageEntry> lineage;
  std::optional<rockblocks::FractureEmbeddingResult> embedding;
  bool verification_passed = false;
  std::optional<bool> oracle_passed;

  const bool need_validated = run_verify || run_embed || run_occt || output_dir.has_value();
  if (need_validated) {
    const auto t_ver = Clock::now();
    const auto ifaces_res =
        rockblocks::InterfaceBuilder(backend).build(candidate, working);
    if (!ifaces_res.succeeded() || !ifaces_res.value.has_value()) {
      std::cerr << "Interface builder failed.\n";
      return 1;
    }
    const auto profile = rockblocks::create_full_verification_profile();
    const rockblocks::VerificationService verifier(backend);
    const auto rep =
        verifier.verify(source, working, candidate, *ifaces_res.value, profile);
    timings["verify_s"] =
        std::chrono::duration<double>(Clock::now() - t_ver).count();
    if (!rep.succeeded() || !rep.value.has_value()) {
      std::cerr << "Verification failed to run.\n";
      return 1;
    }
    verification_passed = rockblocks::all_passed(*rep.value);
    const auto approved =
        verifier.approve(candidate, *ifaces_res.value, *rep.value, profile);
    if (approved.succeeded() && approved.value.has_value()) {
      validated = *approved.value;
    } else if (run_verify || run_occt) {
      std::cerr << "Verification gate FAILED.\n";
      for (const auto& chk : rep.value->checks) {
        if (chk.status != rockblocks::CheckStatus::Pass) {
          std::cerr << "  FAIL [" << chk.check_id << "]";
          for (const auto& d : chk.diagnostics) {
            std::cerr << " " << d.code << ": " << d.message;
          }
          std::cerr << "\n";
        }
      }
      return 1;
    }
  }

  if (run_oracle) {
    const auto t_ora = Clock::now();
    const auto oracle_res =
        rockblocks::compute_reference_oracle(source.solid, source.joints);
    timings["oracle_s"] =
        std::chrono::duration<double>(Clock::now() - t_ora).count();
    const double cand_vol =
        compute_total_volume(candidate, tols.degenerate_area_m2);
    oracle_passed =
        oracle_res.expected_block_count == candidate.blocks.size() &&
        std::abs(oracle_res.total_volume_m3 - cand_vol) <=
            tols.volume_comparison_abs_m3 +
                tols.volume_comparison_rel * oracle_res.total_volume_m3;
  }

  if (run_occt) {
    if (!rockblocks::occt_available()) {
      std::cerr << "Error: --occt requested, but rockblocks_cli was built "
                   "with ROCKBLOCKS_WITH_OCCT=OFF.\n";
      return 1;
    }
    if (bundle.excavation_requests.empty()) {
      std::cerr << "Error: --occt requested, but input JSON has no tunnel or "
                   "excavation requests.\n";
      return 1;
    }
    const rockblocks::ExcavationService exc_service(backend);
    for (const auto& req : bundle.excavation_requests) {
      const auto t_exc = Clock::now();
      const auto exc_res = exc_service.excavate_and_verify(
          source,
          working,
          *validated,
          req,
          rockblocks::create_full_verification_profile(),
          false);
      timings["occt_excavation_s"] =
          std::chrono::duration<double>(Clock::now() - t_exc).count();
      if (!exc_res.succeeded() || !exc_res.value.has_value()) {
        std::cerr << "OCCT excavation failed for stage " << req.stage_id << ":\n";
        for (const auto& d : exc_res.diagnostics) {
          std::cerr << "  [" << d.code << "] " << d.message << "\n";
        }
        return 1;
      }
      validated = exc_res.value->validated_system;
      working = exc_res.value->working_model;
      candidate = validated->candidate_system;
      lineage = exc_res.value->candidate_result.lineage;
      verification_passed = true;
    }
  }

  if (run_embed && validated.has_value()) {
    const auto t_emb = Clock::now();
    const auto emb_res = rockblocks::FractureEmbeddingService(backend).embed(
        source, working, *validated);
    timings["embed_s"] =
        std::chrono::duration<double>(Clock::now() - t_emb).count();
    if (!emb_res.succeeded() || !emb_res.value.has_value()) {
      std::cerr << "Fracture embedding failed.\n";
      return 1;
    }
    embedding = *emb_res.value;
  }

  if (output_dir.has_value()) {
    if (validated.has_value()) {
      const auto bundle_dir = *output_dir / "bundle";
      const auto wr = rockblocks::io::BundleResultWriter{}.write(
          *validated, bundle_dir, embedding, lineage);
      if (!wr.succeeded()) {
        std::cerr << "Failed to write p4.v1 bundle to " << bundle_dir << "\n";
        return 1;
      }
    }
    if (run_vtk) {
      const auto vtk_path = *output_dir / "blocks.vtk";
      const auto vr =
          rockblocks::io::export_vtk_visualization(candidate, vtk_path);
      if (!vr.succeeded()) {
        std::cerr << "Failed to export VTK to " << vtk_path << "\n";
        return 1;
      }
    }
  }

  timings["total_s"] =
      std::chrono::duration<double>(Clock::now() - t_total_start).count();

  nlohmann::json summary{
      {"input", input_path.string()},
      {"block_count", candidate.blocks.size()},
      {"total_volume_m3",
       compute_total_volume(candidate, tols.degenerate_area_m2)},
      {"verification_passed", verification_passed},
      {"occt_enabled", rockblocks::occt_available()},
      {"stage_durations_s", timings},
  };
  if (oracle_passed.has_value()) {
    summary["oracle_passed"] = *oracle_passed;
  }
  if (embedding.has_value()) {
    summary["embedded_patch_count"] = embedding->patches.size();
  }
  if (!lineage.empty()) {
    summary["lineage_count"] = lineage.size();
  }
  std::cout << summary.dump(2) << "\n";
  return 0;
}
