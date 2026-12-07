# Phase 3 (P0-03: Normalization, Vertex Registry, Edge Network, Interface Builder) 코드 및 테스트 적정성 감사 보고서

- **대상 저장소**: `07_DFN_lib_new`
- **기준 문서**: `spec/03_DesignSpec.md` (§2.1, §3.4, §4.3~4.11, §5.1, §9.1, §11.1, §11.2, §18.1), `spec/04_Test_Verification.md` (§7.6~§7.8, §7.11), `spec/2026-12-06/WorkLog.md`
- **집계**: 총 **17건** (Critical **5** / High **8** / Medium **3** / Low **1**)

---

## 1. 검토 파일 목록

### 감사 대상 소스·테스트 파일 (전문 열독)
| 구분 | 상대 경로 | 줄 수 |
|---|---|---:|
| 소스 | `src/rockblocks/normalization/service.py` | 212 |
| 소스 | `src/rockblocks/topology/vertices.py` | 224 |
| 소스 | `src/rockblocks/topology/edges.py` | 184 |
| 소스 | `src/rockblocks/topology/interfaces.py` | 134 |
| 테스트 | `tests/unit/test_p0_topology.py` | 341 |

### 참조 스펙 및 연계 확인 파일
| 구분 | 상대 경로 | 확인 범위 |
|---|---|---|
| 스펙 | `spec/03_DesignSpec.md` | §2.1, §3.4, §4.3~4.11, §5.1, §9.1(`normalization/service.py`), §11.1(`topology/vertices.py`), §11.2(`topology/edges.py`), §18.1(`topology/interfaces.py`) |
| 스펙 | `spec/04_Test_Verification.md` | §7.6(`UT-NRM-001~004`), §7.7(`UT-VTX-001~004`), §7.8(`UT-EDG-001~004`), §7.11(`UT-IFC-001~003`) |
| 로그 | `spec/2026-12-06/WorkLog.md` | 전문 (426줄, P0-03 및 P0-07A~F 항목) |
| 연계 | `src/rockblocks/normalization/policy.py`, `src/rockblocks/domain/{geometry,source,working,intersections,topology,blocks,enums,provenance}.py`, `src/rockblocks/application/{config,pipeline}.py`, `src/rockblocks/intersections/trace_network.py`, `src/rockblocks/geometry/backend/{protocol,python_backend}.py`, `src/rockblocks/verification/input_checks.py`, `src/rockblocks/reconstruction/region_classification.py`, `tests/fixtures/builders.py` | 계약·호출 관계·테스트 현황 교차 검증 |

---

## 2. 발견 결함 목록

### `P3-01` — `NormalizationService.prepare()`가 `hole_loops_uv`를 무음 삭제함
- **심각도**: High
- **위치**: `src/rockblocks/normalization/service.py:119-123`, `145-149`
- **결함 주체**: 소스
- **상세 내용 및 근거**:
  - `joint.region`과 `boundary.region`을 `PolygonRegion`으로 복사할 때 `hole_loops_uv=()`를 하드코딩하여 입력에 구멍 루프(`hole_loops_uv`)가 존재해도 `OperationStatus.UNSUPPORTED`(`UNSUPPORTED_GEOMETRY`)로 차단하지 않고 조용히 삭제한 뒤 `SUCCESS`를 반환함.
  - `ReconstructionPipeline.run()` 경유 시 `check_source_model()`(`verification/input_checks.py:66`)이 사전 차단하지만, `NormalizationService.prepare()` 단독 호출 시 P0 구멍 미지원 계약(`03_DesignSpec.md` §2.1)과 데이터 무결성이 깨짐.
- **권장 수정 방향 및 담당**:
  - `joint.region.hole_loops_uv` 및 `boundary.region.hole_loops_uv`가 비어 있지 않으면 `OperationStatus.UNSUPPORTED` + `UNSUPPORTED_GEOMETRY` 반환(확장 단계에서 구멍 허용 시 각 hole loop에도 `unit_scale` 적용).
  - **담당**: Copilot

### `P3-02` — `NormalizationService.prepare()`의 루프 방향 정리·형상/좌표계 검증 누락
- **심각도**: High
- **위치**: `src/rockblocks/normalization/service.py:80-157`
- **결함 주체**: 소스 (스펙 불일치 포함)
- **상세 내용 및 근거**:
  - `03_DesignSpec.md` §9.1 `prepare()` 처리 순서 3~4번("루프 방향 정리", "지지 평면과 국부좌표 확인")과 §4.5 `PolygonRegion` 조건("외곽 루프는 국부좌표계에서 CCW. 입력 어댑터가 반대 방향을 읽었으면 작업 기하 준비 단계에서 정리한다")이 구현되지 않음.
  - `outer_loop_uv`가 국부좌표계에서 시계 방향(CW)으로 입력돼도 반전 정리하지 않고 그대로 통과시킴(`SV-I03`의 `reverse_region_orientation`은 basis와 loop를 동시 반전해 CCW를 유지하므로 CW 입력을 검증하지 못함).
  - 또한 (a) `boundary.region`에 대해서는 `outer_loop.shape[0] < 3` 검사조차 없고(134~157행), (b) 퇴화 영면적 다각형, (c) P0 미지원 비볼록/자기교차 다각형, (d) `LocalFrame.basis_xyz`의 좌수 좌표계($\det(B) < 0$, `LocalFrame.__post_init__`은 직교성만 검사) 여부를 전혀 검증하지 않음.
- **권장 수정 방향 및 담당**:
  - `prepare()`에서 `det(basis_xyz) > 0` 확인, 외곽 루프 부호 면적 계산 후 퇴화면 `FAILED`(`INPUT_DEGENERATE_FACE`), CW면 CCW로 정규화(단, `basis_xyz`와 함께 일관성 유지), P0에서 비볼록·자기교차 다각형이면 `UNSUPPORTED`/`FAILED` 반환.
  - **담당**: Copilot

