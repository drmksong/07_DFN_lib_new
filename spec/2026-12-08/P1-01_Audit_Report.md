# P1-01 구현 검증 및 오류 보고서

- **작성 일시**: 2026-12-08 +0900
- **검토 대상**: `P1-01` 구현 변경분
  - [normalization/policy.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/normalization/policy.py)
  - [domain/working.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/domain/working.py)
  - [application/config.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/application/config.py)
  - [geometry/_exact_predicates.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/geometry/_exact_predicates.py)
  - [geometry/backend/python_backend.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/geometry/backend/python_backend.py)
- **기준 문서**: [P1_ImplementationPlan.md](./P1_ImplementationPlan.md), [P1_Spec_Decisions.md](./P1_Spec_Decisions.md), [03_DesignSpec.md](../03_DesignSpec.md)

---

## 1. 시험 및 문법 검사 결과 (재검증 Green)

- `cd 07_DFN_lib_new && python -m pytest tests/unit/test_p1_contracts_and_predicates.py -q`: **3 passed** (0.01s)
- `cd 07_DFN_lib_new && python -m pytest -q`: **143 passed** (37.89s, skipped 0건 — P0 140건 + P1-01 3건)
- `cd 07_DFN_lib_new && python -m compileall -q src tests`: **PASS** (exit code 0)
- **판정**: `[P1-01-E1]`, `[P1-01-E2]`, `[P1-01-E5]`가 모두 해결되어 **`P1-01` 단계 통과**. (`[P1-01-E3]` `ccw_hybrid` 대좌표 오차 한계 보강 및 `[P1-01-E4]` `plane_sign_exact` 연결은 후속 `P1-02`/`P1-03` 진행 시 함께 보완 권장)

---

## 2. 발견된 오류 및 누락 목록 (총 5건)

### `[P1-01-E1]` High — `P1-01` 전용 단위 테스트 및 Exact Predicate 테스트 전무
- **위치**: `tests/unit/` (신규/수정 테스트 0건)
- **내용**: [P1_ImplementationPlan.md](./P1_ImplementationPlan.md) `P1-01` 필수 검증에 명시된 다음 테스트가 전혀 작성되지 않았습니다.
  1. `Exact Predicate` 단위 테스트 (`ccw_exact`, `ccw_hybrid`, `segment_intersect_exact`, `point_in_polygon_exact`, `plane_sign_exact` — 직선 위 공선점, 회전된 정밀 교차, 대좌표 근접점 부호 역전 없음 확인)
  2. `NormalizationPolicy.allow_origin_shift` 및 `WorkingModel.origin_shift_xyz` 계약 테스트
  3. `validate_config`의 P1 `RepairPolicy` 검증(`maximum_attempts > 2`, 미허용 `operation_code` 차단, `allow_origin_shift=True` + `allow_coordinate_changes=False` 차단)
- **조치**: `tests/unit/test_p1_exact_predicates.py` 및 `test_p0_common_contracts.py`(또는 `test_p1_contracts.py`)에 단위 테스트 추가 필요.

### `[P1-01-E2]` High — `validate_config`의 P1 설정 검증 결함 2건
- **위치**: `src/rockblocks/application/config.py:169-214`
- **내용**:
  1. **`allow_coplanar_consolidation=True` 무조건 차단 잔존 (L169-177)**: `allow_origin_shift`는 `allow_coordinate_changes`와 함께 허용되도록 분기되었으나, `allow_coplanar_consolidation=True`는 여전히 무조건 `"coplanar consolidation is outside P0"` `INVALID_CONFIGURATION`을 발생시킵니다. 이 상태로는 `P1-03`(`coplanar_overlaps=True`) 진행 시 정상 P1 설정이 `validate_config`에서 거부됩니다. (`p1_profile_requested` 조건에도 `allow_coplanar_consolidation`이 빠져 있음)
  2. **`maximum_displacement_m <= snap_limit_m` 상한 검사 누락 (L184-214)**: `P1_Spec_Decisions.md` Q6-B 및 `03_DesignSpec.md §26.1`은 P1 복구의 `maximum_displacement_m <= snap_limit_m`을 명시했으나, `validate_config`가 `maximum_attempts > 2`와 `allowed_operation_codes`만 검사하고 변위 상한 초과를 검사하지 않습니다.
