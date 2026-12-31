# Stage 5 Implementation Specification (Fracture Re-Embedding, Optional Native OCCT Carving, Standalone CLI & Library Packaging)

## 0. Role & Ground Rules
- You are implementing **Stage 5 (Final Stage)** of the native **C++20** port of `rockblocks` inside `cpp/`.
- **Do NOT modify any existing Python files under `src/` or `tests/`.**
- **Do NOT modify any existing Stage 1–4 test files** (`test_smoke.cpp`, `test_stage1_core.cpp`, `test_exact_predicates_differential.cpp`, `test_stage2_smoke.cpp`, `test_stage2_differential.cpp`, `test_stage3_smoke.cpp`, `test_stage3_differential.cpp`, `test_stage4_smoke.cpp`, `test_stage4_comprehensive.cpp`). You may add a single minimal compile-smoke test (`cpp/tests/test_stage5_smoke.cpp`); comprehensive GoogleTest + Python differential tests (including full `tundemo_204` `567 → 557` OCCT carving + 14-check re-verification + lineage + `find_package(rockblocks)` install test) will be authored and executed by the independent reviewer agent.
- **Dual-Mode Header-Only Pattern**: Prefix every non-template free function or out-of-class member definition in headers with `ROCKBLOCKS_INLINE`.
- **Compiler Warnings**: Zero warnings under `-Wall -Wextra -Wpedantic` with C++20 (including when `ROCKBLOCKS_WITH_OCCT=ON` — mark OCCT includes `SYSTEM` so third-party OCCT header warnings do not pollute our build!).

---

## 1. New Files & Targets to Create

```text
cpp/
├── CMakeLists.txt                              # Add rockblocks::occt (optional), rockblocks_cli, dual-mode static lib (ROCKBLOCKS_HEADER_ONLY=OFF), and install/export rules
├── cmake/
│   └── rockblocksConfig.cmake.in               # CMake package config for find_package(rockblocks)
├── src/
│   └── rockblocks_core.cpp                     # Compiled TU when ROCKBLOCKS_HEADER_ONLY=OFF
├── cli/
│   └── rockblocks_cli.cpp                      # Standalone native CLI binary
└── include/rockblocks/
    ├── rockblocks.hpp                          # Include Stage 5 core headers (domain/embedding, domain/excavation, embedding/*, excavation/service)
    ├── domain/
    │   ├── embedding.hpp                       # EmbeddedFracturePatch, FractureEmbeddingResult
    │   └── excavation.hpp                      # BlockLineageEntry, ExcavationRequest, ExcavationCandidateResult, ExcavationValidationResult, ExcavationSequenceResult
    ├── embedding/
    │   ├── clipping.hpp                        # BlockFaceMesh, block_face_meshes, clip_surface_to_block
    │   └── service.hpp                         # FractureEmbeddingService
    ├── excavation/
    │   ├── service.hpp                         # align_excavation_solid_to_working, validate_excavation_solid, ExcavationService
    │   └── occt_carving.hpp                    # Native C++ OpenCASCADE concave carving (compiled when ROCKBLOCKS_WITH_OCCT=1)
    └── io/
        ├── model_io.hpp                        # Extend DLO JSON reader to also populate ModelInputBundle::excavation_requests from `geometry.tunnel` (polygon/circular extrusion matching Python model_io.py!)
        └── result_io.hpp                       # Extend BundleResultWriter / BundleResultReader with optional `lineage.json` and `embedding.json` + SHA-256 verification
```

---

## 2. Detailed Module Specifications

