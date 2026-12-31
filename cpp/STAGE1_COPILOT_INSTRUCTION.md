# Stage 1 Implementation Instruction for Copilot (C++20 Core Foundation)

## 0. Role & Ground Rules
- You are implementing **Stage 1** of the native **C++20** port of `rockblocks` inside the `cpp/` directory.
- **Do NOT modify any existing Python files under `src/` or `tests/`.**
- **Do NOT write comprehensive GoogleTest test suites in `cpp/tests/`** — only provide a minimal CMake hook (`if(ROCKBLOCKS_BUILD_TESTS)`) and one tiny compile-smoke test (`cpp/tests/test_smoke.cpp`) verifying headers compile cleanly. Comprehensive GoogleTest + Python differential tests will be authored and executed by the review agent after Stage 1.
- **C++ Standard**: C++20 (`CMAKE_CXX_STANDARD 20`, `CMAKE_CXX_STANDARD_REQUIRED ON`, `CMAKE_CXX_EXTENSIONS OFF`).
- **Dual-Mode Header-Only Pattern**: Every non-template free function or out-of-class member function defined in a header MUST be prefixed with `ROCKBLOCKS_INLINE` (defined in `core/config.hpp`) so the codebase works header-only now and transitions cleanly to a compiled `.a`/`.dylib`/`.so` library later.
- **Compiler Warnings**: Enable `-Wall -Wextra -Wpedantic` (on Clang/GCC) and ensure **zero warnings**.

---

## 1. Directory & CMake Structure to Create

```text
cpp/
├── CMakeLists.txt
├── include/
│   └── rockblocks/
│       ├── rockblocks.hpp                  # Convenience umbrella header for Stage 1
│       ├── core/
│       │   ├── config.hpp                  # ROCKBLOCKS_INLINE, version, feature macros
│       │   ├── ids.hpp                     # Typed ID aliases matching domain/ids.py
│       │   ├── enums.hpp                   # Enums + to_string/from_string matching domain/enums.py
│       │   ├── math.hpp                    # Eigen3 aliases (Vec2, Vec3, Mat3), AABB3, tolerances, orthonormal frame helpers
│       │   ├── exact_predicates.hpp        # Shewchuk exact expansion arithmetic matching geometry/_exact_predicates.py
│       │   ├── spatial_index.hpp           # AABB spatial index / BVH matching geometry/spatial_index.py
│       │   └── triangulation.hpp           # 2D ear-clipping / polygon-with-holes triangulation matching geometry/_triangulation.py
│       └── domain/
│           ├── geometry.hpp                # Plane, LocalFrame, PolygonRegion, EllipseRegion, SurfaceRegion, GeometryMeasure
│           ├── provenance.hpp              # SourceReference, ChangeRecord
│           ├── diagnostics.hpp             # Diagnostic
│           ├── source.hpp                  # SourceJoint, SourceBoundaryFace, SourceSolid, SourceModel
│           ├── working.hpp                 # CuttingSurface, WorkingModel
│           ├── topology.hpp                # Vertex, VertexTable, DirectedEdge, EdgeLoop, FacePatch, FaceUse, EdgeNetwork, SurfaceEdgeView, FaceArrangement
│           ├── blocks.hpp                  # Shell, BlockCandidate, CandidateBlockSystem, RegionSide, SharedInterface, ValidatedBlockSystem
│           └── verification.hpp            # CheckResult, VerificationProfile, VerificationReport
└── tests/
    ├── CMakeLists.txt
    └── test_smoke.cpp                      # Minimal GTest compile-smoke test (1-2 assertions only)
```

### `cpp/CMakeLists.txt` Requirements
1. `cmake_minimum_required(VERSION 3.24)` and `project(rockblocks VERSION 0.1.0 LANGUAGES CXX)`.
2. Options:
   - `option(ROCKBLOCKS_HEADER_ONLY "Build rockblocks as header-only INTERFACE library" ON)`
   - `option(ROCKBLOCKS_BUILD_TESTS "Build GoogleTest suite" ON)`
   - `option(ROCKBLOCKS_WITH_OCCT "Enable optional OpenCASCADE carving module" OFF)`
3. Dependencies:
   - `find_package(Eigen3 REQUIRED NO_MODULE)` (link `Eigen3::Eigen` as `INTERFACE` on `rockblocks_core`).
   - `find_package(nlohmann_json REQUIRED)` (available for upcoming `rockblocks_io`; keep `rockblocks_core` independent of `nlohmann_json` if possible, or add optional JSON helpers in a separate header).
   - When `ROCKBLOCKS_BUILD_TESTS` is `ON`: `enable_testing()`, `find_package(GTest REQUIRED)`, `add_subdirectory(tests)`.
