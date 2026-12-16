# Performance, MLX GPU Broad-Phase & C++ (P5) Refactoring Plan

- **작성일**: 2026-12-14
- **대상 워크스페이스**: `07_DFN_lib_new`
- **배경**: `tundemo_204` (`--infinite-joints --occt`, 733개 블록) 및 유한 절리 대규모 모델에서 Python 순차 루프·중복 OCCT 절단으로 인해 테스트/디버깅 반복 속도가 저하됨. P5(`rockblocks._native` C++ 백엔드) 이전에 **중복 제거(R0) → MLX 배치 가속(R1) → 프로파일링 게이트(R2) → C++ 포팅(R3)** 순으로 리팩토링한다.

---

## 1. 기술 원칙 및 경계 (불변 계약)

1. **정밀도 계약 (`float32` vs `float64`)**:
   - Apple Silicon Metal GPU 상의 MLX(`0.31.1`)는 GPU 스트림에서 `float32` 연산을 수행한다.
   - 따라서 MLX는 **보수적 마진(`margin >= 1e-4 m`)을 둔 1단계 Broad-phase 필터링/배치 평가**에만 사용하고, 경계·충돌·최종 게이트 판정은 반드시 **2단계 CPU `float64` (`1e-9` 공차)** 로 확정한다.
2. **Fallback 보장**:
   - `mlx`가 미설치이거나 비활성화된 환경에서도 기존 `PythonGeometryBackend` 경로가 100% 동일하게 동작해야 한다.
3. **백업 및 출력 경로 규칙**:
   - `src/rockblocks bkup/` 수정 금지.
   - 테스트/벤치마크 임시 출력은 `/tmp` 대신 `tmp_path`(pytest) 또는 워크스페이스 내 `out/` 사용.

---

## 2. 단계별 구현 계획

### Phase R0 — 즉시 병목 제거 (중복 OCCT 절단 통합 + 경량 검증 옵션)
1. **OCCT 중복 절단 제거** (`src/rockblocks/geometry/backend/occt_carving.py`):
   - 현재 `carve_with_occt` 내부에서 `verify_occt_cut_components`를 먼저 호출해 블록당 `BRepAlgoAPI_Cut`을 1회 수행한 뒤, 본 루프에서 동일한 블록을 다시 1회 절단하고 있음(총 2회).
   - `carve_with_occt` 본 루프의 단 1회 절단 결과(`valid_residuals`, `removed/split/modified/unchanged`)로 검증 조건까지 동시에 판정하도록 통합하고, `verify_occt_cut_components`는 외부 단독 호출용으로만 유지한다.
2. **개발/반복 테스트용 경량 검증 옵션 (`--fast-verify`)**:
   - `src/rockblocks/cli.py`, `src/rockblocks/application/paper_pipeline.py`, `src/rockblocks/application/config.py`:
     - `--fast-verify` 플래그(기본 `False`) 추가.
     - 활성화 시 전수 격자 기반 `system.coverage` / `system.interior_overlaps` 등 고비용 시스템 검사를 건너뛰는 경량 `VerificationProfile`을 선택(단, `topology.*`, `block.volumes`, `block.connectedness`, `block.shell_orientation`, `system.interface_consistency`는 유지, 또는 별도 프로파일 ID `"fast_dev"`로 기록해 최종 게이트와 명확히 구분).

### Phase R1 — MLX 배치 가속 (`src/rockblocks/geometry/backend/mlx_ops.py`)
1. **신규 모듈**: `src/rockblocks/geometry/backend/mlx_ops.py`
   - `mlx_availability()` 체크 (`import mlx.core as mx`, lazy import).
   - **연산 1 — `batch_aabb_overlap_pairs(mins, maxs, margin)`**:
     - `(N, 3)` AABB 배열을 GPU 텐서 브로드캐스트로 비교해 겹치는 인덱스 쌍 `(i, j)` (`i < j`) 반환.
     - `geometry_checks.py` (`check_self_intersections`의 면 쌍), `system_checks.py` (`check_interior_overlaps`의 블록 쌍), `intersections/surface_pairs.py` (`N^2` 절리 쌍) broad-phase에 연결.
   - **연산 2 — `batch_points_in_convex_or_bbox(points_xyz, block_bounds_min, block_bounds_max)`**:
     - `system_checks.py`의 `check_coverage`에서 수천 개 샘플점 × 수백 개 블록 AABB 후보 매칭을 GPU에서 일괄 계산해 실제 후보 블록 인덱스만 CPU `point_in_block` (`float64`)으로 넘김.
   - **연산 3 — `batch_plane_polygon_distance_filter(points, plane_normals, plane_offsets, margin)`**:
     - `surface_intersections`에서 모든 절리 쌍의 부호 거리 min/max를 GPU에서 일괄 계산해 교차 불가능 쌍을 즉시 제외.
2. **의미 동등성 & fallback 검증**:
   - 기존 `PythonGeometryBackend` 단독 결과와 MLX 활성 결과를 비교하는 단위/통합 테스트 작성 (`tests/unit/test_r1_mlx_ops.py`).

### Phase R2 — P5 프로파일링 게이트
- `tundemo_204` (유한/무한), `368` 케이스 기준 `cProfile` 및 stage-timer 벤치마크를 실행해 MLX 적용 후 남은 CPU 병목(예: `face_tracing`, `block_tracing`, `check_block_connectedness`, `float64` 삼각형 교차)을 정량 확정한다.

### Phase R3 (P5) — C++ Native 확장 (`rockblocks._native`)
- `05. DLO ori/src_dlo_cpp` 패턴(`CMakeLists.txt` + `pybind11`/`nanobind`)을 참조해 R2에서 확정된 `float64` 정밀 기하·위상 추적·병렬 루프를 C++로 포팅한다.
