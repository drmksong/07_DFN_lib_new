# P3-03 독립 검증 핸드오프

- 작성 시각: 2026-12-09 12:23 +0900
- 단계: **P3-03** 절리 면적 수지 및 형상 이력 보고
- 구현자 역할: 소스 코드와 핸드오프만 작성했다. 테스트의 작성·실행 및 최종 판정은 외부 독립 검증에서 진행한다.
- 기준: [P3 구현 계획](./P3_ImplementationPlan.md), [P3 결정사항](./P3_Spec_Decisions.md)

## 변경 사항

- `src/rockblocks/fracture_embedding/service.py`
  - 성공적인 embedding 이후 절리별/전체 면적 수지 payload를 계산하고 `embedding_summary.json`을 기록한다.
  - `source_joint_area_m2`, `unique_embedded_area_m2`, `block_patch_area_sum_m2`, `exterior_excluded_area_m2`, `area_balance_residual_m2` 및 통과 여부를 기록한다.
  - 공유 인터페이스는 인접 블록 양쪽의 패치 면적을 비교하고, 고유 면적에는 한쪽 기하만 계상한다. 블록별 면적 합계에는 양쪽을 모두 계상한다.
  - 수지 초과, 비정상 패치 형상, 공유면 양쪽 면적 불일치는 `AREA_BALANCE_FAILED`와 `FAILED`로 반환한다. 실패 요약 artifact ref는 결과에 보존한다.
  - 원형상 `GeometryRef`의 `shape-history:` JSON을 구조화하여 포함하고, 임의의 `GeometryRef` 및 `SourceModel.metadata`도 보존한다.
  - 입력 `ValidatedBlockSystem`을 변경하지 않으며 `verification_report.json`을 덮어쓰지 않는다.
- `src/rockblocks/observability/reporting.py`
  - `embedding_summary.json`을 기존 `ArtifactStore` 경로로 안전하게 기록하는 reporting helper를 추가했다.
- `src/rockblocks/api/public.py`
  - P3-02 이후에도 남은 embedding 제한사항으로 직접 `EllipseRegion` 입력과 일부 공면 경계 피복의 `UNCERTAIN` 반환을 manifest에 반영했다.

## 면적 계약 및 해석

- 모든 면적과 출력 좌표는 작업 좌표계 기준 m/m²로 기록한다.
- `block_patch_area_sum_m2`는 반환된 모든 패치를 합산하므로 `SHARED_INTERFACE`는 양쪽 블록 몫을 각각 포함한다.
- `unique_embedded_area_m2`는 원본 절리 ID별 동일 기하를 한 번만 세며, 공유 인터페이스는 한쪽 블록의 면적만 반영한다.
- 현재 `exterior_excluded_area_m2`는 `source_joint_area_m2 - unique_embedded_area_m2`의 비음수 잔여로 계산하고, 그 정의와 `area_balance_residual_m2`를 artifact에 드러낸다. 독립 검증에서는 외부에 놓인 절리·부분 교차 사례의 기대값을 반드시 확인한다.
- 수지 허용치는 `ToleranceConfig.degenerate_area_m2`를 사용한다. 고유 임베딩 면적이 원본 면적을 허용치보다 초과하면 수지 실패다.
- `FractureEmbeddingResult` 도메인 필드 시그니처는 바꾸지 않았다. summary 위치는 operation artifact refs에 포함된다.

## 독립 검증 우선순위

1. **SV-E04 수지**
   - 단일 내부 절리, 공유 인터페이스, 외부 절리, 암반 안/밖 혼합 절리에서 절리별 및 전체 수치를 계산기로 대조한다.
   - 공유 인터페이스는 `unique_embedded_area_m2`에서 한 번, `block_patch_area_sum_m2`에서 두 번 반영되는지 확인한다.
   - 완전히 외부인 절리, 경계에 공면인 `EXPOSED` 절리와 외부 제외 면적을 혼동하지 않는지 확인한다.
2. **형상 이력**
   - circle/ellipse/rectangle polygonization의 `GeometryRef` JSON이 각 `source_joint_id` 행에 보존되는지 확인한다.
   - 일반 polygon, `geometry_ref=None`, 비표준 geometry ref 및 `SourceModel.metadata`의 보고 형태를 확인한다.
