# B2-2 Handoff

- 지시문 번호: B2-2 (암반 외부 면 사전 제외 및 핀치 모서리 최소 폐합 셸 분리)
- 작성 시각: 2026-12-17T11:45+09:00
- 수정 파일: `src/rockblocks/reconstruction/block_tracing.py` (소스 1개만 수정)

## 수정 요약

### 1. 암반 외부 절리 포켓 면 사전 제외 (`trace_shells` 진입부)
- `active_faces` 구성 직후, `rockblocks.reconstruction.shell_grouping._point_inside_original_solid`를 import해 사용.
- 각 active face의 외곽 루프 정점 무게중심(centroid)이 `working`의 원암 외부 표면(`BoundaryRole.ORIGINAL_EXTERIOR` surfaces) 내부(또는 경계 허용오차 `1e-5` 이내)에 있지 않으면 `active_faces`에서 제외.
- 안전장치:
  - 경계면(`ORIGINAL_EXTERIOR` 서피스를 support하는 face)은 항상 유지.
  - `working`에 사용 가능한 외부 표면이 없으면(유효하지 않으면) 필터 자체를 건너뜀.
  - 제외 결과가 비면(`kept_faces`가 비면) 원본 `active_faces` 유지 → `active_faces`가 모두 제외되는 예외 없음.
  - 정점을 찾지 못한 face는 유지(보수적).

### 2. 핀치 모서리 최소 폐합 셸 분리
- 헬퍼 `BlockTracer._split_pinched_shell_uses(cleaned_uses, arrangement, angle_tolerance)` 추가 (staticmethod):
  - 각 `base_edge_id`에서 모이는 `(fu, sign)` 목록을 `_oriented_edge_ids`로 수집.
  - `len == 2`(`+` 1개, `-` 1개) 일반 모서리: 두 `FaceUse`를 Union-Find로 같은 성분으로 묶음.
  - `len >= 4` 핀치 모서리: 각 `+`에 대해 `_candidate_angle(pos, neg, base_edge_id, arrangement)`가 최소 양의 회전각(`> 0`)인 짝 `neg`와 1:1 매칭(각도 오름차순 그리디), 매칭된 쌍만 Union-Find로 묶음. 매칭되지 않은 사용 Remain은 유실 방지용 폴백으로 연결.
  - 연결 성분별 `list[FaceUse]` 반환.
- `trace_shells`의 `allow_multi_pair` 경로에서 `cleaned_uses` 생성 후, 성분마다 별도 `Shell`로 `shells.append(...)` 및 `output_face_use_index` 누적. `allow_multi_pair=False` 경로는 기존 동작 유지.

## 검증 결과

- `conda run -n dlo-cq python -m py_compile src/rockblocks/reconstruction/block_tracing.py` → 통과 (COMPILE_OK).
- `pytest tests/unit/test_p0_reconstruction.py tests/unit/test_m2_merged_finite_extraction.py` → **사용자 지시로 실행하지 않음** (미실행).

## 한계 / 미실행

- 위 pytest 빠른 검증은 지시문에 있었으나 사용자 지시(2026-12-17)로 실행하지 않음. 회귀 검증은 후속 지시에서 수행 필요.
- `tundemo_204` 재실행(Stage B3)은 범위 외.