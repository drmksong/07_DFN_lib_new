# Phase 6 (P0-06 & P0-07: 파이프라인·공개 API·산출물·시스템 검증) 코드·테스트 적정성 감사 보고서

- **대상 저장소**: `07_DFN_lib_new`
- **기준 문서**: `spec/02_Codebase_Structure.md`, `spec/03_DesignSpec.md` (§2, §4.5, §5.3, §25~§37, §41), `spec/04_Test_Verification.md` (§3~§6, §7.13~§7.14, §8~§10, §14~§15, §22~§24), `spec/2026-12-06/WorkLog.md`, `spec/2026-12-06/P0_ImplementationPlan.md`
- **집계**: 총 **18건** (Critical **2** / High **9** / Medium **5** / Low **2**) — *(※ `P6-01`은 Phase 5 `P5-20`과 동일 결함 교차 참조)*

---

## 1. 검토 파일 목록

### 소스 및 설정 파일
| 상대 경로 | 줄 수 | 비고 |
|---|---:|---|
| `src/rockblocks/application/pipeline.py` | 364 | 표준 재구성 파이프라인 |
| `src/rockblocks/api/public.py` | 167 | 공개 API 4종 |
| `src/rockblocks/observability/artifacts.py` | 133 | `ArtifactStore`, `FileArtifactStore` |
| `src/rockblocks/observability/events.py` | 60 | `StageEvent`, `EventSink`, `LoggingEventSink` |
| `src/rockblocks/observability/reporting.py` | 95 | `write_run_manifest`, `write_verification_summary` |
| `src/rockblocks/adapters/input/model_io.py` | 1 | 빈 docstring 플레이스홀더 |
| `src/rockblocks/adapters/output/result_io.py` | 36 | `ExportManifest`, `ResultWriter`, `ResultReader` |
| `src/rockblocks/adapters/solvers/protocol.py` | 1 | 빈 docstring 플레이스홀더 |
| `src/rockblocks/adapters/visualization/export.py` | 1 | 빈 docstring 플레이스홀더 |
| `src/rockblocks/repair/service.py` | 1 | 빈 docstring 플레이스홀더 |
| `src/rockblocks/fracture_embedding/service.py` | 1 | 빈 docstring 플레이스홀더 |
| `src/rockblocks/excavation/service.py` | 1 | 빈 docstring 플레이스홀더 |
| `src/rockblocks/postprocessing/statistics.py` | 1 | 빈 docstring 플레이스홀더 |
| `pyproject.toml` | 31 | 패키지·pytest marker 설정 |
| `pyrightconfig.json` | 11 | 정적 타입 검사 설정 |

### 테스트 및 Fixture 파일
| 상대 경로 | 줄 수 | 비고 |
|---|---:|---|
| `tests/unit/test_p0_artifacts.py` | 60 | 산출물 저장소 단위 테스트 |
| `tests/integration/test_p0_public_api.py` | 114 | 공개 API 통합 테스트 |
| `tests/fixtures/builders.py` | 429 | P0 기준 사례·변환 빌더 |
| `tests/fixtures/assertions.py` | 65 | 시스템 검증 공용 단언 |
| `tests/system_verification/reference_cases/test_p0_reference_cases.py` | 66 | SV-T00~T06 |
| `tests/system_verification/invariance/test_p0_input_representation.py` | 147 | SV-I01~I04 |
| `tests/system_verification/invariance/test_p0_rigid_scale.py` | 155 | SV-R01~R04, UT-GEO-012 |

### 교차 검증을 위해 추가 확인한 파일
- `src/rockblocks/__init__.py` (21줄), `src/rockblocks/application/config.py` (135줄), `src/rockblocks/application/context.py` (29줄), `src/rockblocks/application/results.py` (23줄), `src/rockblocks/verification/input_checks.py` (157줄), `src/rockblocks/verification/service.py` (251줄), `src/rockblocks/geometry/backend/registry.py` (39줄), `src/rockblocks/repair/policy.py` (18줄), `src/rockblocks/topology/interfaces.py` (134줄), `src/rockblocks/domain/results.py` (54줄), `src/rockblocks/domain/geometry.py` (91줄), `src/rockblocks/geometry/transforms.py` (131줄)

---

## 2. 발견 결함 목록

### `P6-01`
- **심각도**: `Critical`
- **위치**: `src/rockblocks/application/pipeline.py:334-340`, `src/rockblocks/verification/service.py:228-243`, `tests/system_verification/invariance/test_p0_rigid_scale.py:39-45`
- **결함 주체**: `둘 다` *(※ Phase 5 `P5-20`과 동일 결함)*
- **상세 내용 및 근거**:
  - `pipeline.py:334`에서 `write_verification_summary(report, context)`를 호출해 `run_id`, `profile_id`, `model_revision`, 각 검사의 `check_id`/`status`/`method`/`diagnostics`/`evidence_refs`를 포함한 전체 `verification_report.json`과 `verification_summary.md`를 기록한다.
  - 그러나 직후 `pipeline.py:335-340`의 `self.verification.approve(...)`가 `verification/service.py:228-243`에서 **동일한 파일명 `"verification_report.json"`을 `run_id`·`diagnostics`·`evidence_refs`가 모두 제거된 축약 payload로 덮어쓴다.**
  - 결과적으로 정상 승인(`SUCCESS`)된 모든 실행의 디스크 산출물 `verification_report.json`에서 `03 §33.1`이 요구하는 `진단`·`증거 참조` 및 `run_id`가 유실된다.
  - 테스트 측 `_assert_approved_report()`(`test_p0_rigid_scale.py:39-45`)는 `profile_id`와 `check["status"] == "pass"`만 검사해 이 덮어쓰기를 전혀 적발하지 못했다.
- **권장 수정 방향 및 담당**: `VerificationService.approve()`가 `verification_report.json`을 임의 축약본으로 재작성하지 않고 `write_verification_summary()`(또는 공통 직렬화 함수)를 통해 완전한 보고서를 단일 경로로 영속화하도록 통합하고, 테스트에서 `run_id`/`artifact_schema_version`/`diagnostics`/`evidence_refs`/`verification_summary.md` 존재를 검증. **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

