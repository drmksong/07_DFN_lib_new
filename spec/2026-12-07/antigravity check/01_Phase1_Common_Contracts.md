# Phase 1 (P0-01: 공통 기반·도메인 계약·설정·배열·좌표변환) 감사 보고서

- **대상 저장소**: `07_DFN_lib_new`
- **기준 문서**: `spec/02_Codebase_Structure.md` (v0.2.1), `spec/03_DesignSpec.md` (v0.2.1, §3~§6), `spec/04_Test_Verification.md` (v0.2.1, §7.1~§7.3), `spec/2026-12-06/WorkLog.md`
- **집계**: 총 **15건** (Critical **0** / High **6** / Medium **6** / Low **3**)

---

## 1. 검토 파일 목록

### 운영 소스 파일 (23개)
| 파일 경로 (상대경로) | 줄 수 |
|---|---:|
| `src/rockblocks/__init__.py` | 21 |
| `src/rockblocks/domain/__init__.py` | 1 |
| `src/rockblocks/domain/ids.py` | 17 |
| `src/rockblocks/domain/enums.py` | 46 |
| `src/rockblocks/domain/diagnostics.py` | 17 |
| `src/rockblocks/domain/results.py` | 54 |
| `src/rockblocks/domain/geometry.py` | 91 |
| `src/rockblocks/domain/source.py` | 43 |
| `src/rockblocks/domain/provenance.py` | 24 |
| `src/rockblocks/domain/working.py` | 24 |
| `src/rockblocks/domain/intersections.py` | 87 |
| `src/rockblocks/domain/topology.py` | 96 |
| `src/rockblocks/domain/blocks.py` | 60 |
| `src/rockblocks/domain/verification.py` | 37 |
| `src/rockblocks/domain/embedding.py` | 24 |
| `src/rockblocks/domain/excavation.py` | 35 |
| `src/rockblocks/application/config.py` | 135 |
| `src/rockblocks/application/context.py` | 29 |
| `src/rockblocks/application/results.py` | 23 |
| `src/rockblocks/geometry/arrays.py` | 61 |
| `src/rockblocks/geometry/transforms.py` | 131 |
| `src/rockblocks/normalization/policy.py` | 12 |
| `src/rockblocks/repair/policy.py` | 18 |

### 테스트 파일 (1개)
| 파일 경로 (상대경로) | 줄 수 |
|---|---:|
| `tests/unit/test_p0_common_contracts.py` | 206 |

### 기준 스펙 및 교차 확인 파일
- `spec/02_Codebase_Structure.md` (1,463줄 전체)
- `spec/03_DesignSpec.md` (§1~§7, L1~L1600)
- `spec/04_Test_Verification.md` (§1~§7.4, L1~L800)
- `spec/2026-12-06/WorkLog.md` (426줄 전체)
- 교차 확인: `pyproject.toml`, `src/rockblocks/geometry/__init__.py`, `src/rockblocks/geometry/backend/registry.py`, `src/rockblocks/verification/input_checks.py`, `tests/unit/test_p0_geometry_backend.py`

---

## 2. 발견 결함 목록

### `P1-01` | 심각도: High | 결함 주체: 둘 다
- **위치:** `src/rockblocks/application/config.py:63-135`, `tests/unit/test_p0_common_contracts.py:162-169`
- **상세 내용 및 반례/근거:**
  - `03_DesignSpec.md §5.3` (L1107~L1112)는 `validate_config(config)`가 **공차 유효성**, **음수 반복 한계**, 중복 검사 ID, 빈 프로파일 ID, 설정 충돌, 최대 추적 횟수 양수 여부를 검사하도록 명시하고, `04_Test_Verification.md`는 `UT-CFG-001`(음수 공차) 및 `UT-CFG-003`(`geometry_backend="unknown"`)을 요구한다.
  - 그러나 실제 `validate_config` 구현은:
    1. `config.tolerances`의 7개 필드에 대한 음수/비유한 검사가 **전무**하다. (`ToleranceConfig.__post_init__`이 생성 시 `ValueError`를 발생시키는 것과 별개로, `VerificationProfile`의 빈 ID/중복 ID는 `__post_init__`과 `validate_config` 양쪽에서 중복 검사하면서 `tolerances`·`repair_policy.maximum_attempts`·`repair_policy.maximum_displacement_m`·`verification_profile.maximum_reference_cells`는 모두 누락되어 일관성이 깨져 있다.)
       - **반례:** `object.__setattr__(cfg.tolerances, "position_residual_m", -1e-10)` 또는 `float("nan")` 후 `validate_config(cfg)` 호출 시 `()` 반환.
       - **반례:** `object.__setattr__(cfg.repair_policy, "maximum_attempts", -1)` 또는 `object.__setattr__(cfg.verification_profile, "maximum_reference_cells", -1)` 후 `validate_config(cfg)` 호출 시 `()` 반환.
    2. `config.geometry_backend` 검사가 `if not config.geometry_backend:`(L66)뿐이어서 공백 문자열(`"   "`) 및 미지원 백엔드명(`"unknown"`)이 `validate_config`를 무경고 통과한다(`registry.py`가 백엔드 생성 시점에 `"unknown"`을 잡기는 하나, `validate_config` 단계 및 테스트에서 누락됨).
    3. 테스트(`test_p0_common_contracts.py:162-169`)는 `maximum_trace_steps = 0` 단 1건만 검사한다.
