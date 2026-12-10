# P4 스펙 결정사항 (Excavation & Canonical Model Exchange)

- **작성 일시**: 2026-12-09 +0900
- **선행 기준**: P3 Gate E3 완료 (`227 passed`, `compileall` PASS) 및 로드맵 개정(`d07bf8f`: P4 굴착·정식 모델 교환 / P5 프로파일링 기반 C++ / P6 해석기 어댑터 분리)
- **대상 범위**: `excavate` (`SV-X01`~`SV-X05`, 다단계 순차 굴착, 터널 프로파일 솔리드 헬퍼, 계보 `unchanged/modified/removed/split`), 굴착 후 재구성·검증·절리 재배치 파이프라인 연결, 정식 모델 교환 형식(`ResultWriter`/`ResultReader`)
- **제외 범위**: P5 사전 프로파일링 기반 선택적 C++ 백엔드(`NativeGeometryBackend`), P6 DEM/DDA 해석기 어댑터(`SolverAdapter`)

---

## Q1. 굴착 공간(`excavation_solid`) 입력 검증 및 좌표·단위 정렬 방식 — **옵션 A 확정**

- **결정**:
  1. `ExcavationService.carve`는 `ExcavationRequest.excavation_solid`(`SourceSolid`)의 **폐합 여부, 외향 법선 방향, 자기교차 여부**를 사전 검사한다.
  2. `request.length_unit`과 `ValidatedBlockSystem`의 작업 좌표계 기준(`WorkingModel.origin_shift_xyz`, `m` 단위)을 반영해 **작업 좌표계(`m`)로 자동 변환·정렬**한 뒤 연산한다.
  3. `Capabilities.excavation` 게이트를 유지해, `excavation=False`인 기본(P0~P3) 프로파일에서는 기존과 동일하게 `OperationStatus.UNSUPPORTED`를 반환한다.
  4. `src/rockblocks/geometry/shapes.py`에 `dlo_ori` 터널 입력 형식(`tunnel_polygon_xz_m` 또는 원형 `radius`+`n_sides`, `length`, `axis`, `axis_angle_deg`, `center_x/y/z`)과 호환되는 **폐합 터널 솔리드 생성 헬퍼**를 함께 제공한다.
- **근거**: 대좌표계 및 다양한 단위(`m`/`mm`) 모델에서 전역 터널 중심·회전 좌표를 그대로 입력받아도 암반과 정확히 정렬되며, 잘못된 굴착 솔리드로 인한 차집합 오류를 초기에 차단한다.

---

## Q2. 고체 차집합(`carve`) 기하 연산 범위 및 다단계 순차 굴착 지원 — **옵션 A 확정**

- **결정**: **일반 3D 고체 차집합(`블록 \ 굴착공간`)** 을 구현해 볼록·오목 블록 및 내부 공동(`SV-X01`~`SV-X05`)을 모두 지원하며, **일정 간격으로 연속 굴착하는 다단계 순차 굴착(막장 전진)** 을 지원한다.
  - 블록(외곽 셸 + 공동 셸)과 굴착 솔리드의 3D 면 교차 분할 후 `point_in_block` 판별로 `블록 내부 ∧ 굴착공간 외부` 잔존 셀만 추출하고 연결 성분을 분리한다.
  - 순차 굴착 시 이전 단계 굴착으로 생긴 `EXCAVATION_FREE_FACE`(자유면) 출처를 보존하고, 인접 단계 굴착 경계가 공면으로 맞닿을 때 0 체적 미세 조각(sliver)이 남지 않도록 정리한다.
- **근거**: 다각형 터널 굴착 직후의 잔존 블록은 자연스럽게 오목 다면체나 복수 셸이 되므로, 2단계·3단계 순차 굴착을 이어가려면 오목·공동 블록의 일반 차집합이 필수다.

---

## Q3. 굴착 후 재구성·독립 검증·절리 재배치(`SV-X05`) 파이프라인 연결 — **옵션 A 확정**

- **결정**: **내부 역할 분리 유지 + 사용자용 통합 파이프라인 헬퍼 제공**
  - `ExcavationService.carve`는 설계 스펙(`03_DesignSpec.md §4.14, §28.1`)대로 **미승인 `ExcavationCandidateResult` (`CandidateBlockSystem` + `BlockLineageEntry` 4종 `unchanged/modified/removed/split` + 자유면 `EXCAVATION_FREE_FACE`와 절리면 `JOINT_INTERFACE` 출처 분리)** 만 반환한다.
  - 후속 흐름(`굴착 후보 → 공통 인터페이스 재구성(부분 공유면 재분할·오래된 참조 제거) → 독립 검증/승인 → 선택적 절리 재배치`)을 연결하는 명시적 파이프라인 함수/서비스를 함께 제공해, 다단계 순차 굴착과 `SV-X05`를 일관되게 실행할 수 있게 한다.
