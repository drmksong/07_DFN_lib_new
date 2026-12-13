---
작성 시각: 2026-12-13 15:54 +09:00
단계: DFN 204 엔진 결함 핫픽스
역할: Copilot은 프로덕션 코드 수정과 핸드오프 작성까지 담당했다.

# DFN 204 핫픽스 핸드오프

## 수정 내용

### 1. 직선 모서리 위 degree-2 꼭짓점 허용

- `src/rockblocks/verification/topology_checks.py`
  - `topology.vertex_neighborhoods`에 2개 면으로 구성된 링크를 별도 검사했다.
  - 링크의 양쪽 면 노드가 각각 두 반모서리로 연결된 경우와 꼭짓점 양방향 이웃이 공선이며 반대 방향인 경우만 유효한 직선 모서리 분할 꼭짓점으로 허용한다.
  - 1개 면, 3개 이상의 비정규 링크, 분리된 링크 사이클은 기존 `NONMANIFOLD_BOUNDARY` 차단 규칙을 유지한다.
  - 기존 셸 폐합 검사와 실제 비다양체 차단은 변경하지 않았다.

### 2. 다중 원판·미관통 절리 셸 추적 보완

- `src/rockblocks/reconstruction/block_tracing.py`
  - 다중 면이 허용된 설정에서 공면 구조면에 속한 서로 다른 분할 면 후보를 유효한 고유 셸 후보로 허용했다.
  - 동일 구조면에서 각도 동률이 발생해도 각 후보의 정량화된 면 키가 서로 다르면 첫 후보를 선택한다.
  - 0도 공면 후보에서 같은 구조면을 가리키는 후보가 여러 개일 때도 고유 면 키가 있으면 분할 면 후보로 처리한다.
  - 기존의 중복·비정규 후보 차단과 `allow_multi_surface_edges`이 아닌 경우의 실패 규칙은 유지한다.

### 3. 암반 외부 유령 셸 제거

- `src/rockblocks/reconstruction/shell_grouping.py`
  - 셸의 대표 내부점을 계산한 뒤 원본 암반의 `ORIGINAL_EXTERIOR` 면으로 구성된 폐곡면 내부에 있는지 확인한다.
  - 원본 암반 외부에만 존재하는 셸은 `signed_volume`, `interior_points`, `contained_shell_ids`, 정규화 셸 목록에 포함하지 않는다.
  - 암반 내부 공동 셸의 대표점은 원본 암반 내부에 있으므로 기존 공동 후보 처리와 정상 연결 관계를 유지한다.
  - 원본 외부 면을 식별할 수 없는 기존 모델은 기존 동작을 유지하기 위해 모든 셸을 허용한다.

- 기존 `face_tracing.py`, `face_cleanup.py`, `interfaces.py`는 변경하지 않았다.
- 분할 면과 인접 블록 누락 및 암반 외부 유령 셸의 원인을 각각 셸 추적과 셸 묶음 단계에서 보완했다.

## 변경 파일

- `src/rockblocks/verification/topology_checks.py`
- `src/rockblocks/reconstruction/block_tracing.py`
- `src/rockblocks/reconstruction/shell_grouping.py`
- `spec/2026-12-13/DFN_204_Hotfix_Handoff.md`

## 검증 상태

- 테스트 파일을 추가하거나 수정하지 않았다.
- 테스트 스위트 또는 회귀 테스트를 실행하지 않았다.
- 실제 204 시나리오 재구성·굴착·CLI 실행은 별도 재검증으로 남겼다.
- `conda run -n dlo-cq python -m compileall -q src tests`: 실행 예정
- `git diff --check`: 실행 예정

## 재검증 대상

다음 항목은 별도 독립 검증자가 수행한다.

1. `pytest -v tests/system_verification/test_dfn_204_regression.py`
2. 전체 테스트 회귀 `pytest -q tests`
3. 실제 204 예시 CLI 파이프라인

핫픽스 완료 기준은 기존 260건 회귀가 유지되고 회귀 파일의 2개 테스트가 모두 통과하는 것이다.