- **조치**: `coplanar_overlaps=True`와 결합된 `allow_coplanar_consolidation=True` 허용(단, P0 프로파일에서는 기존 차단 유지) 및 P1 `repair_policy.enabled=True` 시 `maximum_displacement_m > tolerances.snap_limit_m` 검증 추가.

### `[P1-01-E3]` Medium — `ccw_hybrid`의 error bound가 큰 좌표 취소 오차를 반영하지 못함
- **위치**: `src/rockblocks/geometry/_exact_predicates.py:42-56`
- **내용**:
  ```python
  scale = max(abs(ab_x) * abs(ac_y), abs(ab_y) * abs(ac_x), 1.0)
  if abs(float_value) > float(epsilon) * scale:
      return 1 if float_value > 0.0 else -1
  ```
  - `scale`이 벡터 차분(`ab`, `ac`)의 곱만 보고 입력 좌표 `a, b, c`의 절대 크기를 반영하지 않습니다.
  - 또한 `scale >= 1.0`으로 고정되어 `b[0] - a[0]` 단계의 `float64` catastrophic cancellation(큰 좌표 `(9000, 9000)`에서 작은 삼각형 `(1e-3)`을 다룰 때)이나 `epsilon = 1e-12` 설정 시 잘못된 `float64` 부호를 그대로 반환하고 `ccw_exact`로 승격하지 않을 위험이 있습니다.
- **조치**: `ccw_hybrid`의 안전 임계값을 Shewchuk error bound 수준(`(|ab_x * ac_y| + |ab_y * ac_x|) * 1e-12` + 좌표 절대 크기 기반 오차 항)으로 보강하고, `ccw_hybrid == ccw_exact` 일치성을 대좌표·회전·공선 케이스로 테스트해야 합니다.

### `[P1-01-E4]` Medium — `plane_sign_exact` 미연결 및 `python_backend.py`의 `float64` 빠른 필터 비대칭
- **위치**: `src/rockblocks/geometry/backend/python_backend.py:146-151`, `src/rockblocks/geometry/_exact_predicates.py:124-135`
- **내용**:
  1. `plane_sign_exact`가 `_exact_predicates.py`에 구현되어 있으나 `python_backend.py`에서 전혀 호출되지 않습니다(미사용).
  2. `_point_in_convex_polygon_2d`는 `float64` 빠른 필터 없이 매번 `point_in_polygon_exact`(`Fraction` 변환)를 무조건 호출합니다.
  3. `_segments_intersect_2d`가 기존 엄격 내부 교차에서 닫힌 선분 교차(`segment_intersect_exact`, 끝점 접촉 포함 `True`)로 바뀌었으므로, 공면 변/꼭짓점 접촉과 분리 경계에서 의도된 동작인지 단위 테스트로 명확히 고정해야 합니다.
- **조치**: `plane_sign_exact`를 `point_in_surface` / 평면 부호 판정 경로에 연결하고, `_point_in_convex_polygon_2d`에도 `float64` 빠른 필터 → 모호 시 `point_in_polygon_exact` 승격 구조 적용.

### `[P1-01-E5]` Low — `WorkingModel.origin_shift_xyz` 유효성 검증 부재
- **위치**: `src/rockblocks/domain/working.py:20-25`
- **내용**: `origin_shift_xyz: tuple[float, float, float] | None = None`에 `__post_init__` 검사가 없어 `NaN`/`Inf` 또는 길이 3이 아닌 시퀀스가 전달되어도 생성 시점에 차단되지 않습니다.
- **조치**: `origin_shift_xyz is not None`일 때 길이 3 및 `math.isfinite` 검증(`ValueError`) 추가.

---

## 3. 결론 및 다음 권고

- 기존 P0 회귀(`140 passed`)는 안정적으로 유지되었으나, **`[P1-01-E1]`(P1-01 단위 테스트 추가)**과 **`[P1-01-E2]`(`allow_coplanar_consolidation` 및 `snap_limit_m` 검증)**, **`[P1-01-E3]`(`ccw_hybrid` error bound 보강)**을 먼저 해결한 뒤 `P1-02`(대좌표 원점 이동)로 넘어가는 것을 권장합니다.
