# Phase 4 (P0-04: 면·셸·블록 재구성) 코드 및 테스트 정밀 감사 보고서

- **대상 저장소**: `07_DFN_lib_new`
- **기준 문서**: `spec/03_DesignSpec.md` (§12~§17, §37), `spec/04_Test_Verification.md` (§7.9~§7.11), `spec/2026-12-06/comment.md`, `spec/2026-12-06/WorkLog.md`
- **집계**: 총 **13건** (Critical **3** / High **6** / Medium **3** / Low **1**)

---

## 1. 검토 파일 목록

| 구분 | 상대 경로 | 줄 수 / 검토 범위 |
|---|---|---|
| 소스 | `src/rockblocks/reconstruction/edge_cleanup.py` | 88줄 (전체) |
| 소스 | `src/rockblocks/reconstruction/face_tracing.py` | 440줄 (전체) |
| 소스 | `src/rockblocks/reconstruction/face_cleanup.py` | 114줄 (전체) |
| 소스 | `src/rockblocks/reconstruction/block_tracing.py` | 922줄 (전체) |
| 소스 | `src/rockblocks/reconstruction/shell_grouping.py` | 493줄 (전체) |
| 소스 | `src/rockblocks/reconstruction/region_classification.py` | 111줄 (전체) |
| 테스트 | `tests/unit/test_p0_reconstruction.py` | 873줄 (전체) |
| 참고 소스 | `src/rockblocks/geometry/backend/python_backend.py` | L933~1235 (`measure_shell`, `point_in_block`) |
| 참고 소스 | `src/rockblocks/geometry/transforms.py` | 131줄 (전체) |
| 참고 소스 | `src/rockblocks/application/context.py`, `domain/topology.py`, `domain/blocks.py` | 전체 |
| 참고 스펙 | `spec/03_DesignSpec.md` | §12~§17 (L1812~2456), §37 (L4095~4134) |
| 참고 스펙 | `spec/04_Test_Verification.md` | §7.9~§7.11 (L1006~1302) |
| 참고 스펙 | `spec/2026-12-06/comment.md`, `spec/2026-12-06/WorkLog.md` | 115줄 / 426줄 (전체) |

---

## 2. 발견 결함 목록

### `P4-01` [Critical] 내부 구멍(`UT-FAC-004`) 및 중첩 분리 루프 탐지 치명적 우회 결함
- **위치**: `src/rockblocks/reconstruction/face_tracing.py:298-415`
- **결함 주체**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)
- **상세 내용 및 위상적 반례**:
  1. **구멍 루프 완전 누락 (단순 분리 루프 반례)**: 동일 절단면 $S$ 위에 외곽 사각형 $O=[0,1]^2$와 그 내부에 분리된 사각형 구멍 $I=[0.25,0.75]^2$가 각 양방향 모서리로 주어지면, `FaceTracer`는 4개 루프($O_{\text{pos}}, O_{\text{neg}}, I_{\text{pos}}, I_{\text{neg}}$)를 추적한다. L298~302의 `unmatched_negative`는 `geometry_key not in positive_by_geometry`만 모으므로 `O`와 `I` 모두 매칭되어 `unmatched_negative == ()`가 된다. 그 결과 **L303(`surface.region.hole_loops_uv` 존재 시에도!) 및 L319~415 검증 전체가 건너뛰어지며**, 구멍을 통째로 채운 외곽 면 $O$와 내부 면 $I$가 겹쳐진 채 `OperationStatus.SUCCESS`로 반환된다(`03 §13.1` L1929~1933, `UT-FAC-004` 정면 위반).
  2. **분할된 중첩 구멍의 `UT-FAC-006` 검증 우회 반례**: $O$와 $I$가 각각 내부 선분으로 2분할되면 $O_{\text{neg}}, I_{\text{neg}}$가 둘 다 `unmatched_negative`에 포함된다. 이때 (a) L342~387의 방향성 모서리 상쇄는 $O_{\text{neg}}$가 $O$의 패치들과, $I_{\text{neg}}$가 $I$의 패치들과 각각 상쇄되어 통과하고, (b) L389~414의 `point_in_surface` 검사는 $I_{\text{neg}}$의 모든 정점이 원본 사각형 $S$ **내부(`location.value == +1 >= 0`)**에 있어 L405(`location.value < 0`)를 통과한다. 즉 **중첩된 다중 컴포넌트·내부 구멍이 `UT-FAC-006` 게이트를 그대로 통과**한다.
  3. **면적 합집합 및 외곽 단일성 검증 누락**: `03 §13.1` L1938은 positive patch들의 평면 영역 합집합이 exterior complement/원본 유효 영역과 일치해야 함을 요구하지만, (a) `len(unmatched_negative) == 1` 여부, (b) $\sum A_{\text{pos}} \approx |A_{\text{ext\_neg}}|$ 일치 여부, (c) 분리된 positive 루프 간 포함·중첩(2D point-in-polygon) 검사가 전혀 없다.
- **권장 수정 방향 및 담당**:
  - `surface.region.hole_loops_uv`가 비어 있지 않으면 `unmatched_negative` 여부와 무관하게 즉시 `OperationStatus.UNSUPPORTED`(`UNSUPPORTED_GEOMETRY`) 반환.
  - 모든 positive 루프 쌍(및 negative 루프)에 대해 2D 포함·중첩 검사를 수행해 어떤 루프가 다른 positive 루프 내부에 포함되면 P0 구멍/중첩으로 보고 `UNSUPPORTED` 반환.
  - `unmatched_negative` 검증 시 단일 연결 외곽(`len(unmatched_negative) == 1`), 면적 보존($|\sum A_{\text{pos}} - |A_{\text{neg}}|| \le \varepsilon_A$), 그리고 변 중점·정점의 `point_in_surface` 포함성까지 확인.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

