# P3-02 독립 검증 핸드오프

- 작성 시각: 2026-12-09 11:23 +0900
- 단계: **P3-02** 블록-절리 유한 클리핑 엔진
- 구현자 역할: 소스 코드와 핸드오프만 작성했다. 테스트의 작성·실행 및 최종 판정은 외부 독립 검증에서 진행한다.
- 기준: [P3 구현 계획](./P3_ImplementationPlan.md), [P3 결정사항](./P3_Spec_Decisions.md)

## 변경 사항

- `src/rockblocks/fracture_embedding/clipping.py` (신설)
  - 블록 outer/cavity shell의 face loop를 삼각형 mesh로 구성한다.
  - 볼록 블록은 경계면 반공간으로 원본 유한 절리 다각형을 자른다.
  - 오목·공동 블록은 절리 평면과 shell face의 교선 그래프를 구성하고, `point_in_block` 내부 판정과 구멍 포함 삼각분할로 내부 단면 셀을 만든다.
  - 0D/1D 접촉을 면적 패치와 분리하고, 허용오차 불확실 대역 및 모호한 단면 위상은 `UNCERTAIN`으로 반환한다.
  - 직접 `EllipseRegion` 입력과 지원되지 않는 cavity/holed-face capability는 명시적으로 거부한다.
- `src/rockblocks/geometry/backend/python_backend.py`
  - `fracture_embedding` capability가 켜진 경우에만 새 클리핑 엔진을 호출한다. 기본 capability 값은 계속 `False`다.
- `src/rockblocks/fracture_embedding/service.py`
  - 원본 `SourceJoint`를 길이 단위와 `WorkingModel.origin_shift_xyz`에 맞춰 작업 좌표계로 변환한다.
  - `BoundingBoxIndex`로 후보 블록을 찾고, 클리핑 결과를 `INTERNAL`, `SHARED_INTERFACE`, `EXPOSED` 패치와 하위 차원 접촉 참조로 반환한다.
  - 공유/외부 역할 충돌이나 경계 패치의 부분 피복 등 모호한 분류는 임의로 단정하지 않고 `UNCERTAIN`으로 중단한다.
  - `ValidatedBlockSystem` 및 승인/검증 보고서를 변경하지 않는다.

## 독립 검증 우선순위

1. **좌표 및 유한 범위**
   - `m`, `mm`, `cm` 변환과 원점 이동이 source joint 및 블록 좌표와 일치하는지 확인한다.
   - 출력 패치가 원본 다각형 범위를 넘어 연장되지 않는지 확인한다 (`SV-E03`).
2. **볼록·오목·공동 클리핑**
   - 내부 절리와 관통 절리의 예상 면적을 확인한다 (`SV-E01`, `SV-E02`).
   - 오목 블록과 cavity shell 블록에서 cavity 안쪽이 제외되고 내부 면적이 보존되는지 확인한다.
   - source polygon의 concavity와 hole이 보존되는지 확인한다.
3. **역할 및 접촉**
   - `JOINT_INTERFACE` 공면 패치가 양쪽 블록에 같은 `interface_face_id`로 생성되는지 확인한다.
   - `ORIGINAL_EXTERIOR` 공면 패치는 `EXPOSED`로 분류되는지 확인한다.
   - 비공면 내부 패치는 `INTERNAL`; 면적 0 접촉은 패치가 아니라 `lower_dimensional_contact_refs`로 반환되는지 확인한다.
4. **허용오차·실패 경계**
   - `epsilon_p` 및 `10 * epsilon_p` 경계 주변에서 명시된 `UNCERTAIN` 동작을 확인한다.
   - 공유/외부 면 역할 충돌, 단면 그래프의 비다양체 연결, coplanar 경계의 부분 피복이 조용히 오분류되지 않는지 확인한다.
   - capability 비활성화, 직접 `EllipseRegion`, cavity/holed-face 비지원 시 상태와 진단을 확인한다.
5. **회귀 및 이전 검증 조정**
   - P0/P1/P2 회귀와 P3-01 형상/capability 검증을 재실행한다.
   - P3-01 테스트 중 “capability 활성화 상태에서도 다각형 embedding은 아직 UNSUPPORTED”라는 기대는 P3-02 구현으로 만료됐다. capability 비활성 동작은 계속 `UNSUPPORTED`인지 확인하고, 활성 경로 검증은 새 클리핑 결과 계약으로 갱신한다.

## 주의 사항 및 범위

- 하나의 block-clipped 영역이 coplanar interface에 부분적으로만 덮이는 경우 현재 구현은 영역 차집합을 추측하지 않고 `UNCERTAIN`을 반환한다. 독립 검증에서 해당 유효 입력이 필요한지 판별하고, 필요하면 이 단계에서 보완한다.
- P3-03의 면적 수지/`embedding_summary.json` 생성은 이번 변경에 포함하지 않았다.
- P3-04 Gate E3 통합 검증도 아직 완료되지 않았다.

## 구현자 확인 및 미실행 항목

- `conda run -n dlo-cq python -m compileall -q src/rockblocks`: 통과
- `git diff --check`: 통과
- 신규 Python 파일 후행 공백 검사: 통과
- 테스트는 추가·수정·실행하지 않았다. 외부 독립 테스트 결과와 정적 타입 검사 결과는 아직 없다.

## 다음 단계

- 먼저 P3-02 독립 테스트를 작성·실행하고, 실패/경계 사례를 이 구현과 대조한다.
- P3-02 검증 완료 후 P3-03 진행 여부를 결정한다. 이 핸드오프는 P3-03 착수 승인이 아니다.

## 외부 검증 업데이트 (2026-12-09 12:23 +0900)

- 사용자가 P3-02 독립 검증 **PASS**를 확인했다.
- [P3-02_Audit_Report.md](./P3-02_Audit_Report.md)에 신규+전체 `23/223 passed`로 기록되어 있다.
- 구현 세션에서는 테스트를 실행하거나 수정하지 않았다.