### `P3-03` — 단위 변환 `ChangeRecord`의 경계면 출처·영향 객체·변환 배율 누락
- **심각도**: Medium
- **위치**: `src/rockblocks/normalization/service.py:159-175`
- **결함 주체**: 소스
- **상세 내용 및 근거**:
  - `unit_scale != 1.0`일 때 생성하는 `ChangeRecord`의 `source_ids`가 `tuple(joint.source_id for joint in source.joints)`만 포함하여, 동일하게 `unit_scale`로 스케일링된 `source.solid.boundary_faces`의 `source_id`가 완전히 누락됨(예: 절리가 없는 암반 외피를 `mm`/`cm`로 입력하면 `source_ids == ()`).
  - `affected_object_refs=()`로 비워 두었으며, `03_DesignSpec.md` §3.4("변환 배율은 `ChangeRecord`와 실행 기록에 남긴다")와 달리 `description`에 수치 배율(`unit_scale`, 예: `0.001`)이 기록되지 않음.
- **권장 수정 방향 및 담당**:
  - `source_ids`에 경계면과 절리의 모든 `source_id`를 포함하고, `affected_object_refs`에 생성된 `SurfaceId` 참조를 기록하며, `description`에 명시적 변환 배율(`unit_scale`)을 포함.
  - **담당**: Copilot

### `P3-04` — `NormalizationService.propose_vertex_merge()`가 무동작 스텁으로 구현됨
- **심각도**: Medium
- **위치**: `src/rockblocks/normalization/service.py:186-193`
- **결함 주체**: 소스 (스펙 불일치)
- **상세 내용 및 근거**:
  - `03_DesignSpec.md` §9.1(1628~1632행)은 P0에서 `propose_vertex_merge()`가 (1) 보정 불필요 → 빈 제안 성공, (2) 보정 필요하나 정책상 금지 → 실패/불확실, (3) 미구현 보정 → 미지원을 구분하도록 규정함.
  - 실제 구현은 `del events, working, context; return OperationResult.ok(())`로 모든 입력을 무시하고 항상 "보정 불필요"를 반환함. `VertexRegistry.__init__`이 `self.normalization`을 주입받으나(`vertices.py:34`) 실제로 호출하는 곳도 없음.
- **권장 수정 방향 및 담당**:
  - P0 근접 사건/정책 위반(예: `UT-NRM-003` 연쇄 근접 포함)을 탐지해 3가지 상태를 구분 반환하도록 구현하고 `VertexRegistry`와 연동하거나, 스펙상 책임을 `VertexRegistry`와 명확히 정리.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

### `P3-05` — `VertexRegistry.build()`가 `solve_three_planes()`와 `working.surfaces`를 전혀 사용하지 않음 (`UT-VTX-001`, `UT-VTX-003` 핵심 계약 미구현)
- **심각도**: Critical
- **위치**: `src/rockblocks/topology/vertices.py:33-34`, `58-195`
- **결함 주체**: 둘 다 (소스 미구현 + 테스트 누락)
- **상세 내용 및 근거**:
  - `self.backend`는 33행에 저장만 되고 `build()`에서 단 한 번도 호출되지 않으며, `working`도 42행 revision 비교 외에 `working.surfaces`를 전혀 참조하지 않음.
  - `03_DesignSpec.md` §11.1 규칙 1("3개 지지 면 조합 `frozenset({S_a, S_b, S_c})`로 사건을 묶고 `solve_three_planes()` 해 $\mathbf{x}^*$로 단일 전역 정점을 확정. 그룹 내 편차가 $(\varepsilon_p, 10\varepsilon_p]$이면 `UNCERTAIN`, $> 10\varepsilon_p$이면 `FAILED`(`VERTEX_MERGE_CONFLICT`), 한 선을 공유하면 `UNSUPPORTED`(`UNSUPPORTED_MULTI_SURFACE_EVENT`)")이 전부 누락됨.
  - **반례 1 (`UT-VTX-003` 비독립 3평면)**: $x=0, y=0, x+y=0$ 세 평면이 z축을 공유할 때 `(0,0,0)`과 `(0,0,1e-11)`의 두 사건(`incident_surface_ids=(1,2,3)`)을 넣으면 `distance=1e-11 <= 1e-10` 및 동일 면 집합 조건을 통과해 **`SUCCESS`로 강제 병합**함(단일 사건도 `SUCCESS`).
  - **반례 2 (`VERTEX_MERGE_CONFLICT` 미탐지)**: 동일한 독립 3면 `(1,2,3)` 사건 두 개가 `(0,0,0)`과 `(1e-6,0,0)`으로 $10\varepsilon_p$ 초과 이탈해도 `close_matches`가 비어 있어 **`FAILED`(`VERTEX_MERGE_CONFLICT`) 대신 서로 다른 정점 2개를 만들고 `SUCCESS` 반환**.
  - **반례 3 (임의 대표좌표)**: 해석해 $\mathbf{x}^*$ 대신 좌표 사전순 첫 후보의 `existing.xyz`(191행)를 그대로 대표좌표로 사용.
- **권장 수정 방향 및 담당**:
  - 3면 사건을 `frozenset({S_a, S_b, S_c})`로 그룹화하고 `working.surfaces`에서 지지 평면을 조회해 `self.backend.solve_three_planes()` 호출, 해 $\mathbf{x}^*$ 기준 잔차 3구간($\le\varepsilon_p$ / $(\varepsilon_p,10\varepsilon_p]$ / $>10\varepsilon_p$)으로 확정·`UNCERTAIN`·`FAILED`(`VERTEX_MERGE_CONFLICT`) 처리 및 비독립 평면 상태 전파.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