- **근거**: "검증 없는 자동 승인 금지" 핵심 불변식을 100% 유지하면서, 사용자 호출 편의성과 단계별 진단 추적을 동시에 확보한다.

---

## Q4. 정식 모델 교환 형식(`ResultWriter` / `ResultReader`) 포맷 및 무결성 정책 — **옵션 A 확정**

- **결정**: **`JSON + NPZ` 디렉터리 번들 형식 + SHA-256 무결성 검증**을 정식 모델 교환 형식으로 채택한다.
  - 구조·계보·절리 패치·검증 프로파일·백엔드·`model_revision`·`format_version` 등 승인 메타데이터는 **JSON**으로, 정점 좌표(`float64`)·인덱스(`int64`) 등 수치 배열은 정밀도 손실 없이 **NPZ**로 분리 저장한다.
  - 번들 내 각 파일의 **SHA-256 체크섬**과 스키마 버전을 매니페스트(`ExportManifest` 및 번들 메타)에 기록하며, `ResultReader.read()`는 체크섬·버전 불일치 또는 외부 변조가 감지되면 승인 모델로 복원하지 않고 오류/경고(`FAILED`)를 반환한다.
  - 복원된 `ValidatedBlockSystem`은 저장 당시의 승인 기록으로 취급하며, 출처·무결성이 검증되지 않은 외부 파일은 신뢰된 승인 결과로 자동 처리하지 않는다.
- **근거**: 대용량·다각형 터널 모델에서 정밀도와 성능을 확보하고, 추후 P6(DEM/DDA 해석기 맞춤 어댑터)이 안전하게 읽을 수 있는 중립 표준 포맷을 제공한다.

---

## Q5. P4 구현 및 독립 테스트·감사 역할 분담 — **옵션 B 확정**

- **구현 담당 (`코파일럿`)**: `src/rockblocks/` 구현 코드 작성 + `compileall` / `git diff --check` 확인 + 각 단계별 `spec/2026-12-08/P4-0X_Handoff.md` 작성 (테스트 파일 작성·수정·실행 제외).
- **독립 테스트·감사 담당 (`안티그래비티 / 제미나이`)**: 구현 코드·핸드오프 리뷰, 독립 단위·시스템 검증 테스트 작성 및 실행, 회귀 확인, `spec/2026-12-08/P4-0X_Audit_Report.md` 작성.

---

## Q6. P4-03 굴착 후 재구성·검증·절리 재배치 공개 API 및 순차 굴착 규칙 — **옵션 A 확정**

- **결정**: 기존 `excavate(...) -> OperationResult[ExcavationCandidateResult]` 계약을 유지한 채, `src/rockblocks/api/public.py`에 후속 파이프라인 공개 함수를 추가한다.
  - `excavate_and_validate(...)`: `carve` → `InterfaceBuilder` 재구성(부분 공유면 재분할·오래된 참조 제거) → `VerificationService.verify` + `approve` → (선택 `embed_fractures_after=True`) 절리 재배치(`embed_fractures`)를 단일 흐름으로 연결한다.
  - `excavate_sequence(...)`: 각 단계 결과를 `output_directory / f"step_{idx:03d}_{request.stage_id}"` 하위 디렉터리에 격리 저장하며, 직전 단계의 승인된 `ValidatedBlockSystem`을 다음 단계 입력으로 전달해 단계별 `BlockLineageEntry`와 승인 이력을 유지한다.
- **근거**: "검증 없는 자동 승인 금지"를 지키면서 다단계 순차 굴착 및 `SV-X05`를 일관되게 실행할 수 있다.

---

## Q7. P4-04 정식 모델 교환 형식(`ResultWriter` / `ResultReader`) 저장·복원 범위 — **옵션 A 확정**

- **결정**: `ValidatedBlockSystem`을 **필수**로 저장·복원하고, `FractureEmbeddingResult` 및 `BlockLineageEntry` 목록은 **선택(optional)** 으로 동일 `JSON + NPZ` 번들에 함께 수록할 수 있게 한다 (`export_result_bundle` / `import_result_bundle`).
  - **확장성 고려**: 현재 P4에서는 추출·승인된 블록 품질 확인이 주목적이지만, 추후 스키마 변경과 P6 DEM/DDA 해석기 어댑터 연동을 염두에 두고 `format_version`과 선택 섹션(`embedding`, `lineage`, `metadata`)을 명확히 분리한다.
- **근거**: 어댑터 개발 시 블록·인터페이스·절리 패치·굴착 계보를 하나의 무결성 검증된 번들에서 즉시 읽어 매핑할 수 있어 재작업을 방지한다.
