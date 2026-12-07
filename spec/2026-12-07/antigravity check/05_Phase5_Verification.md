# Phase 5 (P0-05: 운영 검증기 및 승인 게이트) 코드 및 테스트 적정성 감사 보고서

- **대상 저장소**: `07_DFN_lib_new`
- **기준 문서**: `spec/03_DesignSpec.md` (§4.3, §4.5, §19~§25, §31, §33.1, §36.3, §37.1), `spec/04_Test_Verification.md` (§1.3~§1.4, §7.12 `UT-VER-001`~`UT-VER-009`), `spec/2026-12-06/WorkLog.md`
- **집계**: 총 **25건** (Critical **14** / High **8** / Medium **2** / Low **1**) — *(※ `P5-20`은 Phase 6 `P6-01`과 동일 결함 교차 참조)*

---

## 1. 검토 파일 목록

### 대상 소스 및 테스트 파일 (전수 검토)
| 구분 | 상대 경로 | 줄 수 |
|---|---|---:|
| 소스 | `src/rockblocks/verification/input_checks.py` | 157 |
| 소스 | `src/rockblocks/verification/geometry_checks.py` | 211 |
| 소스 | `src/rockblocks/verification/topology_checks.py` | 199 |
| 소스 | `src/rockblocks/verification/block_checks.py` | 210 |
| 소스 | `src/rockblocks/verification/system_checks.py` | 667 |
| 소스 | `src/rockblocks/verification/service.py` | 251 |
| 테스트 | `tests/unit/test_p0_verification.py` | 516 |
| **합계** | **7개 핵심 파일** | **2,211** |

### 교차 확인한 기준 스펙 및 연관 파일
- `spec/03_DesignSpec.md` (§4.3, §4.5, §19~§25, §31, §33.1, §36.3, §37.1)
- `spec/04_Test_Verification.md` (§1.3~§1.4, §7.12 `UT-VER-001`~`UT-VER-009`)
- `spec/2026-12-06/WorkLog.md` (P0-05 및 P0-07D 항목)
- 연관 교차 확인: `src/rockblocks/application/pipeline.py`, `src/rockblocks/observability/reporting.py`, `src/rockblocks/observability/artifacts.py`, `src/rockblocks/reconstruction/shell_grouping.py`, `src/rockblocks/geometry/backend/python_backend.py`, `src/rockblocks/domain/{verification,blocks,geometry,topology,working}.py`, `tests/unit/test_p0_geometry_backend.py`, `tests/unit/test_p0_common_contracts.py`

---

## 2. 발견 결함 목록

### [input_checks.py]

