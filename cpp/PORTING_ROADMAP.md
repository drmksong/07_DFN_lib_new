# RockBlocks C++20 Native Porting Roadmap

## 1. Goal & Design Principles
- **Target**: Full native **C++20** port of the `rockblocks` finite-DFN 3D polyhedral rock-block identification and verification library under `cpp/` (**no pybind11**, zero Python runtime dependency).
- **Packaging Strategy (Header-Only → Library Dual-Mode)**:
  - Initially authored as **header-only** under `cpp/include/rockblocks/` using a `ROCKBLOCKS_INLINE` dual-mode macro (`inline` when `ROCKBLOCKS_HEADER_ONLY=1`, empty when compiled into a static/shared library via `cpp/src/*.cpp` later).
  - Clean CMake target separation from day one:
    - `rockblocks::core` — Pure C++20 core (math, exact predicates, domain, normalization, BRep, 14-check verification, BSP&Merge oracle, fracture embedding). Depends only on `Eigen3`.
    - `rockblocks::io` — Source model JSON reader, `rockblocks-json-npz` (`p4.v1`) bundle reader/writer (with SHA-256 manifest), VTK exporter. Depends on `rockblocks::core` + `nlohmann_json`.
    - `rockblocks::occt` — Optional (`ROCKBLOCKS_WITH_OCCT=OFF` by default) OpenCASCADE concave excavation carving module.
- **Dependencies (Already Verified Installed Locally)**:
  - Compiler/Build: Apple Clang 21 (C++20), CMake >= 3.24, Ninja
  - Math: `Eigen3` (`/opt/homebrew/include/eigen3`, 5.0.1)
  - JSON: `nlohmann_json` (`/opt/homebrew/include/nlohmann`, 3.12.0)
  - Tests: `GoogleTest` (`/opt/homebrew/include/gtest`, 1.18.0)
  - Optional CAD: `OpenCASCADE` (Phase 4, `ROCKBLOCKS_WITH_OCCT=ON`)
- **Excluded from C++ Port (Remain Python-Only)**:
  - `qt_viewer.py`, `mlx_ops.py`, `paper_pipeline.py`, pure-Python `excavation/carving.py` (replaced by OCCT in Phase 4).

## 2. Division of Labor
- **Copilot**: Implements C++20 production headers, CMake targets, and CLI according to each stage's instruction document (`cpp/STAGE*_COPILOT_INSTRUCTION.md`).
- **Antigravity**:
  1. Authors stage specifications and exact Python reference contracts.
  2. Writes and executes **GoogleTest** unit/integration tests and **Python Golden Oracle Differential Tests** under `cpp/tests/`.
  3. Reviews Copilot's C++ implementation for numerical fidelity (`1e-16` rad / exact predicate parity), UB/memory safety, and header-only/library dual-mode compliance.

## 3. Five-Stage Roadmap

| Stage | Scope | Reference Python Modules | Verification Gate (Antigravity) |
| :--- | :--- | :--- | :--- |
| **Stage 1** | **CMake + Core Math + Exact Predicates + Domain Types + Basic Geometry/AABB** | `domain/*.py`, `geometry/_exact_predicates.py`, `geometry/transforms.py`, `geometry/spatial_index.py`, `geometry/_triangulation.py` | GoogleTest unit suite + Python `Fraction` differential test on 10,000+ random & near-collinear/near-coplanar cases (`100%` sign parity) |
| **Stage 2** | **Input I/O + Normalization/Repair + Surface Intersections + Topology (Vertices/Edges)** | `adapters/input/model_io.py`, `normalization/*.py`, `repair/*.py`, `intersections/*.py`, `topology/*.py` | Differential test against Python on `T00–T06`, `SV-D01`, `SV-M01`, `tundemo_204` vertex/edge tables |
| **Stage 3** | **BRep Reconstruction Engine (`face_tracing`, `shell_grouping`, `block_tracing`, `region_classification`)** | `reconstruction/*.py` | Exact block count & volume parity on `T00–T06` and `tundemo_204` (`567 blocks`, `V = 8,000.0 m³`) |
| **Stage 4** | **Independent 14-Check Verification Gate + Optional BSP&Merge Oracle + `p4.v1` Bundle I/O & VTK** | `verification/*.py`, `adapters/output/result_io.py`, `adapters/output/metrics.py`, `adapters/visualization/export.py` | Full 14-check fault-injection & invariance parity + `p4.v1` SHA-256 round-trip interoperability with Python |
| **Stage 5** | **Internal Fracture Re-Embedding + Optional `rockblocks::occt` Carving + Library Packaging (`find_package`)** | `fracture_embedding/*.py`, `geometry/backend/occt_carving.py`, `excavation/service.py` | Full `tundemo_204` (`567 → 557 blocks`, `V = 6,539.2006 m³`, `1,442/1,442` adjacency isomorphism) + installable CMake package |
