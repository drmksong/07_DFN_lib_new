# WorkLog — 2026-12-17

## 1. `tundemo_204` `brep` 모드 `block_tracing` 중단 원인 상세 진단
- **진단 실행**: `examples/example_hdcloudjnt_tundemo_204.json`을 `face_tracing` → `face_cleanup`까지 실행해 `edge=1958` 및 `surf 14` 상태 직접 조회.
- **관측 결과**:
  - `face_tracing` → `face_cleanup`: 전체 **4,469개 면 모두 `active`** (`excluded=0`, `unresolved=0`), 면 누락 없음.
  - `edge=1958 (start=[-1.5918, 9.0, -1.1236] -> end=[-13.7034, 9.0, 9.0], surfs=(3, 14))`에는 정확히 2개 면(`face 364 [ACTIVE] J0003`, `face 1867 [ACTIVE] J0014`)만 연결되어 있음.
  - 따라서 `edge=1958`의 `301°` 회전은 유한절리 경계에서 거대 비볼록 모암 블록(Shell #1)이 쐐기 바깥을 감싸며 도는 **정상적인 오목(reflex) 코너**임.
- **근본 원인**:
  - [block_tracing.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/reconstruction/block_tracing.py)의 `EdgeCancellationBucket.add_face_use`(L174-186) 및 `trace_shells`(L943-955)가 단일 셸 내 모서리당 `(+1, -1)` 1쌍만 허용하는 P0 제한에 묶여 있어, 거대 비볼록 블록 내부 핀치/슬릿 모서리(`EDGE base_id=5946`, `surfs=(11, 12)`)에 3번째 면이 진입할 때 `UNSUPPORTED_MULTI_SURFACE_EVENT`로 중단됨.
- **연쇄 예상 이슈 목록 도출**:
  - 동일 `FaceId` 양면(`+1`, `-1`)의 동일 셸 진입 차단(`candidate.face_id not in used_face_ids`), 다중 잔여 모서리(`abs(balance) >= 2`) 기준면 매칭, `InterfaceBuilder`/`topology_checks` 슬릿·핀치 처리, `ShellGrouper`/`RegionClassifier` 비볼록 포함 판정 점검 필요.

## 2. 계획 수립
- 계획서 작성: `spec/2026-12-17/BRep_Pinch_Slit_Fix_Plan.md` (Stage B1 ~ B3)
- 다음 단계: **Stage B1 (`block_tracing.py` 다중 쌍 핀치·슬릿 모서리 일반화)** 코파일럿 구현 착수.

## 2. Stage B1-1·B1-2 적용 및 `BLOCK_TRACE_STALLED` 진단
- **B1-1·B1-2 적용 결과**:
  - 회귀 테스트(`test_p0_reconstruction.py`, `test_m2_merged_finite_extraction.py`, `test_m3_extraction_mode_cli_pipeline.py`): **39 passed**.
  - `tundemo_204` (`brep` 모드): `UNSUPPORTED_MULTI_SURFACE_EVENT` 해소.
- **신규 중단 지점 진단 (`BLOCK_TRACE_STALLED`)**:
  - `Shell #1` `280`면 진행 후 `base_edge_id=5532 (surfs=(10, 12))`에서 `1267(±1)`, `1271(±1)`, `current=(1582, +1)`이 모두 사용된 상태에서 유일한 잔여 후보 `(1582, -1)`이 `!= (current.face_id, -current.orientation)`에 의해 차단됨.
- **B1-3 계획 추가**: `allow_multi_pair=True`이고 다른 후보가 없을 때 `(current.face_id, -current.orientation)` fallback 허용.

## 3. B1-3 적용 결과 및 Stage B2-1 계획
- **B1-3 적용 결과 (`out/tundemo_204_brep`)**:
  - `block_tracing` **691.37초 `success` 완주!** (Stage B1 완료)
  - 후속 `shell_grouping`에서 `"Shell signed volume is degenerate"` (`status: uncertain`) 발생 → 내부 슬릿 양면 쌍(`(face_id, +1)` & `(face_id, -1)`)으로만 이루어진 0-체적 셸 또는 셸 내 슬릿 쌍 잔존이 원인.
- **Stage B2-1 계획**: `block_tracing.py`에서 닫힌 셸 완성 시 내부 슬릿 `(face_id, +1/-1)` 쌍 제거 및 순수 0-체적 슬릿 셸 스킵.
- **역할 분리**: `WorkLog.md`는 Gemini 단독 기록, 로칼은 각 단계별 `<ID>_Handoff.md`만 작성해 파일 충돌 방지.

## 4. `Single-sided face` 원인 규명 (`k=10` 7초 반례) 및 Stage B2-2 계획
- **관측**:
  - `tundemo_204` (`brep` 모드): `block_tracing` (`694.53s`), `shell_grouping` (`1661.14s`), `region_classification` 모두 통과했으나 `interfaces`에서 `Single-sided face 183` 실패.
  - `k=10` (7초) 최소 반례에서 동일 증상(`Single-sided face 6`) 재현 및 원인 규명:
    1. `active_face_ids` 121개 중 21개가 `original_solid` 바깥(`y=-14.37`, `+13.92`)에 존재.
    2. `allow_multi_pair=True`에서 핀치 모서리를 통해 외곽 여집합(`-8000.0`)과 내부 블록(`+4242.6838`)이 하나의 셸(`BT shell 1`, `-3757.3162`)로 합쳐져 `region_classification`에서 통째로 탈락함.
- **Stage B2-2 계획**: `block_tracing.py`에서 (1) `original_solid` 외부 면 사전 제외 및 (2) 핀치 모서리 최소 이면각 쌍 기준 최소 폐합 셸 분리 적용.

## 5. B2-2 이후 추가 수정 및 검증 결과 (2026-12-17 오후)
- **추가 수정 사항**:
  1. `src/rockblocks/reconstruction/block_tracing.py`:
     - B2-2의 `edge.start_vertex_id` `NameError` 수정.
     - `_split_pinched_shell_uses`를 `face.outer_loop.edge_ids` + `desired_edge_id` + 2-패스(`find(pos) is find(neg)` 우선)로 보완하고, **슬릿 쌍(`+1/-1`) 제거보다 먼저 실행**하도록 순서 교정(인접 블록 간 공유 벽면 소실 방지).
     - 외부 절리 포켓 필터링을 `_point_inside_original_solid` 대신 원암 외곽 AABB(`ext_min`/`ext_max`) 기반으로 변경해 내부 면 오탈락 방지.
  2. `src/rockblocks/reconstruction/shell_grouping.py`:
     - `_point_inside_original_solid`의 단일 `(1, 0, 0)` 축 레이가 사각형 면 대각선에 걸려 `Crossings=2`로 오판하던 문제를 **3방향 비축 다수결 레이 판정**으로 수정.
  3. `src/rockblocks/verification/topology_checks.py`:
     - `check_vertex_neighborhoods`에서 `allow_pinch_edges=True`일 때 핀치 꼭짓점(짝수 차수 ≥ 2, `len(link) < 3` 짝수 차수 포함) 허용.
- **검증 결과**:
  - 단위 회귀(`tests/unit/test_p0_verification.py`, `tests/unit/test_p0_reconstruction.py`): **37 passed in 0.53s**.
  - 부분 집합 비교 (`m1` vs `brep`):
    - `k=10`: `m1=23` vs `brep=23` (**full verify `status=success`**)
    - `k=14`: `m1=63` vs `brep=63` (`fast_verify` `status=success`)
    - `k=16`: `m1=88` vs `brep=88` (`fast_verify` `status=success`)
  - 전체 `tundemo_204` (`brep`, `task-2082`):
    - `block_tracing` (`115.53s`), `shell_grouping` (`1687.26s`), `region_classification` (`566`블록), `interfaces` (`1941`개), `topology_checks`, `system.interior_overlaps`, `system.volume_balance` 모두 통과.
    - 단, `system.coverage`에서 1건(`Candidate block 136 incorrectly spans multiple joint-separated reference regions`) 잔존 → `k=18..26` 구간에서 원인 절리 추적 중(`task-2109`).
