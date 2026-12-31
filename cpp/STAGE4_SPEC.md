# Stage 4 Implementation Specification (Independent 14-Check Verification Gate, BSP&Merge Oracle & `p4.v1` Bundle I/O)

## 0. Role & Ground Rules
- You are implementing **Stage 4** of the native **C++20** port of `rockblocks` inside `cpp/`.
- **Do NOT modify any existing Python files under `src/` or `tests/`.**
- **Do NOT modify any existing Stage 1–3 test files** (`test_smoke.cpp`, `test_stage1_core.cpp`, `test_exact_predicates_differential.cpp`, `test_stage2_smoke.cpp`, `test_stage2_differential.cpp`, `test_stage3_smoke.cpp`, `test_stage3_differential.cpp`). You may add a single small compile-smoke test (`cpp/tests/test_stage4_smoke.cpp`); comprehensive GoogleTest + Python differential tests will be authored and executed by the independent reviewer agent.
- **Dual-Mode Header-Only Pattern**: Prefix every non-template free function or out-of-class member definition in headers with `ROCKBLOCKS_INLINE`.
- **Compiler Warnings**: Zero warnings under `-Wall -Wextra -Wpedantic` with C++20.

---

## 1. New Files to Create

```text
cpp/
├── CMakeLists.txt                              # Link ZLIB::ZLIB (find_package(ZLIB REQUIRED)) onto rockblocks_io for compressed NPZ read/write support
└── include/rockblocks/
    ├── rockblocks.hpp                          # Include Stage 4 verification headers
    ├── verification/
    │   ├── input_checks.hpp                    # check_source_model ("input.source_model")
    │   ├── topology_checks.hpp                 # check_edge_reversals, check_shell_closure, check_vertex_neighborhoods
    │   ├── geometry_checks.hpp                 # check_geometric_incidence, check_self_intersections
    │   ├── block_checks.hpp                    # check_block_connectedness, check_block_volumes, check_shell_orientation
    │   ├── system_checks.hpp                   # check_coverage, check_duplicate_blocks, check_interface_consistency, check_interior_overlaps, check_volume_balance
    │   ├── reference_oracle.hpp                # Supporting-plane BSP + finite-extent coplanar cell merging (compute_reference_oracle)
    │   └── service.hpp                         # VerificationService, create_full_verification_profile (14 checks), create_fast_verification_profile (11 checks)
    └── io/
        ├── sha256.hpp                          # Pure C++20 SHA-256 hex digest (zero external deps)
        ├── npz.hpp                             # Pure C++20 NPY v1.0 + ZIP (.npz) reader/writer (supports stored + zlib-deflated entries via ZLIB)
        ├── result_io.hpp                       # BundleResultWriter, BundleResultReader ("rockblocks-json-npz", format_version "p4.v1", SHA-256 manifest verification)
        └── vtk_export.hpp                      # VtkVisualizationExporter / export_vtk_visualization (ASCII legacy .vtk polydata)
```

---

## 2. Detailed Module Specifications (1:1 Mirror of Python Reference)

### 2.1 14-Check Independent Verification Gate (`verification/*.hpp`)
Read the corresponding Python files under `src/rockblocks/verification/` and mirror **all 14 check IDs** and diagnostic semantics accurately:

1. **`input_checks.hpp`** (`src/rockblocks/verification/input_checks.py`):
   - `check_source_model(const SourceModel& source, const ToleranceConfig& tol)` → check_id `"input.source_model"`.
   - Validates non-empty boundary faces, finite coordinates, valid polygon areas (`> degenerate_area_m2`), non-zero normals, and closed exterior boundary.

2. **`topology_checks.hpp`** (`src/rockblocks/verification/topology_checks.py`):
   - `check_edge_reversals(const EdgeNetwork& network)` → `"topology.edge_reversals"`: every edge has a matching `reverse_edge_id` with swapped `(start_vertex_id, end_vertex_id)` and involution `rev(rev(e)) == e`.
   - `check_shell_closure(const CandidateBlockSystem& system, bool allow_holes = false, bool allow_pinch_edges = false)` → `"topology.shell_closure"`: every shell's oriented directed half-edges cancel in exact opposite pairs `(e, rev(e))` with zero unmatched boundary edges.
   - `check_vertex_neighborhoods(const CandidateBlockSystem& system, bool allow_holes = false, bool allow_pinch_edges = false)` → `"topology.vertex_neighborhoods"`: every vertex on each shell has a valid closed manifold umbrella (or controlled pinch-vertex fan when `allow_pinch_edges=true`).