### `P6-02`
- **심각도**: `Critical`
- **위치**: `src/rockblocks/application/pipeline.py:126-149`, `src/rockblocks/api/public.py:90-116`
- **결함 주체**: `소스`
- **상세 내용 및 근거**:
  - `03 §34.1`(표준 처리 순서 Stage B: `B. 백엔드 기능 확인`), `03 §5.3`(line 1116: "백엔드 기능과 요청 기능의 비교는 파이프라인 초기화에서 수행한다"), `02 §16.1`(line 881: "선택한 기능이 실제 백엔드 능력보다 크면 실행 시작 시 보고한다")을 위반하여 **Stage B가 완전히 누락**되어 있다.
  - `src/rockblocks/` 전체에서 `backend.capabilities()` 호출 지점이 0건이다(데드 코드).
  - 반례: `RunConfig.requested_capabilities`에 `coplanar_overlaps=True`, `faces_with_holes=True`, `excavation=True` 등을 설정해 `reconstruct()` 또는 `verify()`를 호출해도 시작 단계에서 거부되지 않고 그대로 실행된다.
  - `api/public.py:90-116`의 `verify()` 역시 `validate_config(config)` 및 기능 대조를 전혀 호출하지 않는다.
- **권장 수정 방향 및 담당**: `ReconstructionPipeline.run()`의 Stage A 직후(Stage B) 및 `api.public.verify()`에서 `config.requested_capabilities`의 True 필드가 `backend.capabilities()`의 False 필드와 충돌하는지 검사해 `OperationStatus.UNSUPPORTED`(`UNSUPPORTED_GEOMETRY` 또는 `INVALID_CONFIGURATION` 진단)로 즉시 중단하고 단위/통합 테스트 추가. **담당**: Copilot

### `P6-03`
- **심각도**: `High`
- **위치**: `src/rockblocks/application/pipeline.py:149-161`
- **결함 주체**: `소스`
- **상세 내용 및 근거**:
  - `03 §34.1`(입력 검사 처리, lines 3860-3868)은 `check_source_model()` 결과 매핑을 다음과 같이 규정한다:
    - `PASS` → 진행 / `FAIL` → `FAILED` / `INDETERMINATE` → **진단에 따라 `UNSUPPORTED` 또는 `UNCERTAIN`** / `NOT_RUN` → **내부 실행 오류로 처리**.
  - 실제로 `verification/input_checks.py:52-79`는 `EllipseRegion`과 `hole_loops_uv`에 대해 `CheckStatus.INDETERMINATE` + `Diagnostic(code="UNSUPPORTED_GEOMETRY")`를 반환한다.
  - 그러나 `pipeline.py:151-155`는 `CheckStatus.INDETERMINATE`를 무조건 `OperationStatus.UNCERTAIN`으로 매핑한다.
  - 반례: 타원 절리(`EllipseRegion`)나 구멍이 있는 면(`hole_loops_uv`)을 `reconstruct()`에 전달하면 `OperationStatus.UNSUPPORTED`가 아니라 `OperationStatus.UNCERTAIN`이 반환된다. 또한 `CheckStatus.NOT_RUN` 시 내부 오류 진단을 추가하지 않는다.
- **권장 수정 방향 및 담당**: `input_check.status == CheckStatus.INDETERMINATE`일 때 진단에 `UNSUPPORTED_GEOMETRY`(또는 `UNSUPPORTED_*`)가 포함되면 `OperationStatus.UNSUPPORTED`, 그 외(`UNCERTAIN_COORDINATE_RANGE` 등)는 `OperationStatus.UNCERTAIN`으로 분기하고, `NOT_RUN`은 명시적 내부 오류 진단과 함께 `FAILED` 반환. **담당**: Copilot

### `P6-04`
- **심각도**: `High`
- **위치**: `src/rockblocks/application/pipeline.py:59-119, 163-364`
- **결함 주체**: `소스`
- **상세 내용 및 근거**:
  - `03 §31.1`(line 3669)과 `03 §34.1`(lines 3899-3909)은 `save_checkpoints=True`일 때 각 주요 단계에서 단계 이름·입력 revision·설정 참조·객체 수·산출물 참조·진단을 기록한 `checkpoints/<stage_name>.json` 및 대응 수치 배열 `checkpoints/<stage_name>.npz` 저장을 규정한다.
  - 실제 `pipeline.py`에서 `_checkpoint()`는 실패 중단 헬퍼 `_stop()`(line 95) 내부에서만 호출된다.
  - 반례: `system_config()`(`save_checkpoints=True`)로 `SV-T00~T06` 정상 실행 시 `checkpoints/` 디렉터리 및 파일이 **단 1개도 생성되지 않는다.**
  - 실패 시에도 `_checkpoint()`는 `stage_name`, `model_revision`, `diagnostics` 3개 필드만 JSON에 저장하고 `checkpoints/<stage>.npz`, 객체 수, 설정 참조, `array_ref`를 전혀 기록하지 않는다. 또한 `approval` 실패 경로(`pipeline.py:341-352`)는 `_stop()`을 거치지 않아 체크포인트조차 누락된다.
- **권장 수정 방향 및 담당**: D~Q 각 주요 단계 완료 및 실패/중단 시 `save_checkpoints=True`이면 단계별 `checkpoints/<stage_name>.json`(단계명·revision·설정 참조·객체 수·`array_ref`·진단)과 대응 `.npz`(정점 좌표·모서리 인덱스 등 수치 배열)를 기록하도록 구현하고 `UT-ART-005`로 검증. **담당**: Copilot

### `P6-05`
- **심각도**: `High`
- **위치**: `src/rockblocks/application/pipeline.py:134-364` (및 전체 서비스 모듈)
- **결함 주체**: `둘 다`
- **상세 내용 및 근거**:
  - `03 §37.1`(lines 4097-4109)은 최소한 면 쌍 처리·선분 쌍 처리·면 추적·셸 추적·블록 쌍 검사·기준 셀 분할·클리핑 반복에서 `cancellation.is_cancelled`를 확인하고 `CANCELLED`를 반환하도록 규정한다.
  - `src/rockblocks/` 전체 검색 결과 `is_cancelled` 검사는 `pipeline.py:134`(Stage C 이전, 실행 시작 전 1회)뿐이며, Stage D~R 사이나 어떤 서비스 내부 루프에서도 취소를 확인하지 않는다.
  - 또한 `UT-API-003`(취소 시 `CANCELLED`, 승인 결과 없음, 중단 기록 존재) 테스트가 전혀 작성되어 있지 않다.
- **권장 수정 방향 및 담당**: `pipeline.py` 각 단계 경계 및 `03 §37.1`에 명시된 6개 P0 핵심 루프(`surface_pairs`, `trace_network`, `face_tracing`, `block_tracing`, `system_checks`의 블록 쌍/기준 셀)에 `context.cancellation.is_cancelled` 검사를 추가하고 `UT-API-003` 통합 테스트 작성. **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

