# WorkLog — 2026-12-16

## 1. 오늘 완료한 작업

### A. 방법 1 (무한절리 분할 후 유한절리 병합) M1·M2·M3 구현 및 검증
계획서: `spec/2026-12-16/Infinite_Merge_Block_Extraction_Plan.md`

- **M1 — 고속 BSP 분할 및 인접 셀 접합 판정 (`src/rockblocks/verification/reference_oracle.py`)**
  - Vertex-filtered BSP 분할(`_bsp_split_cells`) 공용화 및 `compute_reference_oracle` 연결.
  - `residual_cell` 정점·체적·AABB 1회 사전 계산(`cell_vertices`, `cell_aabbs`, `cell_volumes`) 및 `batch_aabb_overlap_pairs` + 반대 법선 평면 버킷(`plane_buckets`) 기반 인접 후보 쌍 필터링 적용.
  - 검증 (`tests/unit/test_m1_reference_oracle_fast.py`):
    - `T00`–`T05` MLX ON/OFF 일치 및 `tundemo_204` 체적 보존·유한/무한 일치 통과.

- **M2 — 접합 그룹 → 3D `CandidateBlockSystem` 추출 (`build_merged_finite_candidate_system`)**
  - `src/rockblocks/verification/reference_oracle.py`에 `build_merged_finite_candidate_system` 구현 및 `src/rockblocks/__init__.py`, `src/rockblocks/verification/__init__.py`에 export.
  - 그룹 내 내부 공유 면 상쇄 후 동일 지지 평면·출처 외곽면 병합(`_edge_canceled_loops`) 및 `outer_shell`/`cavity_shells` 구성.
  - 검증 및 점검 과정에서 발견·수정한 버그 5건:
    1. 비인접 셀 쌍(`shared_area <= area_tolerance`)까지 병합하던 버그 수정 (`if shared_area > area_tolerance and not covered:`).
    2. `_edge_canceled_loops`의 `remaining_expanded`/`adjacency` 동기화 깨짐(`ValueError`) 수정.
    3. `_deduplicate_planes`에서 `abs(dot)` 비교로 대칭 평행 평면(`y=±9`, `z=±9`)이 중복 제거되던 버그 수정 (`dot_signed` 부호 분리).
    4. 블록별 면 병합 시 반대편 분할 경계와의 비정합(T-junction, `Partial sharing`) 방지 로직 반영.
    5. `_joint_polygon_in_plane`에서 비공면(`not coplanar`) 경사 절리를 다른 평면에 2D 투영해 `covered=True`로 오판하던 버그 수정 (`if not coplanar: return []`).
  - 검증 (`tests/unit/test_m2_merged_finite_extraction.py`):
    - `T00`–`T05` 방법 1 vs 방법 2(B-Rep) 블록 수·체적 일치 및 `VerificationService` 전 항목 `PASS` + `tundemo_204` (`747`블록) `InterfaceBuilder` 정합성 통과 (`M1+M2: 15 passed`; `if not coplanar: return []` 이후 `T00`–`T05`: `6 passed`).

- **M3 — CLI/파이프라인 연결 및 방법 1 vs 방법 2 교차 검증 (`cli.py`, `api/public.py`, `application/paper_pipeline.py`)**
  - `rockblocks.cli`: `--extraction-mode {brep,infinite-merge}` (기본값 `brep`) 및 `--infinite-merge` 옵션 추가.
  - `reconstruct(..., extraction_mode=...)` 및 `run_paper_experiment(..., extraction_mode=..., infinite_merge=...)`에서 `_reconstruct_merged_finite` 경로 연결(후속 OCCT 터널 굴착, `paper_metrics`, `VTK`, `result_bundle`, Qt 뷰어 연동).
  - 검증 (`tests/unit/test_m3_extraction_mode_cli_pipeline.py`): **`9 passed`** (`T00`–`T05` 블록별 체적·무게중심·AABB·표면적·interface 면적 1:1 일치, 잘못된 모드 `INVALID_EXTRACTION_MODE` 거부, CLI 파서 및 유한절리+OCCT 터널 굴착 파이프라인 일치).

- **PyVista 좌우 4색 비교 가시화 (`scripts/compare_m1_m2_pyvista.py`)**
  - 기존 추출된 두 결과 폴더의 `vtk/blocks.vtp`를 재계산 없이 바로 읽어, 인접 블록을 그래프 색칠(4색 지도 방식)로 구분해 좌우 연동 뷰어로 비교하도록 구현.
  - 4개 절리 + 원형 터널 모델(`out/_m1_vs_m2_visual/brep` vs `out/_m1_vs_m2_visual/infinite_merge`): 양쪽 모두 `8`개 블록, `total_m3 ≈ 921.626433`으로 일치 확인.