### `P3-06` — `VertexRegistry.build()`가 확정 정점에 대한 제4절단면 교차·근접 검사를 수행하지 않음 (`UT-VTX-004`, `SV-D01` 누락)
- **심각도**: Critical
- **위치**: `src/rockblocks/topology/vertices.py:58-224`
- **결함 주체**: 둘 다 (소스 미구현 + 테스트 불완전)
- **상세 내용 및 근거**:
  - `03_DesignSpec.md` §11.1 규칙 3은 모든 확정 정점 $\mathbf{v}$에 대해 참여 면 집합 외의 절단면 $S_d \in \text{working.surfaces}$와의 평면 수직 거리 $d_{\text{plane}}$ 및 `point_in_surface()` 포함 여부를 검사하여, $d_{\text{plane}} \le \varepsilon_p$이고 내부/경계이면 `UNSUPPORTED`(`UNSUPPORTED_MULTI_SURFACE_EVENT`), $\varepsilon_p < d_{\text{plane}} \le 10\varepsilon_p$ 또는 `point_in_surface`가 `UNCERTAIN`이면 `UNCERTAIN`(`UNCERTAIN_GEOMETRIC_PREDICATE`)을 반환하도록 규정함.
  - 현재 코드는 입력 `event.incident_surface_ids`가 이미 4개 이상이거나(62행), $\le \varepsilon_p$ 병합 후 합집합이 4개 이상인 경우(150행)만 감지함.
  - **반례**: 정육면체 꼭짓점 $(0,0,0)$($S_1, S_2, S_3$)에 제4절리 $S_4$가 $d_{\text{plane}} = 5\times 10^{-10}\text{ m}$(Gray Zone)로 스쳐 지나가거나, `trace` 교차 이벤트에 $S_4$가 등록되지 않은 채 $S_4$가 $(0,0,0)$을 통과할 때 `vertices.py`는 `working.surfaces`를 검사하지 않으므로 **`SUCCESS`로 누락 통과**함.
- **권장 수정 방향 및 담당**:
  - 모든 확정 정점에 대해 `surface.surface_id not in vertex.incident_surface_ids`인 `working.surfaces`를 대상으로 `self.backend.point_in_surface(vertex.xyz, surface.region)`(또는 평면 거리 + 면 포함 판정)을 수행하여 `0`/`1`이면 `UNSUPPORTED`(`UNSUPPORTED_MULTI_SURFACE_EVENT`), `UNCERTAIN`이면 그대로 전파.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

### `P3-07` — `VertexRegistry.build()`가 교집합이 1개 이상인 서로 다른 출처의 근접 끝점을 거리만으로 강제 병합함 (`UT-VTX-002` 위반)
- **심각도**: Critical
- **위치**: `src/rockblocks/topology/vertices.py:148-176`
- **결함 주체**: 둘 다 (소스 로직 결함 + 테스트 커버리지 부족)
- **상세 내용 및 근거**:
  - 162~163행: `if set(existing.incident_surface_ids) & set(candidate.incident_surface_ids): pass` 로직 때문에, 두 후보가 $\le \varepsilon_p$ 거리에 있고 합집합 크기가 3 이하이며 공통 면 ID가 1개라도 있으면 무조건 단일 정점으로 병합함.
  - `03_DesignSpec.md` §11.1 규칙 2·4는 2면 끝점 $(S_a, S_b)$은 해당 두 면을 **모두 포함하는 삼중 교점**과 $\le \varepsilon_p$일 때만 귀속시키며, 서로 다른 출처의 근접 끝점을 거리만으로 합치는 것을 금지함.
  - **반례**: 동일 경계면 $S_1$ 위에서 두 평행(또는 미세 분리된) 절리 $S_2, S_3$의 끝점 $(1,2)$와 $(1,3)$이 $5\times 10^{-11}\text{ m} \le \varepsilon_p$ 거리에 위치하면, 교집합 `{1}`이 비어 있지 않고 합집합 `{1,2,3}` 크기가 3이므로 **$S_2, S_3$가 평행하여 교점이 존재하지 않는데도 하나의 3면 정점 `(1,2,3)`으로 강제 병합하고 `SUCCESS` 반환**함.
- **권장 수정 방향 및 담당**:
  - 삼중 교점(3면) 먼저 정규화한 뒤, 2면 끝점은 `set(endpoint.surfaces).issubset(triple_vertex.surfaces)`인 경우에만 거리 $\le \varepsilon_p$ 귀속 허용; 그 외 서로 다른 출처의 두 정점이 $\le \varepsilon_p$이면 `UNSUPPORTED`(`UNSUPPORTED_MULTI_SURFACE_EVENT`), $(\varepsilon_p, 10\varepsilon_p]$이면 `UNCERTAIN`.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