---

### `P4-02` [Critical] `EdgeCancellationBucket`의 동일 방향 중복(`UT-BKT-002`) 및 4회 사용 합 0 비다양체 모서리(`UT-BKT-003`) 미차단
- **위치**: `src/rockblocks/reconstruction/block_tracing.py:73-138`, `749-761`
- **결함 주체**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)
- **상세 내용 및 위상적 반례**:
  1. **`UT-BKT-002` 위반**: `add_face_use()`(L88~118)는 같은 `(face_id, orientation)`을 두 번 넣거나 같은 기본 모서리를 같은 방향(`+1, +1`)으로 두 번 추가해도 오류/진단 없이 `_balance`를 `+2`로 증가시키고 `OperationResult.ok(None)`을 반환한다(`03 §15.1` L2041: "같은 방향이 비정상적으로 여러 번 사용되면 단순 상쇄로 숨기지 않는다").
  2. **`UT-BKT-003` 위반**: 기본 모서리 $e$가 양방향으로 2회씩 총 4회(`+1, +1, -1, -1` 또는 `+1, -1, +1, -1`) 사용되면 `_balance[base_id] == 0`이 되어 `unmatched_uses()`에서 사라지고 `is_empty()`가 **`True`**를 반환한다. 특히 `+1, -1, +1, -1` 순으로 추가되는 비다양체 4중 모서리에서는 매 단계 `abs(balance) <= 1`이므로 `trace_shells()` L750의 `if abs(balance) != 1:`조차 발화하지 않고 4회 사용 모서리를 포함한 비다양체 셸을 `SUCCESS`로 승인할 수 있다.
  3. **미등록 모서리 묵살**: `_base_edge_id()`(L79~86)에서 `edge is None`이면 그대로 `edge_id`를 반환해 잘못된 모서리 참조를 숨긴다.
- **권장 수정 방향 및 담당**:
  - `EdgeCancellationBucket`에 `base_id`별 `(+1 사용 출처 목록, -1 사용 출처 목록)`과 등록된 `(face_id, orientation)` 집합을 명시적으로 관리하고, `add_face_use()`에서 (a) 미등록 `edge_id`는 `FAILED(INVALID_EDGE_INCIDENCE)`, (b) 동일 `(face_id, orientation)` 중복 또는 동일 방향 2회 이상 사용 시 즉시 `FAILED` 또는 `UNSUPPORTED`(`INVALID_EDGE_INCIDENCE` / `UNSUPPORTED_MULTI_SURFACE_EVENT`)를 반환.
  - `is_empty()`는 `balance == 0`뿐 아니라 모든 사용 모서리가 정확히 `(+1 1회, -1 1회)` 총 2회 사용인지 검증(`has_nonmanifold_uses()` 등 보조 검사 포함).
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

---

### `P4-03` [Critical] `ShellGrouper`의 음수 부호 체적 공동(Cavity) 셸 포함 검사 누락(`UT-SHL-003` 우회) 및 `point_in_block` 오류/불확실 묵살
- **위치**: `src/rockblocks/reconstruction/shell_grouping.py:415-483`
- **결함 주체**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)
- **상세 내용 및 기하적 반례**:
  1. **음수 공동 셸 누락 (L422)**: L422 `if signed_volume[inner.shell_id] <= 0.0: continue`가 모든 음수 부호 체적 셸을 포함 검사에서 무조건 제외한다.
     - **반례**: 외곽 정육면체 $[0,10]^3$ 셸 $S_{\text{out}}$($V=+1000$) 안에 내향 법선 공동 셸 $S_{\text{cav}}=[3,7]^3$($V=-64$)이 배치된 경우(`UT-SHL-003`), L422가 $S_{\text{cav}}$를 건너뛰어 `contained[S_out] = ()`가 되고 `ShellGrouper.group()`이 `OperationStatus.SUCCESS`를 반환한다. 이어 `RegionClassifier.classify()` L60이 `signed_volume <= 0`인 $S_{\text{cav}}$를 조용히 제외하여 **내부 공동이 삭제된 채 꽉 찬 단일 블록으로 오생성**된다(`03 §16.1` L2356~2362, `03 §17.1` L2418 위반).
     - 또한 `outer`가 $V>0$이고 `inner`도 $V>0$만 통과하므로, L424~448의 동일 경계 반대 방향 셸 배제 로직(반대 방향이면 반드시 $V_{\text{inner}}=-V_{\text{outer}}<0$)은 현재 **100% 데드 코드**다.
     - (`WorkLog.md` L239의 의도인 "전체 외곽의 음수 complement 셸을 내부 블록이 포함하는 것으로 오판 방지"는 음수 셸 전체를 건너뛸 게 아니라 `abs(signed_volume[inner]) >= abs(signed_volume[outer])`인 외부 포락 셸만 제외해야 함.)
  2. **`point_in_block` 비성공 상태 및 경계 접촉(`0`) 묵살 (L460~466)**: `location = self.backend.point_in_block(...)` 결과가 `UNCERTAIN`, `FAILED`이거나 `location.value == 0`(두 셸의 점·선·면 접촉으로 경계 위)인 경우에도 L465 `if location.is_success and location.value == 1:`만 검사하고 나머지를 조용히 "미포함"으로 넘긴다(`03 §16.1` L2360~2362: "셸 사이의 점·선 접촉으로 포함 관계가 모호함 -> `UNSUPPORTED_MULTIPLE_SHELLS` 또는 관련 진단 반환" 위반).
