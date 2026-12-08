# P2-01 Copilot 테스트 핸드오프

- 작성 시각: 2026-12-08
- 단계: **P2-01** 오목 다각형(`concave_polygons`) & 구멍 있는 면(`faces_with_holes`)
- 역할: Gemini는 구현 소스(`src/rockblocks/...`)만 완료했다. Copilot이 독립적으로 단위/시스템 테스트(`tests/...`)를 작성·실행하고 결함 리포트를 제출한다.

---

## 변경 파일

- `src/rockblocks/geometry/_triangulation.py`
  - `triangulate_polygon_2d`, `_triangulate_polygon_3d`: P1 `fractions.Fraction` 기반 `ccw_hybrid` / `ccw_exact`로 ear convexity 및 triangle-inclusion 판정 보강.
  - `triangulate_polygon_with_holes_2d`, `_bridge_holes_2d`: 오른쪽 최외곽 정점 우선 ray-cast + reflex-vertex 가시성 체크 + `segment_intersect_exact` 기반 구멍-외곽 브리지(bridge) 연결 후 ear clipping 지원.
  - `_triangulate_polygon_3d(..., hole_coords_list=...)`: 3D 평면 투영 후 3D 원본 정점 기반 구멍 포함 삼각분할 지원.
- `src/rockblocks/verification/input_checks.py`
  - `concave_polygons=True`일 때 절리(`SourceJoint`)의 오목 다각형 허용; `SourceSolid` 경계면은 볼록 유지(오목/구멍 경계면 `UNSUPPORTED_GEOMETRY`).
  - `faces_with_holes=True`일 때 `hole_loops_uv`의 유한성·퇴화·자기교차·외곽 엄격 포함·구멍 간 비중첩·변 공유 금지(`FAILED`)·단일 점 접촉(`nonmanifold_contacts` 연계) 검증.
- `src/rockblocks/normalization/service.py`
  - `faces_with_holes=True`일 때 `hole_loops_uv` 단위 스케일·유효성 검사 및 CW 정규화(외곽 CCW / 구멍 CW) 후 보존.
- `src/rockblocks/geometry/backend/registry.py` & `src/rockblocks/geometry/backend/python_backend.py`
  - `PythonGeometryBackend`에 `concave_polygons`, `faces_with_holes` capability 전달 연결.
  - `intersect_surface_pair`: 오목/구멍 면 교차 시 삼각분할 기반 다중 1D 구간 클리핑 + 구간 합집합(`_clip_line_to_polygon_with_holes_2d`)으로 다중 `IntersectionTrace` / `PointContact` 생성.
  - `point_in_surface`: 구멍 루프 경계(`0`) 및 구멍 내부(`-1`) 판정 + 3구간 잔차 가드 유지.
  - `measure_shell`, `point_in_block`: `face.inner_loops`를 `_triangulate_polygon_3d(..., hole_coords_list=...)`로 처리.
- `src/rockblocks/reconstruction/face_tracing.py`
  - `faces_with_holes=True`일 때 음면적(CW) 내부 닫힌 루프를 포함 관계로 판정해 `FacePatch.inner_loops`에 배정 및 면적 보존 검사 반영.
- `src/rockblocks/verification/geometry_checks.py` & `src/rockblocks/verification/topology_checks.py`
  - `face.inner_loops` 허용 시 루프 체이닝·공면성 검증 추가.

---

## 유지해야 할 계약

1. **P0/P1 회귀 불변**: `concave_polygons=False`, `faces_with_holes=False`일 때 오목 절리 및 `hole_loops_uv`/`inner_loops`는 기존대로 `UNSUPPORTED`로 차단된다.
2. **초기 암반 외피 볼록 유지 (`Q1-C`)**: `SourceSolid` 경계면은 `concave_polygons=True`에서도 볼록만 허용된다.
3. **구멍 유효성 (`Q2-A/B`)**: 외곽 CCW / 구멍 CW, 구멍은 외곽 내부 엄격 포함, 구멍 간 비중첩, 변 공유 시 `FAILED`.
4. **오목/구멍 비평행 교차**: U자/L자 오목 절리 또는 구멍 뚫린 절리가 다른 평면과 만날 때 다중 교차선분(`traces`)이 정확히 분리 생성되어야 한다.

---

## Copilot 독립 검증 우선순위

1. **오목 다각형 (`concave_polygons=True`)**:
   - L자/U자 오목 절리 삼각분할, `point_in_surface`(오목 만입부 `-1`, 내부 `+1`, 경계 `0`, 잔차 대역 `UNCERTAIN`).
   - U자 오목 절리와 직교 평면 교차 시 **2개의 분리된 `IntersectionTrace`** 생성 및 전체 `reconstruct()` 파이프라인 통과 여부.
   - 오목 `SourceSolid` 경계면 입력 시 `concave_polygons=True`에서도 차단되는지 확인.
2. **구멍 있는 면 (`faces_with_holes=True`)**:
   - 사각형 내부 사각 구멍 / 다중 구멍 삼각분할 면적 보존(`outer_area - sum(hole_areas)`).
   - `point_in_surface`: 구멍 내부 `-1`, 구멍 변 `0`, 면 내부 `+1`.
   - 구멍을 관통하는 절단 평면 교차 시 2개의 분리된 교차선분 생성 및 `FaceTracer` `inner_loops` 배정.
   - 부정 테스트: 구멍이 외곽 밖으로 나가거나, 변을 공유하거나, 두 구멍이 겹칠 때 `FAILED` 반환 여부.
3. **Stage B & P0/P1 회귀**:
   - `concave_polygons=False` / `faces_with_holes=False`일 때 `UNSUPPORTED` 차단 유지.
   - 기존 181건 테스트 전수 PASS 유지.
