# P2 실제 코드 구현 계획 (Gate E2)

- **작성 일시**: 2026-12-08 +0900
- **선행 기준**: P1 Gate E1 완료 (`181 passed`, `compileall` PASS) 및 [P2_Spec_Decisions.md](./P2_Spec_Decisions.md)
- **목적**: `concave_polygons`, `faces_with_holes`, `multiple_shells`, `nonmanifold_contacts`를 의존 순서대로 구현하고 **Gate E2** (`SV-M01~M02`, 오목·구멍·비다양체 검증, 기존 P0/P1 회귀 181건 100% 통과)를 달성한다.
- **제외 범위 (후속 P3~P5)**: `embed_fractures` 클리핑(`SV-E*`), `excavate`(`SV-X*`), `NativeGeometryBackend`(`SV-B*`)

---

## 실행 원칙

1. **P0/P1 회귀 불변**: 모든 P2 기능은 `Capabilities` (`concave_polygons`, `faces_with_holes`, `multiple_shells`, `nonmanifold_contacts`)가 명시적으로 `True`일 때만 활성화되며, 기존 P0 140건 및 P1 41건(총 181건)은 100% 통과를 유지한다.
2. **역할 분담 (Gemini 구현 → Copilot 독립 테스트)**:
   - **Gemini**: P2 구현 소스(`src/rockblocks/...`)만 작성하며 P2 테스트 코드는 작성하지 않는다. 각 단계 완료 후 기존 P0/P1 회귀(`181 passed`) 및 `compileall` 통과를 확인하고 `P2-0X_Handoff.md`를 작성한다.
   - **Copilot**: 핸드오프 기준으로 P2 단위/시스템 테스트(`tests/...`)를 독립 작성·실행하고 결함 리포트를 제출한다.
   - **반복 방식**: Gemini 구현 → Copilot 독립 테스트 → 결함 리포트 → Gemini 근본 수정 → Copilot 재검증.
3. **Stage B(`Capabilities`) 선행 게이트**: 각 기능 구현·검증 완료 전까지 `PythonGeometryBackend.capabilities`에서 `False`를 유지해 미구현 기능 요청 시 Stage B에서 `UNSUPPORTED`로 차단하고, 해당 단계 완료 후 활성화한다.
4. **단위 작업별 로그 기록**: `P2-01` ~ `P2-04` 완료 시마다 `spec/2026-12-08/WorkLog.md`에 변경 파일과 `pytest` 결과를 기록한다.

---

## P2-01 — 오목 다각형 & 구멍 있는 면 (`concave_polygons`, `faces_with_holes`)

- **목표**: 오목 절리/재구성 면(암반 외피는 볼록 유지) 및 내부 구멍(`hole_loops_uv` / `inner_loops`)의 입력 검사·정규화·삼각분할·면 추적·기하 검사 지원
- **구현 대상**:
  - `src/rockblocks/geometry/_triangulation.py`: Exact Predicate 기반 ear clipping 보강 + 구멍-외곽 bridge 연결 삼각분할(`triangulate_polygon_with_holes_2d`)
  - `src/rockblocks/verification/input_checks.py`: `concave_polygons=True` 시 오목 `SourceJoint` 허용(`SourceSolid` 3D 볼록성 유지), `faces_with_holes=True` 시 외곽 CCW/구멍 CW·엄격 포함·구멍 간 비중첩·변 공유 금지(`FAILED`)·점 접촉(`nonmanifold_contacts` 연계) 검사
  - `src/rockblocks/normalization/service.py`: 오목 루프 및 `hole_loops_uv` 정규화(외곽 CCW, 구멍 CW)
  - `src/rockblocks/geometry/backend/python_backend.py`: `point_in_surface`, `measure_shell`, `point_in_block`, `intersect_surface_pair`에서 구멍 루프 지원 및 `capabilities.concave_polygons`, `capabilities.faces_with_holes` 연결
  - `src/rockblocks/reconstruction/face_tracing.py`: 내부 CW 루프 포함 트리로 `FacePatch.inner_loops` 배정
  - `src/rockblocks/verification/geometry_checks.py`: 구멍 있는 면의 루프 폐합·자기교차 검사 지원
