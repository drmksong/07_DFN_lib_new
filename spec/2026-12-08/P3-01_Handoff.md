# P3-01 독립 검증 핸드오프

- 작성 시각: 2026-12-09 +0900
- 단계: **P3-01** `Capabilities.fracture_embedding` 계약 및 원·타원 다각형 생성 헬퍼
- 역할: Copilot은 구현 소스만 변경했다. 외부 검증자가 독립 테스트를 작성·실행하고 결함을 보고한다.
- 기준: [P3 구현 계획](./P3_ImplementationPlan.md), [P3 결정사항](./P3_Spec_Decisions.md)

## 변경 파일

- `src/rockblocks/application/config.py`
  - `Capabilities.fracture_embedding: bool = False`를 추가했다.
  - 기존 필드 기반 capability 대조가 Stage B에서 새 필드도 비교한다.
- `src/rockblocks/geometry/backend/python_backend.py`
  - P0 capability 기본값은 `False`로 유지하고 생성자 인자로 capability를 전달한다.
- `src/rockblocks/geometry/backend/registry.py`
  - 요청한 `fracture_embedding` 값을 Python 백엔드에 전달한다.
- `src/rockblocks/geometry/shapes.py` (신설)
  - `circle_to_polygon_region(frame, radius_m, segments)`
  - `ellipse_to_polygon_region(frame, semi_major_m, semi_minor_m, segments)`
  - `rectangle_to_polygon_region(frame, width_m, height_m)`
  - 각 헬퍼는 `frame` 원점을 중심으로 U/V 축에 맞는 CCW `PolygonRegion`을 만든다.
  - 원·타원은 지정된 세그먼트 수로 근사하며, 모든 크기는 유한 양수, 세그먼트 수는 3 이상의 정수여야 한다.
  - `geometry_ref`에는 `shape-history:` 접두어와 `rockblocks.polygonized-shape.v1` JSON 이력을 기록한다.
- `src/rockblocks/fracture_embedding/service.py`
  - 비활성 capability 및 직접 `EllipseRegion` 입력을 `UNSUPPORTED` / `UNSUPPORTED_GEOMETRY`로 유지한다.
  - capability 활성화만으로 클리핑이 구현된 것처럼 처리하지 않는다. 다각형 입력도 P3-02 클리핑 구현 전에는 `UNSUPPORTED`다.
- `src/rockblocks/api/public.py`
  - embedding manifest의 제한사항을 현재 구현 상태에 맞게 갱신했다.

## 독립 검증 우선순위

1. **Capability 및 Stage B**
   - 필드를 생략한 기존 설정에서 `fracture_embedding`이 `False`인지 확인한다.
   - Python backend 생성 시 `False`/`True` 값 전달과 Stage B 대조를 확인한다.
   - capability 비활성 상태의 `embed_fractures()`가 `UNSUPPORTED`인지 확인한다.
2. **다각형 생성 및 형상 이력**
   - 원·타원 다각형의 정점 수와 CCW 방향을 확인한다.
   - 원 면적 근삿값은 `N r² sin(2π/N)/2`, 타원은 `N a b sin(2π/N)/2`; 사각형은 `width_m * height_m`인지 확인한다.
   - `geometry_ref`의 JSON에서 schema, 원형상, 치수 및 원·타원의 세그먼트 수를 확인한다.
   - 비양수/비유한 치수와 3 미만 또는 정수가 아닌 세그먼트 수가 거부되는지 확인한다.
   - 생성 `PolygonRegion`이 기존 `reconstruct()` 경로에서 처리되는지 확인한다.
3. **EllipseRegion 및 범위 경계**
   - capability 활성 시 `EllipseRegion` 직접 입력은 `UNSUPPORTED_GEOMETRY`인지 확인한다.
   - P3-01은 블록 클리핑을 구현하지 않는다. P3-02 전까지 capability 활성 다각형 입력도 성공으로 오인되지 않는지 확인한다.
4. **회귀**
   - 구현 계획에 명시된 기존 P0/P1/P2 회귀 200건을 확인한다.

## 구현 측 확인 및 미실행 항목

- `conda run -n dlo-cq python -m compileall -q '/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/src/rockblocks'`: PASS
- `git diff --check`: PASS
- 테스트 코드는 추가·수정하지 않았고 테스트도 실행하지 않았다. 독립 테스트 및 테스트 결과 보고는 외부 검증에서 진행한다.

## 다음 단계

- 독립 검증에서 발견된 결함을 재현한 뒤 P3-01 범위 안에서 수정·재검증한다.
- P3-01 검증 완료 후에만 P3-02 블록-절리 클리핑으로 넘어간다. 이 핸드오프는 P3-02 착수 승인이 아니다.