- **권장 수정 방향 및 담당**:
  - L422의 무조건 `<= 0.0` 스킵을 제거하고, L424~448의 반대 방향 동일 경계 배제 + `abs(signed_volume[inner]) < abs(signed_volume[outer])` 조건(및 `inner` 정점이 `outer` 외부로 나가지 않는지 보조 검증)으로 실제 내부 공동/내부 셸과 전체 외부 complement 셸을 구분.
  - L465에서 `not location.is_success`이면 해당 상태(`UNCERTAIN`/`FAILED`)를 즉시 전파하고, `location.value == 0`이면 모호한 경계 접촉 진단(`UNCERTAIN` 또는 `UNSUPPORTED_MULTIPLE_SHELLS`)을 반환.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

---

### `P4-04` [High] `FaceTracer`의 자기교차 루프(`UT-FAC-005`)·중복 정점·슬릿(Bridge) 미검출 및 공차 하드코딩
- **위치**: `src/rockblocks/reconstruction/face_tracing.py:186-296`
- **결함 주체**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)
- **상세 내용 및 기하적 반례**:
  1. **자기교차 루프 미검출 (`UT-FAC-005`)**: 보행 중 `repeated: set[EdgeId]`만 확인하고 루프 변 사이의 2D 선분 교차를 검사하지 않는다. 예컨대 비대칭 나비 모양 4변 루프($(0,0)\to(2,2)\to(2,0)\to(0,1)\to(0,0)$)는 각 정점 차수가 2이고 부호 면적이 $0$이 아니므로 `signed_area > 1e-14`를 통과해 정상 `FacePatch`로 승인된다(`03 §13.1` L1945 위반).
  2. **중복 정점(Pinched loop) 및 정·역모서리 동시 포함(Slit/Bridge) 미검출**: 구멍이 외곽과 한 정점에서 접하거나 브리지 모서리 $b$로 연결된 경우, 보행 루프가 동일 정점을 2회 방문하거나 $b$와 $-b$를 모두 포함한 양의 면적 루프를 생성한다(`EdgeCleanupService`는 차수 $\ge 2$라 브리지를 제거하지 않음). `FaceTracer`는 이를 차단하지 않으며, 후속 `BlockTracer._face_use_key()`(L277)에서 중복 정점 퇴화로 연쇄 오류를 유발한다(`03 §13.1` L1947 위반).
  3. **공차 하드코딩 및 중복 키 덮어쓰기**: L278 `if abs(signed_area) <= 1e-14:`가 `context.config.tolerances.degenerate_area_m2`를 무시하며, L291·L293의 딕셔너리 대입(`positive_by_geometry[geometry_key] = ...`)은 동일 기하 루프 중복 시 오류 없이 덮어쓴다.
- **권장 수정 방향 및 담당**:
  - 각 traced loop에 대해 (a) 동일 `start_vertex_id` 중복 여부(단순 다각형 검사), (b) `edge.reverse_edge_id` 동시 포함 여부, (c) 비인접 변 쌍의 2D 선분 교차 검사(자기교차 시 `FAILED`/`UNSUPPORTED`)를 추가.
  - `degenerate_area = context.config.tolerances.degenerate_area_m2 if context is not None else 1e-14` 사용.
  - `geometry_key` 중복 삽입 시 덮어쓰지 않고 명시적 오류/미지원 반환.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

---

### `P4-05` [High] `BlockTracer`의 미상쇄 모서리 1순위(단일 후보) 미구현, 시드 앵커 불일치, `successful_edges` 우회 결함
- **위치**: `src/rockblocks/reconstruction/block_tracing.py:749-898`
- **결함 주체**: 소스 (스펙 불일치 포함)
- **상세 내용 및 반례**:
  1. **1순위(확정 전이 모서리) 미구현**: `03 §15.1` L2132는 유효 후보가 **정확히 1개**인 미상쇄 모서리를 최우선으로 선택하고, 동순위일 때만 2순위(Anchored Frontier Loop Walk)를 적용하도록 규정하나, L819~887에는 후보 개수 1개 우선 필터가 전혀 없다.
  2. **시드 면 시작 앵커 불일치 (L840~853)**: `03 §15.1` L2136은 시드 면의 순회 시작 모서리를 정규 루프 $L_{\text{fwd}}$의 첫 모서리($v_{\min} \to v_{\min+1}$)로 지정했으나, 코드는 `min(oriented_edges, key=_edge_key)`를 사용한다.
     - **반례**: CCW 삼각형 $v_0(0,0,0), v_1(2,0,0), v_2(1,1,0)$에서 $v_{\min}=v_0$이므로 $L_{\text{fwd}}$ 첫 모서리는 $v_0\to v_1$이다. 그러나 `_edge_key`는 $(v_0,v_2,1) < (v_0,v_1,0)$이므로 $v_2\to v_0$을 선택한다.
  3. **`successful_edges`에 의한 `UNSUPPORTED`/`UNCERTAIN` 모서리 우회 (L878~892)**: L878~887이 `edge_options[e][2].is_success`인 모서리를 우선 선택하므로, 현재 프론티어에 3면 비공면 공유(`UNSUPPORTED`) 또는 수치 각도 동률(`UNCERTAIN`)인 미상쇄 모서리 $e_{\text{bad}}$가 존재해도 다른 정상 모서리 $e_{\text{good}}$로 우회한다. 만약 이후 다른 경로로 돌아와 $e_{\text{bad}}$가 상쇄되면 **다중 면 공유/각도 동률 결함이 완전히 은폐된 채 `SUCCESS`를 반환**할 수 있다(`03 §15.1` L2165, L2196 위반).