### `P3-08` — `VertexRegistry.build()` 그리디 클러스터링의 `close_matches[0]` 편향, 회전 비불변성 및 연쇄 병합 허용
- **심각도**: High
- **위치**: `src/rockblocks/topology/vertices.py:102-195`
- **결함 주체**: 소스
- **상세 내용 및 근거**:
  - **결함 A (`close_matches[1:]` 무시)**: 114~133행에서 `distance <= 10.0 * epsilon`인 모든 기존 정점을 `close_matches`에 모은 뒤 **`close_matches[0]`만 검사**하고 나머지를 버림.
    - **반례**: $v_0=(0,0,0)$ `(1,2,3)`, $v_1=(0, 1.05\times 10^{-9}, 0)$ `(4,5,6)`($d=10.5\varepsilon_p > 10\varepsilon_p$로 둘 다 생성) 후 후보 $c=(10^{-11}, 0.6\times 10^{-10}, 0)$ `(1,2,3)`이 들어오면 `close_matches`에 $v_0(0.61\varepsilon_p)$와 $v_1(9.90\varepsilon_p)$가 모두 잡히지만 `close_matches[0]`만 보고 $v_0$에 병합해 **$v_1$과의 Gray Zone 충돌을 무음 누락**함.
  - **결함 B (좌표축 정렬 의존·회전 비불변·연쇄 병합)**: 102~110행에서 `(x, y, z)` 사전순 정렬 후 첫 원소를 중심점으로 고정하고 순차 병합함.
    - **반례**: 동일 출처 세 점 $A=(0.1\varepsilon_p, -0.8\varepsilon_p, 0)$, $B=(0, 0, 0)$, $C=(0.1\varepsilon_p, +0.8\varepsilon_p, 0)$에서 $d(A,B)=d(B,C)\approx 0.806\varepsilon_p \le \varepsilon_p$, $d(A,C)=1.6\varepsilon_p > \varepsilon_p$. 현재 배치에서는 $B$가 $x=0$으로 첫 번째 정렬되어 $A, C$가 모두 $B$에 병합됨(`SUCCESS` — $d(A,C)>\varepsilon_p$인 두 점이 연쇄 병합됨). 반면 좌표계를 z축 기준 90° 회전하면 $A$가 먼저 정렬되어 $C$가 $d=1.6\varepsilon_p$로 `UNCERTAIN` 반환.
- **권장 수정 방향 및 담당**:
  - `P3-05`의 3면 해석해 정규화 후, 확정 정점 집합 전체에 대해 모든 쌍의 거리를 대칭·순서 독립적으로 검사하여 $\le \varepsilon_p$ / $(\varepsilon_p, 10\varepsilon_p]$ 충돌 및 연쇄 병합을 일괄 판정.
  - **담당**: Copilot

### `P3-09` — `EdgeNetworkBuilder.build()`가 `VertexTable` 내 중간 정점 및 `PointContact` 이벤트를 무시하고 누락·이탈 이벤트를 무음 스킵함 (`UT-EDG-003` 위반)
- **심각도**: High
- **위치**: `src/rockblocks/topology/edges.py:90-121`
- **결함 주체**: 둘 다 (소스 결함 + `UT-EDG-003` 테스트 전무)
- **상세 내용 및 근거**:
  - 90~94행은 `trace_network.events` 중 `int(trace.trace_id) in event.incident_trace_ids`인 항목만 순회해 분할점을 수집함.
  - **반례 1 (`VertexTable` 유효 정점·`PointContact` 미분할)**: `TraceNetworkBuilder.build()`(`intersections/trace_network.py:46`)는 모든 `PointContact`를 `incident_trace_ids=()`로 생성함. 또한 단위 테스트나 선분 끝점 병합으로 `VertexTable`에 trace 내부에 놓이는 유효 정점이 존재해도 `event.incident_trace_ids`에 해당 `trace_id`가 없으면 분할되지 않아 **모서리 내부에 미분할 정점이 잔존**함(`03_DesignSpec.md` §11.2 불변조건 및 `UT-EDG-003` 위반).
  - **반례 2 (무음 스킵)**: 112~113행에서 해당 `trace_id`를 명시적으로 참조하는 `event`의 수직 거리 `midpoint_distance > epsilon`이어도 진단 없이 `continue`하며, 115행에서 `find_vertex(event.xyz)`가 `None`(정점 누락)이어도 진단 없이 건너뜀.
- **권장 수정 방향 및 담당**:
  - (1) `trace_events`에 속한 사건이 선분 이탈(`midpoint_distance > epsilon`: Gray Zone이면 `UNCERTAIN`, 초과면 `FAILED`/`INVALID_EDGE_INCIDENCE`) 또는 `VertexTable` 미존재(`vertex_id is None`)이면 즉시 중단; (2) `VertexTable`의 모든 정점에 대해서도 trace 내부 포함(`0 < t < 1`, 수직 거리 $\le \varepsilon_p$ / Gray Zone) 여부를 검증해 누락 없이 분할하거나 불확실/오류 진단.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

### `P3-10` — `EdgeNetworkBuilder.build()`의 정점 조회 모호성, 동일 정점 순서 충돌 미검출, 분할 후 영길이/Gray Zone 미검사
- **심각도**: High
- **위치**: `src/rockblocks/topology/edges.py:40-44`, `49-88`, `122-170`
- **결함 주체**: 소스
- **상세 내용 및 근거**:
  - **결함 A (`find_vertex` 모호성·Gray Zone 미검사, 40~44행)**: `distance <= epsilon`인 첫 정점을 임의 반환하며, 복수 정점 매칭이나 최근접 정점이 $(\varepsilon_p, 10\varepsilon_p]$에 있는 Gray Zone을 검사하지 않음.
  - **결함 B (중복 `vertex_id` 순서 충돌, 122~130행)**: `split_points = sorted(set(split_points), key=lambda item: item[0])`는 `(float, int)` 튜플로 중복 제거하므로, 동일 `vertex_id`가 근소하게 다른 `parameter`로 2회 등록되면(예: `[(0.0, v0), (0.4999, v2), (0.5000, v3), (0.5001, v2), (1.0, v1)]`) `(v2->v3)` 다음 `(v3->v2)`가 생성되어 순서 충돌(`INVALID_EDGE_INCIDENCE`, `03_DesignSpec.md` §11.2 4번) 대신 오진(`UNSUPPORTED_MULTI_SURFACE_EVENT`) 발생.
  - **결함 C (영길이·Gray Zone 검사 불완전, 49, 124~169행)**: trace 길이가 $(\varepsilon_p, 10\varepsilon_p]$인 Gray Zone을 `UNCERTAIN` 처리하지 않고 통과시키며, 분할 후 인접 정점 `(start_id, end_id)` 사이의 실제 물리 길이 `||v_end - v_start|| <= epsilon`을 전혀 검증하지 않음. 또한 모든 세그먼트가 스킵되어 `trace_created_edges`가 비어도 `trace_edge_ids[tid] = ()`로 `SUCCESS` 반환.
  - **결함 D (`trace_id` 중복 덮어쓰기 및 가변 dict, 37, 170행)**: 중복 `trace_id`가 있으면 170행이 이전 매핑을 무음 덮어쓰며, `trace_edge_ids`가 `MappingProxyType`이 아닌 가변 `dict`이고 키가 `TraceId` 대신 원시 `int`.