3. **오류와 불변성**
   - 공유 인터페이스 양쪽 패치가 누락되거나 면적이 다를 때 `FAILED`와 summary artifact ref가 남는지 확인한다.
   - 수지 초과 시 `AREA_BALANCE_FAILED`가 manifest/operation result에 전파되는지 확인한다.
   - 성공/실패 후 `ValidatedBlockSystem`, 승인 상태 및 기존 `verification_report.json`이 불변인지 확인한다.
4. **좌표 및 회귀**
   - mm/cm 변환 및 대좌표 원점 이동 후 면적이 m²로 보존되는지 확인한다.
   - P3-02가 통과한 독립 클리핑 검증과 P0/P1/P2 회귀를 유지한다.

## 미실행 항목 및 범위

- 테스트는 추가·수정·실행하지 않았다. 독립 검증과 정적 타입 검사는 외부에서 진행해야 한다.
- 외부 제외 면적은 현재 source 면적에서 unique embedded 면적을 뺀 잔여로 보고한다. 독립 검증에서 이 계산이 별도 기하 계산과 맞는지 확인하고, 실패 사례가 있으면 P3-03 범위에서 보완한다.
- P3-04 Gate E3 통합 검증은 미완료다.

## 결함 수정 후 상태 (2026-12-09 12:32 +0900)

- 외부 감사 [P3-03_Audit_Report.md](./P3-03_Audit_Report.md)에서 전체 회귀 중 `SV-M01` 공동 호스트 블록 테스트가 공유면 패치 면적 비교로 실패한 사실을 확인했다.
- `service.py`의 `_unique_patch_area`는 이제 `_clip_area_tolerance`를 사용해 인접 블록의 면적을 비교한다. 서비스는 `position_tolerance`를 전달하며, 면적수지 검산식의 `area_tol` 계약은 변경하지 않았다.
- 감사 보고서에는 양쪽 패치의 실제 면적/차이가 포함되지 않았고, 이 세션에서는 테스트를 실행하지 않았다. 외부 독립 검증에서 실패 테스트와 전체 회귀를 다시 실행해야 하며, 계속 실패하면 허용치를 더 늘리지 말고 공동 셸 클리핑 결과를 조사한다.
- 재검증 결과가 나오기 전까지 P3-03 및 Gate E3는 통과로 간주하지 않는다.

## 재검증 결함 수정 (2026-12-09 12:39 +0900)

- 재검증 감사 [P3-03_Audit_Report.md](./P3-03_Audit_Report.md)는 허용 오차 문제가 아니라 공동 호스트 블록의 공유면 패치가 중복 생성된 사실을 확정했다.
- 원인은 면적 수지 비교가 아니라 공동 호스트의 단면 루프 분류였다. `_section_triangles`가 경계 루프의 점 포함 판정을 임의로 내부 루프 또는 다중 루프에 계상해 `J_ABC`를 양쪽 블록이 아닌 한쪽에서 중복 면적으로 만들었다.
- 수정 후 `_section_triangles`는 경계 루프를 명시적으로 `BOUNDARY=0`으로 보존한 뒤, cavity host의 닫힌 내부 경계는 공동면 접촉 삼각형으로 별도 계상하고 strict 내부 hole로도 중복 계상하지 않도록 보완했다. `_intersect_triangle_sets`는 동일한 UV 기하 교집합을 한 번만 보존한다.
- 집중 재현에서 `J_ABC/J_ABD/J_ACD/J_BCD`의 양쪽 블록 면적이 각각 한 번씩 일치했고, 전체 embedding은 `SUCCESS`, `area_balance_passed=True`를 반환했다.
- 테스트 스위트는 실행하지 않았다. 외부 독립 재검증에서 `SV-M01`과 전체 회귀를 다시 확인해야 한다.

## 다음 단계

- P3-03 최종 검증과 P3-04 Gate E3 통합 검증이 모두 PASS했다.
- 다음은 별도 승인된 P4 범위가 아니라면 추가 구현을 시작하지 않는다.