- **권장 수정 방향 및 담당:**
  - `validate_config`에 7개 공차 유한성·비음수 검사, `repair_policy.maximum_attempts >= 0`·`maximum_displacement_m`(유한·비음수), `verification_profile.maximum_reference_cells >= 0`, `geometry_backend.strip()` 공백 및 허용 백엔드명(`{"python", "native"}`) 검사 추가.
  - `UT-CFG-001`(7개 공차 필드 개별 음수/비유한), `UT-CFG-002`(모순 정책), `UT-CFG-003`(`"unknown"` 백엔드) 단위 테스트 추가.
  - **담당:** 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

### `P1-02` | 심각도: High | 결함 주체: 소스
- **위치:** `src/rockblocks/domain/geometry.py:29-40`, `src/rockblocks/geometry/transforms.py:79-85`
- **상세 내용 및 반례/근거:**
  - `LocalFrame.__post_init__`(L37-38)은 `np.allclose(basis.T @ basis, np.eye(3), rtol=1e-9, atol=1e-12)`로 직교성·단위 길이만 검사하고 **우수 좌표계(`det(basis_xyz) ≈ +1`)를 전혀 검사하지 않는다.** `build_frame` 역시 `03_DesignSpec.md §6.2` L1281("8. 직교성·단위 길이·우수 좌표계 확인")의 명시적 검증 단계가 없다.
  - **반례:** `LocalFrame(origin_xyz=np.zeros(3), basis_xyz=np.diag([1.0, 1.0, -1.0]))`는 `basis.T @ basis == I`이므로 예외 없이 생성되지만 `det(basis_xyz) = -1.0`인 **좌수(반사) 좌표계**다. `PolygonRegion`의 외곽 루프가 국부 2D에서 CCW일 때(`03 §4.5` L477), 좌수 프레임에서는 3D 방향이 `-normal`로 반전되어 면 방향·체적 부호가 조용히 왜곡된다.
- **권장 수정 방향 및 담당:**
  - `LocalFrame.__post_init__`에 `if abs(float(np.linalg.det(basis)) - 1.0) > 1e-9: raise ValueError("LocalFrame basis must be right-handed")` 추가 및 `build_frame` 결과 검증 반영. (단, 기존 `SV-I03`의 `reverse_model_orientation` 및 `builders.py`/`cube_working()` 픽스처가 좌수 프레임을 만들지 않는지 동시 확인 필요 — `P6-09`, `P5-22` 참조.)
  - **담당:** Copilot

### `P1-03` | 심각도: High | 결함 주체: 소스
- **위치:** `src/rockblocks/geometry/arrays.py:36-56`
- **상세 내용 및 반례/근거:**
  - `readonly_index_array`가 큰 부동소수점 및 `uint64` 입력에서 **`int64` 오버플로를 거부하지 못하고 조용히 래핑/손상된 음수 인덱스를 반환**한다. (`04_Test_Verification.md §4.4` L296~L300: overflow 및 의도하지 않은 자료형 변환 금지 위반.)
  - **반례 1 (부동소수점 오버플로):** `readonly_index_array([1e30, 2.0], expected_shape=(2,))` 입력 시 `source.dtype.kind == "f"`, `np.isfinite` 통과, `1e30 == np.trunc(1e30)`도 `True`로 통과한 뒤 `np.array(source, dtype=np.int64, copy=True)`에서 예외(`OverflowError`)가 나지 않고 `RuntimeWarning`과 함께 `[-9223372036854775808, 2]`로 손상된다. `float(2**63)` 역시 동일하게 `INT64_MIN`으로 래핑된다.
  - **반례 2 (`uint64` 오버플로):** `readonly_index_array(np.array([2**63 + 1], dtype=np.uint64), expected_shape=(1,))`는 `kind in ("i", "u")`를 통과한 뒤 예외 없이 `-9223372036854775807`로 래핑된다.