4. Targets:
   - `add_library(rockblocks_core INTERFACE)` + `add_library(rockblocks::core ALIAS rockblocks_core)`
   - `target_compile_features(rockblocks_core INTERFACE cxx_std_20)`
   - `target_include_directories(rockblocks_core INTERFACE $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include> $<INSTALL_INTERFACE:include>)`
   - `target_link_libraries(rockblocks_core INTERFACE Eigen3::Eigen)`
   - Add `/opt/homebrew` to `CMAKE_PREFIX_PATH` if not already set on macOS, or ensure standard Homebrew paths work cleanly with `cmake -S cpp -B cpp/build -G Ninja`.

---

## 2. Detailed Module Specifications (1:1 Mirror of Python Reference)

### 2.1 `core/config.hpp`
- Namespace: `rockblocks`
- Macro:
  ```cpp
  #ifndef ROCKBLOCKS_HEADER_ONLY
  #define ROCKBLOCKS_HEADER_ONLY 1
  #endif
  #if ROCKBLOCKS_HEADER_ONLY
  #define ROCKBLOCKS_INLINE inline
  #else
  #define ROCKBLOCKS_INLINE
  #endif
  ```
- Version constants: `kVersionMajor = 0`, `kVersionMinor = 1`, `kVersionPatch = 0`, `kBundleSchemaVersion = "p4.v1"`.

### 2.2 `core/ids.hpp` & `core/enums.hpp`
Mirror `src/rockblocks/domain/ids.py` and `src/rockblocks/domain/enums.py` **exactly**:
- `SourceId = std::string`, `GeometryRef = std::string`
- Integer IDs (`int64_t` or `int32_t` — use `std::int64_t` for safety): `SurfaceId`, `TraceId`, `VertexId`, `EdgeId`, `FaceId`, `FaceUseId`, `ShellId`, `BlockId`.
- Enums (`enum class`):
  - `OperationStatus`: `Success`, `Unsupported`, `Uncertain`, `Failed`, `Cancelled`, `ResourceLimit`
  - `Severity`: `Info`, `Warning`, `Error`
  - `CheckStatus`: `Pass`, `Fail`, `Indeterminate`, `NotRun`
  - `PlaneRelation`: `NonParallel`, `ParallelDisjoint`, `Coplanar`, `Uncertain`
  - `BoundaryRole`: `JointInterface`, `OriginalExterior`, `ExcavationFreeFace`
  - `FracturePatchRole`: `Internal`, `SharedInterface`, `Exposed`, `LowerDimensionalContact`, `Uncertain`
- Provide `ROCKBLOCKS_INLINE std::string_view to_string(...)` returning the **exact lowercase snake_case strings** from Python (e.g., `"joint_interface"`, `"excavation_free_face"`, `"resource_limit"`).

### 2.3 `core/math.hpp`
- Eigen3 aliases:
  - `using Vec2 = Eigen::Vector2d;`
  - `using Vec3 = Eigen::Vector3d;`
  - `using Mat3 = Eigen::Matrix3d;`
- Helper predicates:
  - `is_finite(const Vec2&)`, `is_finite(const Vec3&)`, `is_finite(const Mat3&)`
- `struct AABB3 { Vec3 min_xyz; Vec3 max_xyz; ... }` with `from_points`, `expand(double pad)`, `intersects(const AABB3&, double tol = 0.0)`, `contains(const Vec3&, double tol = 0.0)`, `diagonal()`, `is_valid()`.
- Local-frame projection helpers matching `src/rockblocks/geometry/transforms.py`:
  - `project_to_uv(const LocalFrame&, const Vec3&) -> Vec2`
  - `unproject_from_uv(const LocalFrame&, const Vec2&) -> Vec3`
  - `make_orthonormal_frame(const Vec3& origin, const Vec3& unit_normal) -> LocalFrame` (deterministic right-handed orthonormal basis where column 2 is `unit_normal`).

### 2.4 `core/exact_predicates.hpp` (**CRITICAL: 100% Exact Parity with `src/rockblocks/geometry/_exact_predicates.py`**)
Read `src/rockblocks/geometry/_exact_predicates.py` carefully. Python uses `fractions.Fraction.from_float(double)` to get the **exact mathematical sign** of IEEE-754 `double` arithmetic with zero rounding error.