### 변경·추가된 주요 파일 목록
- **수정 (`src/`)**: `src/rockblocks/__init__.py`, `src/rockblocks/verification/__init__.py`, `src/rockblocks/verification/reference_oracle.py`, `src/rockblocks/api/public.py`, `src/rockblocks/application/paper_pipeline.py`, `src/rockblocks/cli.py`, `src/rockblocks/reconstruction/face_tracing.py`
- **신규 (`spec/`, `tests/`, `scripts/`)**: `spec/2026-12-16/Infinite_Merge_Block_Extraction_Plan.md`, `spec/2026-12-16/WorkLog.md`, `tests/unit/test_m1_reference_oracle_fast.py`, `tests/unit/test_m2_merged_finite_extraction.py`, `tests/unit/test_m3_extraction_mode_cli_pipeline.py`, `scripts/compare_m1_m2_pyvista.py`

### B. 방법 2 (`brep`) `tundemo_204` `face_tracing` 실패 수정
- **원인**: `examples/example_hdcloudjnt_tundemo_204.json` 실행 시 `face_tracing`에서 음의 면적 외곽 여집합(`signed_area = -1293.6332`)이 꼭짓점(`-29.303837, 21.382339`)에서 스치며 핀치(vertex pinch)될 때, `_segments_intersect_2d`가 끝점 공유(`dist == 0.0`)까지 자기교차로 판정해 `FACE_TRACE_FAILED` 발생.
- **수정 (`src/rockblocks/reconstruction/face_tracing.py`)**:
  - 양의 면적 루프(`signed_area > 0.0`), 슬릿/브리지 루프, 내부 구멍(`enclosing`)의 엄격 검사는 그대로 유지하고, 외곽 여집합(`exterior_negative`)의 끝점 공유 핀치만 허용.
- **검증**: `pytest -v tests/unit/test_p0_reconstruction.py tests/unit/test_m3_extraction_mode_cli_pipeline.py` → **`32 passed` (`4.91s`)**.

---

## 2. 미해결 이슈 (내일 이어서 진행할 내용)

### `tundemo_204` `brep` 모드 `block_tracing` 실패 (`UNSUPPORTED_MULTI_SURFACE_EVENT`)
- **재현 명령**:
  ```bash
  rm -rf out/tundemo_204_brep && python -m rockblocks.cli examples/example_hdcloudjnt_tundemo_204.json --output out/tundemo_204_brep --occt --no-embed-fractures --export-result-bundle
  ```
- **오류 메시지**:
  ```text
  [reconstruct] face_tracing -> success (83.94s~85.31s)
  [reconstruct] block_tracing -> unsupported (19.38s~20.03s)
  {"diagnostics": [{"code": "UNSUPPORTED_MULTI_SURFACE_EVENT", "message": "Non-manifold multi-face use along directed edge is unsupported in P0", "severity": "warning", "stage": "reconstruction.edge_cancellation"}], "failed_stage": null, "status": "unsupported"}
  ```
- **오늘 추적한 단서**:
  1. 실패 지점: **Shell #1** (`seed = FaceUse(face_use_id=729, face_id=364, orientation=1)`, `surf=(3,)`).
  2. `EdgeCancellationBucket`에 **563개 면(`face_use`)**이 누적된 뒤, `EDGE base_id=5946 (incident_surfaces=(11, 12))`에 이미 `pos=[(1577, -1)]`, `neg=[(1732, -1)]`가 짝지어진 상태에서 `FaceUse(face_id=1735, orientation=1, surf=(12,))`가 세 번째 면으로 진입하며 중단됨.
  3. Shell #1의 초반 선택 경로:
     - `step 0`: `src=(364, 1, surf=(3,))`, `edge=1958 (surfs=(3, 14))` → 후보가 `(1867, 1, surf=(14,), angle=5.2546 rad ≈ 301°)` **1개뿐**이었음.
     - `step 3`: `edge=1827 (surfs=(3, 5))` → 후보가 `(566, -1, surf=(5,), angle=4.7124 rad = 270°)` **1개뿐**이었음.
     - 정상적인 볼록 셀(< 180° 내각)을 닫지 못하고 > 180° 외각 방향으로 계속 꺾여 나가며 563개 면을 누적함.

### 내일 첫 확인 단계 (Action Items)
1. `edge=1958 (surfs=(3, 14))`에 연결된 **모든 면과 orientation** (`candidates_by_edge[1958]` 및 반대 방향 `reverse_edge_id`)을 조회해, `< 180°` 방향의 `surf 14` 면이 왜 후보에서 빠졌는지(`face_tracing` 누락 vs `face_cleanup` 제거 vs `desired_edge_id` 방향 불일치 vs `J0014` 반경 종료) 확인.
2. 원인 확정 후 `brep` 경로 수정 → `tundemo_204`에서 `out/tundemo_204_brep`와 `out/tundemo_204_m1` 양쪽 모두 생성 및 `scripts/compare_m1_m2_pyvista.py`로 좌우 비교 검증.