- **권장 수정 방향 및 담당:**
  - `int64` 변환 전에 `iinfo = np.iinfo(np.int64)` 범위 검사 추가: `kind == "u"`는 `np.all(source <= iinfo.max)`, `kind == "f"`는 `np.all((source >= float(iinfo.min)) & (source < float(2**63)))` 검증 후 `int64` 변환. 범위 초과 시 `ValueError` 발생.
  - **담당:** Copilot

### `P1-04` | 심각도: High | 결함 주체: 소스
- **위치:** `src/rockblocks/geometry/transforms.py:21-85`
- **상세 내용 및 반례/근거:**
  - `build_frame`에 3가지 계약 결함이 존재한다:
    1. **빈 진단으로 `stop()` 반환(L31-34, L64-67, L73-76):** 실패 시 `OperationResult.stop(OperationStatus.FAILED, diagnostics=())`를 반환하여 실패 원인·단계·진단 코드가 전혀 기록되지 않는다.
    2. **`preferred_axis` 미정규화 상태에서 절대 임계값 `1e-12` 사용(L37-44):** `candidate = preferred - float(np.dot(preferred, normal)) * normal` 후 `candidate_norm > 1e-12`로 판정한다. `preferred`를 먼저 정규화하지 않았기 때문에 입력 벡터 크기에 따라 정반대 오작동이 발생한다.
       - **반례 A (작은 직교 벡터 오거부):** `normal = [0, 0, 1]`, `preferred_axis = [0.0, 1e-13, 0.0]`(법선과 정확히 90° 직교) → `candidate_norm = 1e-13 <= 1e-12`이므로 `preferred_axis`가 무시되고 보조축 `[1, 0, 0]`이 선택됨.
       - **반례 B (큰 거의 평행 벡터 오채택):** `normal = [0, 0, 1]`, `preferred_axis = [0.0, 1e-11, 1e6]`(법선과의 사잇각 `1e-17 rad`, 사실상 평행) → `candidate_norm = 1e-11 > 1e-12`를 통과하여 수치 잡음 방향을 `u`축으로 채택함.
    3. **비유한/잘못된 shape `plane` 필드 처리 불일치(L25-28, L82):** `Plane.__post_init__`을 우회한 비유한 법선(`NaN`/`inf`)이 전달되면 `readonly_float_array`가 미포착 `ValueError`를 발생시켜 `OperationResult.stop(FAILED, ...)`로 반환되지 않는다.
- **권장 수정 방향 및 담당:**
  - (1) 모든 `stop()` 경로에 `Diagnostic(code=..., severity=Severity.ERROR, stage="geometry.transforms", message=...)` 포함.
  - (2) `preferred_axis`의 노름 `pref_norm = np.linalg.norm(preferred)`이 `0.0`보다 크면 먼저 `preferred = preferred / pref_norm`으로 단위화한 뒤 투영 성분의 크기(`sin(theta) > 1e-12`)로 유효성 판정.
  - (3) `plane.origin_xyz`·`plane.unit_normal_xyz`의 비유한/퇴화 입력은 `OperationResult.stop(OperationStatus.FAILED, diagnostics=...)`로 일관 반환.
  - **담당:** Copilot

### `P1-05` | 심각도: High | 결함 주체: 소스
- **위치:** `src/rockblocks/domain/intersections.py:83-87`
- **상세 내용 및 반례/근거:**
  - `SurfaceClipResult`가 `line_contacts_xyz: tuple[np.ndarray, ...]`와 `point_contacts_xyz: tuple[np.ndarray, ...]`를 필드로 가지면서 **`__post_init__`이 전혀 없다.**
  - `03_DesignSpec.md §3.3` (L165~L167): "배열은 별도로 복사하고 읽기 전용으로 설정한다. `frozen=True`만으로 배열 내용까지 불변이 되는 것으로 간주하지 않는다."
  - **반례:** `pt = np.array([1.0, 2.0, 3.0]); res = SurfaceClipResult(area_regions=(), line_contacts_xyz=(), point_contacts_xyz=(pt,)); pt[0] = 999.0` 실행 시 `res.point_contacts_xyz[0]`이 `[999.0, 2.0, 3.0]`으로 변조되며, `NaN`이나 잘못된 shape `(2,)`도 검사 없이 통과한다.