### 2.1 `domain/embedding.hpp` & `domain/excavation.hpp`
- Mirror `src/rockblocks/domain/embedding.py` and `src/rockblocks/domain/excavation.py` 1:1:
  - `EmbeddedFracturePatch { std::string patch_ref; BlockId block_id; SourceId source_joint_id; SurfaceRegion region; FracturePatchRole role; std::optional<FaceId> interface_face_id; }`
  - `FractureEmbeddingResult { std::string model_revision; std::vector<EmbeddedFracturePatch> patches; std::vector<std::string> lower_dimensional_contact_refs; }`
  - `BlockLineageEntry { std::vector<BlockId> parent_block_ids; std::vector<BlockId> child_block_ids; std::string change_type; }` (`"unchanged"`, `"modified"`, `"split"`, `"removed"`)
  - `ExcavationRequest { std::string stage_id; SourceSolid excavation_solid; std::string length_unit = "m"; std::optional<std::array<double, 3>> origin_shift_xyz; }`
  - `ExcavationCandidateResult { CandidateBlockSystem candidate_system; std::vector<BlockLineageEntry> lineage; std::vector<std::pair<std::string, double>> stage_durations_s; }`
  - `ExcavationValidationResult { ExcavationCandidateResult candidate_result; ValidatedBlockSystem validated_system; WorkingModel working_model; std::optional<FractureEmbeddingResult> embedding; }`

### 2.2 `embedding/clipping.hpp` & `embedding/service.hpp`
- Read `src/rockblocks/fracture_embedding/clipping.py` and `src/rockblocks/fracture_embedding/service.py`.
- `FractureEmbeddingService(GeometryBackend backend)`:
  - `embed(const SourceModel& source, const WorkingModel& working, const ValidatedBlockSystem& validated) -> OperationResult<FractureEmbeddingResult>`
  - Clips every finite `SourceJoint` polygon against each AABB-overlapping verified block, splitting it into 2D sub-polygons classified as:
    - `FracturePatchRole::SharedInterface` (coplanar with a shared interface face between two blocks, linking `interface_face_id`),
    - `FracturePatchRole::Internal` (strictly inside a single block — non-separating internal crack),
    - `FracturePatchRole::Exposed` (coplanar with an exterior or excavation free face),
    - `FracturePatchRole::LowerDimensionalContact` (edge/vertex grazing contact).
  - Preserves 100% of finite fracture area (e.g. a non-separating half-plane joint inside a unit cube preserves `0.375 / 0.375 m²` internal area, zero area residual).

### 2.3 `io/model_io.hpp` Tunnel Excavation Request Parsing
- Read how `src/rockblocks/adapters/input/model_io.py` converts `geometry.tunnel` (including `profile: "polygon"` with `tunnel_polygon_xz_m`, `axis`, `length`, `center_x/y/z`, `axis_angle_deg`) into an `ExcavationRequest` (`SourceSolid` prism extrusion with outward-oriented boundary faces).
- Populate `ModelInputBundle::excavation_requests` so reading `examples/example_hdcloudjnt_tundemo_204.json` produces the **exact same 38-sided arched tunnel `ExcavationRequest`** as Python!

### 2.4 `excavation/occt_carving.hpp` (`rockblocks::occt`, Optional `ROCKBLOCKS_WITH_OCCT`)
- Read `src/rockblocks/geometry/backend/occt_carving.py` carefully!
- In `cpp/CMakeLists.txt`:
  - When `ROCKBLOCKS_WITH_OCCT` is `ON`:
    - `find_package(OpenCASCADE REQUIRED)`
    - Add `rockblocks_occt` (`rockblocks::occt`) INTERFACE library linking `rockblocks::core` and the required OCCT libraries (`TKernel`, `TKMath`, `TKG2d`, `TKG3d`, `TKGeomBase`, `TKBRep`, `TKGeomAlgo`, `TKTopAlgo`, `TKPrim`, `TKBO`, `TKShHealing`, `TKBool`), with `${OpenCASCADE_INCLUDE_DIR}` marked `SYSTEM`.
    - Define `ROCKBLOCKS_WITH_OCCT=1` on `rockblocks_occt`.