- **권장 수정 방향 및 담당**:
  - `find_vertex()`에 다중 매칭/Gray Zone 검사 추가, `vertex_id` 기준 중복 통합 및 단조 증가 순서 충돌(`INVALID_EDGE_INCIDENCE`) 검사, 분할 세그먼트 물리 길이 검사(`<= epsilon` → `FAILED`, Gray Zone → `UNCERTAIN`), 중복 `trace_id` 거부 및 `MappingProxyType` 불변 매핑 적용.
  - **담당**: Copilot

### `P3-11` — `InterfaceBuilder.build()`가 `working.surfaces`를 전혀 조회하지 않고 단일 사용 면을 무조건 `ORIGINAL_EXTERIOR`로 위조함
- **심각도**: Critical
- **위치**: `src/rockblocks/topology/interfaces.py:58-87`, `103-119`
- **결함 주체**: 둘 다 (소스 결함 + 테스트 부실)
- **상세 내용 및 근거**:
  - 58~61행에서 `working_surface_by_id` 딕셔너리를 구성해 놓고 **파일 전체에서 단 한 번도 사용하지 않음**(dead code).
  - 65~87행(`len(face_uses) == 1`): 해당 면의 지지 절단면(`working_surface_by_id`)이 실제로 `BoundaryRole.ORIGINAL_EXTERIOR`를 갖는지 확인하지 않고 **무조건 `BoundaryRole.ORIGINAL_EXTERIOR` + `exterior_region_ref="exterior"`를 부여**함.
  - **반례 1 (단측 절리면 위장)**: 내부 절리면(`working_surface.boundary_roles == frozenset()`)이 인접 블록 누락·부분 공유 결함 등으로 한쪽 블록에만 사용된 경우, `03_DesignSpec.md` §18.1("일반 절리 경계가 한쪽 블록만 갖고 외부 경계 출처도 없음 → 정상 공유면으로 처리하지 않는다")에 따라 반드시 `FAILED`(`INTERFACE_INCONSISTENCY`)여야 하나, 현재 코드는 이를 `ORIGINAL_EXTERIOR`로 위조하고 `SUCCESS` 반환.
  - **반례 2 (미존재 `FaceId` 무음 수용)**: `shell.face_uses`의 `face_id`가 `system.arrangement.faces`에 없어 `face is None`이어도(67, 103행) 오류를 내지 않고 `source_ids=()`인 `SharedInterface`를 생성함.
  - **반례 3 (`len(face_uses) == 2`의 역할·출처 미검증)**: 원래 외부 경계면(`ORIGINAL_EXTERIOR`)이 두 블록 사이에 공유돼도 116행에서 무조건 `JOINT_INTERFACE`로 덮어쓰며 `working`의 `source_ids`와 대조하지 않음.
- **권장 수정 방향 및 담당**:
  - `face is None`이면 즉시 `FAILED`(`INTERFACE_INCONSISTENCY` 또는 `INVALID_EDGE_INCIDENCE`) 반환; `face.support_surface_ids`로 `working_surface_by_id`를 조회해 실제 `boundary_roles` 및 `source_ids`를 검증하고, `len(face_uses) == 1`일 때 `BoundaryRole.ORIGINAL_EXTERIOR` 출처가 없으면 `FAILED`(`INTERFACE_INCONSISTENCY`) 반환.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

### `P3-12` — `InterfaceBuilder.build()`가 동일 블록의 양방향 면 사용(`block_a == block_b`)을 정상 `JOINT_INTERFACE`로 승인함
- **심각도**: Critical
- **위치**: `src/rockblocks/topology/interfaces.py:89-120`
- **결함 주체**: 둘 다 (소스 누락 + 테스트 누락)
- **상세 내용 및 근거**:
  - `len(face_uses) == 2` 분기에서 `orientation_a == orientation_b`만 검사하고 **`block_a == block_b`를 전혀 검사하지 않음**.
  - `03_DesignSpec.md` §18.1(2493, 2516행): "서로 다른 두 블록이 같은 FacePatch를 사용한다", "같은 블록의 내부 절리를 두 블록 사이의 접촉면으로 기록하지 않는다."
  - **반례**: 하나의 블록 셸이 동일 `FaceId(0)`을 `+1`과 `-1`로 두 번 사용하면(내부 슬릿/비다양체 셸 결함) `side_a.block_id == side_b.block_id`인 자기 자신과의 `SharedInterface`를 `JOINT_INTERFACE`로 생성하고 `SUCCESS` 반환.
- **권장 수정 방향 및 담당**:
  - `if block_a == block_b:`일 때 `OperationStatus.FAILED` + `INTERFACE_INCONSISTENCY` 반환.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

