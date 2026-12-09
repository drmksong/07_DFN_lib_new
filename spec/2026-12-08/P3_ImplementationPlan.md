# P3 실제 코드 구현 계획 (Gate E3)

- **작성 일시**: 2026-12-09 +0900
- **선행 기준**: P2 Gate E2 완료 (`200 passed`, `compileall` PASS) 및 [P3_Spec_Decisions.md](./P3_Spec_Decisions.md)
- **목적**: `fracture_embedding` (`embed_fractures`) 및 원·타원 다각형 생성 헬퍼(원형상 이력 보존)를 단계별로 구현하고, **Gate E3** (`SV-E01`~`SV-E04`, 오목/공동 블록 재배치, 원·타원 다각형 이력 보존, 기존 P0/P1/P2 200건 100% 통과)를 달성한다.
- **제외 범위 (후속 P4~P5)**: `excavate` (`SV-X*`), `analytic_discs=True` 해석적 곡선 교차, `NativeGeometryBackend` (`SV-B*`)

## 현재 진행 상태 (2026-12-09 12:53 +0900)

- **P3-01**: 외부 감사 및 독립 테스트 PASS. 상세 결과는 [P3-01_Audit_Report.md](./P3-01_Audit_Report.md).
- **P3-02**: 외부 감사 및 독립 테스트 PASS (`23 passed`, 전체 `223 passed`). 상세 결과는 [P3-02_Audit_Report.md](./P3-02_Audit_Report.md).
- **P3-03**: 면적 수지/형상 이력 구현 후 외부 감사에서 `SV-M01` 공유면 면적 중복 회귀 결함이 발견되었다. `_unique_patch_area` 허용치 비교와 공동 호스트의 `_section_triangles` 경계 루프 분류를 수정했고, 외부 최종 검증에서 `27 passed` 집중 검증과 `227 passed` 전체 회귀를 달성했다. 상세 내용은 [P3-03_Handoff.md](./P3-03_Handoff.md)와 [P3-03_Audit_Report.md](./P3-03_Audit_Report.md)를 참고한다.
- **P3-04**: Gate E3 최종 통합 검증 PASS로 마감했다. P3-01~03 구현과 P0/P1/P2 회귀가 함께 통과했으며 `SKIPPED`는 0건이다. 상세 내용은 [P3-04_Handoff.md](./P3-04_Handoff.md)를 참고한다.
- **Gate E3**: 완료.

---

## 실행 원칙

1. **P0/P1/P2 회귀 불변**: `Capabilities.fracture_embedding` 기본값은 `False`이며, 기존 P0/P1/P2 테스트 200건은 수정 없이 100% 통과를 유지한다.
2. **Stage B(`Capabilities`) 선행 게이트**: `fracture_embedding=False`일 때 `embed_fractures()`는 기존 `UNSUPPORTED` 계약을 유지하고, `True`일 때만 `PythonGeometryBackend`와 Stage B 대조 후 실행한다.
3. **단위 작업별 로그 기록**: 각 단계(`P3-01` ~ `P3-04`) 완료 시 `spec/2026-12-08/WorkLog.md`에 변경 파일과 `pytest` 결과를 기록한다.

---

## P3-01 — `Capabilities.fracture_embedding` 계약 & 원·타원 다각형 생성 헬퍼

- **목표**: `fracture_embedding` capability 게이트 연결 및 원·타원→다각형 생성 + 원형상 이력 기록 유틸리티 구축
- **구현 대상**:
  - `src/rockblocks/application/config.py`: `Capabilities`에 `fracture_embedding: bool = False` 추가 및 `validate_capabilities` / Stage B 대조 연결.
  - `src/rockblocks/geometry/backend/python_backend.py` & `registry.py`: `PythonGeometryBackend(..., fracture_embedding: bool = False)` 연결.
  - `src/rockblocks/domain/geometry.py` (또는 `src/rockblocks/geometry/shapes.py`): `circle_to_polygon_region`, `ellipse_to_polygon_region`, `rectangle_to_polygon_region` 헬퍼 구현 및 `GeometryRef` / `metadata` 원형상 이력(`shape`, 반경, 세그먼트 수) 기록 규칙 확정.
  - `src/rockblocks/fracture_embedding/service.py`: `fracture_embedding=False`일 때 기존 `UNSUPPORTED` 반환 유지, `EllipseRegion` 직접 입력 시 `UNSUPPORTED_GEOMETRY` 유지.
- **필수 검증**:
  - `fracture_embedding=False` 기본 P0 회귀 유지.
  - 원/타원 다각형 생성 헬퍼의 면적·CCW·원형상 이력 보존 및 `reconstruct()` 정상 통과.

---

## P3-02 — 블록-절리 2D/3D 클리핑 엔진 (`bollocks` 볼록 고속 + 오목/공동 일반 지원)

