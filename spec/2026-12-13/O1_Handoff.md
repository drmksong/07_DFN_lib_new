---
작성 시각: 2026-12-13 16:37 +09:00
단계: O1 - 독립 검증용 무한 분할 + 유한 절리 셀 병합 오라클
역할: Copilot은 오라클 구현과 핸드오프 작성까지 담당했다.

# O1 구현 핸드오프

## 구현 변경

- 신설 `src/rockblocks/verification/reference_oracle.py`
  - 볼록 암반 `SourceSolid`의 경계면을 외향 반평면으로 변환한다.
  - 절리 평면을 무한 평면 BSP 분할면으로 사용해 볼록 다면체 셀을 생성한다.
  - 다중 절리 조합을 반평면 교차점 열거와 체적 계산으로 분할한다.
  - 인접 셀 쌍의 공유면을 찾아 공유면을 상대 절리 영역과 수직 스캔 면적 비교로 덮힘 판정한다.
  - 공유면이 유한 절리 합집합으로 완전히 덮이면 분리 벽을 유지하고, 암반이 열려 있으면 Union-Find로 병합한다.
  - 선택적 `excavation_solid`의 경계 반평면으로 잔존 암반 셀을 분할하고 굴착 내부 셀을 제외한다.
  - 기대 블록 수, 정렬 체적 목록, 총 체적, 병합 셀 그룹, BSP 셀 수, 잔존 셀 수, 유지 분리 벽 수를 반환한다.
  - `PolygonRegion`과 `EllipseRegion` 유한 절리 영역을 지원하며 원형/타원형은 다각형 근사로 평면 교차를 계산한다.

- 공개 API
  - `compute_reference_oracle(...)`
  - `ReferenceOracle(...)` 별칭
  - `ReferenceOracleResult`
  - `OraclePlane`
  - `OracleConvexCell`

- 루트 패키지와 verification 패키지 공개 항목을 추가했다.

## 주요 계약

```python
compute_reference_oracle(
    solid: SourceSolid,
    joints: Sequence[SourceJoint],
    *,
    excavation_solid: SourceSolid | None = None,
    length_unit: str = "m",
    tolerance: float = 1e-9,
) -> ReferenceOracleResult
```

결과 필드:

- `expected_block_count`
- `block_volumes_m3`
- `total_volume_m3`
- `merged_groups`
- `bsp_cell_count`
- `residual_cell_count`
- `retained_separating_wall_count`

호환 속성:

- `block_count`
- `sorted_block_volumes_m3`
- `merged_cell_groups`

## 구현 범위

- 볼록 암반만 지원한다.
- 절리 평면은 무한 평면으로 분할하고 유한 절리 영역은 공유면 덮힘 판정에만 사용한다.
- 공면 절리 합집합은 공유면 UV 평면의 다각형 교차와 수직 스캔 면적 합산으로 판정한다.
- 굴착체도 볼록 암반과 동일한 경계면 반평면 규칙을 사용한다.
- 기존 `P0~P4` 검증, 재구성, 셸 추적 코드는 수정하지 않았다.

## 검증 상태

- 테스트 파일을 추가하거나 수정하지 않았다.
- 독립 테스트 스위트 또는 `pytest`를 실행하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: 실행 예정
- `git diff --check`: 실행 예정

## 독립 검증 대상

- 무한 절리와 대형 유한 절리 등가성
- `T01`, `T02`, `T03` 및 다중 경사 절리의 오라클 체적 비교
- 선택적 굴착 솔리드 잔존 셀 체적과 병합 그룹 비교