### `P6-06`
- **심각도**: `High`
- **위치**: `src/rockblocks/adapters/input/model_io.py:1`, `src/rockblocks/adapters/visualization/export.py:1`, `src/rockblocks/adapters/solvers/protocol.py:1`, `src/rockblocks/repair/service.py:1`, `src/rockblocks/fracture_embedding/service.py:1`, `src/rockblocks/excavation/service.py:1`, `src/rockblocks/postprocessing/statistics.py:1`
- **결함 주체**: `소스`
- **상세 내용 및 근거**:
  - `03 §30.2`(line 3527)는 **P0 고정 범위**로 `adapters/` 4개 파일 전체의 Protocol(`ModelReader`, `ResultWriter`, `ResultReader`, `VisualizationExporter`, `SolverAdapter`)과 데이터클래스(`ExportManifest`, `CompatibilityReport`) 구현을 명시 요구한다. 그러나 `result_io.py`만 구현되어 있고 나머지 3개(`model_io.py`, `export.py`, `protocol.py`)는 1줄짜리 docstring만 남아 있다.
  - `03 §26.1`~`§29.1`에 P0 동작·공개 심볼이 명시된 `repair/service.py`(`RepairProposal`, `RepairService`), `fracture_embedding/service.py`(`FractureEmbeddingService`), `excavation/service.py`(`ExcavationService`), `postprocessing/statistics.py`(`BlockStatistics`, `summarize_blocks`) 4개 파일 역시 모두 1줄짜리 빈 플레이스홀더다.
  - 이 때문에 `api/public.py:119-167`이 서비스를 위임 호출하지 못하고 하드코딩 스텁으로 우회하고 있으며, `02 §12~§15, §18`의 공개 심볼을 import할 수 없어 `UT-RPR-001`, `UT-EMB-002`, `UT-EXC-001` 계약 테스트 자체가 불가능하다.
- **권장 수정 방향 및 담당**: `adapters/` 3개 파일에 `03 §30` Protocol/dataclass 정의를 추가하고, `repair/service.py`, `fracture_embedding/service.py`, `excavation/service.py`에 `03 §26~§28`의 P0 계약(`UNSUPPORTED`·정책 위반 반환) 및 `postprocessing/statistics.py`에 `BlockStatistics`/`summarize_blocks`를 구현한 뒤 `api/public.py`가 해당 서비스를 호출하도록 연결. **담당**: Copilot

### `P6-07`
- **심각도**: `High`
- **위치**: `tests/integration/test_p0_public_api.py:20-69, 101-114`
- **결함 주체**: `테스트`
- **상세 내용 및 근거**:
  - `source_cube()`(lines 20-56)는 6개 `SourceBoundaryFace` 모두에 `basis_xyz = np.eye(3)`을 사용하여 `face-0/2/4` 3개 면이 `(0,0,0)` 평면 `z=0`에 완전 중복 공면 배치되고 나머지 3개도 수평 XY 사각형이다. 닫힌 정육면체가 아니므로 `reconstruct()`가 매번 교차 단계에서 조기 중단한다.
  - 그 결과 `test_public_reconstruct_writes_manifest_and_stops_safely`(lines 59-69)의 단언 `assert result.status != OperationStatus.SUCCESS or result.validated_system is not None`은 `status != SUCCESS`로만 **공허하게(vacuously) 통과**하며, 정상 `SUCCESS` 경로와 "후보 생성 후 검증 실패 시 `SUCCESS` 차단"(`UT-API-001`) 어느 쪽도 검증하지 못한다.
  - `verify()`는 line 7에서 import만 하고 테스트가 전무(`UT-API-002` 누락)하며, `test_p0_extension_apis_are_explicitly_unsupported`(lines 101-114)는 `source=None, working=None, validated=None, request=None`을 전달해 타입 계약을 위반하고 실제 `ValidatedBlockSystem` 불변성(`UT-EXC-001`)도 검증하지 않는다.
- **권장 수정 방향 및 담당**: 유효한 단위 정육면체 fixture로 교체하고, (1) 정상 `reconstruct()` `SUCCESS` + `validated_system is not None` 확인, (2) 검증 실패 주입 시 `candidate_system is not None`이어도 `status != SUCCESS`·`validated_system is None` 확인(`UT-API-001`), (3) 결함 후보에 대한 `verify()` 호출 성공 + 보고서 `FAIL` 확인(`UT-API-002`), (4) 실제 `ValidatedBlockSystem`을 전달한 `embed_fractures()`/`excavate()`의 `UNSUPPORTED` 및 입력 불변성 확인(`UT-EMB-002`, `UT-EXC-001`). **담당**: Gemini

### `P6-08`
- **심각도**: `High`
- **위치**: `tests/fixtures/assertions.py:42-65`, `tests/system_verification/reference_cases/test_p0_reference_cases.py:41-66`, `tests/system_verification/invariance/test_p0_rigid_scale.py:48-155`
- **결함 주체**: `테스트`
- **상세 내용 및 근거**:
  - `04 §5.2`(lines 354-365)는 분할 동등성 판정을 "블록 개수 일치 / 체적 목록 일치 / 무게중심 목록 일치 / 원시 ID 목록 일치"로만 구현하는 것을 **명시 금지**하고, 기준 사례에서 알려진 공간 영역과의 **일대일 대응** 검사를 요구한다.
  - 그러나 `assertions.py:42-65`의 `assert_case()`는 오직 `len(blocks)`, `len(internal_interfaces)`, 정렬된 `block_volumes` 다중집합만 비교한다.
  - 이에 따라 `04 §10, §15`의 다음 필수 검증 항목이 누락되어 있다:
    - `SV-T00`: 정점 8 / 무방향 모서리 12 / 방향성 모서리 24 / 외피 면 패치 6 위상 수.
    - `SV-T02`: 좌(`0<x<0.5`)·우(`0.5<x<1`) 공간 영역 일대일 대응, 공유면 면적 `1.0 m²`, 동일 `FacePatch` 반대 방향 사용, 절리 `SourceId` 보존.
    - `SV-T04`: 8개 블록 각 면 인접 차수=3 인접 그래프, 중앙 교점 `(0.5, 0.5, 0.5)` 단일 정점.
    - `SV-T05`: 4개 영역 공간 대응 및 4-순환(4-cycle) 인접 그래프.
    - `SV-R01`/`SV-R03`: 역변환 후 원래 공간 영역과의 일대일 대응, 인접 그래프, 회전 하 입력 순서 불변(`SV-R03` line 2331).
    - `SV-R04`: 길이($\propto s$)·면적($\propto s^2$) 비례성 및 인접 그래프 보존(체적·인터페이스 수만 검사).