### `P3-13` — `InterfaceBuilder.build()`의 부분 공유(`UT-IFC-003`) 미감지, `cavity_shell_ids` 무시, 3블록 이상 상태 분류 부적절
- **심각도**: High
- **위치**: `src/rockblocks/topology/interfaces.py:32-55`, `64-133`
- **결함 주체**: 둘 다 (소스 미구현 + 테스트 누락)
- **상세 내용 및 근거**:
  - **부분 공유(`UT-IFC-003`) 미감지**: `block_faces`가 `FaceId` 정수 일치로만 집계하므로, 동일 지지면(`support_surface_ids`) 상에서 블록 A가 전체 면 패치 `FaceId(0)`을, 블록 B가 그 절반 면 패치 `FaceId(1)`을 사용해도 두 패치가 각각 `len(face_uses) == 1`이 되어 `P3-11`과 결합해 둘 다 `ORIGINAL_EXTERIOR`로 정상 통과함(`03_DesignSpec.md` §18.1 "한 면 일부만 공유되는데 하나의 전체 면으로 기록 금지, 공통 면 분할 불완전 진단 반환" 위반).
  - **`cavity_shell_ids` 무음 무시 (34~55행)**: `block.outer_shell_id`만 순회하고 `block.cavity_shell_ids`가 비어 있지 않아도 무시함(P0에서는 `UNSUPPORTED_MULTIPLE_SHELLS` 반환 필요).
  - **3블록 이상 공유 상태 (122~132행)**: 동일 2D 면 패치를 3개 이상 블록이 사용하는 것은 위상적 비다양체 모순인데 `OperationStatus.UNSUPPORTED`(`Severity.WARNING`)로 반환함(`FAILED` + `Severity.ERROR` + `INTERFACE_INCONSISTENCY`가 `03_DesignSpec.md` §3.6·§18.1에 부합).
- **권장 수정 방향 및 담당**:
  - `block.cavity_shell_ids` 존재 시 P0 `UNSUPPORTED`(`UNSUPPORTED_MULTIPLE_SHELLS`) 차단; 동일 지지면(또는 공면) 상의 서로 다른 `FacePatch`가 면적 중첩하는 부분 공유를 기하 변형 없이 감지하여 `FAILED`(`INTERFACE_INCONSISTENCY`) 진단; 3+ face uses를 `FAILED`(`Severity.ERROR`)로 정정.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

### `P3-14` — `NormalizationService` 단위 테스트 전무 및 `mm`/`cm` 단위 변환 검증 부재
- **심각도**: High
- **위치**: `tests/unit/test_p0_topology.py` 및 `tests/` 전체
- **결함 주체**: 테스트
- **상세 내용 및 근거**:
  - `tests/` 전체 검색 결과 `NormalizationService.prepare()`, `propose_vertex_merge()`, `apply_vertex_merge()`를 직접 호출하는 단위 테스트가 **0건**임(`test_p0_topology.py`에서는 `VertexRegistry` 생성자 인자로만 인스턴스화).
  - 전체 테스트 스위트(`unit`, `integration`, `system_verification`)의 모든 `SourceModel`이 `length_unit="m"`만 사용하여 `cm`, `mm` 단위 변환 경로가 한 번도 실행되지 않음.
- **권장 수정 방향 및 담당**:
  - `UT-NRM-001`(입력 보존 모드·원본 불변·`allow_coordinate_changes`/`allow_vertex_snapping`/`allow_coplanar_consolidation` 차단·`EllipseRegion`/구멍 차단), `UT-NRM-002`(`m`/`cm`/`mm` 동일 m 기하 변환·`basis_xyz` 단위 길이 보존·원본 단위 유지·`ChangeRecord` 검증), `UT-NRM-003`(A-B-C 근접 연쇄 병합 방지), `UT-NRM-004`(P0 `apply_vertex_merge` 미지원 계약 및 원본 불변) 테스트 추가.
  - **담당**: Gemini

### `P3-15` — `04_Test_Verification.md` 필수 단위 테스트 다수 미구현 (`UT-VTX-003`, `UT-EDG-001/003/004`, `UT-IFC-002/003` 등)
- **심각도**: High
- **위치**: `tests/unit/test_p0_topology.py:1-341`
- **결함 주체**: 테스트
- **상세 내용 및 근거**:
  - `test_p0_topology.py`에는 테스트 함수가 총 7개뿐이며, 아래 필수 검증 항목이 완전히 누락됨:
    - `UT-VTX-003` (비독립 세 평면: 한 선 공유 / 평행)
    - `UT-VTX-001` 보강 (실제 `working.surfaces` + $\le\varepsilon_p$ 미세 오차 해석해 통합, Gray Zone `UNCERTAIN`, $>10\varepsilon_p$ `VERTEX_MERGE_CONFLICT`)
    - `UT-VTX-002` 보강 (공통 면 1개 공유하는 `(1,2)` vs `(1,3)` 근접 끝점, Gray Zone `UNCERTAIN`, $>10\varepsilon_p$ 분리 유지)
    - `UT-VTX-004` 보강 (`working.surfaces` 제4면 통과 `UNSUPPORTED` 및 Gray Zone `UNCERTAIN`)
    - `UT-EDG-001` (x성분 0인 수직/수평 교선의 다중 정점 진행 방향 정렬)
    - `UT-EDG-003` (모서리 중간 유효 정점 분할 — 현재 `EdgeNetworkBuilder`에 `events`를 전달해 분할하는 테스트 자체가 0건)
    - `UT-EDG-004` (영길이 trace 및 동일 시작·끝 정점 진단)
    - `UT-IFC-002` (같은 방향 공유 → `INTERFACE_INCONSISTENCY`)
    - `UT-IFC-003` (부분 공유 → 진단 및 형상 무변경)
    - 공통: `REVISION_MISMATCH`, `VertexTable` 끝점 누락, 3개 이상 블록 공유, 동일 블록 이중 사용, 단측 절리면.