- **권장 수정 방향 및 담당:**
  - `SurfaceClipResult.__post_init__`을 추가해 `line_contacts_xyz`의 각 배열을 `readonly_float_array(..., expected_shape=(None, 3))`(최소 2점 이상 검사 포함), `point_contacts_xyz`의 각 배열을 `readonly_float_array(..., expected_shape=(3,))`로 복사·검증·읽기 전용 고정.
  - **담당:** Copilot

### `P1-06` | 심각도: High | 결함 주체: 테스트
- **위치:** `tests/unit/test_p0_common_contracts.py:1-206`
- **상세 내용 및 반례/근거:**
  - `04_Test_Verification.md §7.1~§7.3`의 16개 기능 테스트 명세 중 **8개가 완전 미구현, 5개가 부분 구현, 3개만 완전 충족** 상태이며, 특히 아래 치명적 검증 공백이 존재한다:
    1. **`UT-TRF-001` 미검증 (`L141-159`):** `points_to_local`과 `vectors_to_local`의 **국부좌표 결과값 자체를 단 한 번도 assert하지 않고** 왕복(`global(local(x)) == x`)만 비교한다. 방향벡터에서 원점을 잘못 빼더라도 `vectors_to_global`에서 다시 더하거나, 심지어 변환 함수가 항등함수여도 테스트가 통과하는 허위 통과(false pass) 구조다.
    2. **`UT-TRF-003`·`UT-TRF-004` 완전 누락:** 축 정렬 평면 `n=(0,0,1)`만 시험하여 회전 프레임(길이 보존·직교성·우수성·`preferred_axis` 폴백)과 영벡터/비유한 법선 실패를 전혀 시험하지 않는다.
    3. **`UT-DOM-001` 도메인 객체 누락 (`L117-123`):** `readonly_float_array`만 시험하고 정작 `Plane`, `LocalFrame`, `PolygonRegion`, `Vertex`, `IntersectionTrace`, `PointContact`, `IntersectionEvent`, `SurfaceClipResult`, `SourceModel.metadata`, `EdgeNetwork`/`SurfaceEdgeView`의 소유권 분리·쓰기 거부(`pytest.raises(ValueError)`)를 전혀 시험하지 않는다.
    4. **`UT-DOM-002` 저장소 전체 누락:** 중복 `SourceId` 입력 검사 테스트가 `test_p0_common_contracts.py`뿐만 아니라 전체 `tests/` 어디에도 없다.
    5. **`UT-RES-002`, `UT-RES-003`, `UT-ARR-001`, `UT-ARR-003`, `UT-CFG-001~003` 누락/부족:** 값 없는 성공(`ok(None)`), 빈 교차 `SUCCESS` vs `FAILED` vs `UNSUPPORTED` 3자 구분, `(1, 3)` vs `(3,)`·`(N, 2)` vs `(N, 3)` shape 검증, `+inf`/`-inf` 및 `require_finite()`, 7개 공차 음수, 모순 정책, `"unknown"` 백엔드가 모두 빠져 있다.
- **권장 수정 방향 및 담당:**
  - 아래 3절 매핑표의 미구현·부분 구현 13개 UT 항목을 빠짐없이 테스트로 추가하고, `UT-TRF-001`은 `origin=(10,20,30), basis=I, point=(10,20,30), vector=(1,0,0)`에 대해 `point_local == (0,0,0)` 및 `vector_local == (1,0,0)`을 직접 assert하도록 보강.
  - **담당:** Gemini

### `P1-07` | 심각도: Medium | 결함 주체: 스펙 불일치
- **위치:** `src/rockblocks/domain/geometry.py:8`, `src/rockblocks/domain/intersections.py:9`, `src/rockblocks/domain/topology.py:18`
- **상세 내용 및 반례/근거:**
  - `02_Codebase_Structure.md §20.2` (L1058~L1059)는 `domain`의 허용 의존을 `domain 내부의 하위 자료형`으로 제한하고, `geometry`가 `domain`에 의존하도록 단방향 계층을 정의한다.
  - 현재 `domain/geometry.py`, `domain/intersections.py`, `domain/topology.py`가 모두 `from rockblocks.geometry.arrays import readonly_float_array`를 import하여 **`domain` ↔ `geometry` 패키지 수준의 순환 의존**이 발생해 있다. (`geometry/arrays.py`가 `domain`을 import하지 않아 런타임 ImportError만 우연히 피하고 있는 상태.)
