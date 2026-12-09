# P3 스펙 결정사항 (Fracture Embedding & Polygon Discretization)

- **작성 일시**: 2026-12-09 +0900
- **선행 기준**: P1 Gate E1 완료 (`181 passed`) 및 P2 Gate E2 완료 (`200 passed`, `compileall` PASS)
- **대상 범위**: `embed_fractures` (원본 절리 사후 재배치, `SV-E01`~`SV-E04`), 원·타원 다각형 생성 헬퍼 및 원형상 이력 보존
- **제외 범위**: 해석적 타원 교차(`analytic_discs=True` 직접 곡선 해법), 굴착(`excavate`, P4), C++ `NativeGeometryBackend` (P5)

---

## Q1. 좌표계 및 원점 이동(`WorkingModel.origin_shift_xyz`) 정렬 규칙 — **옵션 A 확정**

- **결정**: `embed_fractures` 내부에서 `SourceJoint`를 `unit_scale` 및 `working.origin_shift_xyz`를 적용해 **작업 좌표계(m)** 로 변환한 뒤 `ValidatedBlockSystem`과 클리핑하고, 출력 `EmbeddedFracturePatch.region`도 `ValidatedBlockSystem`과 동일한 **작업 좌표계(m)** 로 반환한다.
- **근거**: 입력은 다양한 단위·대좌표계로 주어질 수 있으나, 계산과 출력 도메인 객체는 모두 작업 좌표계(m)로 통일해 정밀도와 후속 P4/해석기 연동을 일관되게 유지한다.

---

## Q2. 일반 고체 클리핑 범위 (볼록 블록 vs 오목·공동 블록) — **옵션 A 확정**

- **결정**: **볼록 블록 고속 클리핑 + 오목/공동(`cavity_shell_ids`) 블록 일반 지원**을 함께 구현한다.
  - 볼록 블록: 블록 경계 평면들의 반공간(half-space) 클리핑으로 빠르게 절단.
  - 오목·공동 블록: 절리 평면과 블록(외곽 셸 + 공동 셸) 면의 교선으로 절리 평면 상 2D 단면 셀을 구성하고, `point_in_block` 및 2D 다각형 교집합으로 엄격 내부 영역만 추출.
- **근거**: 초기 `SourceSolid`는 볼록이더라도, 유한 절리 분할 결과로 공동 호스트 블록(`SV-M01`)이나 오목 잔존 블록이 자연스럽게 발생하므로 일반 블록 지원을 필수로 둔다.

---

## Q3. 절리 패치 역할(`FracturePatchRole`) 분류 기준 — **추천안 확정**

1. **`SHARED_INTERFACE`**: 원본 절리가 내부 공유 인터페이스(`SharedInterface` with `JOINT_INTERFACE`)와 공면으로 겹치는 영역 → 인접 양쪽 블록(`side_a`, `side_b`) 각각에 패치를 생성하고 동일한 `interface_face_id`를 연결한다.
2. **`EXPOSED`**: 원본 절리가 블록의 외부 노출 경계면(`ORIGINAL_EXTERIOR`)과 공면으로 겹치는 영역 → 해당 블록에 `EXPOSED` (`interface_face_id=None`)로 기록한다.
3. **`INTERNAL`**: 블록 엄격 내부를 지나지만 블록을 분할하지 못한 미관통/dead-end 절리 영역(`SV-E01`, `SV-E02`) → 해당 블록에 `INTERNAL` (`interface_face_id=None`)로 기록한다.
4. **`LOWER_DIMENSIONAL_CONTACT`**: 절리가 블록의 꼭짓점(0D) 또는 모서리(1D)에만 스치고 면적 있는 2D 패치가 없는 경우(예: `SV-E02` 교차선) → 면적 있는 `EmbeddedFracturePatch`로 추가하지 않고 `FractureEmbeddingResult.lower_dimensional_contact_refs`에 기록한다.
5. **`UNCERTAIN`**: 클리핑 또는 경계 접촉 판정이 허용 오차 불확실 대역($\epsilon_p < d \le 10\epsilon_p$)에 걸리는 경우 → `OperationStatus.UNCERTAIN`을 반환한다.