- **권장 수정 방향 및 담당**:
  - `edge_options` 계산 후 비성공(`UNSUPPORTED`/`UNCERTAIN`/`FAILED`) 모서리가 존재하면 우회하지 말고 결정론적 순서상 첫 비성공 결과를 즉시 반환(또는 1순위/2순위 규칙에 따라 선택된 모서리에서만 `_candidate_result`를 평가하되, 다중 지지 평면/영각 위반은 즉시 중단).
  - 미상쇄 모서리 중 `len(candidates) == 1` 집합을 1순위로 분리하고, 시드 면 앵커를 `K_V` 최소 정점 $v_{\min}$에서 출발하는 방향성 모서리($v_{\min}\to v_{\min+1}$)로 수정.
  - **담당**: Copilot

---

### `P4-06` [High] `BlockTracer._candidate_result`의 `_same_plane` 임계값(`1e-2 * angle_tolerance`) 오분류 위험
- **위치**: `src/rockblocks/reconstruction/block_tracing.py:316-327`, `444-551`
- **결함 주체**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)
- **상세 내용 및 수치 반례**:
  - `_candidate_result`는 `FacePatch.support_surface_ids`를 확인하지 않고 법선 각도 $\le 10^{-2}\delta_\theta$($10^{-12}\text{ rad}$)만으로 동일 지지 평면 여부를 추정한다(L452, L491, L527, L534).
  - **반례 1 (`UT-BLK-004c` / `UT-BLK-002b` 위반)**: 서로 다른 두 지지 평면이 $\theta = 5\times 10^{-13}\text{ rad} < 10^{-2}\delta_\theta$의 극미세 예각 쐐기 또는 수치 동률로 만나는 경우, `_same_plane`이 `True`를 반환해 반드시 `UNCERTAIN`이어야 할 사례가 **`UNSUPPORTED`로 오분류**된다.
  - **반례 2 (정상 P0 T-접합 거짓 차단)**: 동일 `support_surface_id` 위의 공면 연장 패치 법선이 대좌표·세장 삼각형 부동소수점 오차로 $2\times 10^{-12}\text{ rad}$($>10^{-2}\delta_\theta$) 차이를 보이면, L524 `_same_plane`이 `False`가 되어 L539 `len(noncoplanar_planes) > 1`이 발화, 정상 P0 배치(예: T-접합/십자 교차)가 `UNSUPPORTED_MULTI_SURFACE_EVENT`로 잘못 차단된다.
- **권장 수정 방향 및 담당**:
  - `FacePatch.support_surface_ids`가 존재하는 경우 동일 지지 평면 판정에 `set(source_face.support_surface_ids) & set(candidate_face.support_surface_ids)`(또는 `WorkingModel` 평면 방정식 비교)을 1차 구조 기준으로 사용하고, `support_surface_ids`가 비어 있는 합성 단위테스트 fixture에 대해서만 엄격한 기하 비교(`angle == 0.0` 또는 별도 구조 판정)를 보조 적용.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

---

### `P4-07` [High] `ShellGrouper`의 Fan 삼각분할(`ear clipping` 미구현), 공차 하드코딩 및 음수 셸 비효율 재시도
- **위치**: `src/rockblocks/reconstruction/shell_grouping.py:122-129`, `228-267`, `332`, `367-412`
- **결함 주체**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)
- **상세 내용 및 기하적 반례**:
  1. **오목 면 Fan 삼각분할 (`UT-SHL-002` 실패 원인)**: `03 §16.1` L2344는 `ear clipping` 삼각분할을 명시하나, L122~129와 L228~231은 `polygon[0]` 고정 fan triangulation을 사용한다. 오목 면(예: L자/U자형 블록의 측면)에서 `polygon[0]`이 오목 꼭짓점 반대편에 있으면 다각형 **외부 빈 공간**을 가로지르며 법선이 반전된 가짜 삼각형이 생성되어, `_find_interior_point`의 무게중심이 면 밖에 놓이고 오프셋이 셸 외부로 향한다. (`python_backend.py:1159-1160` 결함 `P2-03`과 연계.)
  2. **공차 하드코딩 및 `K_V` 키 미적용**: L332 `epsilon_volume = 1e-14`가 `context.config.tolerances.degenerate_volume_m3`를 무시하고, L234 `if normal_norm == 0.0:`이 `degenerate_area_m2`를 무시한다. L243~251의 삼각형 동률 키도 `-0.0` 정규화/양자화된 `K_V` 대신 원시 `float` 튜플을 사용한다.
  3. **음수 셸 탐색 비효율 및 데드 할당 (L367~411)**: L352에서 `signed < 0`을 이미 계산했음에도 L379에서 원본 음수 셸로 `_find_interior_point`를 먼저 실행해 모든 삼각형 $\times 41$회 `point_in_block` 실패 후 L386에서 `flipped_shell`로 재시도한다(`03 §16.1` L2343~2348은 $s = \text{sign}(V)$로 즉시 내향 법선 결정). 또한 L393 `normalized_shell = flipped_shell`은 이후 사용되지 않는 데드 코드이고, L336 `measure_shell()` 결과값도 계산 후 폐기한다.