- **권장 수정 방향 및 담당:**
  - (선택 1) `domain/_arrays.py` 비공개 헬퍼로 배열 검증을 두고 `geometry/arrays.py`가 이를 재노출해 `domain` → `geometry` 의존을 제거하거나,
  - (선택 2) `02_Codebase_Structure.md §20.2`에 `domain` → `geometry/arrays.py` 예외 허용을 명시적으로 문서화.
  - **담당:** 사용자 스펙 확정 후 양측 반영

### `P1-08` | 심각도: Medium | 결함 주체: 소스
- **위치:** `src/rockblocks/domain/topology.py:77-89`
- **상세 내용 및 반례/근거:**
  - `EdgeNetwork.trace_edge_ids`, `SurfaceEdgeView.active_edge_ids_by_surface`, `SurfaceEdgeView.excluded_edge_ids_by_surface`는 `Mapping` 타입이지만 `MappingProxyType(dict(...))`로 감싸지 않아 호출자가 전달한 원본 `dict`를 수정하면 도메인 객체 내부 상태가 변조된다(`03 §3.3` 불변 계약 위반; 같은 도메인 패키지의 `SourceModel.metadata`는 `domain/source.py:39-43`에서 `MappingProxyType`으로 보호하고 있음).
  - **반례:** `d = {TraceId(0): (EdgeId(0),)}; en = EdgeNetwork(VertexTable((), "r0"), (), d, "r0"); d[TraceId(1)] = (EdgeId(1),)` → `en.trace_edge_ids`에 `TraceId(1)`이 추가됨.
- **권장 수정 방향 및 담당:**
  - `EdgeNetwork.__post_init__`과 `SurfaceEdgeView.__post_init__`에서 해당 `Mapping` 필드들을 `MappingProxyType(dict(...))`로 복사·고정.
  - **담당:** Copilot

### `P1-09` | 심각도: Medium | 결함 주체: 소스
- **위치:** `src/rockblocks/domain/topology.py:43-50`
- **상세 내용 및 반례/근거:**
  - `03_DesignSpec.md §4.10` L801은 "모서리의 시작 정점과 끝 정점은 달라야 한다"를 모델 불변조건으로 명시하나, `DirectedEdge`에 `__post_init__` 검증이 없다.
  - **반례:** `DirectedEdge(EdgeId(0), VertexId(1), VertexId(1), EdgeId(0), ())` (자기 루프 정점 및 자기 자신이 역방향 모서리)가 예외 없이 생성됨.
- **권장 수정 방향 및 담당:**
  - `DirectedEdge.__post_init__`에 `if self.start_vertex_id == self.end_vertex_id: raise ValueError(...)` 및 `if self.edge_id == self.reverse_edge_id: raise ValueError(...)` 추가.
  - **담당:** Copilot

### `P1-10` | 심각도: Medium | 결함 주체: 소스
- **위치:** `src/rockblocks/repair/policy.py:14-18`
- **상세 내용 및 반례/근거:**
  - `RepairPolicy.__post_init__`(L17)은 `if self.maximum_displacement_m < 0.0:`만 검사한다. IEEE 754에서 `float("nan") < 0.0`과 `float("inf") < 0.0`은 모두 `False`이므로 비유한 이동 한계가 검증을 통과한다.
  - **반례:** `RepairPolicy("r", False, 0, float("nan"), ())` 및 `maximum_displacement_m=float("inf")`가 정상 생성됨.
- **권장 수정 방향 및 담당:**
  - `math.isfinite(self.maximum_displacement_m)` 검사를 추가해 `NaN`/`±inf` 거부.
  - **담당:** Copilot

### `P1-11` | 심각도: Medium | 결함 주체: 소스
- **위치:** `src/rockblocks/domain/geometry.py:82-91`
- **상세 내용 및 반례/근거:**
  - `GeometryMeasure.__post_init__`은 `self.value`의 유한성만 검사하고, `self.estimated_abs_error`가 `None`이 아닐 때의 유한성(`NaN`/`inf`)과 비음수(`< 0.0`) 조건을 검사하지 않는다.
  - **반례:** `GeometryMeasure(value=1.0, unit="m^3", method="test", estimated_abs_error=-5.0)` 및 `estimated_abs_error=float("nan")`이 정상 생성됨.
- **권장 수정 방향 및 담당:**
  - `if self.estimated_abs_error is not None and (not np.isfinite(self.estimated_abs_error) or self.estimated_abs_error < 0.0): raise ValueError(...)` 추가.
  - **담당:** Copilot

