# P4 실제 코드 구현 계획 (Gate F)

- **작성 일시**: 2026-12-09 +0900
- **선행 기준**: P3 Gate E3 완료 (`227 passed`, `compileall` PASS) 및 [P4_Spec_Decisions.md](./P4_Spec_Decisions.md)
- **목적**: 굴착(`excavate`, 다단계 순차 굴착, `SV-X01`~`SV-X05`), 굴착 후 재구성·검증·절리 재배치 파이프라인, 정식 모델 교환 형식(`ResultWriter`/`ResultReader`)을 단계별로 구현해 **Gate F**를 달성한다.
- **역할 분담**:
  - **구현 (`코파일럿`)**: 각 단계(`P4-01` ~ `P4-04`) 프로덕션 코드 구현 및 `P4-0X_Handoff.md` 작성.
  - **독립 테스트·감사 (`안티그래비티`)**: 코드 리뷰, 독립 테스트 작성·실행, `P4-0X_Audit_Report.md` 작성 및 Gate F 최종 판정.
- **제외 범위 (후속 P5~P6)**: P5 사전 프로파일링 기반 선택적 C++ 백엔드(`NativeGeometryBackend`), P6 DEM/DDA 해석기 어댑터(`SolverAdapter`)

---

## 현재 진행 상태 (2026-12-09 22:22 +0900)

- **P4-01**: 외부 감사 및 독립 테스트 PASS (`5 passed`). 상세 결과는 [P4-01_Audit_Report.md](./P4-01_Audit_Report.md).
- **P4-02**: 외부 감사 및 독립 테스트 PASS (`6 passed`, 전체 `238 passed`). 상세 결과는 [P4-02_Audit_Report.md](./P4-02_Audit_Report.md).
- **P4-03**: 최종 독립 감사 PASS (`4/4`, 전체 `242 passed`)
- **P4-04**: 프로덕션 구현 완료 (핸드오프 작성; 독립 검증 대기)
- **Gate F**: 대기

---

## 실행 원칙

1. **P0/P1/P2/P3 회귀 불변**: `Capabilities.excavation` 기본값은 `False`이며, 기존 `227 passed` 회귀는 수정 없이 100% 통과를 유지한다.
2. **Stage B(`Capabilities`) 선행 게이트**: `excavation=False`일 때 `excavate()`는 기존 `UNSUPPORTED` 계약을 유지하고, `True`일 때만 실행한다.
3. **검증 없는 자동 승인 금지**: `carve()`는 미승인 `ExcavationCandidateResult`만 반환하고, 재구성·독립 검증을 거쳐야만 `ValidatedBlockSystem`으로 승격된다.
4. **단위 작업별 기록**: 각 단계 완료 시 `P4-0X_Handoff.md` / `P4-0X_Audit_Report.md`와 `spec/2026-12-08/WorkLog.md`를 갱신한다.

---

## P4-01 — `Capabilities.excavation` 계약, 굴착 솔리드 사전 검증 & 터널 프로파일 생성 헬퍼

- **목표**: 굴착 capability 게이트 연결, 굴착 솔리드(`SourceSolid`) 기하 검증·작업 좌표계 정렬, `dlo_ori` 호환 터널 프로파일 솔리드 헬퍼 구축
- **구현 대상 (`코파일럿`)**:
  - `src/rockblocks/application/config.py` / `geometry/backend/python_backend.py` / `registry.py`: `Capabilities.excavation` Stage B 대조 및 `PythonGeometryBackend(..., excavation: bool = False)` 연결.
  - `src/rockblocks/geometry/shapes.py`: `tunnel_profile_to_solid` (다각형 2D 단면 또는 원형 `radius`+`n_sides`, `length`, `axis`, `axis_angle_deg`, `center` 기반 폐합·외향 `SourceSolid` 생성 헬퍼) 추가.
  - `src/rockblocks/excavation/service.py` (및 검증 헬퍼): `excavation=False` 시 `UNSUPPORTED` 유지, `excavation=True`일 때 입력 `SourceSolid`의 폐합·외향 방향·자기교차 검사 및 `length_unit` + `origin_shift_xyz` 작업 좌표계(`m`) 정렬 구현.
- **독립 검증 (`안티그래비티`)**:
  - `excavation=False` 기본 P0 회귀 유지 확인.
  - 터널 프로파일 헬퍼(36각형 다각형, 원형, 회전각 `axis_angle_deg`, 중심 이동)의 폐합·외향·체적 정확성 및 비폐합/자기교차/잘못된 단위 거부 확인.

---

## P4-02 — 일반 3D 고체 차집합(`carve`), 다단계 순차 굴착 & 블록 계보(`SV-X01`~`SV-X04`)

