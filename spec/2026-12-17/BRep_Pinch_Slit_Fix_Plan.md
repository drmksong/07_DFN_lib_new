# B-Rep 유한절리 `block_tracing` 오류 수정 및 연쇄 점검 계획 (`2026-12-17`)

- **작성일**: 2026-12-17
- **배경**: `examples/example_hdcloudjnt_tundemo_204.json`의 `brep` 모드 실행 시 `face_tracing` → `face_cleanup`(4,469면 전체 `active`)까지는 통과했으나, `block_tracing`의 **Shell #1** 추적 중 563면 누적 후 `EDGE base_id=5946 (surfs=(11, 12))`에서 `UNSUPPORTED_MULTI_SURFACE_EVENT`로 중단됨.
- **진단 결과 요약**:
  - `edge=1958 (surfs=(3, 14))`의 `301°` 꺾임은 면 누락이 아니라 유한절리 `J0003`/`J0014` 경계에서 거대 비볼록 모암 블록이 쐐기 바깥을 감싸는 정상 오목 코너임.
  - 실제 중단 원인은 `EdgeCancellationBucket.add_face_use` 및 `trace_shells`가 단일 셸 내 모서리당 `(+1, -1)` 1쌍만 허용하는 P0 제한에 묶여, 유한절리 내부 핀치/슬릿 모서리(2쌍 이상)를 거부하기 때문임.

---

## 단계별 수정 및 점검 계획

### Stage B1 — `block_tracing` 다중 쌍 핀치·슬릿 모서리 일반화
- **대상 파일**: [block_tracing.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/reconstruction/block_tracing.py)
- **수정 항목**:
  1. **B1-1 (완료)**: `EdgeCancellationBucket`에 `allow_multi_pair` 추가(`add_face_use` 다중 쌍 허용, `is_empty` 양/음 쌍 균형, `unmatched_source` `balance > 0`/`< 0` 지원).
  2. **B1-2 (완료)**: `trace_shells`에 `allow_multi_pair` 전달, `abs(balance) != 1` 제한 완화, 동일 `FaceId` 양면(`+1`, `-1`) 진입 허용 → 회귀 `39 passed`, `tundemo_204`에서 `UNSUPPORTED_MULTI_SURFACE_EVENT` 해소 확인.
  3. **B1-3 (진행 중)**: `tundemo_204` 재실행 시 `shell_face_uses=280`, `base_edge_id=5532`에서 `face 1582` 내부 슬릿의 유일한 반대면 `(1582, -1)`이 `!= (current.face_id, -current.orientation)` 조건에 막혀 `BLOCK_TRACE_STALLED` 발생 → `allow_multi_pair=True`이고 다른 후보가 없을 때만 `(current.face_id, -current.orientation)` fallback 허용.
- **검증**:
  - 기존 회귀(`test_p0_reconstruction.py`, `test_m2_merged_finite_extraction.py`, `test_m3_extraction_mode_cli_pipeline.py`) + `tundemo_204` `block_tracing` 통과 확인.

### Stage B2 — 후속 파이프라인(`ShellGrouper` / `RegionClassifier` / `InterfaceBuilder` / `VerificationService`) 연쇄 점검
- **대상 파일**: `block_tracing.py`, `shell_grouping.py`, `region_classification.py`, `interfaces.py`, `topology_checks.py`, `geometry_checks.py`
- **완료/진행 항목**:
  1. **B2-1 (완료)**: 닫힌 셸에서 내부 슬릿 `(face_id, +1/-1)` 쌍 제거 → `block_tracing` `694.53s` `success`, `shell_grouping` `1661.14s` `success`.
  2. **B2 (완료)**: `topology_checks.py` (`allow_pinch_edges`), `shell_grouping.py` (0-체적 슬릿 스킵) 반영.
  3. **B2-2 (완료)**:
     - `block_tracing.py`: 외부 절리 포켓 AABB 필터, 핀치 분리(`_split_pinched_shell_uses` 2-패스) → 슬릿 쌍 제거 순서 교정.
     - `shell_grouping.py`: 3방향 비축 다수결 레이 판정으로 내부점 오탈락 해결.
     - `topology_checks.py`: `check_vertex_neighborhoods` 핀치 꼭짓점 허용.
     - 결과: `k=10`(23블록), `k=14`(63블록), `k=16`(88블록) `m1` vs `brep` 1:1 일치 통과.

### Stage B3 — `tundemo_204` `brep` 완주 및 방법 1(`infinite-merge`) 1:1 교차 검증 (진행 중)
- `out/tundemo_204_brep` (`task-2082`): `interfaces`(1,941개), `topology_checks`, `system.interior_overlaps`, `system.volume_balance` 모두 통과.
- 잔여 1건: `system.coverage` (`Candidate block 136 incorrectly spans multiple joint-separated reference regions`, `brep` 566블록 vs `m1` 747블록) → `k=18..26` 구간에서 분기 지점 추적 후 최종 `out/tundemo_204_brep` vs `out/tundemo_204_m1` 4색 지도 비교 완료 예정.
