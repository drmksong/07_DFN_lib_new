# Stage 3 Implementation Instruction for Copilot (BRep Reconstruction Engine & Adjacency Interfaces)

## 0. Role & Ground Rules
- You are implementing **Stage 3** of the native **C++20** port of `rockblocks` inside `cpp/`.
- **Do NOT modify any existing Python files under `src/` or `tests/`.**
- **Do NOT modify existing Stage 1 or Stage 2 test files** (`test_smoke.cpp`, `test_stage1_core.cpp`, `test_exact_predicates_differential.cpp`, `test_stage2_smoke.cpp`, `test_stage2_differential.cpp`). You may add a single small compile-smoke test (`cpp/tests/test_stage3_smoke.cpp`); comprehensive GoogleTest + Python differential tests (including `T00–T06` and full `tundemo_204` 567-block / 8,000.0 m³ / adjacency-graph parity) will be authored and executed by the review agent.
- **Dual-Mode Header-Only Pattern**: Prefix every non-template free function or out-of-class member definition in headers with `ROCKBLOCKS_INLINE`.
- **Compiler Warnings**: Zero warnings under `-Wall -Wextra -Wpedantic` with C++20.

---

## 1. New Files to Create

```text
cpp/include/rockblocks/
├── rockblocks.hpp                              # Include Stage 3 headers
├── reconstruction/
│   ├── edge_cleanup.hpp                        # EdgeCleanupService matching reconstruction/edge_cleanup.py
│   ├── face_tracing.hpp                        # FaceTracer matching reconstruction/face_tracing.py
│   ├── face_cleanup.hpp                        # FaceCleanupService, FaceCleanupResult matching reconstruction/face_cleanup.py
│   ├── block_tracing.hpp                       # BlockTracer, EdgeCancellationBucket matching reconstruction/block_tracing.py
│   ├── shell_grouping.hpp                      # ShellGrouper, ShellGroupingResult matching reconstruction/shell_grouping.py
│   └── region_classification.hpp               # RegionClassifier matching reconstruction/region_classification.py
└── topology/
    └── interfaces.hpp                          # InterfaceBuilder matching topology/interfaces.py
```

---

## 2. Detailed Module Specifications (1:1 Mirror of Python Reference)

### 2.1 `reconstruction/edge_cleanup.hpp`
- Read `src/rockblocks/reconstruction/edge_cleanup.py`.
- `EdgeCleanupService::build_active_view(const EdgeNetwork& network) -> OperationResult<SurfaceEdgeView>`:
  - Iteratively prunes degree-1 dangling edges per cutting surface so non-separating dead-end traces do not corrupt 2D face tracing, recording both `active_edge_ids_by_surface` and `excluded_edge_ids_by_surface` deterministically.

### 2.2 `reconstruction/face_tracing.hpp`
- Read `src/rockblocks/reconstruction/face_tracing.py`.
- `FaceTracer(GeometryBackend backend)`:
  - `trace(const SurfaceEdgeView& active_view, const WorkingModel& working) -> OperationResult<FaceArrangement>`
  - Projects active directed edges of each cutting surface into its 2D `LocalFrame`, traces minimal CCW elementary faces using exact/hybrid angle-turn ordering (CW angle from incoming `-e`, matching `face_tracing.py`), pairs interior hole loops with their enclosing outer loops (respecting `Capabilities::faces_with_holes`), and assigns deterministic `FaceId`s and `SourceReference` provenance.
  - Preserves exact signed-area orientation and rejects degenerate/unclosed loops with structured diagnostics.

### 2.3 `reconstruction/face_cleanup.hpp`
- Read `src/rockblocks/reconstruction/face_cleanup.py`.
- `struct FaceCleanupResult`:
  - `FaceArrangement arrangement`
  - `std::vector<FaceId> active_face_ids`
  - `std::vector<FaceId> excluded_face_ids`
  - `std::vector<FaceId> unresolved_face_ids`
