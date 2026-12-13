# 검증용 무한/유한 오라클 & 선택적 `OCP/CadQuery` 터널 불리언 통합 계획

- **작성일**: 2026-12-13
- **목적**:
  1. 독립 검증용 프로세스(**무한 평면 BSP 분할 + 유한 절리 기반 셀 병합 오라클**)를 구축하여 메인 엔진의 블록 분할 맹점(과분할·미분할·체적 오차)을 추적·교정한다.
  2. `dlo-cq` 환경에 이미 포함된 **`OCP 7.9.3.1` / `CadQuery 2.8.0`** 을 선택적 3D 불리언·터널 굴착 백엔드/어댑터로 도입해 38각형 오목 터널 × 임의 다면체 블록 차집합 및 `build_order: "tunnel_then_joints"`를 강건하게 지원한다.
- **원칙**:
  - 기존 순수 Python `PythonGeometryBackend`와 P0~P4 + S1~S4 테스트(260건+)는 회귀 100% 통과를 유지한다.
  - `OCP`/`CadQuery`는 선택적(optional) 백엔드/어댑터로 분리해 핵심 `rockblocks` 기본 임포트가 무거운 의존성에 묶이지 않도록 한다.
- **역할 분담**:
  - **O1 (검증 오라클 및 등가성 테스트)**: **안티그래비티**가 독립 검증용 오라클 유틸리티와 무한/대형 유한 등가성 테스트를 구축하거나, **코파일럿**이 오라클 유틸리티를 구현하고 안티그래비티가 교차 검증 테스트를 작성한다. *(아래 단계별 지시 기준: 코파일럿 구현 + Handoff / 안티그래비티 독립 검증 + Audit_Report)*

---

## 현재 진행 상태 (2026-12-13 17:22 +0900)

- **O1**: 외부 감사 및 독립 검증 PASS (`9 passed`). 상세 결과는 [O1_Audit_Report.md](./O1_Audit_Report.md).
- **O2**: 외부 감사 및 독립 검증 PASS (`2 passed`, `TopoDS.Face` 1줄 직접 보완). 상세 결과는 [O2_Audit_Report.md](./O2_Audit_Report.md).
- **O3**: 착수 가능 (`tundemo_204` 종단 검증 및 오라클 교차 검증)

---

## O1 — 독립 검증용 무한 분할 + 유한 절리 셀 병합 오라클 & 등가성 기준

- **목표**: 5~20개 절리 규모에서 메인 엔진과 독립적인 수학적 정답(블록 수, 개별/총 체적, 연결 성분)을 산출하는 검증용 오라클 모듈 구축.
- **구현 대상 (`코파일럿`)**:
  - `src/rockblocks/verification/reference_oracle.py` (또는 전용 검증 오라클 모듈 — 기존 `P0` `system_checks.py` 불변):
    - 암반 `SourceSolid`(볼록 도메인)와 절리 평면 목록을 받아 **무한 평면 BSP 분할**로 볼록 다면체 셀들을 생성.
    - 인접 셀 $A, B$ 사이의 공유면 $F_{AB}$가 **원본 유한 절리 영역(단일 또는 공면 합집합)에 100% 덮이면 분리 벽으로 유지**하고, 유한 절리 바깥으로 암반이 이어진 부분이 있으면 **Union-Find로 $A$와 $B$를 병합**.
    - (선택) 터널/굴착 솔리드가 주어진 경우 터널 내부 셀을 제외한 잔존 암반 셀만 병합 대상으로 유지.
    - 반환값: 기대 블록 수, 정렬된 블록 체적 목록, 총 체적, 병합된 셀 그룹 정보.
- **독립 검증 (`안티그래비티`)**:
  - `tests/system_verification/test_o1_infinite_finite_oracle.py`:
    1. **무한 절리 = 대형 유한 절리(`radius ≫ 도메인`) 등가성**: 다중 직교/경사 절리에서 무한 평면 분할 결과와 `radius=50 m` 유한 절리 `reconstruct` 결과의 블록 수·개별 체적 일치 확인.
    2. **유한(부분 관통·미관통) 절리 오라클 교차 검증**: `T01`, `T02`, `T03`, 다중 경사 절리에서 오라클 기대 블록 수·체적과 메인 엔진 결과 일치 확인(불일치 시 메인 엔진 맹점 리포트).