Implement the following functions in `namespace rockblocks::predicates`:
1. `int ccw_exact(const Vec2& a, const Vec2& b, const Vec2& c)` → `-1 / 0 / +1` for exact sign of `(b.x - a.x)*(c.y - a.y) - (b.y - a.y)*(c.x - a.x)`.
2. `int ccw_hybrid(const Vec2& a, const Vec2& b, const Vec2& c, double epsilon)` → fast float64 filter using the **exact same error bound** as Python (`epsilon * cross_term_scale + 32.0 * 2.220446049250313e-16 * coordinate_scale * coordinate_scale`), falling back to `ccw_exact`. Return `0` if any coordinate is non-finite.
3. `bool point_on_segment_exact(const Vec2& a, const Vec2& b, const Vec2& p)`
4. `bool segment_intersect_exact(const Vec2& a, const Vec2& b, const Vec2& c, const Vec2& d)` → closed 2D segment intersection.
5. `int point_in_polygon_exact(const Vec2& p, std::span<const Vec2> polygon)` → `+1` interior, `0` boundary, `-1` exterior.
6. `int plane_sign_exact(const Vec3& point, const Vec3& origin, const Vec3& normal)` → exact sign of `dot(point - origin, normal)` (`-1 / 0 / +1`).

**Numerical Exactness Requirement**:
- Implement **Shewchuk's exact floating-point expansion arithmetic** (`two_sum`, `two_diff`, `two_prod` using `std::fma` or Dekker split, `grow_expansion`, `expansion_sum`) with fixed-size stack buffers (zero heap allocation).
- For `point_in_polygon_exact`, avoid floating-point division for `x_cross`: compare `start_x * (end_y - py) + end_x * (py - start_y)` against `px * (end_y - start_y)` taking care of the sign of `(end_y - py)` — this is algebraically equivalent to exact rational ray-casting with **zero division error**!
- Guard against `-ffast-math` (never enable fast-math in CMake; add `static_assert` or note in `CMakeLists.txt`).

### 2.5 `core/spatial_index.hpp` & `core/triangulation.hpp`
- `spatial_index.hpp`: Mirror `src/rockblocks/geometry/spatial_index.py` (AABB overlap query returning candidate pairs `(i, j)` with `i < j` and single-query `query(const AABB3&, double tol)`). An axis-sorted sweep-and-prune or simple BVH is ideal (must return exact superset of all overlapping AABBs, deterministic sorted order).
- `triangulation.hpp`: Mirror `src/rockblocks/geometry/_triangulation.py` — 2D polygon triangulation supporting outer loop + optional hole loops (bridge-merging holes into outer loop + ear clipping using `ccw_exact` / `point_in_polygon_exact`, returning `std::vector<std::array<std::size_t, 3>>` triangle index triples and signed area helper `polygon_signed_area_2d`).

### 2.6 `domain/*.hpp`
Mirror **every dataclass and its `__post_init__` validation invariants** from `src/rockblocks/domain/`:
- `domain/geometry.hpp`: `Plane`, `LocalFrame`, `PolygonRegion`, `EllipseRegion`, `SurfaceRegion = std::variant<PolygonRegion, EllipseRegion>`, `GeometryMeasure`.
  - Throw `std::invalid_argument` on invalid invariants (e.g., non-unit normal `|‖n‖ - 1| > 1e-9`, non-orthonormal or left-handed `LocalFrame`, `< 3` vertices in polygon loop, non-finite/invalid ellipse dimensions, negative `estimated_abs_error`).
- `domain/provenance.hpp`: `SourceReference`, `ChangeRecord` (validate finite non-negative `max_displacement_m`).
- `domain/diagnostics.hpp`: `Diagnostic`.
- `domain/source.hpp`: `SourceJoint`, `SourceBoundaryFace`, `SourceSolid`, `SourceModel` (validate `length_unit` in `{"m", "mm", "cm"}`).
- `domain/working.hpp`: `CuttingSurface`, `WorkingModel` (validate optional `origin_shift_xyz` finite).
- `domain/topology.hpp`: `Vertex`, `VertexTable`, `DirectedEdge` (validate `start != end` and `edge_id != reverse_edge_id`), `EdgeLoop`, `FacePatch`, `FaceUse` (validate `orientation == -1 || orientation == 1`), `EdgeNetwork`, `SurfaceEdgeView`, `FaceArrangement`.
- `domain/blocks.hpp`: `Shell`, `BlockCandidate`, `CandidateBlockSystem`, `RegionSide` (validate exactly one of `block_id` or `exterior_region_ref` is set), `SharedInterface`, `ValidatedBlockSystem`.
- `domain/verification.hpp`: `CheckResult`, `VerificationProfile` (validate non-empty `profile_id`, no duplicate `required_check_ids`, `maximum_reference_cells >= 0`), `VerificationReport`.

---

## 3. Definition of Done for Stage 1
1. `cmake -S cpp -B cpp/build -G Ninja && cmake --build cpp/build && ctest --test-dir cpp/build --output-on-failure` succeeds with **0 errors and 0 compiler warnings**.
2. All headers under `cpp/include/rockblocks/` compile cleanly when included independently and via `#include <rockblocks/rockblocks.hpp>`.
3. All `ROCKBLOCKS_INLINE` macros are consistently applied to non-template header definitions.
4. No existing Python files were modified.