- **목표**: 작업 좌표계 정렬(`unit_scale` + `origin_shift_xyz`), 볼록 블록 반공간 클리핑, 오목/공동(`cavity_shell_ids`) 블록 2D 단면 클리핑 및 0D/1D 접촉 분리 구현
- **구현 대상**:
  - `src/rockblocks/fracture_embedding/clipping.py` (신설) 또는 `service.py`:
    - `SourceJoint`를 `unit_scale` 및 `working.origin_shift_xyz`로 작업 좌표계(m) 변환.
    - `BoundingBoxIndex`를 활용한 블록-절리 후보 광역 필터링.
    - **볼록 블록**: 블록 외곽 면 평면 기반 2D 반공간 클리핑.
    - **오목·공동 블록**: 절리 평면과 블록(외곽 셸 + 공동 셸) 면의 교선 추출 + 절리 다각형 분할 셀 중 `point_in_block == +1` 엄격 내부 셀만 추출(P2 `triangulate_polygon_with_holes_2d` 재사용).
    - **역할 분류**: 공면 `SharedInterface` (`SHARED_INTERFACE` + `interface_face_id` 양쪽 블록 생성), 공면 `ORIGINAL_EXTERIOR` (`EXPOSED`), 엄격 내부 (`INTERNAL`), 면적 0인 0D/1D 접촉 (`lower_dimensional_contact_refs`), 불확실 대역 ($\epsilon_p < d \le 10\epsilon_p$ → `UNCERTAIN`).
- **필수 검증**:
  - `SV-E01` (내부 절리 복원, `0.25 m²`, 짜투리 무관), `SV-E02` (관통면 `x=0.5` + 내부면 `z=0.5` 분리 `0.125 m²` x 2, 동일 `SourceId`, 교차선 면적 0).
  - `SV-E03` (원래 유한 절리 범위 초과 금지).
  - 오목 블록 및 공동 호스트 블록(`SV-M01`) 내부 절리 클리핑.

---

## P3-03 — 절리 면적 수지(`SV-E04`) 아티팩트, 원형상 이력 보고 & 승인 상태 분리

- **목표**: `SV-E04` 3종 면적 수지 자동 검산·보고(`embedding_summary.json`) 및 `ValidatedBlockSystem` 승인 불변 보장
- **구현 대상**:
  - `src/rockblocks/fracture_embedding/service.py` & `src/rockblocks/observability/reporting.py`:
    - 절리별·전체 `unique_embedded_area_m2`, `block_patch_area_sum_m2`, `exterior_excluded_area_m2`, `source_joint_area_m2`, `area_balance_residual_m2` 계산 및 `embedding_summary.json` 아티팩트 기록.
    - 원형상 이력(`GeometryRef` / `SourceModel.metadata`)을 `embedding_summary.json`에 함께 기록.
    - 수지 오차 초과 시 `FAILED`/`UNCERTAIN` 반환 및 기존 `ValidatedBlockSystem` 승인 상태/`verification_report.json` 무수정 보장.
- **필수 검증**:
  - `SV-E04`: 암반 내부 + 외부 절리 혼합 시 고유 면적·블록 합산 면적·외부 면적 수지 일치 확인.
  - `allow_origin_shift=True` 대좌표계(`(1e6, -1e6, 1e6)`) 입력에서도 `reconstruct` → `embed_fractures` 전체 좌표 일치 및 수지 보존 확인.
  - `embed_fractures` 실패 시에도 기존 `ValidatedBlockSystem` 및 `verification_report.json` 불변 확인.

---

## P3-04 — Gate E3 최종 통합 검증 & 회귀 확인

- **목표**: P3 전체(`SV-E01`~`SV-E04`, 오목/공동, 원·타원 다각형 이력, 대좌표계) 및 P0/P1/P2 200건 회귀 전수 통과
- **Gate E3 최종 합격 기준**:
  - `tests/system_verification/embedding/test_p3_fracture_embedding.py` (`SV-E01`~`SV-E04`, 오목/공동, 대좌표계, P0 차단 회귀) 전수 PASS
  - `tests/unit/test_p3_shapes_and_clipping.py` (원·타원 다각형 생성, 원형상 이력 보존, 0D/1D 접촉 분리, 면적 수지 검산) 전수 PASS
  - 기존 P0(140) + P1(41) + P2(19) = 200건 회귀 100% PASS, `SKIPPED` 0건, `compileall` PASS
- **최종 상태 (2026-12-09 12:53 +0900)**:
  - 외부 독립 검증: P3-01~P3-03 집중 검증 `27 passed`
  - 전체 회귀 + 신규 테스트: `227 passed`, `SKIPPED` 0건
  - 정적 구문 컴파일: `src tests` compileall PASS
  - 판정: Gate E3 PASS
