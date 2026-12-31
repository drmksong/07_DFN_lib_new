# Stage 2 Implementation Instruction for Copilot (Input I/O, Normalization, Intersections & Topology)

## 0. Role & Ground Rules
- You are implementing **Stage 2** of the native **C++20** port of `rockblocks` inside `cpp/`.
- **Do NOT modify any existing Python files under `src/` or `tests/`.**
- **Do NOT modify existing Stage 1 test files** (`cpp/tests/test_stage1_core.cpp`, `cpp/tests/test_exact_predicates_differential.cpp`). You may add a single small compile-smoke test (`cpp/tests/test_stage2_smoke.cpp`) if helpful; comprehensive GoogleTest + Python differential tests will be authored and executed by the review agent.
- **Dual-Mode Header-Only Pattern**: Prefix every non-template free function or out-of-class member definition in headers with `ROCKBLOCKS_INLINE`.
- **Compiler Warnings**: Zero warnings under `-Wall -Wextra -Wpedantic` with C++20.

---

## 1. New Targets & Files to Create

```text
cpp/
├── CMakeLists.txt                           # Add rockblocks_io (rockblocks::io) INTERFACE target linking rockblocks::core + nlohmann_json::nlohmann_json
└── include/rockblocks/
    ├── rockblocks.hpp                       # Include Stage 2 headers (keep rockblocks_io separate or optional)
    ├── domain/
    │   ├── intersections.hpp                # IntersectionTrace, PointContact, CoplanarOverlap, SurfaceClipResult, SurfaceIntersectionSet, IntersectionEvent, TraceNetwork
    │   └── results.hpp                      # OperationResult<T> (status, value, diagnostics) matching domain/results.py
    ├── geometry/
    │   ├── shapes.hpp                       # Box / polygon / disc construction helpers matching geometry/shapes.py
    │   └── backend.hpp                      # GeometryBackend (plane relations, plane-plane & polygon-polygon intersections, point-in-polygon, coplanar clipping) matching geometry/backend/python_backend.py
    ├── normalization/
    │   ├── policy.hpp                       # NormalizationPolicy matching normalization/policy.py
    │   ├── coplanar.hpp                     # convex_polygon_intersection, overlay_coplanar_surfaces matching normalization/coplanar.py
    │   └── service.hpp                      # NormalizationService, VertexMergeProposal matching normalization/service.py
    ├── repair/
    │   ├── policy.hpp                       # RepairPolicy matching repair/policy.py
    │   └── service.hpp                      # RepairService, RepairProposal matching repair/service.py
    ├── intersections/
    │   ├── surface_pairs.hpp                # SurfaceIntersectionService matching intersections/surface_pairs.py
    │   └── trace_network.hpp                # TraceNetworkBuilder matching intersections/trace_network.py
    ├── topology/
    │   ├── vertices.hpp                     # VertexRegistry matching topology/vertices.py
    │   └── edges.hpp                        # EdgeNetworkBuilder matching topology/edges.py
    └── io/
        └── model_io.hpp                     # JSON model reader (structured JSON + DLO example JSON such as examples/example_hdcloudjnt_tundemo_204.json) matching adapters/input/model_io.py
```

### CMake Updates (`cpp/CMakeLists.txt`)
- Keep `rockblocks_core` (`rockblocks::core`) free of `nlohmann_json` (depends only on `Eigen3::Eigen`).
- Add `rockblocks_io` (`rockblocks::io`) as an `INTERFACE` target linking `rockblocks::core` and `nlohmann_json::nlohmann_json`.

---

## 2. Detailed Module Specifications (1:1 Mirror of Python Reference)

### 2.1 `domain/results.hpp` & `domain/intersections.hpp`
- Read `src/rockblocks/domain/results.py` and `src/rockblocks/domain/intersections.py`.
- `template <typename T> struct OperationResult`:
  - `OperationStatus status`
  - `std::optional<T> value`
  - `std::vector<Diagnostic> diagnostics`
  - Helper factories: `OperationResult::ok(T)`, `OperationResult::fail(OperationStatus, std::vector<Diagnostic>)`, `bool succeeded() const`.
- Mirror all 7 types in `domain/intersections.hpp` (`IntersectionTrace`, `PointContact`, `CoplanarOverlap`, `SurfaceClipResult`, `SurfaceIntersectionSet`, `IntersectionEvent`, `TraceNetwork`) with identical fields and finiteness validation.

### 2.2 `geometry/shapes.hpp` & `geometry/backend.hpp`
- Read `src/rockblocks/geometry/shapes.py` and `src/rockblocks/geometry/backend/python_backend.py` (core geometric operations needed by normalization, intersections, and topology):
  - `plane_relation(Plane, Plane, angle_tol, dist_tol) -> PlaneRelation` (`NonParallel`, `ParallelDisjoint`, `Coplanar`, `Uncertain`)
  - `intersect_planes(Plane, Plane, ...)` → line `(origin, direction)`
  - `clip_line_to_polygon_2d(...)` / `intersect_surfaces(CuttingSurface, CuttingSurface, ...)` → trace segments, point contacts, or coplanar overlaps
  - `point_in_polygon_2d(...)` using `predicates::point_in_polygon_exact`
  - `make_box_solid(x_min, y_min, z_min, x_len, y_len, z_len)` and `make_polygonal_disc_joint(center, dip_deg, dip_dir_deg, radius, n_sides)` matching Python's exact dip/dip-direction normal convention!
    - **CRITICAL**: Check Python's exact dip / dip-direction → unit normal and polygonal disc vertex generation in `src/rockblocks/adapters/input/model_io.py` and `src/rockblocks/geometry/shapes.py` so `example_hdcloudjnt_tundemo_204.json` produces **identical** 3D polygon vertices to Python!