- **권장 수정 방향 및 담당**:
  - 2D 국부 평면 투영 기반 `ear clipping` 삼각분할 헬퍼를 도입(`shell_grouping.py`와 `python_backend.py` 공용).
  - `degenerate_volume_m3`, `degenerate_area_m2`를 `context.config.tolerances`에서 읽고, `signed < 0`이면 처음부터 `flipped_shell`(또는 `s = -1` 내향 법선)로 탐색. `K_V` 정렬 적용.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

---

### `P4-08` [High] `CancellationToken` 취소 확인 전면 누락 (`03 §37.1`)
- **위치**: `src/rockblocks/reconstruction/face_tracing.py:74-440`, `src/rockblocks/reconstruction/block_tracing.py:553-922` (및 `edge_cleanup.py:16`, `face_cleanup.py:27`, `shell_grouping.py:303`, `region_classification.py:30`)
- **결함 주체**: 소스
- **상세 내용**: `03 §37.1` L4099~4109는 최소한 **면 추적**과 **셸 추적** 반복에서 `context.cancellation.is_cancelled`를 확인해 `OperationStatus.CANCELLED`를 반환할 것을 필수 계약으로 명시한다. 그러나 `FaceTracer.trace()`와 `BlockTracer.trace_shells()` 어디에도 취소 확인이 없으며, `EdgeCleanupService`, `FaceCleanupService`, `RegionClassifier`는 `del context`로 인자를 폐기한다.
- **권장 수정 방향 및 담당**:
  - `FaceTracer.trace()`(면/보행 반복), `BlockTracer.trace_shells()`(셸/단계 반복) 및 `EdgeCleanupService`·`FaceCleanupService`·`ShellGrouper`·`RegionClassifier` 주요 루프에서 `if context is not None and context.cancellation.is_cancelled: return OperationResult.stop(OperationStatus.CANCELLED, ...)`를 추가하고 취소 단위 테스트 추가.
  - **담당**: Copilot

---

### `P4-09` [Medium] `BlockTracer` 키 함수의 퇴화 불변조건 위반 은폐 및 `Q(n_use)` 오버플로 검사 누락
- **위치**: `src/rockblocks/reconstruction/block_tracing.py:25-32`, `244-314`
- **결함 주체**: 소스
- **상세 내용**:
  1. `03 §15.1` L2145($K_V(v_{\text{start}}) == K_V(v_{\text{end}})$ 영길이 모서리)와 L2150(루프 내 $K_V$ 중복 정점)은 반드시 `OperationStatus.FAILED` 반환을 요구한다. 그러나 `_edge_key()` L244~245는 `return ()`, `_face_use_key()` L277~278·L300~305는 `return (), face_use.orientation`을 조용히 반환하여 빈 튜플이 최소 키로 선출되는 오동작을 유발한다.
  2. `_face_use_key()` L271~278은 `minimum` 정점의 중복만 검사하므로, 최소 정점이 아닌 정점이 중복된 자기접촉 루프(예: `v0 -> v1 -> v2 -> v1 -> v3`)는 감지조차 못한다(`len(set(point_keys)) != len(point_keys)` 검사 누락).
  3. `_uses_quantized_keys()`(L25~32)는 정점 좌표만 `|c|/h <= 2**52`를 검사하고 단위 법선($|n_i|\le 1$)은 검사하지 않으므로, 정점 좌표가 매우 작고 $h < 2^{-52}$인 경우 `Q(n_use)`가 오버플로 조건을 위반할 수 있다.
- **권장 수정 방향 및 담당**:
  - `_edge_key` 및 `_face_use_key`가 퇴화 위반 시 `OperationResult.stop(OperationStatus.FAILED, ...)`(또는 센티널로 호출부에서 즉시 `FAILED` 반환)를 전파하고, 루프 전체 정점 키 유일성(`len(set(point_keys)) == len(point_keys)`)을 검증. `_uses_quantized_keys`에 `1.0 / grid_size_m <= float(2**52)` 조건 추가.
  - **담당**: Copilot

---

### `P4-10` [Medium] `FaceCleanupService`의 미등록 모서리 묵살 및 `EdgeCleanupService`/`FaceCleanupService`의 고차 시간복잡도
- **위치**: `src/rockblocks/reconstruction/face_cleanup.py:45-78`, `src/rockblocks/reconstruction/edge_cleanup.py:38-73`
- **결함 주체**: 소스
- **상세 내용**:
  1. `face_cleanup.py:51-58`에서 `if edge_id in edge_pair_by_edge_id`로 미등록 `edge_id`를 조용히 제외하므로, 3개 이상의 미등록 모서리를 가진 손상 면은 `pairs_by_face[face_id]`가 공집합이 되어 L66 `for pair in set():`를 통과해 `all_edges_shared = True`로 살아남는다.
  2. `face_cleanup.py:45-78`은 매 고정점 반복마다 `edge_pair_by_edge_id`를 재구축하고 3중 루프($O(F^2 E)$)로 공유 여부를 탐색한다(`Counter` 집계 시 $O(FE)$).
  3. `edge_cleanup.py:39, 62`는 매 반복·매 모서리마다 `network.edges` 전체를 선형 탐색(`next(...)`)하여 사슬 그래프에서 $O(|E|^3)$ 소요(`03 §12.1` L1834~1837은 $O(|E|)$ 큐 기반 알고리즘 명시).
