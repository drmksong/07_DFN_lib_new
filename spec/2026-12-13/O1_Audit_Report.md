# O1 코드 리뷰 및 독립 검증 감사 보고서

- 작성일: 2026-12-13
- 대상 단계: **O1** (`spec/2026-12-13/O1_Handoff.md` — `src/rockblocks/verification/reference_oracle.py`)
- 최종 판정: **PASS (O2 착수 가능)**

## 1. 코드 리뷰 및 직접 보완 사항 (`src/rockblocks/verification/reference_oracle.py`)

독립 검증 테스트 실행 중 발견된 아래 4건의 버그를 직접 보완했다.
1. **`_facet_planes` & `_polyhedron_volume` 체적 오차 (`1/6` 축소)**: `_facet_planes`가 내향/외향 법선을 모두 유지해 중복 면(정육면체에서 9면)을 만들던 문제를 외향 법선 통일 및 방향 일치 중복 제거로 수정하고, `_polyhedron_volume`이 내부 중심점 기준 절대값 사면체 합(`abs(...) / 6.0`)을 쓰도록 보완.
2. **`_shared_plane_coverage` CCW 외향 법선 부호 오류**: 2D 공유 다각형 클리핑 법선이 안쪽을 향해 덮힘 면적이 `0.0`으로 나오던 문제를 `(y1 - y0, x0 - x1)` 외향 법선으로 수정.
3. **실제 인접 공유면 교집합(`first ∩ second`) 및 덮힘 허용치 보완**: 대각선/비접촉 셀(`slab` 양쪽 등)이 잘못 병합되지 않도록 양쪽 셀 다각형의 2D 교집합 면적으로만 공유면을 판정하고, `area_tolerance = 1e-18` 대신 `max(area_tolerance, tolerance * max(1.0, shared_area))`로 ULP 오차 오판정 방지.
4. **`_subtract_excavation` `np.ndarray` 비교 오류**: `candidate_planes not in residual_deduplicated`가 `OraclePlane` 내부 NumPy 배열 비교로 `ValueError`를 내던 문제를 반올림 키 집합(`seen_keys`)으로 수정.

## 2. 독립 검증 실행 결과

- **신규 시스템 검증 테스트**: `tests/system_verification/test_o1_infinite_finite_oracle.py` (9건)
  - `pytest -v tests/system_verification/test_o1_infinite_finite_oracle.py`: **9 passed in 2.50s**
    - 무한 절리(`r=200`) vs 대형 유한 절리(`r=20`) vs 메인 엔진 등가성 (`8 blocks`): **PASS**
    - `T00` ~ `T05` (미관통 `T01`/`T03` 병합, 관통 `T02`/`T04`, 경사 `T05`) 오라클 ↔ 메인 엔진 일치: **6/6 PASS**
    - 공면 2분할 절리 합집합 유지 & 틈새 병합: **PASS**
    - 선택적 굴착(`slab` `2×0.4 m³`, `notch` `0.75 m³`): **PASS**
- **정적 구문 컴파일**: `python -m compileall -q src tests`: **PASS (`exit code 0`)**

## 3. 다음 단계

- **O2** (`OCP 7.9.3.1` / `CadQuery 2.8.0` 기반 선택적 3D 불리언·38각형 오목 터널 굴착 어댑터 및 `tunnel_then_joints` 지원) 착수 가능.
