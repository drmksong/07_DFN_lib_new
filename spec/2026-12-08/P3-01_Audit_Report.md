# P3-01 코드 리뷰 및 독립 검증 보고서

- 작성일: 2026-12-09
- 대상 단계: P3-01 `Capabilities.fracture_embedding` 계약 및 원·타원 다각형 생성 헬퍼 (`spec/2026-12-08/P3-01_Handoff.md`)
- 판정: **PASS (코드 리뷰 이상 없음, 신규 17건 + 전체 217건 전수 통과)**

## 1. 코드 리뷰 요약

- `src/rockblocks/application/config.py`: `Capabilities.fracture_embedding: bool = False` 기본값 추가로 기존 설정 하위 호환 및 Stage B 대조(`validate_capabilities`) 자동 포함 확인.
- `src/rockblocks/geometry/backend/python_backend.py` & `registry.py`: `PythonGeometryBackend(..., fracture_embedding: bool = False)` 및 `P0_CAPABILITIES.fracture_embedding = False` 유지 확인.
- `src/rockblocks/geometry/shapes.py`:
  - `circle_to_polygon_region`, `ellipse_to_polygon_region`, `rectangle_to_polygon_region`이 `frame` 원점 중심 CCW `PolygonRegion` 생성, 비양수/비유한/`bool`/세그먼트 3 미만/`semi_major_m < semi_minor_m` 입력 검증, `shape-history:` JSON(`rockblocks.polygonized-shape.v1`) 기록 모두 스펙과 일치.
- `src/rockblocks/fracture_embedding/service.py` & `src/rockblocks/api/public.py`:
  - P3-01 범위에서 capability 비활성, `EllipseRegion` 직접 입력, P3-02 이전 다각형 입력 모두 `UNSUPPORTED` (`UNSUPPORTED_GEOMETRY`)로 안전 차단되어 범위 경계가 정확함.

## 2. 독립 테스트 및 실행 결과

- **신규 테스트 파일**: `tests/unit/test_p3_01_shapes_and_capabilities.py` (17건)
  1. `Capabilities.fracture_embedding` 기본 `False`, Stage B 불일치 감지 및 백엔드 전달 검증
  2. 원·타원·사각형 다각형 정점 수, CCW 방향, 정확한 다각형 면적($\frac{N}{2}r^2\sin(2\pi/N)$, $\frac{N}{2}ab\sin(2\pi/N)$, $w \cdot h$), `geometry_ref` JSON 원형상 이력 검증
  3. 14종 잘못된 치수/세그먼트 입력에 대한 `ValueError` 검증
  4. 다각화 타원 절리의 `reconstruct()` 정상 2블록 분할 통과, `embed_fractures()`의 P3-01 경계(`UNSUPPORTED`) 및 직접 `EllipseRegion` / 비활성 capability 차단 확인
- **실행 결과**:
  - `pytest tests/unit/test_p3_01_shapes_and_capabilities.py -v`: **17 passed in 0.31s**
  - `pytest -q` (전체 스위트): **217 passed in 67.42s** (`SKIPPED` 0건, 기존 P0/P1/P2 200건 회귀 없음)
  - `python -m compileall -q src tests`: **exit code 0**