### 2.3 `normalization/` & `repair/`
- Read `src/rockblocks/normalization/{policy.py, coplanar.py, service.py}` and `src/rockblocks/repair/{policy.py, service.py}`.
- Enforce the **explicit input-preservation policy**:
  - Default `NormalizationPolicy`: `allow_coordinate_changes=false`, `allow_vertex_snapping=false`, `allow_coplanar_consolidation=false`, `require_source_compatibility=true`, `allow_origin_shift=false`.
  - Default `RepairPolicy`: `enabled=false`.
- Implement:
  - `NormalizationService::prepare_working_model(const SourceModel&, const NormalizationPolicy&)` (including optional `origin_shift_xyz` centering when `allow_origin_shift=true`, unit scaling `mm`/`cm` → `m`, and coplanar surface consolidation when `allow_coplanar_consolidation=true`).
  - `convex_polygon_intersection` and `overlay_coplanar_surfaces` in `normalization/coplanar.hpp`.
  - `RepairService` honoring `RepairPolicy` (opt-in disabled by default; deterministic, logged `ChangeRecord` when enabled).

### 2.4 `intersections/` (`surface_pairs.hpp`, `trace_network.hpp`)
- Read `src/rockblocks/intersections/surface_pairs.py` and `src/rockblocks/intersections/trace_network.py`.
- `SurfaceIntersectionService::compute(const WorkingModel&) -> OperationResult<SurfaceIntersectionSet>`:
  - Uses `BoundingBoxIndex` / `candidate_pairs` for AABB pre-filtering.
  - Computes pairwise traces, point contacts, and coplanar overlaps deterministically (sorted by `(surface_id_a, surface_id_b)`).
- `TraceNetworkBuilder::build(const WorkingModel&, const SurfaceIntersectionSet&) -> OperationResult<TraceNetwork>`:
  - Computes trace–trace intersection events and endpoint events on every cutting surface with deterministic ordering and exact/hybrid tolerance guards.

### 2.5 `topology/` (`vertices.hpp`, `edges.hpp`)
- Read `src/rockblocks/topology/vertices.py` and `src/rockblocks/topology/edges.py`.
- `VertexRegistry::build(const WorkingModel&, const TraceNetwork&, const NormalizationPolicy&) -> OperationResult<VertexTable>`:
  - Deduplicates/registers vertices with exact provenance (`incident_surface_ids`, `incident_trace_ids`), respecting `NormalizationPolicy` (no silent snapping when `allow_vertex_snapping=false`; explicit `OperationStatus::Uncertain` / `Unsupported` on near-tolerance or out-of-scope degeneracies just like Python!).
- `EdgeNetworkBuilder::build(const WorkingModel&, const TraceNetwork&, const VertexTable&) -> OperationResult<EdgeNetwork>`:
  - Splits every trace at all interior vertices sorted by parameter `t`, creates paired half-edges `(e, e_rev)` with `reverse_edge_id`, populates `trace_edge_ids`, and attaches `incident_surface_ids`.

### 2.6 `io/model_io.hpp` (in `rockblocks::io`)
- Read `src/rockblocks/adapters/input/model_io.py`.
- Support loading:
  1. **DLO / Example JSON** (e.g., `examples/example_hdcloudjnt_tundemo_204.json`: `geometry.domain`, `geometry.known_joints` with `center_x/y/z`, `dip_deg`, `dip_direction_deg`, `radius`, plus optional `tunnel` metadata stored in `ModelInputBundle` for Stage 5).
  2. **Structured SourceModel JSON** (direct `solid.boundary_faces` + `joints` + `length_unit` + `metadata`).
- Return `OperationResult<ModelInputBundle>` (with `SourceModel source_model` and optional `build_order`).

---

## 3. Definition of Done for Stage 2
1. `cmake -S cpp -B cpp/build -G Ninja && cmake --build cpp/build && ctest --test-dir cpp/build --output-on-failure` succeeds with **0 errors and 0 warnings**.
2. All existing Stage 1 tests (`rockblocks.smoke`, `rockblocks.stage1_core`, `rockblocks.exact_predicates_diff`) continue to pass.
3. Loading `examples/example_hdcloudjnt_tundemo_204.json` via `rockblocks::io` and running `NormalizationService -> SurfaceIntersectionService -> TraceNetworkBuilder -> VertexRegistry -> EdgeNetworkBuilder` runs cleanly in C++20.
4. No existing Python files (`src/`, `tests/`) were modified.
