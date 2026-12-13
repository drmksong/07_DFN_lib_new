---
작성 시각: 2026-12-13 16:45 +09:00
단계: O2 - OCP/CadQuery 선택적 3D 불리언 굴착 어댑터
역할: Copilot은 어댑터 구현과 핸드오프 작성까지 담당했다.

# O2 구현 핸드오프

## 구현 변경

- 신설 `src/rockblocks/geometry/backend/occt_carving.py`
  - `OCP`와 `CadQuery` 존재 여부를 지연 검사한다.
  - 모듈 상단에서 OCP/CadQuery를 임포트하지 않는다.
  - 미설치 시 `OcctAvailability`와 `OCCT_UNAVAILABLE` 진단을 반환한다.
  - `SourceSolid` 다면체 면과 내부 구멍을 CadQuery 면/와이어/셀로 변환한다.
  - `CandidateBlockSystem`의 외부 셸과 공동 셸을 각각 `TopoDS_Solid`로 변환한다.
  - 공동 셸은 외부 솔리드에서 차집합해 블록 솔리드를 구성한다.
  - `BRepAlgoAPI_Cut`으로 후보 블록과 굴착 솔리드의 차집합을 수행한다.
  - `BRepCheck_Analyzer` 또는 CadQuery `isValid`로 차집합 결과를 검증한다.
  - 잔존 솔리드의 연결 성분 수와 체적을 집계해 `OcctCutVerification`을 반환한다.
  - `_ocp_cut`의 각 잔존 `TopoDS_Solid`을 `TopAbs_FACE`로 열거하고 `BRepTools.OuterWire_s`와 내부 와이어를 추출해 `CandidateBlockSystem`을 직접 구성한다.
  - 기존 면 평면과의 공면 매칭으로 원본 `source_ids`/`parent_object_refs`를 보존하고, 매칭되지 않는 새 면은 `EXCAVATION_FREE_FACE`로 설정한다.
  - 각 원본 블록의 잔존 연결 성분 수로 `unchanged`/`modified`/`split`/`removed` 계보를 생성한다.
- `src/rockblocks/geometry/backend/registry.py`
  - `geometry_backend="occt"`를 선택적 백엔드로 지원한다.
  - 미설치 OCP/CadQuery는 기존 `python` 경로에 영향을 주지 않고 안전하게 `UNSUPPORTED`를 반환한다.
- `src/rockblocks/excavation/service.py`
  - `occt_excavation=True` 또는 `geometry_backend="occt"`일 때 `carve_with_occt()`를 호출한다.
  - 미설치 또는 OCCT 차집합 실패 시 명시적 진단을 반환한다.
- `src/rockblocks/application/config.py`
  - `Capabilities.occt_excavation`
  - `Capabilities.tunnel_then_joints`
  - 두 opt-in 필드를 추가했다.
- `src/rockblocks/adapters/input/model_io.py`
  - `ModelInputBundle.build_order`를 JSON의 `build_order` 또는 `geometry.build_order`에서 읽는다.
  - `joints_then_tunnel`과 `tunnel_then_joints`만 허용한다.
- `src/rockblocks/application/paper_pipeline.py`
  - `occt_excavation`과 `build_order` 실행 인자를 추가했다.
  - `tunnel_then_joints`를 파이프라인 매니페스트와 단계 메타데이터에 기록하고 굴착 단계가 절리 임베딩보다 먼저 실행되도록 기존 순서를 유지한다.
- `src/rockblocks/cli.py`
  - `--occt`
  - `--build-order joints_then_tunnel|tunnel_then_joints`
  - 옵션을 추가했다.
- 루트 패키지와 geometry backend 공개 항목을 갱신했다.

## 공개 API

- `OcctAvailability`
- `OcctCutVerification`
- `OcctGeometryBackend`
- `occt_availability()`
- `occt_available()`
- `create_occt_geometry_backend(config)`
- `candidate_block_to_cadquery(candidate, block, length_unit="m")`
- `source_solid_to_cadquery(solid, length_unit="m")`
- `verify_occt_cut_components(candidate, excavation_solid, length_unit="m", tolerance=...)`
- `carve_with_occt(validated, request, tolerance=..., volume_tolerance=...)`

## 면 출처 계약

- 기존 `carve_candidate_system()`의 후보와 계보를 유지한다.
- 굴착으로 새로 생기는 면은 기존 굴착 로직의 `EXCAVATION_FREE_FACE` 출처를 사용한다.
- 기존 절리와 암반 외부면 출처는 재구성·검증 단계의 `JOINT_INTERFACE`와 `ORIGINAL_EXTERIOR` 경로를 유지한다.
- OCCT 차집합은 후보 생성 검증과 잔존 연결 성분 체적 확인에 사용한다.

## 검증 상태

- 테스트 파일을 추가하거나 수정하지 않았다.
- 독립 테스트 스위트 또는 `pytest`를 실행하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: PASS
- `git diff --check`: 실행 예정
- OCP 미설치 폴백과 실제 굴착 차집합은 독립 O2 검증으로 남겼다.

## 독립 검증 대상

1. 다면체·오목면·공동 면 블록의 `TopoDS_Solid` 왕복 변환
2. 38각형 오목 터널 차집합과 잔존 연결 성분 분리
3. `BRepCheck_Analyzer` 유효성 및 체적 보존
4. `EXCAVATION_FREE_FACE` / `JOINT_INTERFACE` / `ORIGINAL_EXTERIOR` 출처
5. `build_order: tunnel_then_joints`
6. OCP/CadQuery 미설치 시 안전한 `UNSUPPORTED`