### `P1-12` | 심각도: Medium | 결함 주체: 소스
- **위치:** `src/rockblocks/domain/results.py:13-54`, `src/rockblocks/application/results.py:11-23`
- **상세 내용 및 반례/근거:**
  - `OperationResult`에 `__post_init__`이 없어 `OperationResult(status=OperationStatus.FAILED, value=123)`처럼 비-`SUCCESS` 상태에 정상 `value`를 직접 넣어 생성할 수 있다(`03 §4.4`: "실패 결과는 정상 후속 입력으로 사용할 수 없다").
  - `ReconstructionRunResult.__post_init__`(L21-23)은 `status == SUCCESS and validated_system is None`만 거부하고, 반대로 **`status != SUCCESS`인데 `validated_system is not None`인 모순 상태**와 **`status == SUCCESS`인데 `verification_report_ref is None`인 상태**를 허용한다(`03 §5.5`).
- **권장 수정 방향 및 담당:**
  - `OperationResult.__post_init__`에 `self.status != OperationStatus.SUCCESS and self.value is not None` 거부 추가.
  - `ReconstructionRunResult.__post_init__`에 `self.status != OperationStatus.SUCCESS and self.validated_system is not None` 거부 및 `self.status == OperationStatus.SUCCESS and not self.verification_report_ref` 거부 추가.
  - **담당:** Copilot

### `P1-13` | 심각도: Low | 결함 주체: 소스
- **위치:** `src/rockblocks/geometry/arrays.py:20-33`
- **상세 내용 및 반례/근거:**
  - `readonly_float_array`가 입력 `dtype.kind`를 사전 확인하지 않고 곧바로 `np.array(value, dtype=np.float64, copy=True)`를 수행한다.
  - **반례:** `readonly_float_array([1+2j, 3+0j], expected_shape=(2,))`는 `ValueError`를 내지 않고 `ComplexWarning`과 함께 허수부를 조용히 버리고 `[1.0, 3.0]`을 반환한다. 문자열(`["1.0", "2.0"]`)이나 불리언(`[True, False]`)도 암묵 변환된다(`04 §4.4` L300).
- **권장 수정 방향 및 담당:**
  - `source = np.asarray(value)` 후 `source.dtype.kind not in ("f", "i", "u")`이면 `ValueError` 발생(단, 빈 시퀀스 `[]`는 NumPy에서 `float64`이므로 정상 허용됨).
  - **담당:** Copilot

### `P1-14` | 심각도: Low | 결함 주체: 소스
- **위치:** `src/rockblocks/geometry/transforms.py:11-18`
- **상세 내용 및 반례/근거:**
  - 비공개 함수 `_normalized(value, name)`가 정의되어 있으나 파일 내 어디에서도 호출되지 않는 미사용 코드(dead code)다.
- **권장 수정 방향 및 담당:**
  - `_normalized`를 삭제하거나 `build_frame` 내부 벡터 정규화(예: `preferred_axis` 정규화)에 실제로 활용.
  - **담당:** Copilot

### `P1-15` | 심각도: Low | 결함 주체: 둘 다
- **위치:** `src/rockblocks/domain/topology.py:72-74`, `src/rockblocks/domain/provenance.py:14-24`, `src/rockblocks/domain/geometry.py:50-62`, `tests/unit/test_p0_common_contracts.py:1-206`
- **상세 내용 및 반례/근거:**
  1. `FaceUse.__post_init__`(L73): `self.orientation not in (-1, 1)`은 Python에서 `True == 1`이므로 `FaceUse(..., orientation=True)`를 허용한다.
  2. `ChangeRecord`(L14-24): `max_displacement_m`에 유한성·비음수 검증이 없다.
  3. `PolygonRegion.__post_init__`(L50-62): `03 §4.5` L476("마지막 점에 첫 점을 중복 저장하지 않는다")의 닫힘 중복점 검사가 도메인 생성 시점에는 없다(`verification/input_checks.py`에만 위임).
  4. 테스트 구조·마커: `04_Test_Verification.md §3`(L177~L182)은 5개 파일(`test_domain_contracts.py`, `test_operation_result.py`, `test_arrays.py`, `test_transforms.py`, `test_config.py`)로 명세하고 `§4.2`는 `pyproject.toml`에 등록된 `unit`/`p0` marker 사용을 규정하나, 현재 `test_p0_common_contracts.py` 단일 파일에 marker 없이 작성되어 있다.
  5. *(참고 교차확인)* `verification/input_checks.py:35-48`에서 중복 `SourceId` 진단 코드가 `INPUT_SELF_INTERSECTION`으로 기록되어 `UT-DOM-002`("중복 ID 진단")와 코드 의미가 어긋난다(`P5-02`에서 별도 감사됨).