- **권장 수정 방향 및 담당**: `assertions.py`에 알려진 영역 대표점 포함(`point_in_block` 또는 독립 반평면 검사) 기반의 일대일 공간 대응 함수(`assert_partition_equivalent`)와 인접 그래프 동형 비교(`assert_adjacency_graph_equivalent`)를 구현하고, `SV-T00~T06`, `SV-I01~I04`, `SV-R01/R03/R04`의 누락 단언(위상 수, 공유면 면적, 길이·면적 스케일, 역변환 대응)을 보강. **담당**: Gemini

### `P6-09`
- **심각도**: `High`
- **위치**: `tests/fixtures/builders.py:85-178`
- **결함 주체**: `테스트`
- **상세 내용 및 근거**:
  - **왼손좌표계 경계면 결함 (`builders.py:87-90`)**: `cube_boundaries()`의 `boundary-0`(`x=0` 면)은 `basis = ((0,0,-1), (1,0,0), (0,1,0))`으로 열벡터가 `u=(0,1,0)`, `v=(0,0,1)`, `n=(-1,0,0)`이다. `u × v = (+1,0,0) = -n`이므로 `det(basis) = -1`(왼손좌표계)이며, 국부 CCW `outer_loop_uv`가 3D에서 **내향 법선**을 형성해 `basis_xyz[:, 2]`(외향 법선)와 모순된다(나머지 5개 면은 모두 `det=+1` 오른손좌표계). `04 §5.1`(line 332: "builder 자체도 shape·방향·체적을 확인한다") 자가 검증도 부재하다.
  - **관통 절리 형상 스펙 불일치 (`builders.py:121-178`)**: `04 §9.2`(lines 1643-1658)는 완전 관통 축 정렬 절리를 암반 외부까지 돌출된 `[-0.25, 1.25] × [-0.25, 1.25]` 유한 사각형으로 정의한다. 그러나 `x_joint()`, `y_joint()`, `z_joint()`의 기본값이 `(0.0, 1.0) × (0.0, 1.0)`으로 정육면체 경계에 딱 맞춰져 있어, `T02`, `T04`, `T05`(`x_joint`), `T06`가 암반 외부 돌출 절리 트리밍 경로를 실제로 시험하지 않는다(`oblique_joint`만 `-0.25..1.25`로 돌출).
- **권장 수정 방향 및 담당**: (1) `boundary-0`의 기저를 오른손 외향 좌표계(예: `origin=(0,0,0)`, `u=(0,0,1)`, `v=(0,1,0)`, `n=(-1,0,0)` → `basis=((0,0,-1),(0,1,0),(1,0,0))`, `det=+1`)로 교정하고 `builders.py`에 `det(basis) == +1` 및 외향 법선 자가 검증 추가, (2) 완전 관통 `x_joint`/`y_joint`/`z_joint`의 기본 범위를 `(-0.25, 1.25)`로 변경하여 `04 §9.2` 준수(변경 후 `SV-T02/T04/T05/T06` 전체 재실행 검증 필수). **담당**: Gemini

### `P6-10`
- **심각도**: `High`
- **위치**: `pyproject.toml:23-31`, `tests/` 전체 테스트 파일
- **결함 주체**: `테스트`
- **상세 내용 및 근거**:
  - `pyproject.toml:23-31`에 `unit`, `integration`, `system_verification`, `p0`, `extension`, `slow`, `native` 마커가 등록되어 있고, `04 §4.2`와 `04 §23`(line 2846)은 `python -m pytest tests/system_verification -m p0`를 공식 P0 시스템 검증 명령으로 정의한다.
  - 그러나 전체 테스트 파일 중 커스텀 마커가 붙은 테스트는 `test_p0_rigid_scale.py:67`의 `@pytest.mark.extension` **단 1개**뿐이며, `@pytest.mark.p0`, `@pytest.mark.unit`, `@pytest.mark.integration`, `@pytest.mark.system_verification`은 **0건**이다.
  - 반례: `pytest tests/system_verification -m p0` 실행 시 0개 테스트가 선택된다.
- **권장 수정 방향 및 담당**: 각 테스트 모듈(또는 `pytestmark`)에 계층 마커(`unit`/`integration`/`system_verification`)와 프로파일 마커(`p0`/`extension`)를 일관 부여하여 `04 §23`의 모든 실행 명령이 의도한 테스트 집합을 정확히 선택하도록 정비. **담당**: Gemini

### `P6-11`
- **심각도**: `High`
- **위치**: `tests/integration/test_p0_public_api.py`, `tests/unit/test_p0_artifacts.py`
- **결함 주체**: `테스트`
- **상세 내용 및 근거**:
  - `04 §8`의 통합 테스트 **`IT-001`(교차→모서리)**, **`IT-002`(모서리→블록 후보)**, **`IT-003`(인터페이스→승인)**, **`IT-004`(단계별 실패 모의 주입 시 후속 단계 미호출·진단 보존·부분 산출물 저장·오승인 차단)** 가 `tests/integration/`에 전혀 구현되지 않았다(`test_p0_public_api.py` 4개 함수만 존재).
  - `tests/unit/test_p0_artifacts.py` 역시 `04 §7.14`의 핵심 요구 다수가 누락되었다:
    - `UT-ART-001`: 절대 경로(`/tmp/...`), 중첩 `a/../../outside.json`, 심볼릭 링크 이탈, 빈 경로/`"."`, `write_arrays`/`write_text` 경로 이탈 미검증.
    - `UT-ART-003`: 쓰기/권한 실패 유도 및 실패 비은닉 검증 전무.
    - `UT-ART-004`: `Enum`·`Path`·`NewType` 직렬화, `float("inf")`/`float("-inf")` 거부, `np.ndarray` 직접 JSON 전달 거부 미검증.
    - `UT-ART-005`: `shape` 보존 단언, 비-`.npz` 확장자 거부, 체크포인트 JSON `array_ref`↔NPZ 키 일관성, 쓰기 오류 시 기존 정상 파일 무손상(원자적 교체) 미검증.
  - `observability/events.py` 및 `observability/reporting.py` 단위 테스트 전무.
- **권장 수정 방향 및 담당**: `tests/integration/test_p0_pipeline.py`(또는 `test_p0_public_api.py` 확장)에 `IT-001`~`IT-004`·`UT-API-001~003`·`UT-RPR-001` 추가, `tests/unit/test_p0_artifacts.py`에 `UT-ART-001~005` 누락 케이스 및 `reporting`/`events` 단위 테스트 보강. **담당**: Gemini