#### **P5-01** | 심각도: **Critical** | 주체: **둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)** | 위치: `src/rockblocks/verification/input_checks.py:102-151`, `tests/unit/test_p0_verification.py:185-219`
- **상세 내용 및 근거/반례**:
  - `03_DesignSpec.md §20.1 (L2591-2603)`이 규정한 P0 입력 검사 13개 항목 중 핵심 기하·위상 항목 6개가 미구현 상태이다:
    1. **최소 3개의 서로 다른 정점(#4)**: `L103`은 `loop.shape[0] < 3`, `L117-123`은 연속 중복 정점만 검사하므로 `[A, B, A, B]`(서로 다른 정점 2개, 영면적)이 `PASS`.
    2. **외곽 루프 자기교차(#6)**: 나비넥타이 다각형 `[[0,0],[1,1],[1,0],[0,1]]`이 `PASS`.
    3. **입력 암반 외피 폐합(#8)** & **외피 방향 일관성(#9)**: `L138-151`은 `if not source.solid.boundary_faces:`만 검사한다. 면이 1장뿐이거나 열린 상자여도 `PASS`.
    4. **암반 영역 볼록성(#10)** & **절리 다각형 볼록성(#11)**: 오목 다면체 암반과 L자형 오목 절리 다각형이 `PASS` (P0에서는 `INDETERMINATE` / `UNSUPPORTED_GEOMETRY`여야 함).
    5. **명확한 영면적·영체적(#13)**: 공선 삼각형 `[[0,0],[1,0],[2,0]]` 및 영체적 암반이 `PASS`.
  - **현장 입증 반례**: `tests/unit/test_p0_verification.py:185-214`의 `cube_source_model()` 자체가 `z=0` 평면 위에 동일한 정사각형 6장을 겹쳐 놓은 영체적·개방형 비정상 모델인데, `check_source_model(cube_source_model())`가 `CheckStatus.PASS`를 반환한다.
- **권장 수정 방향 및 담당**: `check_source_model()`에 2D 다각형 유효성(서로 다른 정점 수, 부호 면적, 2D 자기교차, 볼록성 판정) 및 3D 외피 폐합·방향 일관성·암반 볼록성·양의 체적 검사를 구현하고, 테스트 픽스처 수정 및 결함 주입 테스트 추가 → **담당: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)**

#### **P5-02** | 심각도: **Medium** | 주체: **소스** | 위치: `src/rockblocks/verification/input_checks.py:35-48, 85, 102-136`
- **상세 내용 및 근거/반례**:
  - `L35-48`: 중복 `SourceId` 검출 시 기하 자기교차 코드인 `code="INPUT_SELF_INTERSECTION"`(`L42`)을 잘못 사용한다.
  - `L85` vs `L103`: 좌표 범위 검사(`np.max(np.abs(global_points * unit_scale)) > 1.0e4`)가 비유한 값 검사(`L103`)보다 먼저 실행되어, `Inf`가 유입될 경우 `FAIL(INPUT_NONFINITE_COORDINATE)` 대신 `INDETERMINATE(UNCERTAIN_COORDINATE_RANGE)`로 오분류되며, `L103`도 `03 §4.3 L331`의 `INPUT_NONFINITE_COORDINATE` 대신 `INPUT_DEGENERATE_FACE`를 사용한다.
  - `L102`: `L66-79`에서 `hole_loops_uv`가 비어 있지 않으면 이미 즉시 반환하므로 `*region.hole_loops_uv`는 dead code다.
  - `L117-123`: 연속 정점 거리 검사가 `== 0.0` 완전 일치만 검사하여 `position_residual_m` 이하의 퇴화 모서리를 놓친다.
- **권장 수정 방향 및 담당**: 진단 코드를 의미에 맞게 분리(`INPUT_DUPLICATE_SOURCE_ID` 등 문서화 코드 및 `INPUT_NONFINITE_COORDINATE`), 비유한 검사를 좌표 상한 검사 이전으로 이동, `context.config.tolerances.position_residual_m` 기반 모서리 길이 판정 적용 → **담당: Copilot**

#### **P5-03** | 심각도: **High** | 주체: **소스 (스펙 불일치)** | 위치: `src/rockblocks/verification/input_checks.py:13-17`, `src/rockblocks/verification/service.py:108-137`, `src/rockblocks/application/pipeline.py:149, 327`
- **상세 내용 및 근거/반례**:
  - `input_checks.py:17`: `del context`로 `RunContext`(공차, `requested_capabilities`, 취소 토큰)를 전혀 사용하지 않으며 시그니처도 `context: RunContext | None = None`으로 스펙(`03 §20.1 L2584`)과 다르다.
  - `service.py:108-137`: `03 §19.2 L2549`의 첫 번째 필수 검사 ID인 `"input.source_model"`이 `known_check_ids`에는 있으나 `callbacks`에 없어, 프로파일에 `"input.source_model"`이 포함되면 무조건 `CheckStatus.NOT_RUN`(`INCOMPLETE_VERIFICATION`)을 반환하여 **14개 전체 P0 프로파일로는 승인이 불가능**하다.
  - `pipeline.py:149, 327`: 파이프라인 A단계에서 `check_source_model`을 실행하지만 그 `CheckResult`를 `VerificationService.verify()`나 `VerificationReport`에 전달·병합하지 않는다.
- **권장 수정 방향 및 담당**: `VerificationService.verify()`가 선행 `input.source_model` 결과(또는 `source` 입력)를 수용해 보고서에 통합할 수 있도록 계약을 정비하고, 파이프라인과 14개 필수 체크 프로파일 테스트를 연동 → **담당: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)**

---

### [geometry_checks.py]

#### **P5-04** | 심각도: **Critical** | 주체: **소스** | 위치: `src/rockblocks/verification/geometry_checks.py:14-83`
- **상세 내용 및 근거/반례**:
  - `check_geometric_incidence()`는 `backend`(`L21: del backend`)와 `working.surfaces`를 전혀 사용하지 않으며, 실제로는 `revision` 비교, 네트워크 edge 정점 존재/길이, face의 `len(edge_ids) < 3`만 검사한다.
  - `03 §21.1 (L2646-2655)` 요구 항목 대부분이 누락되었다:
    1. **면 루프 모서리 존재 및 연쇄 미검사**: `face.outer_loop.edge_ids = (999, 998, 997)`(미존재 EdgeId) 또는 `e[i].end_vertex_id != e[i+1].start_vertex_id`(끊어진/역방향 루프)가 `PASS`.
    2. **정점-지지평면 부합 잔차 미검사**: 큐브 정점 하나를 지지 평면 밖으로 `+100 m` 이동해도 모서리 길이만 `> tolerance`이면 `PASS`.
    3. **면 공면성 및 유한 절리 범위 포함성 미검사**: 비틀린(non-planar) 사각형 면이나 원래 `CuttingSurface` 다각형 영역을 크게 벗어난 면 패치가 `PASS`.
    4. `support_surface_ids` 유효성, `face.inner_loops`, `arrangement`/`network`/`vertices` 내부 `model_revision` 불일치 미검사.
- **권장 수정 방향 및 담당**: 루프 모서리 참조 및 폐합 연쇄 검증, `working.surfaces` 지지 평면 대비 정점 잔차 계산 및 진단 기록, 면 공면성 및 `backend.point_in_surface()`를 이용한 유한 면 영역 포함성 검사 구현 → **담당: Copilot**

#### **P5-05** | 심각도: **Critical** | 주체: **소스** | 위치: `src/rockblocks/verification/geometry_checks.py:103-159, 186-211`
- **상세 내용 및 근거/반례**:
  - **공유 정점 면 쌍 전면 스킵 (`L138-139`)**: `if vertices_by_face[first_id] & vertices_by_face[second_id]: continue`로 정점을 1개라도 공유하는 모든 면 쌍의 교차 검사를 생략한다.
    - **반례 1**: 모든 사면체는 임의의 두 면이 2개 정점을 공유하므로 삼각형 교차 검사가 **0쌍** 실행된다.
    - **반례 2**: 공통 꼭짓점 `v0`에서 만나는 접힌 피라미드(자기교차 셸) 또는 정육면체의 한 면을 인접 면을 관통하도록 접은 경우, 정점을 공유하므로 검사를 건너뛰어 `PASS` 반환.
  - **공면/평행 삼각형 전면 스킵 (`L202`)**: `if abs(denominator) <= 1e-12: continue`로 동일 평면 위에서 겹치거나 교차하는 삼각형을 모두 건너뛴다(`03 §21.1 L2677` "허용되지 않은 면적 중첩" 위반).
  - **단일 면 자기교차 미검사 (`L105-118`)**: 동일 `EdgeId` 반복만 검사하며, `(e, reverse(e))` 왕복 사용이나 서로 다른 모서리로 이루어진 나비넥타이형 자기교차 루프(`03 §21.1 L2676`)를 검출하지 못한다.
- **권장 수정 방향 및 담당**: (1) 단일 면 2D 루프 자기교차 및 역모서리 중복 검사 추가, (2) 공유 정점/공유 모서리 면 쌍에 대해 공유 경계를 제외한 내부 관통·중첩 검사 구현, (3) 공면 삼각형 2D 겹침/교차 판정 추가, (4) 블록 셸 단위로 검사 범위 명확화 → **담당: Copilot**

#### **P5-06** | 심각도: **High** | 주체: **소스** | 위치: `src/rockblocks/verification/geometry_checks.py:92, 122-131, 176-183, 190-206`
- **상세 내용 및 근거/반례**:
  - `L92`: `del context, backend`로 설정 공차(`position_residual_m`, `angle_rad`)와 취소 토큰을 무시한다.
  - `L190-191, L201-202`: 정규화하지 않은 외적 법선 `first_normal`, `second_normal`으로 `denominator = dot(end - start, normal)`을 계산하고 하드코딩된 `1e-12`와 비교한다. `denominator`의 차원이 $L^3$이므로, **반례**: 한 변이 $L = 10^{-4}\,\text{m}$인 유효 소형 블록에서는 수직 관통 삼각형도 $|denominator| \approx 10^{-12}$가 되어 교차를 놓치고 `PASS`한다. 마찬가지로 `L178-182`의 `-1e-12`도 $L^2$ 차원 값과 비교되어 스케일에 취약하다.
  - `L122-125`: `edge is None`일 때 오류 대신 무음 `continue`하여 깨진 면이 빈 삼각형으로 `PASS`하며, `vertices[edge.start_vertex_id]`는 정점 누락 시 `CheckResult(FAIL)` 대신 미처리 `KeyError` 예외를 던진다(`03 §3.6` 위반).
  - `L128-131`: 루프 연쇄 검증 없이 단순 팬 삼각화(`polygon[0]`)를 수행하므로 오목 면이나 비연쇄 루프에서 잘못된 삼각형이 생성된다.
- **권장 수정 방향 및 담당**: `context.config.tolerances` 기반의 무차원·정규화 법선 공차 판정 적용, 누락 모서리/정점 시 `CheckStatus.FAIL(INVALID_EDGE_INCIDENCE)` 반환, 비볼록/지원 외 면 형상은 귀절단 삼각화 또는 `INDETERMINATE` 반환 → **담당: Copilot**

---

### [topology_checks.py]

#### **P5-07** | 심각도: **High** | 주체: **소스** | 위치: `src/rockblocks/verification/topology_checks.py:10-39`
- **상세 내용 및 근거/반례**:
  - `03 §22.1 (L2711-2717)`은 `e의 시작점과 끝점은 다르다`를 명시하지만 `check_edge_reversals()`는 이를 검사하지 않는다.
  - **반례 1 (자기 루프 + 자기 역방향)**: `DirectedEdge(edge_id=1, start_vertex_id=0, end_vertex_id=0, reverse_edge_id=1)` → `L17-20` 조건을 모두 통과하여 `PASS`.
  - **반례 2 (중복 `edge_id`)**: `L13`의 딕셔너리 컴프리헨션이 중복 `edge_id`를 무음 덮어쓰기하므로 `[e1, e1, e2]`(동일 `edge_id` 중복)가 `PASS`.
- **권장 수정 방향 및 담당**: `edge.start_vertex_id == edge.end_vertex_id`, `edge.edge_id == edge.reverse_edge_id`, `len(edge_by_id) != len(network.edges)` 검사 추가 → **담당: Copilot**

#### **P5-08** | 심각도: **Critical** | 주체: **소스** | 위치: `src/rockblocks/verification/topology_checks.py:53-102`
- **상세 내용 및 근거/반례**:
  - **누락 모서리 무음 `continue` (`L73-75`)**: `edge = edge_by_id.get(edge_id); if edge is None: continue`로 알 수 없는 `EdgeId`를 조용히 무시한다. 모든 모서리가 깨진 면들로 이루어진 셸이 `uses == {}`로 `PASS`.
  - **빈 셸 `PASS` (`L82-84`)**: `Shell(shell_id=1, face_uses=())`일 때 `uses == {}`, `balances == {}`이므로 `any(...)`가 `False`가 되어 `PASS` 반환 (`system.shells == ()`도 `PASS`).
  - **동일 면 양방향 중복 사용(팬케이크 셸) `PASS`**: `face_uses = (FaceUse(1, face_id=0, +1), FaceUse(2, face_id=0, -1))`로 이루어진 영체적 2면 팬케이크 셸은 모든 기본 모서리가 2회·합 0으로 상쇄되어 `PASS`.
  - `L76-79`: `check_edge_reversals`를 선행 검증하지 않아 비대칭 `reverse_edge_id` 입력 시 `base_id` 집계가 왜곡되며, `face.inner_loops` 및 `len(face.outer_loop.edge_ids) < 3`도 검사하지 않는다.
- **권장 수정 방향 및 담당**: 빈 셸/누락 모서리/선행 `edge_reversals` 실패/셸 내 동일 `face_id` 중복 사용/2개 이하 모서리 루프를 모두 `FAIL`로 차단 → **담당: Copilot**

#### **P5-09** | 심각도: **Critical** | 주체: **소스** | 위치: `src/rockblocks/verification/topology_checks.py:124-199`
- **상세 내용 및 근거/반례**:
  - **연결성(단일 순환) 검사 누락 (`L181`)**: `method` 문자열(`L198`)은 `"single connected 2-regular face-link cycle at shell vertices"`라 주장하지만, 실제 코드는 `any(len(neighbours) != 2 ...)`만 검사하고 **그래프 연결성(BFS/DFS)을 전혀 검사하지 않는다**.
    - **반례 (핀치 정점 / Pinch Vertex)**: 두 사면체(또는 두 정육면체)가 꼭짓점 `v0` 하나만 공유하는 단일 비다양체 셸을 구성하면, `v0`의 face-link 그래프는 **서로소인 2개의 3-순환($C_3 \sqcup C_3$)**이 된다. 모든 노드의 차수가 2이므로 `check_shell_closure`와 `check_vertex_neighborhoods` **모두 `PASS`**한다 (`03 §22.1 L2769` 직접 위반).
  - **잘못된 공유 모서리 판정 (`L160-178`)**: 두 면 `first_index`, `second_index`가 `vertex_id`에 **입사하는 모서리**를 공유하는지 보지 않고, 두 면의 **임의의 모서리**가 겹치는지(`first_pairs & second_pairs`) 검사한다.
    - **반례**: `vertex_id`에 닿는 두 면이 `vertex_id`를 포함하지 않는 먼 모서리 `(a, b)`를 공유하는 경우, `vertex_id` 주변 링크에 가짜 간선이 추가된다. 또한 두 면이 `vertex_id`에서 2개 모서리를 공유해도 `set`에 병합되어 차수 이상이 은폐된다.
  - **빈 셸 `PASS` 및 `KeyError` 잠재 결함**: `shell.face_uses == ()`이면 `incident == {}`로 `PASS`하며, `L163-164, L172-173`의 `edge_by_id[edge_id]`는 모서리 누락 시 `KeyError`를 발생시킨다.
- **권장 수정 방향 및 담당**: (1) `vertex_id`에 실제 입사한 모서리 `(vertex_id, other_v)` 기준으로 인접 다중간선(차수) 구성, (2) 각 정점 링크 그래프의 2-정규성 + BFS/DFS 단일 연결 성분 검증, (3) 빈 셸 및 누락 모서리 차단 → **담당: Copilot**

---

### [block_checks.py]

#### **P5-10** | 심각도: **High** | 주체: **소스** | 위치: `src/rockblocks/verification/block_checks.py:3, 15-65`
- **상세 내용 및 근거/반례**:
  - `L40-46`: `backend.measure_shell()`이 명백한 구조 결함으로 `OperationStatus.FAILED`를 반환해도(`python_backend.py:939-1043`) 이를 `CheckStatus.INDETERMINATE`로 하향 변환한다.
  - `L47-60`: `measure.value.value <= 0.0` 또는 `not np.isfinite(...)`인 명백한 무효/영체적 블록도 `FAIL`이 아닌 `INDETERMINATE`로 반환한다. (참고: `python_backend.py:1059`가 `abs(volume)`을 반환하므로 음수 부호 체적도 여기서 양수로 통과됨.)
  - `block.cavity_shell_ids`를 전혀 확인하지 않아 공동 셸을 가진 P2 범위 블록을 차감 없이 `PASS` 처리한다(`03 §23.1 L2793`).
  - `L3`: 미사용 `from collections import defaultdict` import 존재.
- **권장 수정 방향 및 담당**: `measure.status == FAILED` 및 `volume <= 0` / 비유한 체적은 `FAIL`로, `0 < volume <= degenerate_volume_m3` 및 백엔드 `UNCERTAIN`은 `INDETERMINATE`로 분리하고, 비어 있지 않은 `cavity_shell_ids`는 P0에서 `INDETERMINATE(UNSUPPORTED_MULTIPLE_SHELLS)` 처리 → **담당: Copilot**

#### **P5-11** | 심각도: **Critical** | 주체: **소스** | 위치: `src/rockblocks/verification/block_checks.py:68-154`
- **상세 내용 및 근거/반례**:
  - **`03 §23.1 (L2832)` 명시적 금지 위반**: 스펙은 *"닫힌 경계, 정상적인 정점·모서리 주변 구조, 자기교차 부재, 유효한 내부·외부 분리, 내부 영역 안정 판정 — 해당 전제나 판정 방법이 구현되지 않았으면 단순 면 그래프 연결만 확인하고 PASS를 반환하지 않는다"*고 못 박고 있으나, 현재 구현은 `context`와 `backend`를 무시(`L74`)하고 단순 면 그래프 DFS만 수행한 뒤 `PASS`를 반환한다.
  - **정점 공유 기반 연결 판정 오류 (`L134`)**: 모서리 공유가 아닌 `current_vertices & face_to_vertex_ids.get(other, set())`(**정점 공유**)로 인접성을 정의한다.
    - **반례**: 단일 꼭짓점 하나만 공유하는 두 개의 분리된 정육면체/사면체(핀치 정점, 체적 내부는 2개로 분리됨)가 `check_block_connectedness`에서 `PASS`하며, **P5-09**와 결합하면 `check_vertex_neighborhoods`까지 함께 `PASS`한다.
  - `block.cavity_shell_ids` 미검사, 미존재 `face_id` 1개만 있는 셸이 `PASS`하는 경계 결함 존재.
- **권장 수정 방향 및 담당**: 모서리 공유 기반 면 그래프 연결성으로 수정하고, 스펙이 요구하는 5개 전제(폐합, 정점·모서리 다양체성, 자기교차 부재, `backend` 기반 내부점 검증, 단일 셸 확인)를 선행 확인하며 전제 미충족 시 `FAIL` 또는 `INDETERMINATE` 반환 → **담당: Copilot**

#### **P5-12** | 심각도: **Critical** | 주체: **소스** | 위치: `src/rockblocks/verification/block_checks.py:157-210`
- **상세 내용 및 근거/반례**:
  - **아키텍처 계층·독립성 위반 (`L163, L190-191`)**: `from rockblocks.reconstruction.shell_grouping import ShellGrouper`를 import하여 검출기의 비공개 메서드 `grouper._signed_volume(...)`를 직접 호출한다. 이는 `03 §36.3 (L4088)`(*"verification은 검출기의 비공개 builder import 금지"*) 및 `04 §1.3` 검증기 독립성 원칙 위반이다.
  - **`shell is None` 무음 `continue` (`L171-173`)**: 블록이 존재하지 않는 `outer_shell_id`를 참조하면 조용히 건너뛰고 `PASS`를 반환한다.
  - **단일 반전 면 및 열린 셸 미검출 (`L191-192`)**: `03 §23.1 (L2850, L2855)`은 인접 면 모서리 반대 방향 및 자기교차 부재를 요구하지만, 코드는 총 부호 체적 `signed_volume <= 0.0`만 확인한다.
    - **반례 (`UT-VER-002` / `UT-VER-001`)**: 단위 정육면체 `[0,1]^3`에서 기준점 `v_ref = (0,0,0)`일 때 `x=1`, `y=1`, `z=1` 면이 각각 $+1/3$씩 기여한다. 윗면(`z=1`) **하나만 반전**시키면 총 부호 체적이 $1/3 + 1/3 - 1/3 = +1/3 > 0$, 윗면을 **제거**하면 $+2/3 > 0$이므로 `check_shell_orientation()`이 **`PASS`**를 반환한다!
  - `block.cavity_shell_ids` 미검사 및 `context` 미사용, 루프 내 `ShellGrouper` 불필요 반복 생성(`L190`).
- **권장 수정 방향 및 담당**: `ShellGrouper` import 제거 후 `verification` 내부 독립 부호 체적 계산 함수 구현, `shell is None`을 `FAIL`로 차단, 인접 면 반대 모서리 방향(셸 폐합/일관성) 및 비자기교차 전제와 공동 셸 방향 확인 추가 → **담당: Copilot**

---

### [system_checks.py]

#### **P5-13** | 심각도: **Critical** | 주체: **소스** | 위치: `src/rockblocks/verification/system_checks.py:272-348`
- **상세 내용 및 근거/반례**:
  - `03 §24.2 (L2998-3049)`는 (1) 지지 평면으로 볼록 셀 임시 분할 → (2) 인접 셀 공통 면 구성 → (3) **실제 유한 절리 덮임 여부로 통과 가능성 판정 및 셀 병합** → (4) 병합된 기준 영역과 후보 블록의 **1:1 공간 대응**(하나의 후보가 서로 다른 기준 영역을 잘못 합치지 않음 포함)을 요구한다.
  - 현재 `_build_reference_cells()`는 유한 절리를 무한 평면으로만 자르고 공통 면·유한 절리 통과 가능성·셀 병합·1:1 대응을 **전혀 구현하지 않았다**.
  - **반례 (관통 절리 미분할 블록이 전체 검증 PASS)**: 단위 정육면체 `[0,1]^3`을 완전 관통 절리 `x = 0.5`로 절단해야 하는데, 결함 있는 검출기가 절리를 무시하고 미분할 단일 블록 `[0,1]^3` 1개만 출력한 경우:
    - `_build_reference_cells`는 2개 셀(중심 `(0.25,0.5,0.5)`, `(0.75,0.5,0.5)`) 생성 → 두 중심점 모두 단일 블록 내부(`containing_blocks == 1`) → `check_coverage` **PASS**, `check_volume_balance` **PASS**, `check_interior_overlaps` **PASS**, `check_duplicate_blocks` **PASS**.
  - `03 §24.2 (L3049)` (*"이 연산을 올바르게 구현하지 못한 상태에서는 대체 샘플링만 수행하고 완전 검증으로 표시하지 않는다"*) 직접 위반.
- **권장 수정 방향 및 담당**: `03 §24.2`에 따라 (a) 인접 기준 셀 간 공통 면 polygon 구성, (b) 실제 유한 절리 polygon과의 2D 차집합/개구부 면적 판정으로 통과 가능한 인접 셀을 Union-Find 병합하여 기준 블록 영역 구성, (c) 기준 영역 ↔ 후보 블록 1:1 전단사(중복 귀속·과병합·누락 모두 검출) 검증 구현 → **담당: Copilot**

#### **P5-14** | 심각도: **Critical** | 주체: **소스** | 위치: `src/rockblocks/verification/system_checks.py:475-513`
- **상세 내용 및 근거/반례**:
  - `check_coverage()`는 `L495`에서 `any(container_count == 0 ...)`만 검사하며, `working` 기준 셀의 **단일 중심점**만 `point_in_block`으로 질의한다.
  - **반례 1 (`04 §7.12` 필수 사례 `UT-VER-006` 완전 실패!)**:
    - 암반 `[0,1]^3`(절리 없음), 후보 블록 `A = [0, 0.6]×[0,1]^2`, `B = [0.4, 0.8]×[0,1]^2` (누락 영역 `0.8 < x <= 1.0`, 중첩 영역 `0.4 <= x <= 0.6`).
    - `_build_reference_cells`는 셀 1개(중심 `(0.5, 0.5, 0.5)`) 생성 → `(0.5, 0.5, 0.5)`는 A·B 모두의 내부이므로 `container_count == 2` → `L495`의 `container_count == 0`이 `False` → **`check_coverage`가 `CheckStatus.PASS` 반환!**
  - **반례 2 (99.2% 누락 블록 `PASS`)**: 암반 `[0,1]^3`에 대해 중심부 작은 블록 `[0.4, 0.6]^3`(체적 0.008) 1개만 출력해도 중심 `(0.5,0.5,0.5)`가 내부이므로 `container_count == 1` → **`check_coverage`가 `PASS` 반환!** (`A=[0, 0.51]×[0,1]^2`로 49% 누락해도 `PASS`).
  - **반례 3 (원래 암반 외부 돌출 미검사, `03 §24.1 L2942` 위반)**: 후보 블록 `[-1, 2]^3`을 출력해도 중심 `(0.5,0.5,0.5)`가 내부이므로 **`check_coverage`가 `PASS` 반환!**
  - **반례 4 (`location.value == 0` 처리)**: 중심점이 블록 경계 위(`0`)에 놓일 때 `INDETERMINATE` 처리 없이 미포함(`0`)으로 취급한다(`L346`).
- **권장 수정 방향 및 담당**: (1) 기준 셀을 **후보 블록의 지지 평면들로도 추가 세분**하여 모든 세분 셀이 정확히 `container_count == 1`인지 검사(이로써 `UT-VER-005`, `UT-VER-006`, 부분 누락·중첩 모두 결정론적 검출), (2) 모든 후보 블록 정점이 원래 암반 반공간 내부(공차 이내)에 있는지 외부 돌출 검사 추가, (3) `container_count != 1`은 `FAIL`, 경계 모호성(`value == 0`)은 `INDETERMINATE` 처리 → **담당: Copilot**

#### **P5-15** | 심각도: **Critical** | 주체: **소스** | 위치: `src/rockblocks/verification/system_checks.py:401-472`
- **상세 내용 및 근거/반례**:
  - **단일 AABB 중점 표본 결함 (`L432-467`)**: 두 블록 AABB 교집합 상자의 정중앙 `center = (overlap_minimum + overlap_maximum) * 0.5` **단 1점**만 검사한다.
    - **반례 1 (두 볼록 사면체 중첩 미검출)**:
      - `Block A = conv{(0,0,0), (1,0,0), (0,1,0), (0,0,1)}` ($x+y+z \le 1$)
      - `Block B = conv{(0,0,0), (1,0,0), (0,1,0), (1,1,1)}`
      - 두 AABB 교집합은 `[0,1]^3`, 중점 `(0.5,0.5,0.5)`는 `Block A` 외부($0.5+0.5+0.5=1.5 > 1$) → `first_location.value == -1` → **`PASS` 반환!** 그러나 `(0.25, 0.25, 0.1)` 등 양의 3D 체적 영역($\ge 1/24$)이 명백히 중첩된다.
  - **경계점(`value == 0`)의 `PASS` 오판 (`L454`)**: `first_location.value == 1 and second_location.value == 1`이 아니면 무조건 통과시킨다.
    - **반례 2 (절반 체적 중첩이 `PASS`)**: `Block A = [0,1]^3`, `Block B = {(x,y,z) ∈ [0,1]^3 : x <= y}` (즉 $B \subset A$, 중첩 체적 = **0.5**). AABB 중점 `(0.5, 0.5, 0.5)`에서 `A`는 `+1`, `B`는 `0`(경계) → `L454`가 `False` → **`PASS` 반환!** (`03 §24.1 L2936` *"면 접촉과 양의 체적 중첩을 구분하지 못하면 INDETERMINATE다"* 직접 위반).
  - 부가: `_block_shell_bounds` (`L57-63`)의 누락 면/모서리 무음 스킵 및 누락 정점 `KeyError`, `context.cancellation` 미확인(`03 §37.1 L4105`).
- **권장 수정 방향 및 담당**: AABB 중첩 블록 쌍에 대해 (a) 볼록 P0 블록의 경우 두 블록 반공간 교집합 다면체(`_cell_vertices`+`_cell_volume`)의 체적 및 내부점으로 결정론적 중첩 판정, 또는 세분 기준 셀의 `container_count > 1`로 중첩 검증, (b) 비볼록이거나 경계(`0`)로 판별 불가 시 `INDETERMINATE` 반환, (c) 취소 토큰 확인 추가 → **담당: Copilot**

#### **P5-16** | 심각도: **High** | 주체: **소스** | 위치: `src/rockblocks/verification/system_checks.py:70-318`
- **상세 내용 및 근거/반례**:
  - **`frame.origin_xyz`를 면 중심점으로 오용 (`L185-188, L219-249`)**: 진단 메시지는 `"Boundary centroids"`라 표기하지만 실제로는 `surface.region.frame.origin_xyz`를 사용한다.
    - **반례**: 단위 정육면체 `[0,1]^3`의 `y=0` 면을 동일 평면상의 `origin_xyz = (-5, 0, 0)`과 이동된 `outer_loop_uv`로 합법적으로 표현하면, `x=0` 면 기준 `dot(n, support - origin)`이 `+5`와 `-1`로 부호가 엇갈려 **유효한 단위 정육면체에서 `INDETERMINATE(UNSUPPORTED_GEOMETRY)`로 실패**한다. 또한 `meaningful == ()`이면 법선 방향을 검증 없이 그대로 채택한다.
  - **무가지치기 $2^k$ 지수 폭발 (`L272-293`)**: 매 절단 평면마다 공집합 셀을 가지치기하지 않고 무조건 `cell_constraints`를 2배 확장한다.
    - **반례**: 평행 절리 10개(실제 셀은 11개뿐)에서 $2^{10} = 1024 > 1000$으로 즉시 `RESOURCE_LIMIT` 중단된다.
  - **`_cell_vertices` 전역 좌표 풀이 및 하드코딩 `det <= 1e-12` (`L70-107`)**: 국소 원점 이동 없이 전역 좌표로 `np.linalg.solve`를 호출하므로 P0 좌표 상한(`1e4 m`) 근처에서 반올림 오차가 증폭되어 유효 셀 정점이 탈락할 수 있고, `1e-12` 및 `10.0 * tolerance_m` 하드코딩·조건수 가드 부재.
  - **`_cell_volume` 중복 평면 이중 합산 (`L119-168`)**: 동일/중복 평면이 `planes`에 포함되면 같은 면의 사각뿔 체적을 중복 합산한다.
  - `03 §37.1 (L4106)` 기준 셀 분할 루프 내 취소 토큰 확인 누락.
- **권장 수정 방향 및 담당**: (1) 외피 지지점은 실제 3D 다각형 정점 중심(centroid)으로 계산, (2) 매 절단 평면 적용 직후 공집합/영체적 셀 가지치기(pruning) 및 `cancellation` 확인, (3) `_cell_vertices`에 국소 원점 이동(평행이동 불변) 및 SVD 조건수·잔차 가드 적용, (4) 중복 평면 제거 → **담당: Copilot**

#### **P5-17** | 심각도: **High** | 주체: **소스** | 위치: `src/rockblocks/verification/system_checks.py:351-398`
- **상세 내용 및 근거/반례**:
  - `check_duplicate_blocks()`는 `context`와 `backend`를 무시(`L357`)하고 `tuple(sorted(int(face_use.face_id) for face_use in shell.face_uses))`만 비교한다.
  - **반례**: `arrangement.faces`에 동일 정점·기하 위치를 가리키는 복제 `FacePatch`(`FaceId(6..11)`)를 만들어 `Shell(2)`와 `BlockCandidate(2)`를 등록하면, 완전히 동일한 `[0,1]^3` 블록이 2번 반환되었음에도 `face_id` 집합이 달라 **`PASS`** 반환 (`03 §24.1 L2915, L2924` 위반).
  - `block.cavity_shell_ids`도 signature에서 누락되어 있다.
- **권장 수정 방향 및 담당**: 정규화된 기하 경계(정점 좌표 집합/삼각형 집합) 및 AABB+체적 1차 필터 + `point_in_block`/기준 셀 대응의 기하학적 동일 영역 비교로 보강하고 `cavity_shell_ids` 반영 → **담당: Copilot**

#### **P5-18** | 심각도: **Medium** | 주체: **소스** | 위치: `src/rockblocks/verification/system_checks.py:516-601`
- **상세 내용 및 근거/반례**:
  - `L537-548`: 원래 암반 체적(`source_volume`)만 필요한데 모든 `cut_planes`까지 $2^k$ 분할하는 `_build_reference_cells()`를 호출한다. 결과적으로 평행 절리 10개만 있어도 `check_volume_balance`까지 불필요하게 `RESOURCE_LIMIT`로 중단된다.
  - `L577`: `abs(measure.value.value)`를 합산하여 음수 부호 체적을 은폐할 수 있다(내부적으로 `measure_shell`도 `abs` 반환).
  - `L595`: 블록 총 체적이 암반 체적보다 **큰 경우**(중첩·외부 돌출)에도 진단 코드로 `"UNCOVERED_REGION"`을 잘못 사용한다.
  - `L570-576`: `measure.status == OperationStatus.FAILED`를 `CheckStatus.INDETERMINATE`로 하향 변환한다.
- **권장 수정 방향 및 담당**: 외피 반공간(`boundary_planes`)만으로 암반 체적을 직접 계산하도록 분리, `block_volume > source_volume + tol`일 때 `OVERLAPPING_BLOCKS` 등 정확한 코드 사용, 백엔드 `FAILED`는 `FAIL`로 전파 → **담당: Copilot**

#### **P5-19** | 심각도: **Critical** | 주체: **소스** | 위치: `src/rockblocks/verification/system_checks.py:604-667`
- **상세 내용 및 근거/반례**:
  - `03 §24.1 (L2969-2977)`의 7개 요구 사항 중 2개(`face_id` 존재, `block_id` 존재)와 revision 비교만 구현되었고 나머지 핵심 5개가 누락되었다:
    1. **빈 `interfaces=()`가 `PASS`**: 6개 면을 가진 단위 정육면체 블록에 `interfaces=()`를 전달해도 `PASS` (`test_p0_verification.py:411`에서 실제로 이를 통과시킴).
    2. **공유면 양측 `FaceUse` 반대 방향 미검사**: `system.shells`를 전혀 조회하지 않음.
    3. **외부 경계 역할(`boundary_roles`)과 `side_a`/`side_b`(`exterior_region_ref` vs `block_id`) 일치 여부 미검사**: 내부 공유면에 `ORIGINAL_EXTERIOR`가 붙거나, 외부면에 블록 2개가 붙거나, 양쪽 모두 `exterior_region_ref`여도 `PASS`.
    4. **동일 `face_id` 중복 인터페이스 / `side_a.block_id == side_b.block_id` / 누락된 블록 면 인터페이스 미검사**.
    5. **`interface.source_ids`의 `working.surfaces` 출처 유효성 미검사**.
- **권장 수정 방향 및 담당**: 모든 블록 셸의 `FaceUse`를 집계하여 인터페이스와 1:1 대조하고, 양측 `FaceUse.orientation` 반대 부호, `boundary_roles`↔`RegionSide` 정합성, `source_ids` 출처 유효성, 중복/누락 인터페이스를 모두 검증 → **담당: Copilot**

---

### [service.py]

#### **P5-20** | 심각도: **Critical** | 주체: **둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)** | 위치: `src/rockblocks/verification/service.py:228-243`, `src/rockblocks/application/pipeline.py:334-340`, `src/rockblocks/observability/reporting.py:51-81`
*(※ Phase 6 `P6-01`과 동일 결함)*
- **상세 내용 및 근거/반례**:
  - `service.py:228-243`의 `approve()`는 `verification_report.json`을 저장할 때 `check_id`, `status`, `method`만 포함한 축약 `payload`를 기록하며 **`diagnostics`, `evidence_refs`, `run_id`를 모두 누락**시킨다(`03 §33.1 L3773-3784` 위반).
  - 더 심각하게, `pipeline.py:334`에서 `write_verification_summary(report, context)`가 완전한 `verification_report.json`(포함: `run_id`, `diagnostics`, `evidence_refs`)을 기록한 직후, `pipeline.py:335`에서 `self.verification.approve(...)`가 같은 경로 `"verification_report.json"`을 **축약 `payload`로 덮어써서 진단·증거 필드를 파괴**한다!
- **권장 수정 방향 및 담당**: `approve()`의 보고서 직렬화를 `write_verification_summary()`(또는 동일 스키마 공용 직렬화)와 통합하여 `run_id`, `diagnostics`, `evidence_refs`가 항상 보존되도록 수정하고 이중 덮어쓰기 제거 → **담당: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)**

#### **P5-21** | 심각도: **High** | 주체: **소스** | 위치: `src/rockblocks/verification/service.py:48-251`
- **상세 내용 및 근거/반례**:
  - **중복 `check_id` 덮어쓰기 승인 우회 취약점 (`L191-194`)**: `checks_by_id = {check.check_id: check for check in report.checks}`는 중복 `check_id`가 있을 때 뒤 항목으로 앞 항목을 덮어쓴다.
    - **반례**: `report.checks = (CheckResult("topology.shell_closure", FAIL), CheckResult("topology.shell_closure", PASS))`를 `approve()`에 넘기면 `FAIL`이 덮어쓰여 **승인이 통과**된다!
  - **승인 시 `interfaces` 정합성 미검증 (`L156-251`)**: `approve()`는 전달받은 `interfaces`를 전혀 검사하지 않고 `ValidatedBlockSystem`에 그대로 넣는다(`L247`). `verify()` 때 유효한 인터페이스로 `PASS` 받은 보고서를 재사용해 `approve()` 시 변조되거나 빈 `interfaces=()`를 주입해도 통과한다(`03 §25.1 L3104` 위반).
  - **임의의 `system.revision_consistency` 추가 (`L140-148`) 및 `set(required_ids) != set(checks_by_id)` (`L195`)**: `verify()`는 revision 불일치 시 프로파일에 없는 `"system.revision_consistency"` 항목을 임의 추가한다. 또한 `approve()`는 추가 보조 검사가 있거나 순서/중복이 있는 경우를 정교하게 다루지 못한다.
  - **선행 검사 게이팅·프로파일 검증·설정 오류 코드 누락 (`L48-139`)**: `03 §25.1 (L3086-3094)`의 (1) `verify()` 내 profile ID 확인, (4)(6) 선행 검사(`revision`, `edge_reversals`, `shell_closure` 등) 실패 시 의존 후속 검사의 `NOT_RUN` 기록, 미등록 검사 ID에 대한 `INVALID_CONFIGURATION` 설정 오류 처리(현재는 `INDETERMINATE` + `INCOMPLETE_VERIFICATION`)가 미구현이다.
- **권장 수정 방향 및 담당**: (1) `approve()`에서 `len(checks_by_id) != len(report.checks)`(중복 check_id) 즉시 거부 및 모든 보고서 항목 `PASS` 확인, (2) `approve()` 시 `interfaces`와 `system` 기본 정합성/일치성 검증, (3) `verify()`에 선행 의존 그래프 기반 `NOT_RUN` 게이팅 및 미등록 ID `INVALID_CONFIGURATION` 적용 → **담당: Copilot**

---

### [tests/unit/test_p0_verification.py]

#### **P5-22** | 심각도: **Critical** | 주체: **테스트** | 위치: `tests/unit/test_p0_verification.py:95-219`
- **상세 내용 및 근거/반례**:
  - **`cube_source_model()` 기하 결함 (`L185-214`)**: `for index in range(6)` 루프에서 모두 동일한 `origin=[0,0,0]`, `basis=np.eye(3)`, `square=[[0,0],[1,0],[1,1],[0,1]]`을 사용하여, 정육면체가 아니라 **`z=0` 평면에 정사각형 6장을 포개 놓은 영체적·개방형 비정상 모델**을 생성한다. `test_input_check_accepts_p0_polygon_source` (`L217-219`)가 이에 대해 `PASS`를 단언하여 **P5-01** 결함을 테스트로 고착화했다.
  - **`cube_working()` 기하 결함 (`L95-182`)**:
    - Face 4 (`L145-154`): `origin=[0,0,0]`, `basis=[[1,0,0],[0,-1,0],[0,0,-1]]`, `loop=[[0,0],[1,0],[1,1],[0,1]]` → 3D 정점이 `(0,0,0), (1,0,0), (1,-1,0), (0,-1,0)`로 **`y ∈ [-1, 0]`에 위치하여 단위 정육면체 `[0,1]^3` 완전히 바깥**에 놓여 있다!
    - Face 0 (`L105-114`) 및 Face 3 (`L135-144`): `det(basis) == -1`(왼손 좌표계)로 `uv` 반시계 루프가 외향 법선 기준 시계 방향이 된다.
    - 기존 코드가 Face 4의 실제 정점을 한 번도 읽지 않았기 때문에 이 결함이 숨겨져 왔다.
- **권장 수정 방향 및 담당**: `cube_source_model()`과 `cube_working()`을 6개 외향 오른손 법선·정확한 `[0,1]^3` 경계 정점을 갖는 유효한 정육면체 픽스처(예: `tests/fixtures/builders.py` 공유 또는 정정)로 교체 → **담당: Gemini**

#### **P5-23** | 심각도: **Critical** | 주체: **테스트** | 위치: `tests/unit/test_p0_verification.py:255-516`
- **상세 내용 및 근거/반례**:
  - `04_Test_Verification.md §7.12`가 명시한 검증기 자체 단위 테스트 9건 중 **3건(`UT-VER-003`, `UT-VER-005`, `UT-VER-006`)이 테스트 스위트 전체에 완전히 누락**되어 있고, **2건(`UT-VER-002`, `UT-VER-004`)은 요구 검증 항목의 일부만 검증**한다:
    - **`UT-VER-003` (자기교차)**: 완전 누락 (`check_self_intersections`는 `L35`에 import만 되고 단 한 번도 직접 호출되지 않음).
    - **`UT-VER-005` (누락 블록 — 정육면체 절반만 출력)**: 완전 누락.
    - **`UT-VER-006` (체적 합계 일치 누락·중첩 — `04 §7.12 L1393` "이 사례는 필수다")**: 완전 누락. (실제 실행 시 **P5-14**로 인해 `check_coverage`가 `PASS`하여 실패함.)
    - **`UT-VER-002` (반전 면)**: `check_shell_closure`만 호출하고 `check_shell_orientation`은 호출하지 않음(**P5-12** 은폐).
    - **`UT-VER-004` (중복 블록)**: `check_duplicate_blocks`만 호출하고 `check_interior_overlaps` 동시 실패 여부를 확인하지 않으며, 동일 `shell_id` 복제만 시험(**P5-17** 은폐).
- **권장 수정 방향 및 담당**: `UT-VER-001`~`UT-VER-009` 전 항목(특히 `UT-VER-003`, `UT-VER-005`, `UT-VER-006` 및 `UT-VER-002`/`004` 보완)을 수작업 결함 후보로 완전 구현 → **담당: Gemini** (소스 결함 해소와 병행 시 **둘 다**)

#### **P5-24** | 심각도: **High** | 주체: **테스트** | 위치: `tests/unit/test_p0_verification.py:35, 217-425`
- **상세 내용 및 근거/반례**:
  - 14개 검사 함수 중 결함 주입(부정) 테스트가 존재하는 것은 `check_shell_closure`와 `check_duplicate_blocks` **단 2개뿐**이며, 나머지 12개는 결함 주입 테스트가 0건이다.
  - **실제 분기 커버리지 0% 구간 다수**:
    - `test_valid_cube_checks_pass` (`L248`)와 `test_full_p0_system_checks_approve_unit_cube` (`L409`)는 모두 **1-블록 정육면체**만 사용하여 `check_interior_overlaps`의 쌍 비교 루프(`system_checks.py:428-467`)가 **단 1회도 실행되지 않는다**.
    - `test_full_p0_system_checks_approve_unit_cube` (`L411`)는 `interfaces=()`를 전달하므로 `check_interface_consistency`의 루프(`system_checks.py:633-662`)가 **단 1회도 실행되지 않는다**.
    - 같은 테스트(`L384-398`)는 `"input.source_model"`을 제외해 13개 프로파일만 실행함으로써 **P5-03**을 회피했다.
  - `check_vertex_neighborhoods`, `check_block_connectedness`, `check_shell_orientation`, `check_interface_consistency`는 단위 테스트에 import조차 되지 않았다.
- **권장 수정 방향 및 담당**: 14개 모든 검사 함수에 대해 정상·결함(FAIL)·불확실/미지원(INDETERMINATE) 케이스를 단위 테스트로 추가하고, 다중 블록·유효 인터페이스·14개 전체 프로파일 승인 테스트 구축 → **담당: Gemini**

#### **P5-25** | 심각도: **Low** | 주체: **테스트** | 위치: `tests/unit/test_p0_verification.py:255, 348, 359, 379, 405, 435, 495`
- **상세 내용 및 근거/반례**:
  - `L359, L405, L435, L495`: 불변 dataclass(`@dataclass(frozen=True, slots=True)`)인 `RunConfig`에 `object.__setattr__`를 사용하여 불변 계약을 우회 변이하는 안티패턴 4회 사용 (`dataclasses.replace` 사용 권장).
  - `L255`: `test_open_shell_is_rejected(tmp_path)`에서 `tmp_path` 미사용.
  - `L348`: `context = make_context(tmp_path)` 생성 후 사용하지 않고 `L360`에서 즉시 덮어씀.
  - `L379`: `verification_report.json` 파일 존재 여부(`exists()`)만 확인하고 JSON 스키마(`diagnostics`, `evidence_refs`, `artifact_schema_version` 등) 내용을 전혀 검증하지 않아 **P5-20**을 놓침.
- **권장 수정 방향 및 담당**: `dataclasses.replace`로 교체, 데드 코드 정리, 저장된 `verification_report.json` 페이로드 내용 단언 추가 → **담당: Gemini**

---

## 3. 스펙 매핑표 및 14개 검사 함수별 건전성 요약표

### 3.1 `04_Test_Verification.md §7.12` UT 항목별 구현 여부 매핑표

| UT ID | 시나리오 | 구현 상태 | 테스트 위치 | 비고 / 미충족 사항 |
|---|---|---|---|---|
| **UT-VER-001** | 열린 셸 (한 면 제거 → `shell_closure FAIL`) | **구현됨** | `test_p0_verification.py:255-270` | `tmp_path` 미사용 경미 이슈 |
| **UT-VER-002** | 반전 면 (한 면 사용 반전 → 방향 또는 폐합 `FAIL`) | **부분 구현** | `test_p0_verification.py:273-294` | `check_shell_closure`만 검증; `check_shell_orientation` 미검증(호출 시 `PASS` 결함 존재, **P5-12**) |
| **UT-VER-003** | 자기교차 (면 관통 → `self_intersections FAIL/INDETERMINATE`) | **미구현** | 없음 | `check_self_intersections` import(`L35`)만 되고 미호출 |
| **UT-VER-004** | 중복 블록 (같은 위치 2회 등록 → `duplicate_blocks` & `interior_overlaps FAIL`) | **부분 구현** | `test_p0_verification.py:297-320` | `check_duplicate_blocks`(동일 `shell_id`)만 검증; `check_interior_overlaps` 및 별도 `FaceId` 중복 미검증 |
| **UT-VER-005** | 누락 블록 (정육면체 절반만 출력 → `coverage` & `volume_balance FAIL`) | **미구현** | 없음 | `coverage`/`volume_balance` 부정 테스트 전무 |
| **UT-VER-006** | **체적 합계 일치 누락·중첩 (필수)** (`[0,0.6]`+`[0.4,0.8]`) | **미구현** | 없음 | 현 소스 실행 시 `check_coverage`가 `PASS` 반환(**P5-14**) |
| **UT-VER-007** | 검사 미실행 (`NOT_RUN` → 승인 거부, `INCOMPLETE_VERIFICATION`) | **구현됨** | `test_p0_verification.py:427-461` | `approve()` 경로 정상 검증 |
| **UT-VER-008** | 판정 불확실 (`INDETERMINATE` → 승인 거부) | **구현됨** | `test_p0_verification.py:487-516` | `approve()` 경로 정상 검증 |
| **UT-VER-009** | revision 불일치 (`REVISION_MISMATCH`, 승인 거부) | **부분 구현** | `test_p0_verification.py:463-484` | `approve()`만 검증; `verify()`의 `system.revision_consistency` 부작용 미검증 |

### 3.2 14개 필수 검사 함수별 건전성 요약표

| # | Check ID | 함수명 (모듈) | 소스 건전성 | 단위 테스트 | 핵심 결함 ID |
|---:|---|---|---|---|---|
| 1 | `input.source_model` | `check_source_model` (`input_checks.py`) | **부적합 (Critical)** | 결함 픽스처 PASS만 존재 | **P5-01, P5-02, P5-03, P5-22** |
| 2 | `geometry.incidence` | `check_geometric_incidence` (`geometry_checks.py`) | **부적합 (Critical)** | 정상 1건만 | **P5-04** |
| 3 | `geometry.self_intersections` | `check_self_intersections` (`geometry_checks.py`) | **부적합 (Critical)** | 직접 호출 0건 | **P5-05, P5-06, P5-23** |
| 4 | `topology.edge_reversals` | `check_edge_reversals` (`topology_checks.py`) | **부분 적합 (High)** | 정상 1건만 | **P5-07** |
| 5 | `topology.shell_closure` | `check_shell_closure` (`topology_checks.py`) | **부적합 (Critical)** | 정상+결함 2건 | **P5-08** |
| 6 | `topology.vertex_neighborhoods` | `check_vertex_neighborhoods` (`topology_checks.py`) | **부적합 (Critical)** | 직접 호출 0건 | **P5-09** |
| 7 | `block.volumes` | `check_block_volumes` (`block_checks.py`) | **부분 적합 (High)** | 정상 1건만 | **P5-10** |
| 8 | `block.connectedness` | `check_block_connectedness` (`block_checks.py`) | **부적합 (Critical)** | 직접 호출 0건 | **P5-11** |
| 9 | `block.shell_orientation` | `check_shell_orientation` (`block_checks.py`) | **부적합 (Critical)** | 직접 호출 0건 | **P5-12** |
| 10 | `system.duplicate_blocks` | `check_duplicate_blocks` (`system_checks.py`) | **부분 적합 (High)** | 정상+부분 결함 1건 | **P5-17** |
| 11 | `system.interior_overlaps` | `check_interior_overlaps` (`system_checks.py`) | **부적합 (Critical)** | 쌍 루프 0회 실행 | **P5-15, P5-24** |
| 12 | `system.coverage` | `check_coverage` (`system_checks.py`) | **부적합 (Critical)** | 정상(0절리) 1건만 | **P5-13, P5-14, P5-16, P5-23** |
| 13 | `system.volume_balance` | `check_volume_balance` (`system_checks.py`) | **부분 적합 (Medium)** | 정상(0절리) 1건만 | **P5-16, P5-18, P5-23** |
| 14 | `system.interface_consistency` | `check_interface_consistency` (`system_checks.py`) | **부적합 (Critical)** | 빈 인터페이스 0회 루프 | **P5-19, P5-24** |

---

## 4. 적정하게 구현·검증된 항목 요약

1. **P0 입력 프로파일 경계 차단 일부 (`input_checks.py:18-31, 52-101`)**: 지원 단위(`m`, `mm`, `cm`) 외 거부(`INPUT_INVALID_UNIT`), `EllipseRegion` 및 구멍(`hole_loops_uv`)의 `INDETERMINATE(UNSUPPORTED_GEOMETRY)` 차단, 절대좌표 `1e4 m` 상한의 `INDETERMINATE(UNCERTAIN_COORDINATE_RANGE)` 차단은 P0 정책과 일치한다.
2. **역방향 모서리 기본 관계 검사 (`topology_checks.py:14-21`)**: `reverse` 존재 여부, 시작·끝점 교환, 대합(`reverse(reverse(e)) == e`) 핵심 관계 검증은 올바르게 동작한다(단, 자기 루프·중복 ID 보완 필요).
3. **다양체 셸 모서리 사용 횟수·부호 상쇄 동시 판정 (`topology_checks.py:76-84`)**: 4회 사용으로 합만 0이 되는 비다양체 모서리를 `count != 2`와 `balance != 0` 동시 검사로 차단한 점은 `03 §22.1 L2736-2741`에 부합한다(`UT-VER-001`, `UT-VER-002`에서 검증됨).
4. **승인 게이트 핵심 차단 계약 (`service.py:163-226`)**: `VerificationService.approve()`가 `model_revision` 불일치(`REVISION_MISMATCH`), `profile_id` 불일치, `NOT_RUN` / `INDETERMINATE` / `FAIL` 상태에 대해 명시적 `OperationStatus.FAILED`로 승인을 차단하고(`UT-VER-007`, `UT-VER-008`, `UT-VER-009` 검증됨), 승인 성공 시 `artifact_store`에 실제 저장한 보고서 참조를 `ValidatedBlockSystem.verification_report_ref`에 기록하는 기본 흐름은 올바르다(단, 보고서 JSON 스키마 보존 및 중복 `check_id`/`interfaces` 검증 보완 필요).
5. **체적 비교 허용 오차 공식 (`system_checks.py:579-583`)**: `volume_comparison_abs_m3 + volume_comparison_rel * source_volume` 수식은 `03 §24.1 L2952-2956`과 정확히 일치하며, `_cell_volume()`의 내부 평균점 기준 피라미드 분할(`system_checks.py:117, 157-167`) 자체는 평행이동 불변으로 구현되어 있다.
6. **불변 도메인 검증 타입 (`domain/verification.py:9-37`)**: `CheckResult`, `VerificationProfile`(빈 `profile_id`, 중복 `required_check_ids`, 음수 `maximum_reference_cells` 차단), `VerificationReport` 계약 정의가 깔끔하다.
