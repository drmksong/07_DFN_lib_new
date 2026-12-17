# B2 Handoff

- 지시문 번호: B2 (핀치/슬릿 셸 후속 검증 및 그룹핑 보완)
- 작성 시각: 2026-12-17T10:45+09:00

## 수정 요약

### 1. `src/rockblocks/verification/topology_checks.py`
- `check_shell_closure`에 `allow_pinch_edges: bool = False` 키워드 인자 추가.
  - `allow_pinch_edges=True`이면 모서리 사용 횟수 검사를 `count < 2 or count % 2 != 0`일 때만 실패하도록 완화 (핀치 모서리 `count == 4`, `balance == 0` 허용).
  - `balance != 0` 검사는 항상 유지.
  - 기본값 `False`(P0 전용 프로파일)에서는 기존 `count != 2` 동작 유지.
- `check_vertex_neighborhoods`에도 동일 인자를 추가해 폐합 사전검사(prerequisite)로 전달.
- 호출부 배선(인자 추가에 따른 최소 연동):
  - `src/rockblocks/verification/block_checks.py`: `check_block_connectedness`, `check_shell_orientation`의 사전검사 호출에서 `allow_pinch_edges = multi_surface_edges or concave_polygons or multiple_shells` 전달.
  - `src/rockblocks/verification/service.py`: `topology.shell_closure`, `topology.vertex_neighborhoods` 콜백에서 동일 조건 전달.

### 2. `src/rockblocks/reconstruction/shell_grouping.py`
- `ShellGrouper.group`의 `abs(signed) <= epsilon_volume` 분기 안전장치 추가:
  - 이미 유효(0-체적이 아닌) 셸이 하나 이상 처리된 상태(`shells_to_return` 중 `abs(signed_volume) > epsilon_volume` 존재)에서는 잔여 0-체적/퇴화 슬릿 셸을 `continue`로 건너뜀.
  - 유효 셸이 하나도 없으면 기존대로 `UNCERTAIN`(`UNCERTAIN_GEOMETRIC_PREDICATE`)으로 중단.

## 검증 결과

- `conda run -n dlo-cq python -m py_compile src/rockblocks/verification/topology_checks.py src/rockblocks/reconstruction/shell_grouping.py src/rockblocks/verification/block_checks.py src/rockblocks/verification/service.py` → 통과 (COMPILE_OK).
- `conda run -n dlo-cq python -m pytest -q tests/unit/test_p0_verification.py tests/unit/test_p0_reconstruction.py` → **37 passed** in 0.77s.

## 한계 / 미실행

- `tundemo_204` `brep` 완주 재실행(Stage B3)은 본 지시 범위에 포함되지 않아 실행하지 않음.
- 핀치 모서리(`count == 4`)에 대한 신규 단위 테스트는 추가하지 않음(지시가 빠른 검증만 요구).