3. **`geometry_checks.hpp`** (`src/rockblocks/verification/geometry_checks.py`):
   - `check_geometric_incidence(const CandidateBlockSystem& system, const WorkingModel& working, const GeometryBackend& backend)` → `"geometry.incidence"`: every vertex of every active face lies on its support surface plane within `position_residual_m` (or scaled tolerance).
   - `check_self_intersections(const CandidateBlockSystem& system, const GeometryBackend& backend)` → `"geometry.self_intersections"`:
     - Uses `candidate_pairs` (Sweep-and-Prune AABB) to pre-filter face pairs so `tundemo_204` (`4,469` faces) runs in milliseconds!
     - Checks non-adjacent face-triangle pairs for proper 3D interior triangle–triangle intersections (excluding shared vertices/edges).

4. **`block_checks.hpp`** (`src/rockblocks/verification/block_checks.py`):
   - `check_block_connectedness(const CandidateBlockSystem& system, const GeometryBackend& backend)` → `"block.connectedness"`: each block's outer shell face-use graph is edge-connected (single connected component).
   - `check_block_volumes(const CandidateBlockSystem& system, const GeometryBackend& backend)` → `"block.volumes"`: every block has net volume `> degenerate_volume_m3` (outer shell positive, cavity shells negative, net positive).
   - `check_shell_orientation(const CandidateBlockSystem& system, const GeometryBackend& backend)` → `"block.shell_orientation"`: every outer shell has strictly positive signed volume (outward normals) and every cavity shell has strictly negative signed volume (inward normals).

5. **`system_checks.hpp`** (`src/rockblocks/verification/system_checks.py`):
   - `check_duplicate_blocks(const CandidateBlockSystem& system, const GeometryBackend& backend)` → `"system.duplicate_blocks"`: no two blocks share the exact same sorted face-set or identical shell.
   - `check_interface_consistency(const CandidateBlockSystem& system, std::span<const SharedInterface> interfaces, const WorkingModel& working)` → `"system.interface_consistency"`: every active face in `system` has a consistent `SharedInterface` entry matching its incident block sides (1 interior block + 1 exterior, or 2 distinct blocks with opposite orientations `+1`/`-1`).
   - `check_interior_overlaps(const CandidateBlockSystem& system, const GeometryBackend& backend)` → `"system.interior_overlaps"`:
     - Uses `candidate_pairs` (Sweep-and-Prune AABB) over all block AABBs to pre-filter overlapping block pairs!
     - For each overlapping AABB pair `(bi, bj)`, checks whether an interior sample point of `bi` lies strictly inside `bj` (or vice versa) or triangles penetrate the other block's interior.
   - `check_volume_balance(const CandidateBlockSystem& system, const WorkingModel& working, const GeometryBackend& backend)` → `"system.volume_balance"`: sum of all block volumes matches the exterior solid volume within `max(volume_comparison_abs_m3, volume_comparison_rel * ref_volume)`.
   - `check_coverage(const CandidateBlockSystem& system, const WorkingModel& working, const GeometryBackend& backend)` → `"system.coverage"`: deterministic interior grid/ray sample points inside the exterior domain are covered by at least one block (zero missing-block voids, catching compensating-error defects!).

6. **`service.hpp`** (`src/rockblocks/verification/service.py`):
   - `create_full_verification_profile()` → `VerificationProfile("paper-p4", {all 14 check IDs}, 10000)`
   - `create_fast_verification_profile()` → `VerificationProfile("fast_dev", {11 check IDs}, 10000)`
   - `VerificationService(GeometryBackend backend)`:
     - `verify(const SourceModel&, const WorkingModel&, const CandidateBlockSystem&, std::span<const SharedInterface>, const VerificationProfile&) -> OperationResult<VerificationReport>`
     - Runs all required checks in profile order, returns `OperationResult::ok(report)` (with every check `CheckStatus::Pass` / `Fail` / `Indeterminate` / `NotRun`), plus helper `bool all_passed(const VerificationReport&)`.

