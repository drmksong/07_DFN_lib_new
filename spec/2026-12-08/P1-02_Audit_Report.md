# P1-02 독립 테스트 및 검증 보고서

- 작성일: 2026-12-08
- 대상 단계: P1-02 (대좌표계 작업 원점 이동 및 `SV-R02`)
- 판정: **PASS (통과)**

## 1. 구현 범위 및 스펙 정합성

- `src/rockblocks/verification/input_checks.py` (`check_source_model`)
  - `allow_origin_shift=False` (P0 기본값): `1e4 m` 초과 대좌표 입력에 대해 `CheckStatus.INDETERMINATE` (`UNCERTAIN_COORDINATE_RANGE`)를 유지합니다.
  - `allow_origin_shift=True` 및 `allow_coordinate_changes=True`: 외곽 경계(`source.solid.boundary_faces`) AABB 중심 `0.5 * (min + max)`를 작업 원점으로 계산해 상대 범위가 `1e4 m` 이내이면 `CheckStatus.PASS`를 반환하고, 이동 후에도 상대 스팬이 `1e4 m`를 초과하면 `UNCERTAIN_COORDINATE_RANGE`를 유지합니다.
- `src/rockblocks/normalization/service.py` (`NormalizationService.prepare`)
  - 작업 원점 이동 적용 시 `WorkingModel.origin_shift_xyz`에 이동량을 기록하고 `ChangeRecord(operation_code="ORIGIN_SHIFT")`를 추가합니다.
  - 좌표가 이미 `1e4 m` 이내이면 `origin_shift_xyz`는 `None`으로 유지됩니다.
  - `allow_origin_shift=True`이고 `allow_coordinate_changes=False`이면 `OperationStatus.FAILED` (`INVALID_CONFIGURATION`)를 반환합니다.

## 2. 독립 테스트 구성 및 실행 결과

### 추가된 테스트 파일
1. `tests/unit/test_p1_contracts_and_predicates.py` (P1-02 단위 테스트 2건 추가)
   - `test_check_source_model_origin_shift_accepts_large_translation_and_rejects_large_span`
   - `test_normalization_service_origin_shift_records_center_and_change_record`
2. `tests/system_verification/invariance/test_p1_origin_shift.py` (`SV-R02` P1 시스템 검증 4건 신규 작성)
   - `test_sv_r02_p1_origin_shift_approves_large_translation` (`T02` + `(1e6, -1e6, 1e6)` 평행이동, 체적/인터페이스/`origin_shift_xyz`/`ChangeRecord("ORIGIN_SHIFT")`/파티션 동치성/아티팩트 검증)
   - `test_sv_r02_p1_origin_shift_rotated_translated_t05` (`T05` + 회전 + `(1e6, -1e6, 1e6)` 평행이동, 체적 `[0.045, 0.225, 0.275, 0.455]`, `interfaces=4` 및 파티션 동치성 검증)
   - `test_sv_r02_p1_origin_shift_invariant_to_boundary_order` (`SV-I01` 경계 순서 치환 불변성 검증)
   - `test_sv_r02_p1_excessive_relative_span_remains_uncertain` (`2.5e4` 스케일 대형 영역의 `OperationStatus.UNCERTAIN` 유지 검증)

### 실행 결과
- P1-01/P1-02 집중 검증 (`pytest tests/unit/test_p1_contracts_and_predicates.py tests/system_verification/invariance/test_p1_origin_shift.py -v`): **9 passed in 1.25s**
- 전체 회귀 + 신규 테스트 (`pytest -q`): **149 passed in 39.13s**
- 정적 구문 컴파일 (`python -m compileall -q src tests`): **exit code 0**
