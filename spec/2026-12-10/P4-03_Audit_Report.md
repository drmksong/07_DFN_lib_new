# P4-03 코드 리뷰 및 독립 테스트 감사 보고서

- 작성일: 2026-12-10
- 대상 단계: **P4-03** 굴착 후 재구성·독립 검증·절리 재배치 (`SV-X05` & 다단계 순차 굴착)
- 판정: **FAIL (결함 3건 발견 — 수정 후 재검증 필요)**

## 1. 실행된 테스트 명령과 결과

- 명령: `pytest tests/system_verification/excavation/test_p4_03_pipeline.py -v`
- 결과: **1 passed, 3 failed in 1.35s**
  - `test_p4_03_disabled_excavation_capability_remains_unsupported`: **PASS**
  - `test_sv_x05_excavation_removes_joint_interface_separates_free_faces_and_embeds_internal_fracture`: **FAIL** (`OperationStatus.FAILED`)
  - `test_p4_03_partial_interface_resplit_when_top_half_excavated`: **FAIL** (`OperationStatus.FAILED`)
  - `test_p4_03_sequential_tunnel_excavation_with_directory_isolation_and_embedding`: **FAIL** (`OperationStatus.FAILED`)

---

## 2. 발견된 결함 상세 (3건 — 3개 종단 테스트 모두 동일 원인에서 중단)

### 결함 1: `excavate_and_validate`가 `VerificationService.verify()`에 `source_model` / `input.source_model`을 전달하지 않음
- **근거 (`src/rockblocks/api/public.py:631-637`)**:
  - `verification.verify(reconstructed.value, interfaces.value, promoted_working, config.verification_profile, context)` 호출 시 `source_model=source` (또는 `source is None`일 때 사전 검증 완료된 `input.source_model` CheckResult)를 전달하지 않고 있음.
- **관측 진단**:
  - `Diagnostic(code='INCOMPLETE_VERIFICATION', stage='verification.service', message='input.source_model requested without source_model or precomputed CheckResult')`

### 결함 2: 굴착 후 재구성된 블록 면에서 `SELF_INTERSECTION` 발생
- **관측 진단**:
  - `Diagnostic(code='SELF_INTERSECTION', stage='verification.geometry_checks', message='Faces intersect or overlap inconsistently')`
- **원인 설명**:
  - `carve()` 및 `reconstruct_excavation_candidate()`가 굴착 후 잔존 블록의 면(`FacePatch`)을 삼각형/다각형 셀들로 재구성할 때, 동일 평면 분할 셀 또는 새로 생성된 자유면과 기존 절단면 사이의 모서리·정점 공유가 `geometry_checks.check_self_intersections` 기준과 맞지 않아 비일관 교차로 판정되고 있음.

### 결함 3: 굴착 후 재구성된 셸에서 `NONMANIFOLD_BOUNDARY` (`Shell edge closure is inconsistent`) 발생
- **관측 진단**:
  - `Diagnostic(code='NONMANIFOLD_BOUNDARY', stage='verification.topology_checks', message='Shell edge closure is inconsistent')`
- **원인 설명**:
  - `reconstruct_excavation_candidate()`로 생성된 `Shell` 내부의 `DirectedEdge`들이 모든 모서리에서 정확히 정·역방향 쌍(`+1, -1`)으로 닫히지 않고(예: T-junction 분할 모서리 미병합 또는 `FacePatch` 외곽/내부 루프와 `EdgeNetwork` 불일치), `check_shell_closure`에서 실패함.
  - 이로 인해 후속 `topology`/`block`/`system` 검사들이 모두 `Skipped because prerequisite check(s) did not pass: topology.shell_closure`로 연쇄 스킵됨.

### 수정 제안 (근거 기반)
1. `src/rockblocks/api/public.py:631`: `verification.verify(..., source_model=source)` 전달 (및 `source is None`인 순차 호출을 위해 입력 `validated` 기반의 `input.source_model` pass 처리 또는 `source` 필수/선택 정책 정합화).
2. `carve()` / `reconstruct_excavation_candidate()`에서 생성되는 잔존 블록 `Shell`의 모서리 정합성(공면 분할 셀 병합 또는 T-junction 모서리 분할 일치 → 모든 다양체 모서리가 정확히 `+1, -1`로 닫히도록 보장) 및 `geometry_checks` 인접 면 교차 조건 통과 보장.