---

## O2 — `OCP / CadQuery` 기반 선택적 3D 불리언·터널 굴착 어댑터 (`OcctBackend` / `occt_carving`)

- **O2 상태 (2026-12-13)**: 지연 임포트 OCP/CadQuery 어댑터, `OcctGeometryBackend`, `carve_with_occt`, 굴착/공동 솔리드 변환 및 `BRepAlgoAPI_Cut` 검증을 구현했다. 독립 O2 테스트는 별도 진행.
- **목표**: `OCP` (`BRepAlgoAPI_Cut`, `BRepAlgoAPI_Splitter`, `BRepCheck_Analyzer`)를 선택적 어댑터로 연결하여 임의 다면체 블록 × 38각형 오목 터널 차집합 및 `build_order: "tunnel_then_joints"`를 지원한다.
- **구현 대상 (`코파일럿`)**:
  - `src/rockblocks/geometry/backend/occt_carving.py` (또는 `occt_backend.py`):
    - `OCP`는 지연 임포트(lazy import)로 분리해 미설치 환경에서도 기존 모듈 임포트 및 `PythonGeometryBackend`가 깨지지 않게 유지.
    - `CandidateBlockSystem` ↔ `TopoDS_Solid` 양방향 변환(평면 다각형 면 + `inner_loops` + `cavity_shell_ids` 지원).
    - `carve_with_occt(...)`: 임의의 다면체 블록(볼록/오목/다면체)에서 임의의 굴착 솔리드(38각형 오목 터널 등)를 `BRepAlgoAPI_Cut`으로 차집합하고, 연결 성분(`TopExp_Explorer` on `TopAbs_SOLID`)별로 분리해 `EXCAVATION_FREE_FACE`와 기존 `JOINT_INTERFACE` / `ORIGINAL_EXTERIOR` 면 출처를 정확히 보존한 `ExcavationCandidateResult` 반환.
    - `RunConfig` / `Capabilities` 또는 `excavate` 경로에서 선택적으로 `occt` 백엔드(또는 fallback/opt-in 옵션)를 호출할 수 있게 연결.
    - `ModelInputBundle` / `paper_pipeline.py`에서 `build_order: "tunnel_then_joints"` 지원(터널 먼저 굴착 후 절리 분할 또는 등가 순서 처리).
- **독립 검증 (`안티그래비티`)**:
  - `tests/system_verification/excavation/test_o2_occt_tunnel_carving.py`:
    1. 절리 분할된 다면체(비-직육면체) 블록 여러 개를 **38각형 오목 말굽형 터널**로 동시에 관통 굴착(`BRepAlgoAPI_Cut`) → `validate()` 통과 및 체적 보존 확인.
    2. 다단계 순차 굴착(`step_1` + `step_2`) + `EXCAVATION_FREE_FACE`와 `JOINT_INTERFACE` 출처 분리 확인.
    3. `OCP` 미설치 시뮬레이션 시 안전하게 실패/폴백 확인.

---

## O3 — `example_hdcloudjnt_tundemo_204.json` 종단 검증 & 메인 엔진 맹점 교정 마감

- **목표**: `O1` 오라클과 `O2` `OCP` 터널 굴착을 결합해 실전 `tundemo_204` (유한 절리 + 38각형 터널 및 대형 유한 절리 `radius=50 m` 대조군)를 종단 통과시키고, 발견된 메인 엔진 맹점을 교정한다.
- **필수 검증 (`안티그래비티`)**:
  1. `test_regression_example_tundemo_204_full_26_joints_and_tunnel` (`clipping.py` `UNCERTAIN` 해소 포함) PASS.
  2. 대형 유한 절리(`radius=50 m`, 무한 절리 등가 대조군) + 38각형 터널 실행 시 블록 분할·체적 보존 및 `O1` 오라클 교차 검증 PASS.
  3. 전체 스위트 `pytest -q tests` 100% PASS (`SKIPPED` 0건) 및 CLI + **Qt 3D 뷰어** 실물 확인.
