# P4-01 구현 핸드오프

- 작성 시각: 2026-12-09 21:27 +0900
- 단계: **P4-01** `Capabilities.excavation` 계약, 굴착 솔리드 사전 검증 및 터널 프로파일 생성 헬퍼
- 역할: Copilot은 P4-01 프로덕션 코드 구현과 핸드오프 작성까지 담당했다. 독립 테스트 작성·실행과 감사 판정은 별도 검증 주체가 수행한다.
- 기준: [P4 구현 계획](./P4_ImplementationPlan.md), [P4 스펙 결정사항](./P4_Spec_Decisions.md)

## 구현 변경

- `src/rockblocks/application/config.py`
  - `Capabilities.excavation` 기본값을 `False`로 명시했다.
- `src/rockblocks/geometry/backend/python_backend.py`
  - `PythonGeometryBackend(..., excavation: bool = False)` 생성자 인자를 추가했다.
  - P0 기본 capability와 함께 excavation capability를 전달한다.
- `src/rockblocks/geometry/backend/registry.py`
  - 요청한 excavation capability를 Python 백엔드에 전달한다.
- `src/rockblocks/domain/excavation.py`
  - `ExcavationRequest`에 선택적 `origin_shift_xyz`를 추가했다.
  - 기존 단위 제한(`m`, `mm`, `cm`)과 원점 좌표 유한성 검사를 유지한다.
- `src/rockblocks/excavation/service.py`
  - excavation capability가 비활성이면 `UNSUPPORTED`를 반환한다.
  - excavation solid을 요청 단위에서 `m` 작업 좌표계로 변환한다.
  - `origin_shift_xyz`를 적용한다.
  - 폐합 면 수, 중복 없는 폐합 간선, 면적, 부호 체적, 면 루프 자기교차를 검증한다.
  - 유효한 굴착 입력은 P4-02 차집합 미구현 상태를 명시적으로 `UNSUPPORTED_GEOMETRY`로 보고한다.
- `src/rockblocks/geometry/shapes.py`
  - `tunnel_profile_to_solid()`을 추가했다.
  - 다각형 단면과 원형 `radius`/`n_sides` 입력을 지원한다.
  - `length`, `axis`, `axis_angle_deg`, `center` 및 중심 좌표 개별 인자를 지원한다.
  - 폐합 경계 면과 외향 법선 방향을 가진 `SourceSolid`을 생성한다.
- `src/rockblocks/api/public.py`
  - excavation manifest의 제한사항을 P4-01 범위와 P4-02 차집합 미구현 상태로 갱신했다.

## 범위 경계

- P4-01은 굴착 capability 전달, 터널 프로파일 생성, 입력 단위·좌표 정렬 및 솔리드 사전 검증까지만 구현했다.
- 일반 3D 고체 차집합(`carve`), 다단계 순차 굴착, 계보 생성은 구현하지 않았다.
- P4-02 작업은 별도 착수 승인 후 진행한다.

## 독립 검증 대상

1. `Capabilities.excavation` 기본 `False`, backend 전달 및 Stage B mismatch를 확인한다.
2. capability 비활성 상태의 `excavate()`가 기존 `UNSUPPORTED` 계약을 유지하는지 확인한다.
3. 원형과 다각형 터널 프로파일의 폐합·외향 법선·회전·중심 이동·체적을 확인한다.
4. 비폐합, 내부 면 법선, 자기교차, 비유한 좌표, 부적절한 단위 및 치수를 거부하는지 확인한다.
5. `m`/`mm`/`cm` 변환과 `origin_shift_xyz`가 작업 좌표계로 정렬되는지 확인한다.

## 테스트 및 작업 상태

- 테스트 파일을 추가하거나 수정하지 않았다.
- 테스트 스위트 또는 독립 검증을 실행하지 않았다.
- P4-01 검증은 별도 테스트 세션에서 수행한다.