- **권장 수정 방향 및 담당**:
  - `FaceCleanupService`에서 미등록 `edge_id` 발견 시 `OperationStatus.FAILED(INVALID_EDGE_INCIDENCE)` 반환, `edge_pair_by_edge_id` 루프 외 사전 구축 및 `Counter` 기반 공유 면 수 집계.
  - `EdgeCleanupService`에 `edge_by_id` 사전 구축 및 큐 기반 차수 갱신 적용.
  - **담당**: Copilot

---

### `P4-11` [Medium] `RegionClassifier`의 비연속 `BlockId`, `KeyError` 위험, 공동 셸 미확인 및 타입 계약 불일치
- **위치**: `src/rockblocks/reconstruction/region_classification.py:23-90`, `src/rockblocks/reconstruction/shell_grouping.py:303-314`
- **결함 주체**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)
- **상세 내용**:
  1. **비연속 `BlockId` (L85)**: `block_id=BlockId(shell_index)`는 음수 셸을 건너뛰어도 `shell_index`를 그대로 쓰므로 `BlockId(0)`이 비고 `BlockId(1)`부터 시작하는 등 불연속 ID가 생성된다(`BlockId(len(blocks))`가 적절).
  2. **예외 노출 (L60)**: `grouping.signed_volume_m3_by_shell[shell.shell_id]`가 키 누락 시 `OperationResult(FAILED)` 대신 `KeyError` 예외를 던진다(`03 §3.6` 위반).
  3. **공동 셸 및 외피 기준 미확인**: `grouping.contained_shell_ids_by_shell`가 비어 있지 않은 입력이 전달돼도 검사하지 않고 `cavity_shell_ids=()`로 고정하며(`03 §17.1` L2419 위반), `self.backend`와 `working.surfaces`를 전혀 사용하지 않는다.
  4. **타입 시그니처 불일치**: `ShellGrouper.group(..., context: RunContext)`(L308)와 `RegionClassifier.classify(..., context: RunContext)`(L28)는 `context`가 non-Optional로 선언되어 있으나, `test_p0_reconstruction.py` L317·L330·L366·L379는 `context=None`을 전달한다.
- **권장 수정 방향 및 담당**:
  - `BlockId(len(blocks))` 사용, `signed_volume` 누락 시 `FAILED(INVALID_EDGE_INCIDENCE)` 반환, `contained_shell_ids_by_shell` 비공집합 발견 시 `UNSUPPORTED(UNSUPPORTED_MULTIPLE_SHELLS)` 반환.
  - `context: RunContext | None = None` 통일 또는 테스트에서 유효한 `RunContext` 전달.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

---

### `P4-12` [High] `test_p0_reconstruction.py`의 무의미한 다중 상태 Assertion, 데드 테스트 분기, 비공개 메서드 과의존 및 대량 UT 누락
- **위치**: `tests/unit/test_p0_reconstruction.py:226-873` (특히 L305-335, L387-439, L524-765)
- **결함 주체**: 테스트
- **상세 내용**:
  1. **약한 Assertion 및 미실행 데드 분기 (L305~335)**: `test_shell_grouping_and_region_classification_square`는 닫히지 않은 단일 사각형을 `Shell`로 넘긴 뒤 L319~323에서 `assert grouping.status in (SUCCESS, UNCERTAIN, UNSUPPORTED)`로 거의 모든 상태를 허용한다. 실제로 열린 사각형은 부호 체적이 `0.0`이라 항상 `UNCERTAIN`을 반환하므로 **L325~334의 `RegionClassifier` 검증 분기는 단 한 번도 실행되지 않는다**(`04 §26.2` 위반).
  2. **비공개 API 직접 호출 과다**: `_signed_volume`(L419, L426), `_oriented_points`(L513), `_coordinate_key`(L560, L568), `_candidate_result`(L684, L702), `_face_use_key`(L719, L736, L756) 등 비공개 메서드를 직접 테스트하고 공개 API(`trace_shells`, `group`, `classify`)를 통한 상태·진단코드 검증이 누락되어 있다.
  3. **대규모 UT 커버리지 공백**: 아래 3절 매핑표와 같이 `04_Test_Verification.md` §7.9~§7.11의 28개 세부 UT 중 **완전 구현은 0건**, **부분 구현 11건**, **완전 미구현 17건**이다(특히 `UT-CLN-001~003`, `UT-FAC-002~005`, `UT-FCL-002`, `UT-BKT-001~003`, `UT-BLK-001`, `UT-BLK-004a~c`, `UT-SHL-002~003` 전부 누락).
  4. **사소한 테스트 결함**: L345~350에서 직전에 얻은 `face_cleanup.value`를 버리고 `FaceCleanupResult`를 수동 재생성하며, 실패 테스트(L269, L302, L691, L709) 대부분이 `Diagnostic.code`를 검증하지 않는다.
- **권장 수정 방향 및 담당**:
  - L305~335 테스트를 명시적 단일 상태 단언(예: 퇴화 열린 셸 -> `UNCERTAIN` + `UNCERTAIN_GEOMETRIC_PREDICATE`)으로 교체하고, 3절 매핑표의 모든 미구현·부분 구현 UT를 공개 API + 정확한 상태·진단 코드 단언으로 보강.
  - **담당**: Gemini

---