- **권장 수정 방향 및 담당:**
  - `FaceUse`에 `isinstance(self.orientation, bool)` 배제, `ChangeRecord.max_displacement_m` 유한·비음수 검사 추가, 테스트에 `@pytest.mark.unit` / `@pytest.mark.p0` 적용 및 테스트 파일 명명 정책을 스펙과 동기화.
  - **담당:** 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

---

## 3. `04_Test_Verification.md` UT 항목별 구현 여부 매핑표 (`UT-DOM-001` ~ `UT-TRF-004`)

| UT ID | 명세 항목 (`04` §7.1~§7.3) | 구현 상태 | 현재 테스트 위치 (`test_p0_common_contracts.py`) | 미비/결함 요약 |
|---|---|---|---|---|
| `UT-DOM-001` | 원본 배열의 소유권 분리 (도메인 기하 객체 + `readonly_float_array`) | **부분 구현** | `test_readonly_float_array_copies_and_validates` (L117-123) | `readonly_float_array`만 검증. `Plane`, `LocalFrame`, `PolygonRegion`, `Vertex`, `IntersectionTrace`, `PointContact`, `IntersectionEvent`, `SurfaceClipResult` 등 도메인 객체 소유권 분리 및 쓰기 거부 예외 테스트 전무. |
| `UT-DOM-002` | 원본 ID 중복 (`SourceId`) | **미구현** | 없음 (전체 `tests/`에도 없음) | 중복 `SourceId` 입력 검사 테스트 전무 (`P5-02`의 진단 코드 오류와 연계). |
| `UT-RES-001` | 값 있는 성공 (`SUCCESS + value`) | **구현 완료** | `test_operation_result_status_is_explicit` (L80-84) | 충족. |
| `UT-RES-002` | 값 없는 성공 (`SUCCESS + None`) | **미구현** | 없음 | `OperationResult.ok()` / `OperationResult.ok(None)`의 `is_success == True` 및 `value is None` 테스트 누락. |
| `UT-RES-003` | 실패와 빈 교차 구분 (`SUCCESS` 빈 교차 / `FAILED` / `UNSUPPORTED`) | **부분 구현** | `test_operation_result_status_is_explicit` (L86-98) | `FAILED`만 테스트. 빈 `SurfaceIntersectionSet`의 `SUCCESS` 및 `UNSUPPORTED` 3자 구분 누락. |
| `UT-RES-004` | 잘못된 `stop(SUCCESS, ...)` 호출 거부 | **구현 완료** | `test_operation_result_status_is_explicit` (L100-101) | 충족. |
| `UT-ARR-001` | shape 검사 (`(1, 3)` vs `(3,)`, `(N, 2)` vs `(N, 3)`, 자동 flatten 금지) | **부분 구현** | `test_readonly_float_array_copies_and_validates` (L128-129) | 동일 차원 길이 불일치(`[1.0, 2.0]` vs `(3,)`)만 테스트. 스펙 명시 `(1, 3)` vs `(3,)` 및 `(N, 2)` vs `(None, 3)`, `readonly_index_array` shape 검사 누락. |
| `UT-ARR-002` | 정수 잘림 방지 (`[1.2, 2.0]` 거부) | **구현 완료** | `test_readonly_index_array_rejects_fractional_float` (L132-138) | 기본 시나리오 충족. (`NaN`/`inf`/bool/오버플로 `[1e30]`·`uint64` 경계 시험 보강 필요.) |
| `UT-ARR-003` | 비유한 좌표 (`NaN`, `+inf`, `-inf` 각각 시험) | **부분 구현** | L125-126, `test_geometry_measure_rejects_nonfinite` (L172-178) | `NaN`만 테스트. `+inf`, `-inf` 및 공개 함수 `require_finite()` 테스트 누락. |
| `UT-CFG-001` | 음수 공차 (모든 공차 필드 7개 개별 시험) | **미구현** | 없음 (`test_p0_config_validation`은 `maximum_trace_steps=0`만 시험) | 7개 공차 필드 음수/비유한 테스트 전무. `validate_config` 소스 결함(`P1-01`)과 직결. |
| `UT-CFG-002` | 모순된 정책 (`allow_coordinate_changes=False` + `allow_vertex_snapping=True` 등) | **미구현** | 없음 | 모순 정책 및 P0 금지 정책(`allow_coplanar_consolidation`, `repair_policy.enabled`) 테스트 전무. |
| `UT-CFG-003` | 지원하지 않는 백엔드 (`geometry_backend="unknown"`) | **미구현** | 없음 (전체 `tests/`에도 `"unknown"` 테스트 없음) | `"unknown"` 백엔드 설정 오류·Python 자동 대체 금지 검증 누락. `validate_config` 소스 결함(`P1-01`)과 직결. |
| `UT-TRF-001` | 점과 벡터의 평행이동 차이 (`origin=(10,20,30)`, `point_local=(0,0,0)`, `vector_local=(1,0,0)`) | **미구현** | `test_build_frame_and_coordinate_transforms` (L141-159) | 국부좌표 중간값을 전혀 assert하지 않고 왕복만 검증하여 평행이동 차이를 검증하지 못함(`P1-06`). |
| `UT-TRF-002` | 왕복 변환 (`전체→국부→전체`, 입력 배열 불변) | **부분 구현** | `test_build_frame_and_coordinate_transforms` (L151-159) | 왕복은 있으나 입력 배열(`points`, `vectors`) 미변경 확인·출력 읽기 전용 확인·1D `(3,)` 거부 시험 누락. |
| `UT-TRF-003` | 회전 프레임 (길이 보존·직교성·점/벡터 왕복) | **미구현** | 없음 | 축 정렬 `n=(0,0,1)`만 시험. 회전/경사 평면, `preferred_axis`, 직교성·우수성·길이 보존 검증 전무. |
| `UT-TRF-004` | 잘못된 법선 (영벡터 법선 → 실패, NaN 프레임 금지) | **미구현** | 없음 | `Plane` 및 `build_frame`의 영벡터·비단위·비유한 법선 거부 시험 전무. |