- **목표**: 볼록·오목·공동 블록 대상 일반 3D 고체 차집합, 연결 성분 분리, 4종 계보(`unchanged/modified/removed/split`), 다단계 순차 굴착 및 면 출처 보존 구현
- **구현 대상 (`코파일럿`)**:
  - `src/rockblocks/excavation/` (필요 시 `boolean.py` / `carving.py` 신설) 및 `service.py` / `python_backend.py`:
    - `BoundingBoxIndex` 기반 영향 블록 필터링.
    - 블록(외곽 셸 + 공동 셸)과 굴착 솔리드의 3D 면 교차 분할 → `블록 내부 ∧ 굴착공간 외부` 잔존 셀 추출 → 연결 성분 분리로 새 `CandidateBlock` 구성.
    - `BlockLineageEntry` 4종(`unchanged`, `modified`, `removed`, `split`) 정확 기록.
    - 기존 면(`ORIGINAL_EXTERIOR`, `JOINT_INTERFACE`, 이전 `EXCAVATION_FREE_FACE`)과 새 굴착 자유면(`EXCAVATION_FREE_FACE`) 출처 분리 보존 및 연속/인접 단계 공면 접촉 시 0 체적 슬리버 제거.
- **독립 검증 (`안티그래비티`)**:
  - `SV-X01` (굴착 없음 → `unchanged`, 체적 불변, 새 자유면 없음).
  - `SV-X02` (완전 제거 → 잔존 블록 0개, `removed`, `UNSUPPORTED`와 구분).
  - `SV-X03` (슬래브 굴착 분할 → 블록 2개 `[0.4, 0.4]`, `split`, 자유면 `x=0.4, 0.6`).
  - `SV-X04` (내부 공동 → 외곽 셸 1 + 공동 셸 1, 잔존 체적 `0.875`).
  - 다단계 순차 굴착(절리 분할 블록에 터널을 일정 간격으로 2~3단계 연속 차집합).

---

## P4-03 — 굴착 후 재구성·독립 검증·절리 재배치(`SV-X05`) 파이프라인 연결

- **목표**: 굴착 후보의 공통 인터페이스 재구성(부분 공유면 재분할·오래된 참조 제거), 독립 검증/승인, 선택적 절리 재임베딩 연결 및 통합 순차 파이프라인 제공
- **구현 대상 (`코파일럿`)**:
  - `src/rockblocks/excavation/` & `reconstruction/` & `api/public.py`:
    - `ExcavationCandidateResult`를 입력받아 부분 공유면을 재분할하고 삭제/제거된 면·블록의 오래된 인터페이스 참조를 정리한 뒤 `validate`로 승격하는 후속 흐름 연결.
    - `EXCAVATION_FREE_FACE`와 `JOINT_INTERFACE` 출처가 재구성·검증·절리 재배치(`embed_fractures`) 후에도 정확히 구분·보존되도록 연결.
    - `api/public.py`에 기존 `excavate()`를 유지하면서 `excavate_and_validate(...)` 및 `excavate_sequence(...)` (`step_{idx:03d}_{stage_id}` 하위 디렉터리 격리) 공개 API 추가.
- **독립 검증 (`안티그래비티`)**:
  - `SV-X05` (굴착과 절리 교차: 기존 절리 인터페이스 일부 제거, 굴착 자유면 생성·출처 구분, 부분 공유면 재분할, 오래된 참조 제거, 내부 절리 재배치 및 면적 수지 유지).
  - 다단계 순차 굴착(`1단계 굴착→검증 → 2단계 굴착→검증 → 절리 재배치`) 종단 간 통합 검증.

---

## P4-04 — 정식 모델 교환 형식(`ResultWriter` / `ResultReader`) & Gate F 최종 통합 검증

- **목표**: `JSON + NPZ` 번들 기반 정식 `ResultWriter` / `ResultReader` 구현, SHA-256 무결성·스키마 버전·승인 메타데이터 보존 검증, Gate F 최종 통합 통과
- **구현 대상 (`코파일럿`)**:
  - `src/rockblocks/adapters/output/result_io.py` (및 정식 번들 직렬화 모듈):
    - `BundleResultWriter` / `BundleResultReader` (`ResultWriter` / `ResultReader` Protocol 구현).
    - `ValidatedBlockSystem` 필수 + `FractureEmbeddingResult` / `BlockLineageEntry` 선택(optional) 수록, 향후 스키마 확장 및 P6 어댑터 연동을 고려한 `format_version`·선택 섹션 분리.
    - `ExportManifest` + 번들 메타 JSON(`format_version`, 검증 프로파일, 백엔드·코드 정보, `model_revision`, SHA-256 파일 체크섬) + 정밀 좌표/인덱스 NPZ 저장 및 복원.
    - 외부 변조(체크섬 불일치), 스키마 버전 불일치, 누락 파일 시 복원 거부(`FAILED`) 및 승인 기록 의미 보존.
  - `src/rockblocks/api/public.py`: `export_result_bundle(...)` / `import_result_bundle(...)` 공개 함수 연결.
- **Gate F 최종 합격 기준 (`안티그래비티`)**:
  - P4-01 ~ P4-04 전수 PASS (`SV-X01`~`SV-X05`, 다단계 순차 굴착, 터널 프로파일 헬퍼, `ResultWriter`/`ResultReader` 왕복 및 변조 차단).
  - 기존 P0~P3 회귀 227건 100% PASS, `SKIPPED` 0건, `compileall` PASS.
