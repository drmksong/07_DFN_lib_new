# Infinite-Joint BSP + Finite-Extent Merge Block Extraction Plan (Method 1 vs Method 2)

- **작성일**: 2026-12-16
- **목적**: 무한 절리 BSP 분할 후 유한 절리 범위로 미분할 블록을 접합해 **실제 3D 블록(`CandidateBlockSystem`)을 추출하는 방법 1**을 완성하고, 기존 B-Rep 기반 **방법 2(교면·교선·폐체적)** 와 1:1 교차 검증할 수 있게 한다.

---

## 단계별 계획

### M1 — 고속 BSP 분할 및 인접 셀 접합 판정 (`src/rockblocks/verification/reference_oracle.py`)
1. **고속 Vertex-Filtered BSP 공용화**:
   - `compute_reference_oracle`이 기존 느린 `_split_halfspace`를 매 셀마다 호출하는 대신, `build_infinite_joint_candidate_system`에서 검증된 vertex-filtered BSP(정점 부호 거리 선검사 + `_active_halfspaces` 축소)를 공용 헬퍼(`_bsp_split_cells`)로 분리해 사용.
2. **인접 셀 사전 인덱싱 + 중복 `_enumerate_vertices` 제거**:
   - 각 `residual_cell`의 정점·체적·AABB를 루프 진입 전 **단 1회만** 미리 계산(`cell_vertices`, `cell_aabbs`, `cell_volumes`).
   - `O(C²)` 전체 쌍에서 매번 `_opposite_shared_plane`과 `_enumerate_vertices`를 호출하는 대신,
     - `batch_aabb_overlap_pairs`(또는 AABB 겹침 검사) + **반대 법선 평면 해시 버킷**(셀의 반공간 평면을 `(nx, ny, nz, offset)` 키로 인덱싱하고 반대 평면 `(-nx, -ny, -nz, -offset)` 버킷과만 매칭)으로 실제 인접 후보 셀 쌍만 추출해 `_shared_plane_coverage` 실행.
3. **의미 보존**:
   - `compute_reference_oracle`의 반환값(`ReferenceOracleResult`: `expected_block_count`, `block_volumes_m3`, `total_volume_m3`, `merged_groups`, `bsp_cell_count`, `residual_cell_count`, `retained_separating_wall_count`) 및 모든 기존 `O1` 테스트 계약 100% 보존.

### M2 — 접합 그룹 → 3D `CandidateBlockSystem` 추출 (`build_merged_finite_candidate_system`)
- 각 `group` 내 셀들의 내부 공유 면(쌍으로 상쇄되는 접합면)을 제거하고 외곽 경계면만 추출.
- 동일 지지 평면·동일 출처의 인접 외곽면을 2D 에지 상쇄로 병합하고, 연결 요소 분리를 통해 `outer_shell` 및 `cavity_shells` 구성.

### M3 — CLI/파이프라인 연결 및 방법 1 vs 방법 2 교차 검증
- `--infinite-merge` (또는 `--extraction-mode`) 연결 → OCCT 터널 굴착·`metrics`·VTK·Qt 뷰어 연동.
- `T00~T05` 및 `tundemo_204`에서 방법 1과 방법 2의 블록 수·체적·경계면 면적 일치 회귀 테스트 작성 및 검증.