### `P6-12`
- **심각도**: `Medium`
- **위치**: `src/rockblocks/observability/artifacts.py:40-124`
- **결함 주체**: `소스`
- **상세 내용 및 근거**:
  - **(a) 루트 자체 경로(`""`, `"."`) 허용 및 루트 외부 `.tmp` 작성 (`artifacts.py:40-50, 72-78`)**: `relative_path="."` 전달 시 `resolved == self.root_directory`가 되어 `relative_to()`를 통과하며, `destination.with_name(f".{destination.name}.tmp")`가 **`root_directory.parent`(실행 루트 바깥)**에 임시 파일을 생성한다.
  - **(b) `Path` 직렬화 계약 미준수 (`artifacts.py:56-57`)**: `03 §31.1`(line 3673)과 `UT-ART-004`는 `Path`를 "실행 루트 기준 POSIX 상대 경로 문자열"로 변환하도록 요구하나, `value.as_posix()`는 루트 내부 절대 `Path`를 호스트 전체 절대 경로 그대로 출력하고 루트 외부 절대 `Path`도 차단하지 않는다.
  - **(c) `artifact_schema_version` 덮어쓰기 (`artifacts.py:86-92`)**: `{"artifact_schema_version": "p0.v1", **payload}` 순서 때문에 `payload`에 `"artifact_schema_version": "bad"`가 포함되면 `"p0.v1"`이 덮어씌워진다.
  - **(d) 쓰기 실패 시 임시 파일 누수 (`artifacts.py:72-78, 118-123`)**: `write`/`fsync`/`np.savez`/`os.replace` 실패 시 `.{name}.tmp`를 정리하는 `except` 블록이 없다.
  - **(e) NumPy 스칼라 처리 미흡 (`artifacts.py:67-68`)**: `np.float32("nan")`은 `isinstance(..., float)`가 `False`여서 유한성 가드를 우회한다(`json.dumps`에서 `TypeError`).
- **권장 수정 방향 및 담당**: (a) `resolved == self.root_directory`이면 `ValueError` 발생, (b) `_json_value`를 인스턴스 메서드로 바꿔 `Path`가 절대 경로면 `relative_to(self.root_directory).as_posix()`로 정규화(루트 밖이면 `ValueError`), (c) `"artifact_schema_version"` 충돌 거부 또는 고정 덮어쓰기, (d) `try/except`로 임시 파일 `unlink(missing_ok=True)` 정리(및 `tempfile.NamedTemporaryFile(dir=destination.parent, delete=False)` 권장), (e) `np.floating`/`np.integer` 명시 변환 및 유한성 검사. **담당**: Copilot

### `P6-13`
- **심각도**: `Medium`
- **위치**: `src/rockblocks/observability/reporting.py:3-95`
- **결함 주체**: `소스`
- **상세 내용 및 근거**:
  - **`write_run_manifest()` 필수 항목 누락 (`reporting.py:8-48`)**: `03 §33.1`(lines 3759-3771) 및 `02 §19.1` 대비 다음 항목이 누락되어 있다: ① **코드·백엔드 버전**, ② **지원 기능(`capabilities`)**, ③ **실행 단계 목록**, ④ **복구 이력 참조**, ⑤ **전체 설정(`tolerances`, `normalization_policy`, `repair_policy`, `verification_profile`)**(현재 `settings`는 3개 키만 기록).
  - **`write_verification_summary()` 정보 부족 (`reporting.py:51-95`)**: JSON에 `03 §33.1`(line 3779)의 `수행 여부`(`executed`) 필드가 명시되지 않았고, `verification_summary.md`(lines 82-94)에는 전체 합격 여부·각 검사의 진단 메시지·증거 참조가 전혀 출력되지 않아 실패 원인을 문서만으로 파악할 수 없다.
  - **허용 의존 관계 위반 (`reporting.py:3-4`)**: `02 §20.2`(line 1060: `observability` 허용 의존=`domain`, 표준 라이브러리) 및 `03 §33.1`(lines 3788-3792: `TYPE_CHECKING`과 지연 표기 권장)과 달리 런타임 최상위에서 `rockblocks.application.context`/`results`를 직접 import하여 `application ↔ observability` 상호 의존을 형성한다.
- **권장 수정 방향 및 담당**: `from __future__ import annotations` + `if TYPE_CHECKING:`으로 런타임 순환 의존을 제거하고, `write_run_manifest()`에 누락된 버전·공차·정책·기능·단계·복구 참조 필드를 보완하며, `write_verification_summary()` JSON의 `executed` 필드 및 `verification_summary.md`의 진단/증거 출력을 추가. **담당**: Copilot

### `P6-14`
- **심각도**: `Medium`
- **위치**: `src/rockblocks/api/public.py:56-167`
- **결함 주체**: `소스`
- **상세 내용 및 근거**:
  - **`reconstruct()` 백엔드 실패 시 비표준 매니페스트 (`api/public.py:67-81`)**: `write_run_manifest()`를 쓰지 않고 인라인 딕셔너리로 `manifest.json`을 작성하여 `run_manifest_ref`, `backend_name`, `model_revision`, `candidate_present`, `validated_present`, `verification_report_ref`, `settings`, 진단 `stage`가 모두 누락된다.
  - **`verify()` 제네릭 반환 타입 불일치 및 안전성 (`api/public.py:90-116`)**: 반환 타입이 `OperationResult[VerificationReport]`인데 실패 시 `OperationResult[GeometryBackend]`(`line 100`)와 `OperationResult[tuple[SharedInterface, ...]]`(`line 107`)를 그대로 반환한다. 또한 `is_success and value is None`인 비정상 결과를 만나면 실패로 전환하지 않고 `SUCCESS(None)`을 반환한다.
  - **`embed_fractures()`/`excavate()` 계약 축소 (`api/public.py:119-167`)**: `03 §35.1`(lines 4000-4005)의 "입력 관계 확인 → 서비스 호출 → 결과와 제한사항 저장"을 생략하고 모든 인자를 `del`한 채 산출물 기록 없이 반환한다.
- **권장 수정 방향 및 담당**: (1) `reconstruct()` 백엔드 실패 시 `write_run_manifest(result, context)` 재사용, (2) `verify()`에서 실패/값 누락 시 `OperationResult.stop(...)`으로 명시적 `OperationResult[VerificationReport]` 구성, (3) `embed_fractures()`/`excavate()`가 `P6-06`에서 구현한 서비스와 `RunContext`를 호출하고 제한사항 매니페스트를 기록하도록 정비. **담당**: Copilot