---

## 4. 적정하게 구현·검증된 항목 요약

- **공개 심볼·패키지 구조 정합성:** `rockblocks/__init__.py` 및 `domain/` 14개 모듈, `application/config.py`, `application/context.py`, `application/results.py`, `geometry/arrays.py`, `geometry/transforms.py`, `normalization/policy.py`, `repair/policy.py`의 모든 공개 클래스·열거형·`NewType`·필드명·함수 시그니처가 `02_Codebase_Structure.md` 및 `03_DesignSpec.md` v0.2.1과 정확히 일치함.
- **도메인 불변 기본 골격:** 모든 도메인·설정·결과 자료형이 `@dataclass(frozen=True, slots=True)`(단, `RunContext`는 스펙대로 `@dataclass(slots=True)`)로 정의됨.
- **핵심 도메인 검증 구현:**
  - `Plane`(shape `(3,)`, 비영벡터, 단위 길이 `1e-9`, 읽기 전용 복사), `PolygonRegion`(외곽/구멍 루프 `(N, 2)`, 최소 3정점, 읽기 전용 복사), `EllipseRegion`(`semi_major >= semi_minor > 0`, 유한성).
  - `IntersectionTrace`, `PointContact`, `IntersectionEvent`, `Vertex`의 좌표 배열 읽기 전용 복사 및 `(3,)` shape·유한성 검사.
  - `SourceModel`의 지원 단위(`m`, `mm`, `cm`) 검증 및 `metadata`의 `MappingProxyType` 불변 보호.
  - `RegionSide`의 배타적 논리합(XOR), `VerificationProfile`의 빈 ID·중복 ID·음수 셀 수 거부, `ExcavationRequest` 단위 검증, `BlockLineageEntry` 허용 `change_type` 검증.
- **좌표 변환 행벡터 공식 및 2D shape 계약:** `points_to_local`, `points_to_global`, `vectors_to_local`, `vectors_to_global` 모두 `03 §4.5` 행벡터 관례(`(p - o) @ B`, `v @ B`, `p_l @ B.T + o`, `v_l @ B.T`)와 `(N, 3)` 엄격 shape 계약, 읽기 전용 신규 배열 반환을 정확히 구현함.
- **`CancellationToken` 및 `RunContext`:** `threading.Event` 기반의 스레드 안전 취소 토큰과 실행 문맥이 스펙대로 간결하게 구현되고 기본 동작이 테스트됨.
- **`OperationResult` 핵심 성공/실패 구분:** `is_success`가 `status == OperationStatus.SUCCESS`로만 판정되며 `stop(OperationStatus.SUCCESS, ...)`를 명시적으로 거부함.