### 2.2 Optional BSP&Merge Oracle (`verification/reference_oracle.hpp`)
- Read `src/rockblocks/verification/reference_oracle.py`.
- Implement `compute_reference_oracle(const SourceSolid& solid, std::span<const SourceJoint> joints, double tolerance = 1e-9) -> ReferenceOracleResult`:
  - Starts from the convex exterior bounding polyhedron (from `solid.boundary_faces` half-spaces).
  - Iteratively splits convex cells along each joint's infinite supporting plane (Sutherland–Hodgman 3D convex polyhedron half-space clipping).
  - Merges adjacent convex cells across shared planar walls that are **NOT** covered by any finite joint polygon (union-find connected components over non-separating walls).
  - Returns `ReferenceOracleResult` (`expected_block_count`, sorted `block_volumes_m3`, `total_volume_m3`, `merged_groups`, `bsp_cell_count`, `retained_separating_wall_count`).

### 2.3 Solver-Neutral `p4.v1` Bundle I/O & VTK Export (`io/{sha256.hpp, npz.hpp, result_io.hpp, vtk_export.hpp}`)
- Read `src/rockblocks/adapters/output/result_io.py` and `spec/05_Solver_Integration_Spec.md`.
- **`io/sha256.hpp`**: Pure C++20 FIPS 180-4 SHA-256 (`sha256_hex(std::span<const std::uint8_t>)`, `sha256_file(const std::filesystem::path&)`).
- **`io/npz.hpp`**:
  - Reads/writes NumPy `.npy` v1.0 arrays (`<f8` float64 and `<i8` int64, 1D and 2D C-contiguous).
  - Reads/writes `.npz` (ZIP archive containing `*.npy` entries): supports both method 0 (stored) and method 8 (deflate via `ZLIB::ZLIB`) on read, and writes valid standard ZIP `.npz` readable by Python `numpy.load(...)`!
- **`io/result_io.hpp`**:
  - `BundleResultWriter::write(const ValidatedBlockSystem&, const std::filesystem::path& dir)` writes `manifest.json`, `model.json`, and `geometry.npz` matching Python's **exact `p4.v1` schema**:
    - `manifest.json`: `format_name="rockblocks-json-npz"`, `format_version="p4.v1"`, `model_revision`, `verification_profile_id`, `verification_report_ref`, `file_refs`, `sha256` map.
    - `model.json`: `format_name`, `format_version`, `model_revision`, `candidate`, `interfaces`, `verification`.
    - `geometry.npz`: all 14 arrays (`vertex_xyz`, `vertex_ids`, `edge_ids`, `edge_start_vertex_ids`, `edge_end_vertex_ids`, `edge_reverse_ids`, `face_ids`, `outer_loop_edge_ids`, `outer_loop_offsets`, `shell_ids`, `shell_face_use_face_ids`, `shell_face_use_orientations`, `shell_face_use_offsets`, `block_ids`).
  - `BundleResultReader::read(const std::filesystem::path& dir)` verifies **every SHA-256 hash in `manifest.json`** (returning `OperationStatus::Failed` on tampering/mismatch!) and restores `ValidatedBlockSystem` with zero coordinate drift (`max |Δx| = 0.0`).
- **`io/vtk_export.hpp`**:
  - `export_vtk_visualization(const CandidateBlockSystem&, const std::filesystem::path& output_vtk)` exports a valid legacy ASCII `.vtk` `POLYDATA` mesh with triangulated block faces and `block_id` cell scalars.

---

## 3. Definition of Done for Stage 4
1. `cmake -S cpp -B cpp/build -G Ninja && cmake --build cpp/build && ctest --test-dir cpp/build --output-on-failure` succeeds with **0 errors and 0 compiler warnings**.
2. All existing Stage 1–3 tests continue to pass untouched.
3. `rockblocks_stage4_smoke` compiles and passes cleanly.
4. No existing Python files (`src/`, `tests/`) were modified.