---

## Q4. 원본 절리 연장 금지(`SV-E03`) 및 유한 범위 클리핑 규칙 — **확정**

- **결정**:
  - `embed_fractures`는 `WorkingModel`의 정규화/공면 분해 짜투리나 연장 평면을 쓰지 않고, **반드시 원본 `SourceJoint.region`의 실제 유한 2D 영역**(작업 좌표계 변환 후)을 기준으로 클리핑한다 (`SV-E01`, `SV-E03`).
  - 블록이 원본 절리보다 크더라도 재배치 패치는 원래 유한 절리 범위 밖으로 확장되지 않는다.
  - 암반 `SourceSolid` 외부에 놓인 절리 영역은 패치를 생성하지 않고 `SV-E04` 외부 면적 항목으로 분리 집계한다.

---

## Q5. 절리 면적 수지(`SV-E04`) 보고 및 검증 계약 — **옵션 A 확정**

- **결정**: `FractureEmbeddingResult`의 기존 도메인 필드 시그니처는 그대로 유지하고, `embedding_summary.json` 아티팩트에 절리별 및 전체 **3종 면적 수지**를 기록하고 서비스 내부에서 자동 검산한다:
  1. `unique_embedded_area_m2`: 고유 기하 패치 면적 (`SHARED_INTERFACE`는 1회만 계상)
  2. `block_patch_area_sum_m2`: 블록별 패치 면적 총합 (`SHARED_INTERFACE`는 양쪽 블록에서 각각 계상)
  3. `exterior_excluded_area_m2`: 암반 외부에 존재하는 원본 절리 면적
  - 수지 검산식: `abs(source_joint_area_m2 - (unique_embedded_area_m2 + exterior_excluded_area_m2)) <= area_tol` (초과 시 `FAILED`/`UNCERTAIN`).

---

## Q6. `Capabilities` 게이트 및 P0 회귀 유지 방식 — **옵션 A 확정**

- **결정**: `Capabilities` (`src/rockblocks/application/config.py`)에 `fracture_embedding: bool = False`를 추가한다.
  - `fracture_embedding=False` (P0/P1/P2 기본값): 기존 P0와 동일하게 `OperationStatus.UNSUPPORTED` 반환.
  - `fracture_embedding=True`: `PythonGeometryBackend.capabilities.fracture_embedding`과 Stage B 대조 후 실제 절리 재배치 실행.

---

## Q7. `SourceJoint` 형상 범위, 원·타원 다각형 생성 헬퍼 & 승인 상태 분리 — **확정**

- **형상 범위**: `PolygonRegion`(볼록·오목·구멍 포함) 전면 지원. `EllipseRegion` 직접 입력은 `analytic_discs=False` 기준 `UNSUPPORTED_GEOMETRY` 차단 계약을 유지한다.
- **원·타원 다각형 생성 헬퍼 및 이력 보존**:
  - 원형·타원형 절리는 입력/어댑터 헬퍼(예: `circle_to_polygon_region`, `ellipse_to_polygon_region`)를 통해 $N$각형 `PolygonRegion`으로 생성하여 기존 다각형 파이프라인과 100% 동일하게 처리한다.
  - 생성된 `PolygonRegion.geometry_ref` 및/또는 `SourceModel.metadata`에 원형상 정보(예: `shape=ellipse|circle|rectangle|polygon`, 반경/세그먼트 수)를 기록하고, `embedding_summary.json`에서 `source_joint_id`별 원형상 이력을 함께 보존한다.
- **승인 상태 분리**: `embed_fractures()`가 `FAILED`/`UNCERTAIN`/`UNSUPPORTED`를 반환하더라도 입력 `ValidatedBlockSystem`의 승인 상태와 `verification_report.json`은 변경·무효화하지 않는다.
