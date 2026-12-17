# Phase 5 Implementation Plan — 방식 A (C++ 코어 백엔드 + 단일 실행파일 배포)

- **작성일**: 2026-12-18
- **기본 전략**:
  - **Phase 5 (방식 A)**: 연산 병목인 기하·위상·검증·굴착 코어만 **C++20 + OpenMP (`pybind11` / `nanobind`)**로 포팅하고, 기존 Python 어댑터(JSON/DXF IO, VTK, Qt 뷰어, `metrics`, `pytest` 회귀 체계)를 그대로 유지한 채 **PyInstaller / Nuitka**로 단일 실행파일 배포를 달성한다.
  - **Phase 6 (방식 B, 후속)**: 여건과 충분한 공수 확보 후 Python 의존성을 완전히 제거하는 100% 순수 C++ 전체 포팅 및 DEM/DDA 해석기 연동을 진행한다.

---

## 단계별 세부 계획

### P5-0 — 정량 프로파일링 베이스라인 확정
- 대상 모델: `T00`–`T05`, `tundemo_204` (`brep` 357s + `occt` 3,494s / `infinite-merge` 83s + `occt` 1,354s), `tundemo_368`.
- `cProfile` + `perf_counter`로 함수별 시간 점유율·호출 횟수 측정 후 C++ 이관 우선순위 확정.

### P5-1 — C++20 네이티브 모듈 빌드 및 Fallback 기반 구축
- `cpp/` (CMake + `nanobind` 또는 `pybind11` + OpenMP) 빌드 구조 및 `src/rockblocks/native/` 브리지 추가.
- 네이티브 모듈 미탑재 시 기존 Python 백엔드로 자동 fallback 유지.
- 배열 소유권·연속 메모리(`float64`/`int64`)·예외/진단 변환 계약 수립.

### P5-2 — Verification 및 Reference Oracle C++ 포팅
- `geometry_checks.py` (`check_self_intersections` 삼각형 AABB + 교차 판정), `system_checks.py` (`check_interior_overlaps`, `check_system_coverage` AABB + 내부점 판정).
- `reference_oracle.py` (`_bsp_split_cells`, `_shared_plane_coverage`, `build_merged_finite_candidate_system`).
- 목표: `k=26` 기준 `verification` `219s → 10s 이하`, `m1` `83s → 5s 이하`.

### P5-3 — Reconstruction (`face_tracing`, `block_tracing`, `shell_grouping`) C++ 포팅
- `face_tracing` 2D 교선/루프 추적 및 포함 판정, `block_tracing` 핀치/슬릿 분리 및 이면각 추적, `shell_grouping` 내부점/포함 판정 C++화.
- 모든 기존 `pytest` (`test_p0_*`, `test_m1~m3_*`) 결과와 허용 오차 완화 없이 1:1 동등성 검증.

### P5-4 — OCCT 터널 굴착 멀티코어 병렬화 (`occt_carving`)
- 터널 단면(반경/다각형) 사전 필터링 추가 + 블록별 `BRepAlgoAPI_Cut` / `BRepCheck_Analyzer`를 네이티브 OpenMP 멀티코어(또는 병렬 워커)로 실행.
- 목표: `tundemo_204` 굴착 `1,354~3,494s → 수십 초~1분대`.

### P5-5 — 단일 실행파일 패키징 및 최종 교차 검증
- PyInstaller / Nuitka로 Python + C++ `.so`/`.pyd` + OCCT/VTK/PyVista 의존성을 묶은 독립 실행파일 빌드(macOS/Windows).
- 외부 Python 미설치 환경에서 `tundemo_204` `brep` vs `infinite-merge` CLI 실행 및 결과 동등성 검증.