- `FaceCleanupService::classify(const FaceArrangement& arrangement) -> OperationResult<FaceCleanupResult>`:
  - Iteratively prunes dangling faces whose boundary edges have incidence count < 2 in 3D (so internal non-separating fracture patches are cleanly excluded from block shell tracing while remaining recoverable for Stage 5 fracture re-embedding).

### 2.4 `reconstruction/block_tracing.hpp` (**CRITICAL: Exact Half-Edge Cancellation & `REG-001` Pinch-Edge Fix**)
- Read `src/rockblocks/reconstruction/block_tracing.py` carefully — especially:
  1. `EdgeCancellationBucket(const EdgeNetwork& network, bool allow_multi_pair = false)`:
     - Tracks directed half-edge cancellation when assembling each closed shell (`add_face_use`, `is_empty`, `unmatched_uses`, `unmatched_source`, `sources`).
  2. `BlockTracer(GeometryBackend backend)`:
     - `trace_shells(const FaceCleanupResult& cleanup, const WorkingModel& working) -> OperationResult<std::vector<Shell>>`
     - Performs 3D dihedral-angle shell stitching around each edge (`+1` and `-1` face-use orientations), selecting the minimal interior dihedral turn.
     - **CRITICAL (`REG-001` pinch-edge fix)**: Faithfully port the exact dihedral-angle / pinch-edge tie-breaking and multi-use handling in `block_tracing.py` that prevents $10^{-16}\text{ rad}$ floating-point pinch-edge defects at `tundemo_204` (`k = 23..26`).
     - Respects `maximum_trace_steps` guard and deterministic `ShellId` ordering.

### 2.5 `reconstruction/shell_grouping.hpp`
- Read `src/rockblocks/reconstruction/shell_grouping.py`.
- `struct ShellGroupingResult`:
  - `std::vector<Shell> shells`
  - `std::map<ShellId, double> signed_volume_m3_by_shell`
  - `std::map<ShellId, std::vector<ShellId>> contained_shell_ids_by_shell`
  - `std::map<ShellId, Vec3> interior_point_xyz_by_shell`
  - `std::string model_revision`
- `ShellGrouper(GeometryBackend backend)`:
  - `group(std::span<const Shell> shells, const FaceArrangement& arrangement, const WorkingModel& working) -> OperationResult<ShellGroupingResult>`
  - Computes exact divergence-theorem signed volume of each closed shell (using `triangulate_polygon_with_holes_2d` for faces with holes and `FaceUse::orientation == -1` vertex-walk reversal!), computes a certified interior sample point per shell, and determines shell-in-shell containment for cavity shells (`multiple_shells` capability).

### 2.6 `reconstruction/region_classification.hpp`
- Read `src/rockblocks/reconstruction/region_classification.py`.
- `RegionClassifier(GeometryBackend backend)`:
  - `classify(const ShellGroupingResult& grouping, const FaceArrangement& arrangement, const WorkingModel& working) -> OperationResult<CandidateBlockSystem>`
  - Separates the exterior void shell (negative signed volume) from interior positive-volume rock blocks, attaches cavity shells to their immediate enclosing outer shell, and returns a deterministic `CandidateBlockSystem`.

### 2.7 `topology/interfaces.hpp`
- Read `src/rockblocks/topology/interfaces.py`.
- `InterfaceBuilder::build(const CandidateBlockSystem& system, const WorkingModel& working) -> OperationResult<std::vector<SharedInterface>>`:
  - Builds the exact face-to-face topological contact adjacency graph (`SharedInterface`: `face_id`, `side_a`, `side_b`, `boundary_roles`, `source_ids`) for every active face in the reconstructed block system.

---

## 3. Definition of Done for Stage 3
1. `cmake -S cpp -B cpp/build -G Ninja && cmake --build cpp/build && ctest --test-dir cpp/build --output-on-failure` succeeds with **0 errors and 0 warnings**.
2. All existing Stage 1 and Stage 2 tests continue to pass untouched.
3. Running the full Stage 2 + Stage 3 BRep pipeline on `examples/example_hdcloudjnt_tundemo_204.json` produces **567 blocks** with total volume **`8,000.0 m³`**.
4. No existing Python files (`src/`, `tests/`) were modified.