- **권장 수정 방향 및 담당**:
  - 누락된 모든 UT 및 경계/오류 계약을 실제 도메인 객체와 `WorkingModel.surfaces`로 구성해 `test_p0_topology.py`(또는 `test_p0_normalization.py` 분리)에 추가.
  - **담당**: Gemini

### `P3-16` — `test_p0_topology.py`의 더미 객체 사용, 허위 테스트명 및 불완전한 Assertion
- **심각도**: Medium
- **위치**: `tests/unit/test_p0_topology.py:96-121`, `186-294`, `296-341`
- **결함 주체**: 테스트
- **상세 내용 및 근거**:
  - **동적 더미 객체 사용(191~235, 247~281행)**: `IntersectionTrace`와 `Vertex` 대신 `type("Trace", (), {...})()`와 `type("Vertex", (), {...})()`를 사용함. 더미 `Vertex`에는 필수 필드인 `incident_surface_ids`, `incident_trace_ids`가 없고 `vertex_id`도 원시 `int`여서 실제 도메인 타입 계약 검증이 우회됨.
  - **허위 테스트명 및 미검증 필드(296~341행)**: 함수명이 `test_interface_builder_builds_shared_and_external_interfaces`인데 실제로는 2블록 공유면 `face_0` 1개만 생성하며 **외부 인터페이스(`ORIGINAL_EXTERIOR`)를 단 1건도 테스트하지 않음**. 또한 `working_model()`의 `surfaces`가 비어 있고, `boundary_roles`·`source_ids`·`face_id` assertion이 전부 빠져 있음.
  - **진단 코드 미검증·미사용 코드**: `test_vertex_registry_rejects_nearby_different_sources`(121행) 및 `test_edge_network_reverse_pairs_and_duplicate_trace_pair`(239행)가 `result.status`만 확인하고 `diagnostic.code`를 검증하지 않음; 187행과 243행의 `backend` 변수는 미사용.
- **권장 수정 방향 및 담당**:
  - 모든 더미 `type(...)`을 실제 `IntersectionTrace`, `Vertex`, `VertexId`로 교체하고, 외부 경계면(`ORIGINAL_EXTERIOR`)과 내부 공유면(`JOINT_INTERFACE`)을 실제 `WorkingModel.surfaces`와 함께 모두 검증하며, 실패/미지원 테스트에 진단 코드(`code`) assertion 추가.
  - **담당**: Gemini

### `P3-17` — 원시 `int` ID 혼용, 미사용 변수/import 및 함수 내 지연 import
- **심각도**: Low
- **위치**:
  - `src/rockblocks/topology/vertices.py:23-24`, `60`, `81`, `86`, `91`, `98`
  - `src/rockblocks/topology/edges.py:10`, `37`, `170`, `182-184`
  - `src/rockblocks/topology/interfaces.py:32`, `35`, `58`, `74`, `76`, `107`, `109`, `113`
  - `src/rockblocks/normalization/service.py:117`, `143`
- **결함 주체**: 소스
- **상세 내용 및 근거**:
  - `Vertex.incident_surface_ids`/`incident_trace_ids`, `EdgeNetwork.trace_edge_ids` 키, `SharedInterface.face_id`, `RegionSide.block_id`에 `NewType` 래퍼(`SurfaceId`, `TraceId`, `FaceId`, `BlockId`) 대신 원시 `int`를 저장함.
  - `edges.py:10`의 `EdgeLoop` import 미사용, `edges.py:182-184` `int_to_vertex_id` 및 `normalization/service.py:117, 143`의 루프 내부 반복 `from ... import ...`, `interfaces.py:32, 35`의 `shell_to_block` 미사용.
- **권장 수정 방향 및 담당**:
  - 상단 import 정리, 미사용 변수/import 제거, 도메인 ID 타입 일관 적용.
  - **담당**: Copilot

---

## 3. `04_Test_Verification.md` UT 항목별 구현 여부 매핑표