### `P4-13` [Low] 미사용 import, 반환 타입 불일치 및 데드 코드 정리
- **위치**:
  - `src/rockblocks/reconstruction/edge_cleanup.py:4-5` (`Diagnostic`, `OperationStatus`, `Severity` 미사용)
  - `src/rockblocks/reconstruction/face_tracing.py:12` (`SourceReference` 미사용), `403-404` (`OperationResult[int]`를 `OperationResult[FaceArrangement]` 함수에서 그대로 반환)
  - `src/rockblocks/reconstruction/block_tracing.py:719-730` (L776 필터로 도달 불가 데드 코드), `909-920` (`FaceUseId` 재부여가 초기 `2*N` 이후 번호부터 시작)
- **결함 주체**: 소스
- **권장 수정 방향 및 담당**:
  - 미사용 import 제거, `face_tracing.py:404`를 `OperationResult.stop(location.status, diagnostics=location.diagnostics)`로 명시 변환(및 `location.is_success and location.value is None` 시 `FAILED` 반환), `FaceUseId` 0 기반 부여 정리.
  - **담당**: Copilot

---

## 3. `04_Test_Verification.md` UT 항목별 구현 여부 매핑표

> 참고: `tests/` 전체 검색 결과 재구성 6개 서비스를 직접 단위 테스트하는 파일은 `tests/unit/test_p0_reconstruction.py`가 유일함.

| UT ID | 테스트 항목 | 구현 여부 | 대응 테스트 / 미흡·누락 사유 |
|---|---|---|---|
| `UT-CLN-001` | 말단 가지 제거 | **미구현** | `test_edge_cleanup_keeps_closed_square_edges`(L226)는 가지 없는 닫힌 사각형만 시험 |
| `UT-CLN-002` | 반복 말단 제거 (열린 사슬) | **미구현** | 테스트 없음 |
| `UT-CLN-003` | 면별 상태 분리 | **미구현** | 테스트 없음 |
| `UT-FAC-001` | 삼각형·사각형 면 추적 | **부분 구현** | `test_face_tracer_builds_closed_square_loop`(L247): 사각형만 시험, 삼각형 및 루프 방향(양의 면적) 미검증 |
| `UT-FAC-002` | 오목한 단순 루프 | **미구현** | 테스트 없음 |
| `UT-FAC-003` | 시작 정점 조기 복귀 | **미구현** | 테스트 없음 (소스 로직은 간선 기반 종료로 동작) |
| `UT-FAC-004` | 내부 구멍 (`UNSUPPORTED`) | **미구현** | 테스트 없음 + **소스 결함 `P4-01`** |
| `UT-FAC-005` | 자기교차 루프 거부 | **미구현** | 테스트 없음 + **소스 결함 `P4-04`** |
| `UT-FAC-006` | exterior complement 검증 | **부분 구현** | `test_ut_fac_006_*`(L849, L859): T02 정상 및 `force_outside=-1` 모킹만 검증; 상쇄 불일치·`UNCERTAIN` 전파·실제 중첩 루프 누락 + **소스 결함 `P4-01`** |
| `UT-FCL-001` | 고립 면 제외·블록 금지 | **부분 구현** | `test_face_cleanup_excludes_isolated_face`(L265): `FAILED`만 확인, 진단 코드 미확인 |
| `UT-FCL-002` | 연쇄 면 제거 (고정점·기록) | **미구현** | 테스트 없음 (부분 생존 + 연쇄 제외 케이스 미검증) |
| `UT-BKT-001` | 정상 모서리 상쇄 | **미구현** | `test_edge_cancellation_bucket_and_block_tracer`(L272)는 1면만 추가해 `not is_empty()`만 확인; 6면 폐합 상쇄·출처 보존 미검증 |
| `UT-BKT-002` | 같은 방향 중복 진단 | **미구현** | 테스트 없음 + **소스 결함 `P4-02`** |
| `UT-BKT-003` | 4회 사용 합 0 비다양체 차단 | **미구현** | 테스트 없음 + **소스 결함 `P4-02`** |
| `UT-BLK-001` | 두 면 쐐기 방향 (볼록/오목) | **미구현** | 테스트 없음 (소스 각도 공식 자체는 정합) |
| `UT-BLK-002a` | 구조적 각도 동률 (`UNSUPPORTED`) | **부분 구현** | `test_structural_angle_tie_is_unsupported`(L679): 공면 중복만 비공개 `_candidate_result`로 검증; 3면 비공면 공유·진단코드·공개 API 미검증 |
| `UT-BLK-002b` | 수치적 근접 동률 (`UNCERTAIN`) | **부분 구현** | `test_numerical_angle_tie_is_uncertain`(L694): 비공개 `_candidate_result`만 호출; 진단코드·공개 API 미검증 + **`delta <= 1e-2*angle_rad` 결함 `P4-06`** |
| `UT-BLK-003` | 추적 정체 / `maximum_trace_steps` | **부분 구현** | L285~302에서 단일 면 `FAILED`만 확인; `BLOCK_TRACE_STALLED` 코드, 상태 반복 정체, `RESOURCE_LIMIT` 미검증 |
| `UT-BLK-004a` | 자기 반전 배제 (막다른 절리 끝단) | **미구현** | 명시적 슬릿 끝단 배치 및 `BLOCK_TRACE_STALLED` 단언 없음 |
| `UT-BLK-004b` | 공면 중복 패치 영각 ($\theta=0$) | **미구현** | 테스트 없음 |
| `UT-BLK-004c` | 극미세 예각 쐐기 ($\theta \in (0,\delta_\theta)$) | **미구현** | 테스트 없음 + **소스 결함 `P4-06`** |
| `UT-BLK-005a` | 미상쇄 모서리 결정론 순서 / 명명 반전 | **부분 구현** | `test_face_use_total_order_is_independent_of_input_and_id_order`(L524): 단일 사면체만 검증해 다중 셸·FIFO 백트래킹·1순위 단일 후보 미검증 + **소스 결함 `P4-05`** |
| `UT-BLK-005b` | 양자화 경계점·`-0.0`·`h=0` | **부분 구현** | `test_coordinate_quantization_boundaries_and_zero_normalization`(L551): 비공개 `_coordinate_key`만 검증; `|c|/h > 2**52` 및 공개 `trace_shells` 미검증 |
| `UT-BLK-005c` | 양자화 셀 충돌 / 동일 최소 모서리 / 완전 동률 | **부분 구현** | `test_complete_face_use_tie_uses_source_contract`(L767): 사례 3 타 출처 `UNSUPPORTED`만 검증; 사례 1(0.2h 서브그리드 충돌)·사례 2(동일 최소 모서리)·사례 3 동일 출처 `FAILED` 누락 |
| `UT-BLK-005d` | 모서리 반전·루프 회전·방향 반전 키 불변 | **부분 구현** | `test_face_use_key_is_loop_rotation_and_orientation_canonical`(L712): 비공개 `_face_use_key`로 사례 2·3만 검증; 사례 1(`_edge_key`) 및 공개 `trace_shells` 셸 순서 불변성 미검증 |
| `UT-SHL-001` | 단일 외곽 셸 | **부분 구현** | `test_tetrahedron_block_trace_grouping_and_classification`(L337): 사면체로 간접 확인; `interior_point_xyz_by_shell` 내부 검증 및 정육면체 미검증 |
| `UT-SHL-002` | 정점 평균 외부인 오목 형상 | **미구현** | 테스트 없음 + **소스 결함 `P4-07`** |
| `UT-SHL-003` | 내부 셸 (`UNSUPPORTED_MULTIPLE_SHELLS`) | **미구현** | 테스트 없음 + **소스 결함 `P4-03`** |