- **필수 검증**:
  - 오목 절리(L자/ㄷ자) 및 구멍 있는 절리 단위·시스템 테스트
  - `concave_polygons=False` / `faces_with_holes=False`일 때 기존 `UNSUPPORTED` 회귀 유지

---

## P2-02 — 복수 셸 & 공동 귀속 (`multiple_shells`, `SV-M01`, `SV-M02`)

- **목표**: 외곽 셸(`+`) + 공동 셸(`-`, `cavity_shell_ids`) 블록 구성, 부호 체적 합산, 공동 인터페이스 및 내부 블록 분리 지원
- **구현 대상**:
  - `src/rockblocks/reconstruction/shell_grouping.py`: 엄격 내부 대표점(`_find_interior_point`) 기반 직접 포함 트리(경계 불확실 대역 시 `UNCERTAIN`)
  - `src/rockblocks/reconstruction/region_classification.py`: `multiple_shells=True` 시 직접 포함 공동 셸을 `cavity_shell_ids`로 귀속(`False` 시 `UNSUPPORTED_MULTIPLE_SHELLS` 유지)
  - `src/rockblocks/topology/interfaces.py`: `cavity_shell_ids`의 면 패치도 양쪽 블록(`side_a`/`side_b`)을 잇는 `SharedInterface`로 정상 구성
  - `src/rockblocks/verification/block_checks.py`: 외곽 셸 + 공동 셸 합산 부호 체적($V_{\text{outer}} + \sum V_{\text{cavity}}$) 및 공동 셸 내향 방향 일관성 검사
  - `src/rockblocks/geometry/backend/python_backend.py`: `capabilities.multiple_shells` 연결
- **필수 검증**:
  - `SV-M01` (내부 사면체 블록 `1/48 m³` + 공동을 가진 주변 암반 `47/48 m³`, 총 2블록, 총 체적 `1.0 m³`)
  - `SV-M02` (삼각형 BCD 제거 시 사면체 미폐합 → 단일 블록 `1.0 m³`)
  - P0/P1 모드에서 `multiple_shells=False` 시 기존 차단 회귀 유지

---

## P2-03 — 비다양체 접촉(`nonmanifold_contacts`) & 체적 연결성 분리

- **목표**: 블록 간 점·선 접촉 허용, 블록 내부 자기접촉(pinch) 차단, 면 공유·체적 연결성 분리 검증
- **구현 대상**:
  - `src/rockblocks/verification/topology_checks.py` & `src/rockblocks/reconstruction/block_tracing.py`: `nonmanifold_contacts=True` 시 서로 다른 블록 간 점·선 접촉 허용, 동일 블록 내부 자기접촉(pinch)은 `NONMANIFOLD_TOPOLOGY` 차단
  - `src/rockblocks/verification/block_checks.py`: `check_block_connectedness`에서 면 공유/체적 내부 연결성 기준으로 점·모서리만 스치는 분리 체적 차단 및 공동 셸 포함 블록의 내부 연결성 검사
  - `src/rockblocks/geometry/backend/python_backend.py`: `capabilities.nonmanifold_contacts` 연결
- **필수 검증**:
  - 블록 간 정점/모서리 접촉(허용) vs 블록 내부 자기접촉(차단) 단위·시스템 테스트

---

## P2-04 — 독립 검증기 비볼록·공동 셸 일반화 & Gate E2 최종 검증

- **목표**: 비볼록·구멍·복수 셸 블록에 대한 `system_checks.py` 완전성 확보 및 Gate E2 통과
- **구현 대상**:
  - `src/rockblocks/verification/system_checks.py`:
    - `check_interior_overlaps`: 비볼록/공동 셸 블록 쌍에 대해 면-면 내부 관통 검사 + 엄격 내부 표본점(`point_in_block`) 상호 외부 확인(`SV-M01` `PASS` 보장)
    - `_build_reference_regions` / `check_coverage`: 구멍 있는 절리(`hole_loops_uv`)를 2D 차집합 커버리지에서 제외(초기 암반 외피 볼록 분할 유지)
- **Gate E2 최종 합격 기준**:
  - `SV-M01~M02`, 오목·구멍·비다양체 단위/시스템 테스트 전수 PASS
  - 기존 P0(140) + P1(41) = 181건 회귀 100% PASS, `SKIPPED` 0건, `compileall` PASS