- Implement `carve_with_occt(const ValidatedBlockSystem& validated, const WorkingModel& working, const ExcavationRequest& request, const GeometryBackend& backend) -> OperationResult<ExcavationCandidateResult>`:
  1. Precompute `ExistingFaceSource` lookup table once per call (just like the optimized Python version!).
  2. Build the excavation `TopoDS_Solid` from `request.excavation_solid` via `BRepBuilderAPI_MakePolygon` → `BRepBuilderAPI_MakeFace` → `BRepBuilderAPI_Sewing` → `BRepBuilderAPI_MakeSolid` (orienting outward with `BRepLib::OrientClosedSolid`).
  3. For each block in `validated.candidate_system`:
     - AABB pre-filter against the excavation solid's AABB: if disjoint, keep block **unchanged** immediately (fast path, `change_type = "unchanged"`).
     - Otherwise, build the block's `TopoDS_Solid` (respecting `FaceUse::orientation == -1` vertex walk reversal and inner hole wires!), run `BRepAlgoAPI_Cut(block_solid, excavation_solid)`, extract resulting `TopAbs_SOLID` components with volume `> degenerate_volume_m3`:
       - 0 solids → `"removed"`
       - 1 solid with volume ≈ original volume (within `volume_comparison_abs_m3`) → `"unchanged"` (keep original block geometry)
       - 1 solid with reduced volume → `"modified"`
       - ≥ 2 solids → `"split"`
  4. Reconstruct the unified post-excavation `CandidateBlockSystem` (`VertexTable`, `EdgeNetwork`, `FaceArrangement`, `Shell`s, `BlockCandidate`s) with exact `EXCAVATION_FREE_FACE` vs `JOINT_INTERFACE` / `ORIGINAL_EXTERIOR` face provenance and `stage_durations_s` (`carve_with_occt`).
- Implement `ExcavationService::excavate_and_verify(...)` which runs `carve_with_occt`, rebuilds `SharedInterface`s (`InterfaceBuilder`), and runs the mandatory post-carving **14-check `VerificationService`** gate!

### 2.5 `cli/rockblocks_cli.cpp` & Dual-Mode Library Packaging
- **`cpp/cli/rockblocks_cli.cpp`** (`rockblocks_cli` executable):
  - Flags: `--input <path>`, `--output-dir <path>`, `--verify`, `--oracle`, `--embed`, `--occt` (if built with OCCT), `--vtk`, `--help`.
  - Prints a clean JSON/text summary of block count, total volume, verification gate pass/fail, and stage timings.
- **Dual-Mode Packaging in `cpp/CMakeLists.txt`**:
  - When `ROCKBLOCKS_HEADER_ONLY=OFF`: build `rockblocks_core` as a `STATIC` library compiling `cpp/src/rockblocks_core.cpp` (which defines `ROCKBLOCKS_HEADER_ONLY=0` and includes `<rockblocks/rockblocks.hpp>`), while keeping `ROCKBLOCKS_HEADER_ONLY=ON` as the default `INTERFACE` library.
  - Add `GNUInstallDirs` + `CMakePackageConfigHelpers` (`rockblocksConfig.cmake`, `rockblocksConfigVersion.cmake`, `rockblocksTargets.cmake`) so `cmake --install` produces a relocatable package usable via `find_package(rockblocks REQUIRED)`.

---

## 3. Definition of Done for Stage 5
1. Default header-only build (`ROCKBLOCKS_HEADER_ONLY=ON`, `ROCKBLOCKS_WITH_OCCT=OFF`): `cmake -S cpp -B cpp/build -G Ninja && cmake --build cpp/build && ctest --test-dir cpp/build --output-on-failure` passes with **0 warnings**.
2. OCCT build (`ROCKBLOCKS_WITH_OCCT=ON` with `-DCMAKE_PREFIX_PATH="/opt/homebrew;/Users/myungkyusong/.conda/envs/dlo-cq"`): compiles `rockblocks::occt` and `rockblocks_cli` with **0 warnings**.
3. All existing Stage 1–4 tests pass untouched; no Python files (`src/`, `tests/`) were modified.