### `P6-15`
- **심각도**: `Medium`
- **위치**: `src/rockblocks/observability/events.py:27-60`, `src/rockblocks/application/pipeline.py`
- **결함 주체**: `소스`
- **상세 내용 및 근거**:
  - `context.event_sink.emit()`이 `pipeline.py` 및 전체 코드베이스에서 단 한 번도 호출되지 않아 `StageEvent`(`started`/`completed`/`stopped`/`failed`)가 전혀 기록되지 않는다.
  - `LoggingEventSink.emit()`(`events.py:31-38`)은 `run_id`, `stage_name`, `event_type`, `timestamp_utc`만 로그에 남기고 `model_revision`, `object_counts`, `duration_seconds`, `diagnostic_codes`를 모두 버린다. 이는 `03 §32.1`(line 3725: "실행 시간이 0 또는 아직 측정되지 않은 경우를 구분한다")을 위반한다.
  - `stage_event()`(`events.py:41-60`)은 `02 §19`(line 981)의 공개 심볼 목록(`StageEvent`, `EventSink`, `LoggingEventSink`)에 없는 미등록 공개 함수다(`02 §26` 규칙 10~11).
- **권장 수정 방향 및 담당**: `pipeline.py` 각 단계 전후에 `event_sink.emit()`으로 `started`/`completed`/`stopped`/`failed` 이벤트를 발행하고, `LoggingEventSink.emit()`이 `duration_seconds`(`None` vs `0.0` 구분)·`model_revision`·`object_counts`·`diagnostic_codes`를 구조화 출력하도록 수정. `stage_event()`는 비공개 `_stage_event()`로 변경하거나 `02`/`03`에 정식 등재. **담당**: 사용자 스펙 확정 후 양측 반영

### `P6-16`
- **심각도**: `Medium`
- **위치**: `src/rockblocks/application/pipeline.py:354-363`, `src/rockblocks/application/config.py:105-113`
- **결함 주체**: `스펙 불일치`
- **상세 내용 및 근거**:
  - `pipeline.py:359`는 `SUCCESS` 결과 생성 시 `diagnostics=()`로 고정해 선행 단계(정규화·교차·검증)에서 발생한 `INFO`/`WARNING` 진단을 모두 폐기한다.
  - `application/config.py:105-113`은 `repair_policy.enabled=True`를 `INVALID_CONFIGURATION`으로 반환해 `pipeline.py:128-133`에서 `OperationStatus.FAILED`가 된다. 반면 `03 §26.1`(line 3180)은 "복구 활성이나 적용 연산 미구현: `UNSUPPORTED`"로 규정하고 있어 상태 코드가 충돌한다.
- **권장 수정 방향 및 담당**: `pipeline.py`에서 단계별 진단을 누적하여 최종 `ReconstructionRunResult.diagnostics`에 보존하고, `repair_policy.enabled=True`의 P0 상태 코드(`FAILED` vs `UNSUPPORTED`)를 `03 §5.3`/`§26.1` 기준으로 `UNSUPPORTED`로 정렬할지 확정 후 코드 반영. **담당**: 사용자 스펙 확정 후 양측 반영

### `P6-17`
- **심각도**: `Low`
- **위치**: `tests/conftest.py`(부재), `tests/fixtures/reference_data/`(비어 있음), `tests/fixtures/builders.py:17`, `tests/integration/test_p0_public_api.py:1, 7, 11, 17`
- **결함 주체**: `테스트`
- **상세 내용 및 근거**:
  - `02 §4`(line 343) 및 `04 §5.3`(lines 367-380)이 지정한 `tests/conftest.py`가 존재하지 않는다. 이로 인해 `builders.py:17`과 `test_p0_public_api.py:17`이 `tests.unit.test_p0_common_contracts`의 `p0_config`를 직접 import하는 비정상적 테스트 간 결합이 발생했다.
  - `tests/fixtures/reference_data/`에는 `.gitkeep`만 존재하며 `04 §27.2`의 기준 데이터 파일이 없다.
  - `tests/integration/test_p0_public_api.py:1, 7, 11`에 미사용 import(`Path`, `verify`, `SourceReference`)가 남아 있다.
- **권장 수정 방향 및 담당**: `p0_config` 및 공용 fixture를 `tests/conftest.py`와 `tests/fixtures/builders.py`로 이전해 단위 테스트 파일에 대한 교차 import를 제거하고 미사용 import 정리. **담당**: Gemini

### `P6-18`
- **심각도**: `Low`
- **위치**: `tests/system_verification/invariance/test_p0_input_representation.py:53-147`
- **결함 주체**: `테스트`
- **상세 내용 및 근거**:
  - `SV-I02`(line 84): `offset=2` 단일 이동만 검증하고 모든 순환 시작 정점(`offset=1, 2, 3`)을 검증하지 않는다.
  - `SV-I03`(line 105): 모든 경계면·절리를 일괄 반전한 경우만 시험하며, 일부 면만 반전된 혼합 입력을 시험하지 않고 최종 외피 외향 법선 일관성(`04 §14` line 2256)을 명시 단언하지 않는다.
  - `SV-I04`(lines 120-147): `T05` 1건만 시험하며 `JOINT_INTERFACE`의 `SourceId`만 검사하고 외부 경계면(`ORIGINAL_EXTERIOR`)의 `SourceId` 귀속 대응은 확인하지 않는다.
- **권장 수정 방향 및 담당**: `SV-I02`에 `offset in (1, 2, 3)` 파라미터화, `SV-I03`에 부분 반전 케이스 추가 및 최종 외피 외향 법선 명시 확인, `SV-I04`에 `ORIGINAL_EXTERIOR` 출처 ID 대응 단언 추가. **담당**: Gemini

---

## 3. `04_Test_Verification.md` UT/IT/SV/Gate D 항목별 이행 여부 매핑표