---

## 4. 적정하게 구현·검증된 항목 요약

1. **면별 독립 dead-end 정리의 기본 논리** (`edge_cleanup.py:17-87`): `surface_id`별로 `active_set`과 인접 그래프를 분리해 차수 $\le 1$ 말단 모서리를 고정점까지 반복 제거하며, 원본 `EdgeNetwork`를 변경하지 않는다.
2. **Half-edge CCW 좌측 면 회전 규칙 및 간선 기반 종료 조건** (`face_tracing.py:146-255`): 국부좌표 `(p - origin) @ basis` 투영(열 기준 직교 기저 `transforms.py`와 정합), `atan2` CCW 정렬, 역방향 모서리 직전 시계방향 선택 `(reverse_position - 1) % len`, 시작 방향성 모서리 복귀 종료(시작 정점 조기 종료 방지), `maximum_trace_steps` 초과 시 `RESOURCE_LIMIT` 반환이 정확하다.
3. **면 후보 정리의 동시 일괄 고정점 제거** (`face_cleanup.py:34-82`): 한 패스에서 제거 대상 `excluded_in_pass`를 먼저 모두 수집한 뒤 일괄 적용하여 입력 순서 의존성을 제거했고, 잔여 활성 면이 0개일 때 `FAILED`로 블록 생성을 차단한다.
4. **블록 추적 회전각 $\theta_i$ 수식·부호 및 다중 공유 모서리 필터 방향** (`block_tracing.py:330-385`, `522-550`): `r0 = cross(n0, e)`, `ri = cross(ni, -e)`, `atan2(dot(e, cross(ri, r0)), dot(r0, ri))` 공식과 부호가 `03 §15.1` 및 볼록($\pi/2$)·공면($\pi$)·오목($3\pi/2$)·자기반전($0$) 쐐기 기하와 정확히 일치하며, `comment.md` ①에 따라 기준 면 지지 평면을 제외한 비공면 후보 평면이 2개 이상일 때만 `UNSUPPORTED_MULTI_SURFACE_EVENT`로 차단한다.
5. **방향 정규화 기하 전순서 키의 기본 구조 및 `-0.0` 정규화·양자화 공식** (`block_tracing.py:20-71`, `212-313`): `norm_zero`, `floor(c/h + 0.5)` 양자화, `h <= 0` 및 `|c|/h > 2**52` 원시 `float64` 폴백, 무방향 루프 키 `S(loop_geom)` + `loop_dir_bit` + 법선 키 구조가 `03 §15.1` 및 `UT-BLK-005b/d`의 핵심 공식과 부합한다.
6. **국소 원점 이동 부호 체적 계산 및 내향 법선 이진 축소 골격** (`shell_grouping.py:132-144`, `262-290`): 첫 삼각형 정점을 공통 기준점으로 이동해 대좌표 평행이동 불변성(`test_shell_grouping_signed_volume_is_translation_invariant`)을 확보했고, `0.25 * min(inradius, minimum_extent)`에서 최대 41회 이진 축소 및 `10 * position_residual_m` 하한 가드가 구현되어 있다.
7. **사면체 기준 E2E 단위 경로** (`test_p0_reconstruction.py:337-385`, `524-548`): 유효 사면체에 대해 `FaceCleanup -> BlockTracer -> ShellGrouper -> RegionClassifier` 정상 연결 및 ID/배열 순서 반전 불변성이 검증되어 있다.