| UT ID | 검증 항목 | 소스 구현 여부 | 테스트 구현 여부 (`tests/unit/`) | 비고 / 관련 결함 |
|---|---|---|---|---|
| `UT-NRM-001` | 입력 보존 모드 | 부분 구현 | **미구현** | 단위 변환·원본 불변·정책 차단은 구현되었으나 구멍 무음 삭제(`P3-01`), 루프 방향/비볼록 미검증(`P3-02`), 테스트 0건(`P3-14`) |
| `UT-NRM-002` | 단위 변환 (`m`/`cm`/`mm`) | 부분 구현 | **미구현** | `origin_xyz`/`outer_loop_uv` 스케일링은 구현되었으나 `ChangeRecord`에 경계면 `source_ids`·배율 누락(`P3-03`), 전체 테스트에 `cm`/`mm` 0건(`P3-14`) |
| `UT-NRM-003` | 근접 연쇄 병합 방지 | **결함 있음** | **미구현** | `propose_vertex_merge` 스텁(`P3-04`), `VertexRegistry`는 좌표순 그리디 병합으로 A-B-C 연쇄 병합 허용(`P3-08`) |
| `UT-NRM-004` | 보정 후 revision | P0 범위 외 (차단만 구현) | **미구현** | P0 `apply_vertex_merge` `UNSUPPORTED` 차단 계약 테스트도 없음(`P3-14`) |
| `UT-VTX-001` | 동일한 일반 삼중 교점 | **결함 있음** | 부분 구현 | `solve_three_planes()` 미호출·`VERTEX_MERGE_CONFLICT` 미처리(`P3-05`); 테스트는 동일 좌표·빈 `WorkingModel`만 확인 |
| `UT-VTX-002` | 근접하지만 다른 교점 | **결함 있음** | 부분 구현 | 공통 면 1개 공유 끝점 `(1,2)` vs `(1,3)` 강제 병합(`P3-07`); 테스트는 분리된 1면 사건만 확인하고 코드/Gray Zone 미검증 |
| `UT-VTX-003` | 비독립 세 평면 | **미구현** | **미구현** | `solve_three_planes()` 미호출로 한 선 공유 3평면을 `SUCCESS` 병합(`P3-05`, `P3-15`) |
| `UT-VTX-004` | 네 면의 동일 점 교차 | 부분 구현 | 부분 구현 | 이벤트 4면·병합 4면만 검사; `working.surfaces` 제4면 통과·Gray Zone 검사 누락(`P3-06`) |
| `UT-EDG-001` | 진행 방향 정렬 | 부분 구현 | **미구현** | 매개변수 투영 `dot(p-s, d)/||d||^2`는 있으나 `events` 분할 테스트 자체가 없음(`P3-15`) |
| `UT-EDG-002` | 역방향 모서리 | 구현됨 | 부분 구현 | `reverse(reverse(e)) == e` 동작·테스트 존재; 단 테스트가 더미 객체 사용 및 `trace_edge_ids` 미검증(`P3-16`) |
| `UT-EDG-003` | 미분할 교점 | **결함 있음** | **미구현** | `VertexTable` 내 정점·`PointContact` 미분할 및 누락 이벤트 무음 스킵(`P3-09`, `P3-15`) |
| `UT-EDG-004` | 영길이 모서리 | 부분 구현 | **미구현** | trace 시작-끝 영길이·동일 정점은 차단하나 분할 세그먼트 길이 및 Gray Zone 미검사(`P3-10`), 테스트 전무(`P3-15`) |
| `UT-IFC-001` | 정상 공유면 | 부분 구현 | 부분 구현 | 2블록 반대방향 매칭 동작; 단 `working.surfaces` 미조회(`P3-11`), 동일 블록 이중 사용 미차단(`P3-12`), 테스트는 외부면·role·source 미검증(`P3-16`) |
| `UT-IFC-002` | 같은 방향 공유 | 구현됨 | **미구현** | `interfaces.py:91-102`에 `INTERFACE_INCONSISTENCY` 구현됨; 단위 테스트 전무(`P3-15`) |
| `UT-IFC-003` | 부분 공유 | **미구현** | **미구현** | 동일 지지면 부분 중첩 패치 감지 로직 전무, 오히려 양쪽을 `ORIGINAL_EXTERIOR`로 오분류(`P3-11`, `P3-13`, `P3-15`) |

---

## 4. 적정하게 구현·검증된 항목 요약

1. **원본 모델 불변성 및 기본 단위 스케일링 방향 (`normalization/service.py:76, 96-101, 136-141`)**:
   - `m`/`mm`/`cm` 변환 시 `readonly_float_array(...) * unit_scale`로 새 배열을 생성해 `SourceModel`을 변형하지 않으며, `origin_xyz`와 `outer_loop_uv`만 스케일링하고 `basis_xyz`의 정규직교성(단위 길이)은 보존함.
   - `policy.allow_coordinate_changes`, `allow_vertex_snapping`, `allow_coplanar_consolidation` 활성 시 `OperationStatus.UNSUPPORTED`로 명시 차단하고, `EllipseRegion` 절리 입력도 `UNSUPPORTED`로 차단함.
   - `apply_vertex_merge()`는 P0에서 `OperationStatus.UNSUPPORTED`로 안전 차단함.
2. **Revision 불일치 사전 차단 (`vertices.py:42-53`, `edges.py:22-33`, `interfaces.py:19-30`)**:
   - 3개 위상 빌더 모두 `model_revision` 불일치 시 즉시 `OperationStatus.FAILED` + `REVISION_MISMATCH`를 반환하도록 일관되게 구현됨.
3. **4면 이벤트 기본 차단 (`vertices.py:62-76, 150-161` 및 `test_p0_topology.py:124-183`)**:
   - 단일 `IntersectionEvent`에 4개 이상 면이 연결되거나, 두 3면 사건 병합 결과가 4개 이상 면이 되는 경우 `OperationStatus.UNSUPPORTED` + `UNSUPPORTED_MULTI_SURFACE_EVENT`를 반환하며 단위 테스트로 검증됨.
4. **역방향 모서리 쌍 및 중복 trace 쌍 차단 (`edges.py:131-168` 및 `test_p0_topology.py:186-293`)**:
   - 각 분할 세그먼트마다 `forward`/`reverse` 상호 참조 쌍을 생성하며, 서로 다른 두 trace가 동일 무방향 정점 쌍 `{v_a, v_b}`를 중복 생성하려 할 때 `OperationStatus.UNSUPPORTED`(`UNSUPPORTED_MULTI_SURFACE_EVENT`)로 차단함.
5. **공유면 동일 방향 충돌 차단 (`interfaces.py:91-102`)**:
   - 2개 `FaceUse`의 `orientation`이 같을 때 `OperationStatus.FAILED` + `INTERFACE_INCONSISTENCY`를 반환하는 분기가 구현되어 있음(단위 테스트 추가 필요).
6. **정점 ID 재부여 결정론 (`vertices.py:196-217`)**:
   - 최종 확정된 정점 목록을 좌표·참여 면·참여 선분 키로 정렬한 뒤 `VertexId(0..N-1)`을 순차 재부여하는 후처리 구조 자체는 적절함(단, 앞단 클러스터링의 회전 비불변 결함 `P3-08` 수정 필요).