| 항목 ID | 요구 사항 (`04_Test_Verification.md`) | 실제 구현/테스트 위치 | 상태 | 미비 사유 / 비고 |
|---|---|---|---|---|
| `UT-RPR-001` | 복구 비활성 시 미적용 및 원래 실패 유지 | 없음 (`repair/service.py` 1줄) | **미이행** | `RepairService` 미구현, 관련 테스트 전무 (`P6-06`, `P6-16`) |
| `UT-RPR-002` | 복구 후 revision 갱신·재실행 | 없음 | **P1+ 제외** | P0 범위 외 (확장 단계) |
| `UT-EMB-001` | 원본 절리 기반 재배치 복원 | 없음 | **P3 제외** | P0 범위 외 |
| `UT-EMB-002` | 미지원 클리핑 `UNSUPPORTED`, 가짜 패치 금지 | `test_p0_public_api.py:101-108` | **부분 이행** | `FractureEmbeddingService` 1줄 빈 파일; API에 `None` 인자 전달 (`P6-06`, `P6-07`) |
| `UT-EXC-001` | P0 굴착 `UNSUPPORTED`, 빈 성공 금지, 입력 불변 | `test_p0_public_api.py:109-114` | **부분 이행** | `ExcavationService` 1줄 빈 파일; `validated=None` 전달로 입력 불변성 미검증 (`P6-06`, `P6-07`) |
| `UT-ART-001` | `../outside.json` 실행 루트 이탈 거부 | `test_p0_artifacts.py:9-13` | **부분 이행** | `../outside.json`만 확인; 절대경로·심볼릭링크·`""`/`"."`·`write_arrays`/`write_text` 누락 (`P6-11`, `P6-12`) |
| `UT-ART-002` | 반환 참조가 실제 파일 지시 | `test_p0_artifacts.py:16-37` | **부분 이행** | JSON/NPZ 존재 확인; `write_text`·`reporting` 참조 미검증 |
| `UT-ART-003` | 저장 실패 비은닉 | 없음 | **미이행** | 쓰기/권한 실패 테스트 전무 (`P6-11`) |
| `UT-ART-004` | `artifact_schema_version`, `NaN/±inf` 금지, Enum/Path/NewType 변환, `ndarray` 거부 | `test_p0_artifacts.py:16-53` | **부분 이행** | `p0.v1`과 `nan`만 확인; `Enum`/`Path`/`NewType`/`±inf`/`ndarray` 거부 미검증 + `Path` 상대경로 버그 (`P6-11`, `P6-12`) |
| `UT-ART-005` | `float64`/`int64` NPZ, `allow_pickle=False`, `object` 거부, `array_ref` 일관성, 원자적 교체 | `test_p0_artifacts.py:25-53` | **부분 이행** | `dtype`·`allow_pickle=False`·`object` 거부만 확인; `shape`·`array_ref`·체크포인트 NPZ·실패 시 무손상 미검증 (`P6-04`, `P6-11`) |
| `UT-API-001` | `reconstruct()` `SUCCESS`는 승인 시스템 필수, 후보만 성공 금지 | `test_p0_public_api.py:59-69` | **불충분(결함)** | `source_cube()` 파손으로 공허 통과; 정상 성공 및 검증 실패 비승인 경로 모두 미검증 (`P6-07`) |
| `UT-API-002` | `verify()` 실행 `SUCCESS` + 보고서 `FAIL` 구분 | 없음 (`verify` 미사용 import) | **미이행** | `verify()` 호출 테스트 전무 (`P6-07`, `P6-14`) |
| `UT-API-003` | 취소 토큰 → `CANCELLED`, 승인 없음, 중단 기록 | 없음 | **미이행** | 파이프라인 시작 1회만 확인, 테스트 전무 (`P6-05`) |
| `IT-001` | 교차→선분망→정점→모서리 통합 | 없음 (`tests/integration/` 부재) | **미이행** | 통합 테스트 파일 없음 (`P6-11`) |
| `IT-002` | 모서리→정리→면→셸→영역 분류 통합 | 없음 (`tests/integration/` 부재) | **미이행** | 단위 사면체 테스트만 존재, 통합 실패 전달·계약 테스트 없음 (`P6-11`) |
| `IT-003` | 후보→인터페이스→검증→승인 통합 | 없음 (`tests/integration/` 부재) | **미이행** | 단위 큐브 테스트만 존재, `tests/integration/` 부재 (`P6-11`) |
| `IT-004` | 각 단계 실패 모의 주입 시 후속 미호출·진단·부분 산출물 | 없음 | **미이행** | 단계별 실패 단락(short-circuit) 통합 테스트 전무 (`P6-11`) |
| `IT-005` | 복구 반복 제어 | 없음 | **P1+ 제외** | P0 복구 비활성 (Gate E 대상) |
| `SV-T00` | 절리 없는 암반 (1블록, 체적 1, 위상 8/12/24/6) | `test_p0_reference_cases.py:15` | **부분 이행** | 블록 수·체적·원본 불변 통과; 위상 수 8/12/24/6 미검증 + Face 0 왼손좌표계 (`P6-08`, `P6-09`) |
| `SV-T01` | 내부 미관통 절리 1개 (1블록, 체적 1, 원본 보존) | `test_p0_reference_cases.py:16` | **부분 이행** | 기본 통과; Face 0 왼손좌표계·산출물 보고서 미검증 (`P6-08`, `P6-09`) |
| `SV-T02` | 완전 관통 절리 1개 (`[0.5, 0.5]`, 인터페이스 1, 면적 1) | `test_p0_reference_cases.py:17` | **부분 이행** | flush `[0,1]` 절리 사용(`§9.2` 불일치); 공간 대응·면적 `1m²`·출처 ID 미검증 (`P6-08`, `P6-09`) |
| `SV-T03` | 교차하는 내부 미관통 절리 2개 (1블록, 체적 1) | `test_p0_reference_cases.py:18` | **부분 이행** | 기본 통과; Face 0 왼손좌표계·산출물 미검증 (`P6-09`) |
| `SV-T04` | 직교 관통 절리 3개 (8블록×0.125, 인터페이스 12, 차수 3, 중앙 단일 정점) | `test_p0_reference_cases.py:19` | **부분 이행** | flush `[0,1]` 절리; 인접 차수 3·중앙 `(0.5,0.5,0.5)` 단일 정점·공간 대응 미검증 (`P6-08`, `P6-09`) |
| `SV-T05` | 비직교 관통 절리 2개 (`[0.045,0.225,0.275,0.455]`, 4-순환) | `test_p0_reference_cases.py:20` | **부분 이행** | `x_joint` flush `[0,1]`; 4-순환 인접 그래프·공간 영역 대응 미검증 (`P6-08`, `P6-09`) |
| `SV-T06` | 얇은 블록 (`g=1e-6`, 3블록 `[0.5, 1e-6, 0.499999]`) | `test_p0_reference_cases.py:21` | **부분 이행** | flush `[0,1]` 절리; 3영역 공간 대응·인접성 미검증 (`P6-08`, `P6-09`) |
| `SV-I01` | 절리 입력 순서 모든 순열 (T02/T04/T05) | `test_p0_input_representation.py:45-75` | **부분 이행** | 전체 순열 실행 우수; 공간 대응·원본 귀속 의미 미검증 (`P6-08`) |
| `SV-I02` | 다각형 시작 정점 순환 이동 | `test_p0_input_representation.py:78-96` | **부분 이행** | `offset=2` 1종만 검증, 공간 대응 미검증 (`P6-08`, `P6-18`) |
| `SV-I03` | 면 법선·루프 방향 반전 | `test_p0_input_representation.py:99-117` | **부분 이행** | 전체 일괄 반전만 검증; 부분 반전·외향 법선 명시 단언 부족 (`P6-09`, `P6-18`) |
| `SV-I04` | 원본 `SourceId` 변경 | `test_p0_input_representation.py:120-147` | **부분 이행** | `T05`의 절리 출처 ID 확인 우수; 외부 경계면 출처 ID 미검증 (`P6-18`) |
| `SV-R01` | 평행이동 `(10, -20, 30)` | `test_p0_rigid_scale.py:48-64` | **부분 이행** | 체적·승인 보고서 확인; 역이동 공간 대응·인접 그래프 미검증 (`P6-08`) |
| `SV-R02` | 대좌표 `(1e6, -1e6, 1e6)` P0 `extension` 계약 | `test_p0_rigid_scale.py:67-88` | **충족** | `@pytest.mark.extension`, `UNCERTAIN`, `validated_system is None`, `UNCERTAIN_COORDINATE_RANGE`, `manifest.json` 모두 검증 |
| `SV-R03` | 회전(`Rz(30°)` 후 `Rx(20°)`) + P0 상한 조합(`UT-GEO-012`) | `test_p0_rigid_scale.py:90-133` | **부분 이행** | 회전+9000m 이동 승인 확인 우수; 역회전 공간 대응·인접 그래프·회전 하 입력 순서 불변 미검증 (`P6-08`) |
| `SV-R04` | 크기 변화 (`1e-3`, `1`, `1e3`) 차원 비례 공차 | `test_p0_rigid_scale.py:136-155` | **부분 이행** | 3배율 체적($\propto s^3$)·승인 통과; 길이($\propto s$)·면적($\propto s^2$) 비례 및 인접 그래프 미검증 (`P6-08`) |
| **Gate D** | 기본 승인 시스템 완료 판정 (`04 §22`) | 종합 판정 | **미충족 (보류 필요)** | `P6-01`(보고서 덮어쓰기), `P6-02`(Stage B 누락), `P6-03`(INDETERMINATE→UNSUPPORTED 오매핑), `P6-04`(체크포인트 미작성), `P6-05`(취소 미구현), `P6-06`(P0 필수 어댑터/서비스 7파일 비어 있음), `P6-07`~`P6-11`(파손된 API 테스트·`assert_case`·왼손 Face 0·마커 누락·IT 전무) 해결 전까지 Gate D 완료 판정 불가 |

---

## 4. 적정하게 구현·검증된 항목 요약

1. **공개 API 시그니처 및 최상위 패키지 노출 (`02 §17.1`, `03 §35.1~§35.2`)**:
   - `src/rockblocks/__init__.py`의 재노출 심볼 7종(`reconstruct`, `verify`, `embed_fractures`, `excavate`, `SourceModel`, `RunConfig`, `ReconstructionRunResult`) 및 `__all__`이 `03 §35.2`와 정확히 일치한다.
   - `api/public.py` 4개 함수의 파라미터 이름·타입·키워드 전용 `output_directory: Path` 시그니처가 `03 §35.1`과 일치한다.
2. **출력 디렉터리 덮어쓰기 방지 (`03 §35.1`)**:
   - `api/public.py:28-33, 128-131, 153-156` 및 `FileArtifactStore.__init__`(`exist_ok=False`)에서 기존 디렉터리 재사용을 일관되게 `FileExistsError`로 차단하며 `test_public_output_directory_is_not_overwritten`, `test_file_artifact_store_rejects_existing_root`로 검증되었다.
3. **후보와 승인 결과의 엄격한 분리 (`03 §34.1`, `application/results.py:21-23`)**:
   - `ReconstructionRunResult.__post_init__`이 `SUCCESS` 상태이면서 `validated_system is None`인 인스턴스 생성을 차단하고, `pipeline.py`에서도 `VerificationService.approve()` 통과 시에만 `OperationStatus.SUCCESS`를 반환한다.
4. **백엔드 실패 비은닉 (`03 §35.1`, `geometry/backend/registry.py`)**:
   - `native` 또는 알 수 없는 백엔드 요청 시 Python 백엔드로 암묵적 대체하지 않고 `UNSUPPORTED`/`FAILED`를 반환한다.
5. **`FileArtifactStore`의 기본 보안·NPZ 계약 (`observability/artifacts.py`)**:
   - `..`·절대경로·심볼릭 링크 탈출(`relative_to`), `allow_nan=False`, `np.ndarray` JSON 거부, `.npz` 확장자 강제 및 `dtype.kind in {"i","u","f"}`/`hasobject` 검사(`allow_pickle=False` 호환), `os.fsync` + `os.replace` 기반 원자적 교체 구조가 기본 골격으로 잘 잡혀 있다(`P6-12` 엣지 케이스만 보강 필요).
6. **`adapters/output/result_io.py` 계약 구현 (`03 §30.2`)**:
   - `ExportManifest`, `ResultWriter(Protocol)`, `ResultReader(Protocol)`의 필드와 메서드 시그니처가 `03 §30.2`와 정확히 일치한다.
7. **`SV-R02` P0 좌표 상한 확장 경계 검증 (`test_p0_rigid_scale.py:67-88`)**:
   - `@pytest.mark.extension`으로 정확히 분리되어 있으며, `(1e6, -1e6, 1e6)` 입력을 공차 확대 없이 `UNCERTAIN` + `UNCERTAIN_COORDINATE_RANGE` + `validated_system is None` + `manifest.json` 생성으로 안전 중단함을 검증한다.
8. **표준 파이프라인 A→C→D→…→R 단계 연결과 원본 불변 검증**:
   - `pipeline.py`는 Stage B를 제외하면 `03 §34.1`의 표준 순서대로 모든 서비스를 단일 주입 `backend`/`spatial_index`로 연결하고 실패 시 즉시 중단하며, `test_p0_reference_cases.py:61-66`은 `SourceModel` 배열 불변·읽기 전용 플래그·원본 절리 ID 보존을 명시적으로 확인한다.
