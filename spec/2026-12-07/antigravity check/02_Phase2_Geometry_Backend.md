# Phase 2 (P0-02: Python 기하 백엔드·공간 인덱스·교차 연산) 코드 및 테스트 적정성 감사 보고서

- **대상 저장소**: `07_DFN_lib_new`
- **기준 문서**: `spec/03_DesignSpec.md` (§4.3, §4.5, §4.9, §7, §8, §10), `spec/04_Test_Verification.md` (§7.4~§7.5, §7.7), `spec/2026-12-06/WorkLog.md`
- **집계**: 총 **16건** (Critical **5** / High **7** / Medium **3** / Low **1**)

---

## 1. 검토 파일 목록

### 소스 파일 (`src/rockblocks/`)
| 파일 경로 (상대경로) | 줄 수 | 비고 |
| --- | ---: | --- |
| `src/rockblocks/geometry/backend/protocol.py` | 97 | `GeometryBackend` Protocol |
| `src/rockblocks/geometry/backend/registry.py` | 39 | 백엔드 선택 및 `native` 미지원 계약 |
| `src/rockblocks/geometry/backend/native_backend.py` | 1 | 1줄 docstring만 존재 |
| `src/rockblocks/geometry/backend/python_backend.py` | 1,290 | `float64_residual_guarded` 백엔드 전체 |
| `src/rockblocks/geometry/spatial_index.py` | 37 | `BoundingBox`, `SpatialIndex`, `BoundingBoxIndex` |
| `src/rockblocks/intersections/surface_pairs.py` | 79 | `SurfaceIntersectionService` |
| `src/rockblocks/intersections/trace_network.py` | 108 | `TraceNetworkBuilder` |

### 테스트 및 참조 파일
| 파일 경로 (상대경로) | 줄 수 | 비고 |
| --- | ---: | --- |
| `tests/unit/test_p0_geometry_backend.py` | 918 | P0-02 단위 테스트 전체 |
| `tests/system_verification/invariance/test_p0_rigid_scale.py` | 155 | `UT-GEO-012` 시스템 검증 확인용 |
| `spec/03_DesignSpec.md` (§4.3, §4.5, §4.9, §7, §8, §10) | 4,414 | 설계 명세 대조 |
| `spec/04_Test_Verification.md` (§7.4~§7.5, §7.7) | 3,319 | UT 항목 대조 |
| `spec/2026-12-06/WorkLog.md` | 426 | P0-02, P0-07B/C/F 이력 확인 |

*(※ 호출 정합성 확인을 위해 `src/rockblocks/verification/block_checks.py:1-80`, `src/rockblocks/reconstruction/shell_grouping.py:320-365`, `src/rockblocks/topology/vertices.py:1-120` 일부 추가 열람)*

---

## 2. 발견 결함 목록

### [Critical]

#### `P2-01` — 공면 다각형 최단거리 함수의 선분 교차 미검출 및 단일 정점 검사로 면적 중첩을 빈 교차(`SUCCESS`)로 오판
- **심각도**: `Critical`
- **위치**: `src/rockblocks/geometry/backend/python_backend.py:96-150`, `307-340`
- **결함 주체**: `둘 다` (소스 수학 결함 + 테스트가 정점 `second[0]`이 `first` 경계에 걸치는 1개 배치만 검증)
- **상세 내용 및 수학적 반례**:
  - `_segment_segment_distance()` (`96-110`)는 두 선분이 실제로 교차(crossing)하는지 검사하지 않고 4개 끝점-선분 거리만 계산함.
  - `_polygon_polygon_distance_2d()` (`129-150`)는 두 다각형의 첫 정점 `first[0]`, `second[0]`만 내부 포함 검사함.
  - **반례 1 (십자형 `+` 중첩)**: `first = [-1, 1] × [-0.1, 0.1]`, `second = [-0.1, 0.1] × [-1, 1]`은 공면 면적 `0.04 m²`가 중첩되지만, `first[0]=(-1,-0.1) ∉ second`, `second[0]=(-0.1,-1) ∉ first`이고 모든 끝점-변 거리의 최솟값이 **`0.9 m > 10·ε_p`**가 되어 `intersect_surface_pair`가 `UNSUPPORTED_COPLANAR_OVERLAP` 대신 **빈 교차 `OperationStatus.SUCCESS`**를 반환함.
  - **반례 2 (정점 순환 회전)**: `first = [(0,0),(1,0),(1,1),(0,1)]`, `second = [(1.5,1.5),(0.5,1.5),(0.5,0.5),(1.5,0.5)]` (면적 `0.25 m²` 중첩) 역시 `first[0] ∉ second`, `second[0] ∉ first`, 끝점-변 최소거리 **`0.5 m`**가 되어 빈 교차 `SUCCESS`로 오판됨. 기존 `test_coplanar_overlap_is_unsupported_and_separation_is_success`는 우연히 `second[0]=(0.5, 0.0)`이 `first` 변 위에 있어서만 통과함.
- **권장 수정 방향 및 담당**:
  - `_segment_segment_distance`에 2D 선분 교차 판정(교차 시 `0.0` 반환)을 추가하고, 양쪽 다각형의 모든 정점 포함 검사(또는 SAT/GJK 기반 볼록 다각형 최단거리)로 교정. 십자형 중첩·정점 회전 반례 테스트 추가.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

#### `P2-02` — `intersect_traces`에서 무차원 선분 파라미터(`[0, 1]`)를 미터 단위 `ε_p`와 직접 비교
- **심각도**: `Critical`
- **위치**: `src/rockblocks/geometry/backend/python_backend.py:626-662`, `699-702`
- **결함 주체**: `둘 다` (소스 차원 오류 + 길이 `1 m` 선분만 테스트)
- **상세 내용 및 수학적 반례**:
  - **공선 분기 (`626-662`)**: `second_parameter_0/1`과 `overlap = end - start`는 `first` 길이 $L_1$로 정규화된 무차원 파라미터인데, 이를 `epsilon` (`position_residual_m`, 단위 `m`) 및 `10.0 * epsilon`과 직접 비교함.
    - 반례: $L_1 = 100\text{ m}$, $\varepsilon_p = 10^{-10}\text{ m}$일 때 실제 중첩 길이 $5\times 10^{-9}\text{ m} = 50\,\varepsilon_p$ (`UNSUPPORTED` 필수)가 파라미터 공간에서는 `5e-11 <= epsilon`으로 판정되어 **점 접촉 `SUCCESS`로 오판**됨. 반대로 실제 간극 $5\times 10^{-9}\text{ m}$ ($50\,\varepsilon_p$)로 분리된 공선 선분도 `end - start = -5e-11 >= -epsilon`이 되어 **허위 교차 이벤트를 생성**함.
    - 또한 음수 공선 간극의 Gray Zone `[-10·ε_p, -ε_p)`에 대한 `UNCERTAIN` 분기가 누락됨.
  - **비평행 분기 (`699-702`)**: `0.0 - epsilon <= first_parameter <= 1.0 + epsilon` 역시 무차원 파라미터를 미터 단위 `epsilon`과 비교함.
    - 반례: $L_1 = 1000\text{ m}$ (`SV-R04` `scale=1e3` 수준)이면 끝점 바깥 $5\times 10^{-8}\text{ m}$ ($500\,\varepsilon_p$) 지점을 교점으로 오판하고, $L_1 = 0.01\text{ m}$이면 끝점 반올림 오차 $5\times 10^{-12}\text{ m}$ ($0.05\,\varepsilon_p$)를 누락함. 또한 선분 밖 거리 $(\varepsilon_p, 10\,\varepsilon_p]$ 구간에 대한 Gray Zone `UNCERTAIN` 판정이 누락됨.
- **권장 수정 방향 및 담당**:
  - 공선 중첩/간극 길이를 `physical_overlap = (end - start) * first_direction_norm` (미터)으로 환산하고 3구간 가드(`> 10·ε_p -> UNSUPPORTED`, `(ε_p, 10·ε_p]` 및 `[-10·ε_p, -ε_p) -> UNCERTAIN`, `|d| <= ε_p -> 점 접촉`, `< -10·ε_p -> 빈 교차`) 적용.
  - 비평행 분기에서도 초과 거리 `max(0, -t1, t1-1)*L1`, `max(0, -t2, t2-1)*L2`를 미터 단위로 계산해 3구간 가드 적용.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

#### `P2-03` — `point_in_block`·`measure_shell`의 Fan Triangulation 사용으로 오목 면(L자 셸 등)에서 외부점을 경계(`0`)/`UNCERTAIN`으로 오판
- **심각도**: `Critical`
- **위치**: `src/rockblocks/geometry/backend/python_backend.py:1023-1030`, `1159-1160`
- **결함 주체**: `둘 다` (소스 fan triangulation + `UT-GEO-010` 오목 L자 셸 테스트 누락)
- **상세 내용 및 수학적 반례**:
  - `03_DesignSpec.md` §7.3 F (`1484`)는 `ear clipping` 삼각분할을 명시하고, `04_Test_Verification.md` `UT-GEO-010` (`778`)은 오목 L자 단일 셸의 `point_in_block` 검증을 필수 요구함.
  - 현재 두 메서드 모두 `(coords[0], coords[i], coords[i+1])` 단순 fan triangulation을 사용함.
  - **반례**: L자 상면($z=1$) 꼭짓점이 `v1=(2,0,1), v2=(2,1,1), v3=(1,1,1), v4=(1,2,1), v5=(0,2,1), v0=(0,0,1)` 순서일 때 fan 삼각형 `(v1, v3, v4)`(CW 뒤집힘)와 `(v1, v4, v5)`가 셸 외부 오목 절개 영역을 관통함.
  - `point_in_block` (`1176-1180`)이 이 가짜 삼각형까지의 거리 `_distance_point_triangle`을 계산하므로, 블록 밖 `0.4 m` 떨어진 외부점 `p = (1.4, 1.4, 1.0)`에 대해 최단거리 `0.0 <= ε_p`가 되어 **`-1`(외부) 대신 `0`(경계)을 반환**하고, `p = (1.4, 1.4, 1.0 + 5e-10)`에는 `UNCERTAIN`을 반환함.
- **권장 수정 방향 및 담당**:
  - 면의 국부 2D 평면 투영 기반 `ear clipping` 삼각분할 공용 헬퍼를 구현해 `measure_shell`과 `point_in_block`에 공통 적용하고, 오목 L자 셸의 여러 시작 정점 회전에 대해 `UT-GEO-010` 테스트 추가.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

#### `P2-04` — `_distance_point_triangle`의 `determinant > 1e-12` ($\text{m}^4$ 단위) 하드코딩으로 밀리미터(`scale=1e-3`) 및 얇은 삼각형에서 면 내부 거리 판정 붕괴
- **심각도**: `Critical`
- **위치**: `src/rockblocks/geometry/backend/python_backend.py:1279-1285`
- **결함 주체**: `둘 다` (소스 차원 오류 + 소규모/얇은 블록 경계 `point_in_block` 단위 테스트 누락)
- **상세 내용 및 수학적 반례**:
  - `determinant = ab_dot * ac_dot - ab_ac**2 = ||ab × ac||² = (2·Area)²`로 단위가 **$\text{m}^4$**임.
  - **반례 (`SV-R04` `scale=1e-3`)**: `1 mm` 정육면체를 8분할한 `0.5 mm` 서브블록 면 삼각형은 `||ab|| = ||ac|| = 5e-4 m`, `Area = 1.25e-7 m²`, **`determinant = (2.5e-7)² = 6.25e-14 <= 1e-12`**임 (`ToleranceConfig.degenerate_area_m2 = 1e-14 m²`에 해당하는 `4e-28`보다 `1e16`배 큰 임계값).
  - 따라서 `if determinant > 1e-12:`가 **항상 거짓**이 되어 면 내부 수직거리 계산(`1281-1284`)을 건너뛰고 3개 변 거리(`1286-1290`)로 떨어짐.
  - 결과적으로 면 중앙 경계점 `(2.5e-4, 2.5e-4, 0)`의 거리가 `0` 대신 `2.5e-4 m >> 10·ε_p`로 계산되어 **`0`(경계) 대신 `UNCERTAIN`**을 반환하고, 면에서 `5·ε_p` 안쪽 Gray Zone 점은 경계 가드를 우회하여 **`UNCERTAIN` 대신 `SUCCESS(+1)`로 오판**됨.
- **권장 수정 방향 및 담당**:
  - 라인 `1263`의 `normal_squared`가 곧 `determinant`이므로 절대 임계값 `1e-12`를 제거하고 스케일 불변 상대 조건(예: `determinant > 1e-30 * max(ab_dot * ac_dot, 1e-300)` 및 `normal_squared > 0`)으로 교체. `scale=1e-3` 블록 면 내부 경계/Gray Zone 테스트 추가.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

#### `P2-05` — `intersect_surface_pair` 클리핑 루프 내 `if parameter_min > parameter_max:` 조기 종료가 음수 반올림 오차의 `PointContact`를 묵살하고 후속 분기를 죽은 코드로 만듦
- **심각도**: `Critical`
- **위치**: `src/rockblocks/geometry/backend/python_backend.py:455-463`, `475-485`
- **결함 주체**: `둘 다` (소스 논리 오류 + `UT-GEO-007` 점 접촉 테스트 완전 누락)
- **상세 내용 및 수학적 반례**:
  - `03_DesignSpec.md` §7.3 B (`1472-1473`)는 $\Delta t = t_{\max} - t_{\min}$에 대해 $|\Delta t| \le \varepsilon_p$ (즉 $-\varepsilon_p \le \Delta t \le \varepsilon_p$)를 `PointContact`로 규정하며, 라인 `476-485`도 이를 구현함.
  - 그러나 라인 `455`가 `if parameter_min > parameter_max:`(공차 0)로 즉시 빈 교차 `SUCCESS`를 반환하므로, 회전·평행이동된 점 접촉에서 IEEE 754 반올림으로 $t_{\min} = 0.5 + 10^{-16}$, $t_{\max} = 0.5 - 10^{-16}$ ($\Delta t = -2\times 10^{-16} \in [-\varepsilon_p, 0)$)가 되면 `PointContact`가 **조용히 빈 교차로 유실**됨. 또한 라인 `476-484`(`if delta < -epsilon:`)는 도달 불가능한 죽은 코드임.
- **권장 수정 방향 및 담당**:
  - 라인 `455`를 `if parameter_min - parameter_max > epsilon:`으로 수정(또는 루프 종료 후 라인 `475-516`에서 일괄 판정). 회전 포함 `UT-GEO-007` 점 접촉 테스트 추가.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

---

### [High]

#### `P2-06` — `intersect_surface_pair` 평행 변 클리핑(`abs(denominator) <= 1e-14`)의 `numerator` 단위 오류(`m²` vs `m`) 및 Gray Zone 누락
- **심각도**: `High`
- **위치**: `src/rockblocks/geometry/backend/python_backend.py:436-450`
- **결함 주체**: `소스`
- **상세 내용 및 수학적 반례**:
  - `edge = end - start` 길이가 $L$일 때 `numerator = _cross_2d(edge, point2 - start) = L · d_signed` ($\text{m}^2$), `denominator = L · sin(φ)` ($\text{m}$)임.
  - `L = 1000 m`이면 변 위 오차 `d_signed = -1e-12 m` ($|d| \le \varepsilon_p$)가 `numerator = -1e-9 < -1e-10`으로 **거짓 분리**되고, `L = 1e-3 m`이면 변 바깥 `d_signed = -1e-8 m` ($100\,\varepsilon_p$)가 `numerator = -1e-11 > -1e-10`으로 **거짓 내부 통과**됨.
  - 또한 직선이 변에 평행하면서 바깥 `(-10·ε_p, -ε_p)` Gray Zone에 있을 때 `UNCERTAIN` 대신 빈 교차 `SUCCESS`를 반환하며, `abs(denominator) <= 1e-14` 역시 변 길이 $L$에 종속됨.
- **권장 수정 방향 및 담당**:
  - `edge_unit = edge / ||edge||`로 정규화해 실제 수직거리 $d_{\text{signed}}$ (m)와 $|\sin\phi|$를 계산하고, $d_{\text{signed}} < -10\,\varepsilon_p$이면 분리, $[-10\,\varepsilon_p, -\varepsilon_p)$는 선분 투영 구간이 상대 다각형과 겹칠 때 `UNCERTAIN`을 반환하도록 보강.
  - **담당**: Copilot

#### `P2-07` — `intersect_surface_pair`의 공면/평행 정점-평면 일관성 재확인 누락 및 결과 끝점·중점의 지지 평면 잔차 검산 누락
- **심각도**: `High`
- **위치**: `src/rockblocks/geometry/backend/python_backend.py:266-340`, `485-543`
- **결함 주체**: `소스`
- **상세 내용 및 스펙 근거**:
  - `03_DesignSpec.md` §7.3 A (`1469`): "`intersect_surface_pair`에서는 두 유한 다각형의 모든 정점-평면 거리로 공면·분리 일관성을 재확인한다." -> 현재 `classify_planes` 결과만 사용하고 유한 다각형 정점들의 상대 평면 거리를 전혀 재확인하지 않음. 두 원점이 $10^4\text{ m}$ 떨어지고 미세 기울기 $\theta = 10^{-12} \le 10^{-2}\delta_\theta$일 때, 실제 다각형 정점이 원점 근처에서 접촉함에도 `PARALLEL_DISJOINT`로 누락하거나 반대로 정점에서 $10^{-8}\text{ m}$ 분리된 면을 `COPLANAR`로 오판할 수 있음.
  - `03_DesignSpec.md` §7.3 B (`1473`, `1475`): `PointContact` 중점 및 `IntersectionTrace` 양 끝점(`start_xyz`, `end_xyz`)의 두 지지 평면 잔차 $\le \varepsilon_p$ 검산 필수 -> 현재는 교선 기준점 `point_xy` (`392-396`)만 검산하고 `midpoint`, `start_xyz`, `end_xyz` 잔차 검산이 누락됨.
- **권장 수정 방향 및 담당**:
  - `COPLANAR`/`PARALLEL_DISJOINT` 분기에서 양쪽 다각형 모든 정점의 상대 평면 거리를 재확인(불일치 또는 Gray Zone 시 `UNCERTAIN`)하고, `midpoint`/`start_xyz`/`end_xyz`의 두 평면 잔차 $> \varepsilon_p$ 시 `UNCERTAIN` 반환 추가.
  - **담당**: Copilot

#### `P2-08` — `intersect_traces`의 3D 지지 평면 잔차·선분 투영 잔차 검산 누락 및 `incident_surface_ids` 중복 포함
- **심각도**: `High`
- **위치**: `src/rockblocks/geometry/backend/python_backend.py:570-575`, `665-681`, `704-722`
- **결함 주체**: `둘 다` (소스 누락/버그 + 테스트가 `incident_surface_ids` 및 3D 평면 이탈 잔차를 검증하지 않음)
- **상세 내용 및 수학적 반례**:
  - `03_DesignSpec.md` §7.3 C (`1476`): "비평행 교점은 두 선분 구간 투영 잔차와 3D 지지 평면 잔차가 모두 $\le \varepsilon_p$일 때만 승인한다." -> 현재 `((p - first_start) @ basis)[:2]`로 z 성분을 무조건 버리며, 3D 지지 평면 거리와 두 3D 선분까지의 최단거리 잔차를 전혀 검산하지 않음. 예: `second`가 `support` 평면 위 `z = 1.0 m`에 떠 있는 꼬인 선분(skew)이어도 2D 투영 교차만으로 `SUCCESS` 이벤트를 반환함.
  - 라인 `675-678`, `715-718`: `incident_surface_ids=(*first.surface_ids, *second.surface_ids)`가 공유 지지면 ID를 중복 생성함(예: `(SurfaceId(9), SurfaceId(1))`와 `(SurfaceId(9), SurfaceId(2))` 교차 시 **`(9, 1, 9, 2)` 4원소 튜플** 생성). `VertexRegistry`가 `set()`으로 우연히 완화하고 있을 뿐 `IntersectionEvent` 계약 훼손.
- **권장 수정 방향 및 담당**:
  - 생성된 3D 교점(`point_xyz`/`midpoint_xyz`)의 지지 평면 수직 거리 및 양쪽 3D 선분 최단거리가 모두 $\le \varepsilon_p$인지 검산(초과 시 `UNCERTAIN`), `incident_surface_ids`는 중복 제거(예: `tuple(dict.fromkeys(...))` 또는 정렬 유일 튜플) 적용.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

#### `P2-09` — `solve_three_planes` 퇴화 분기의 `np.linalg.lstsq(..., rcond=None)`로 평행 분리(불능) 평면계를 `UNSUPPORTED`(공유선)로 오분류
- **심각도**: `High`
- **위치**: `src/rockblocks/geometry/backend/python_backend.py:751-781`
- **결함 주체**: `둘 다` (소스 수치 선형대수 결함 + `UT-GEO-009` 테스트 미구현)
- **상세 내용 및 수학적 반례**:
  - 라인 `751`은 $\sigma_3 \le 10^{-2}\,\delta_\theta\,\sigma_1 = 10^{-12}\,\sigma_1$에서 퇴화 분기로 진입하지만, 라인 `752`의 `np.linalg.lstsq(..., rcond=None)`은 NumPy 기본 절단값 `3 * eps_mach ≈ 6.66e-16`을 사용함.
  - **반례**: 평면1 $x=0$, 평면2 $(\cos\phi)x + (\sin\phi)y = 1$ ($\phi = 5\times 10^{-13}\text{ rad}$, **1.0 m 평행 분리**), 평면3 $z=0$. 여기서 $\sigma_3/\sigma_1 \approx 2.5\times 10^{-13} \le 10^{-12}$로 퇴화 분기에 진입하지만 `rcond=None`이 $\sigma_3$를 절단하지 않아 `x ≈ (0, 2e12, 0)`의 거대해를 구하고 `residual ≈ 0 <= ε_p`로 평가됨 -> **불능(`FAILED`) 대신 `UNSUPPORTED`("Three planes share a line or plane")로 오분류**.
  - 부수 결함: 라인 `775`에서 `OperationStatus.FAILED` 반환 시 진단 코드가 `UNSUPPORTED_MULTI_SURFACE_EVENT`로 부적절하게 재사용됨.
- **권장 수정 방향 및 담당**:
  - `np.linalg.lstsq(normals, shifted_rhs, rcond=1e-2 * angle_epsilon)`으로 특잇값 절단 기준을 분기 조건과 일치시키고, `FAILED` 분기 진단 코드를 적절히 정비. `UT-GEO-009`(공유선 `UNSUPPORTED` 및 평행 불능 `FAILED`) 테스트 추가.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

#### `P2-10` — `measure_shell`의 절대 체적 반환(`abs(volume)`) 및 `GeometryMeasure` 필드(`unit`, `method`, `estimated_abs_error`)가 `03_DesignSpec.md` §7.3 F와 불일치
- **심각도**: `High`
- **위치**: `src/rockblocks/geometry/backend/python_backend.py:1057-1064`
- **결함 주체**: `스펙 불일치` (소스 구현이 스펙 명시 4개 항목 모두 위반)
- **상세 내용**:
  - `03_DesignSpec.md` §7.3 F (`1484`) 대조:
    1. `value=abs(volume)`: 스펙은 방향성 체적 $V = \frac{1}{6}\sum_k \tilde{\mathbf{v}}_{k,0} \cdot (\tilde{\mathbf{v}}_{k,1} \times \tilde{\mathbf{v}}_{k,2})$ 명시. `abs()` 때문에 내향(반전) 셸에도 양수 체적이 반환되며 `ShellGrouper._signed_volume` 코드 중복의 원인이 됨.
    2. `unit="m3"` -> 스펙 명시 `"m^3"`.
    3. `method="oriented_triangles"` -> 스펙 명시 `"float64_ear_clipping_signed_tetrahedra"`.
    4. `estimated_abs_error=epsilon * epsilon * epsilon` (`1e-30`) -> 스펙 명시 `None` (`03 §4.5` 라인 526). 수학적으로도 1차 체적 오차는 $O(\text{Area}\cdot\varepsilon_p) \sim 10^{-10}\text{ m}^3$이지 $\varepsilon_p^3 = 10^{-30}$이 아님.
- **권장 수정 방향 및 담당**:
  - `unit="m^3"`, `method="float64_ear_clipping_signed_tetrahedra"`, `estimated_abs_error=None`으로 수정. 방향성 부호 체적(`value=volume`)으로 정렬 시 `ShellGrouper`/`verification/block_checks.py`/`system_checks.py`/`assertions.py` 및 단위 테스트와 함께 일관성 확인.
  - **담당**: 사용자 스펙 확정 후 양측 반영

#### `P2-11` — `SpatialIndex`/`BoundingBoxIndex`의 스펙 인터페이스 미구현 및 `SurfaceIntersectionService`에서 공간 인덱스 미사용(죽은 주입)
- **심각도**: `High`
- **위치**: `src/rockblocks/geometry/spatial_index.py:20-37`, `src/rockblocks/intersections/surface_pairs.py:14-41`, `tests/unit/test_p0_geometry_backend.py:855-860`
- **결함 주체**: `둘 다` (소스 인터페이스 불일치·미사용 + `UT-SPA-001`~`003` 테스트 전무)
- **상세 내용**:
  - `03_DesignSpec.md` §8.1 (`1529-1559`)은 `SpatialIndex`에 `candidate_surface_pairs(surfaces, *, expansion_m)` 및 `candidate_blocks_for_surface(surface, system)`을 규정하고, 중복/자기쌍 제외·경계 접촉 포함·`expansion_m` 확장을 요구함.
  - 실제 `spatial_index.py`는 `query(bounds)`만 정의되어 위 메서드와 규칙이 전무함.
  - `SurfaceIntersectionService.__init__` (`surface_pairs.py:21`)은 `self.spatial_index`를 저장만 하고 `build()` (`34-41`)에서 **전혀 호출하지 않은 채** 이중 루프로 전수 비교함. (`build()`에 `context: RunContext` 및 취소 확인도 누락됨 — `03 §10.1`.)
  - `test_surface_intersection_service_and_trace_network` (`857-859`)도 인덱스에 ID `1`만 넣고 ID `2`를 넣지 않았는데도 교차가 성공해 미사용 결함을 방치함.
- **권장 수정 방향 및 담당**:
  - `SpatialIndex`/`BoundingBoxIndex`에 `candidate_surface_pairs`(+ `expansion_m`, `>=`/`<=` 경계 접촉 포함, `i < j` 중복/자기쌍 배제) 및 `candidate_blocks_for_surface` 구현, `SurfaceIntersectionService.build()`에서 실제 사용하도록 연결, `UT-SPA-001`~`003` 테스트 작성.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

#### `P2-12` — `TraceNetworkBuilder.build()`가 선분 끝점을 `TraceNetwork.events`에 등록하지 않음 (`03 §10.2` 및 `UT-INT-002` 위반)
- **심각도**: `High`
- **위치**: `src/rockblocks/intersections/trace_network.py:40-108`, `tests/unit/test_p0_geometry_backend.py:531-542`, `910-918`
- **결함 주체**: `둘 다` (소스 계약 누락 + 테스트가 `assert len(network.value.events) == 1`로 누락을 정상으로 고착화)
- **상세 내용**:
  - `03_DesignSpec.md` §10.2 (`1707`, `1718`): "3. 각 선분 끝점을 사건으로 등록", "원래 선분의 끝점도 작업 사건으로 보존한다."
  - `04_Test_Verification.md` `UT-INT-002` (`923`): "끝점 두 개와 중간 교점 등록. 중간 교점의 참여 면·선분 참조 보존."
  - 실제 `TraceNetworkBuilder.build()`는 `point_contacts`와 선분-선분 교차점만 `events`에 추가하고 trace 끝점을 전혀 등록하지 않음(후속 `VertexRegistry`가 `trace_network.traces`를 직접 순회해 우회 중).
  - 또한 입력 `intersections.traces`의 `trace_id` 유일성을 검증하지 않아 중복 ID 입력 시 `processed_pairs`에서 쌍이 조용히 누락될 수 있음.
- **권장 수정 방향 및 담당**:
  - `TraceNetworkBuilder.build()`에서 각 trace의 `start_xyz`/`end_xyz`를 `IntersectionEvent`로 등록(`VertexRegistry` 중복 입력 정리와 함께 정합화)하고 `trace_id` 중복 검사 추가. `UT-INT-002`가 끝점+중간교점+참조 보존을 모두 단언하도록 수정.
  - **담당**: 둘 다 (Gemini: 실패/반례 테스트 우선 작성 → Copilot: 소스 수정)

---

### [Medium]

#### `P2-13` — P0 미지원 기하(`hole_loops_uv`, `inner_loops`, `cavity_shell_ids`) 및 퇴화 셸 면(`len < 3`) 방어 검사 누락
- **심각도**: `Medium`
- **위치**: `src/rockblocks/geometry/backend/python_backend.py:250-264`, `983-1022`, `1075-1091`, `1122-1158`
- **결함 주체**: `소스`
- **상세 내용**:
  - `point_in_surface` (`851`)만 `hole_loops_uv`를 `UNSUPPORTED`로 차단하고, `intersect_surface_pair` (`250-264`), `measure_shell` (`face.inner_loops`), `point_in_block` (`face.inner_loops`, `block.cavity_shell_ids`)는 구멍/공동 셸을 검사 없이 조용히 무시함.
  - `measure_shell` (`1021`)과 `point_in_block` (`1157`)은 정점 3개 미만의 퇴화 면을 오류 처리 없이 `continue`로 건너뜀.
- **권장 수정 방향 및 담당**:
  - P0 미지원 `hole_loops_uv`/`inner_loops` (`UNSUPPORTED_GEOMETRY`), `cavity_shell_ids` (`UNSUPPORTED_MULTIPLE_SHELLS`) 명시적 차단 및 `len(coordinates) < 3`에 대한 `FAILED` 반환 추가.
  - **담당**: Copilot

#### `P2-14` — `intersect_traces` 공선 판정에서 수직 거리를 `second_start_2d` 한 끝점으로만 측정
- **심각도**: `Medium`
- **위치**: `src/rockblocks/geometry/backend/python_backend.py:608-615`
- **결함 주체**: `소스`
- **상세 내용 및 수학적 반례**:
  - 두 선분 사이각이 $10^{-12} \le 10^{-2}\delta_\theta$이고 `second` 길이가 $1000\text{ m}$일 때, `second_start_2d`의 수직 거리는 $11\,\varepsilon_p$여서 즉시 빈 교차(`613-614`)로 종료되더라도 반대 끝점 `second_end_2d`는 수직 거리 $0$으로 실제로 접촉할 수 있음(반대 경우 `start=0`, `end=10·ε_p`도 동일).
- **권장 수정 방향 및 담당**:
  - `second_start_2d`와 `second_end_2d` 양 끝점의 수직 거리(최솟값/최댓값)를 함께 확인해 일관된 3구간 판정 적용.
  - **담당**: Copilot

#### `P2-15` — `test_p0_geometry_backend.py`의 `04_Test_Verification.md` UT 항목 대폭 누락 및 진단 코드 검증 부재
- **심각도**: `Medium`
- **위치**: `tests/unit/test_p0_geometry_backend.py:1-918`
- **결함 주체**: `테스트`
- **상세 내용**:
  - 완전 미구현 UT: `UT-GEO-002`, `UT-GEO-003`, `UT-GEO-006`, `UT-GEO-007`, `UT-GEO-009`, `UT-SPA-001`, `UT-SPA-002`, `UT-SPA-003` (8건).
  - 핵심 하위 사례 누락: `UT-GEO-004` (`intersect_surface_pair` 평행 분리, 반대 법선 `-n`), `UT-GEO-005` (사례 B 변 접촉, 사례 C 점 접촉, Gray Zone, `UNSUPPORTED_COPLANAR_OVERLAP` 코드), `UT-GEO-010` (모서리/정점 `0`, 오목 L자 셸, 열린 결함 셸 `UNCERTAIN`), `UT-GEO-011` (사례 2, 4, 5a, 5b 및 진단 코드), `UT-INT-001~002` (다중 쌍 전역 `TraceId` 유일성·`A-B`/`B-A` 대칭·실패 전파·끝점/참조 보존), `registry` 미등록 백엔드명(`FAILED` + `INVALID_CONFIGURATION`).
- **권장 수정 방향 및 담당**:
  - 아래 3절 매핑표의 미구현·부분 구현 항목 및 `P2-01`~`P2-12` 반례 회귀 테스트를 `test_p0_geometry_backend.py`에 체계적으로 보강.
  - **담당**: Gemini

---

### [Low]

#### `P2-16` — `native_backend.py` 스텁 부재, `point_in_block` `FAILED` 진단 `Severity` 불일치, 미사용 심볼
- **심각도**: `Low`
- **위치**:
  - `src/rockblocks/geometry/backend/native_backend.py:1` (`03 §7.4`의 `NativeGeometryBackend` 클래스 시그니처 부재)
  - `src/rockblocks/geometry/backend/python_backend.py:153-159` (미사용 `_polygon_bbox`), `1115`, `1133`, `1149` (`OperationStatus.FAILED` 반환에 기본 `Severity.WARNING` 사용 — `1087` 및 `measure_shell`은 `Severity.ERROR`)
  - `src/rockblocks/geometry/backend/protocol.py:22` (미사용 `FaceUse` import)
  - `src/rockblocks/geometry/spatial_index.py:4` (미사용 `Sequence` import)
- **결함 주체**: `소스`
- **권장 수정 방향 및 담당**:
  - `point_in_block` `FAILED` 진단의 `Severity.ERROR` 통일, 미사용 심볼 정리, `NativeGeometryBackend` 인터페이스 스텁 추가(또는 스펙 동기화).
  - **담당**: Copilot

---

## 3. `04_Test_Verification.md` UT 항목별 구현 여부 매핑표

| UT ID | 스펙 요구 내용 | 구현 여부 | 실제 테스트 위치 및 충족/누락 상세 |
| --- | --- | --- | --- |
| `UT-GEO-001` | `x=1, y=2` (`z=0` 유효 교선 `(1,2,t)`, 잔차 확인) | **부분 구현** | `test_p0_geometry_backend.py:329-389` (`x=0.5, y=0.5` 수직 교선 확인; 두 평면 잔차 직접 단언 없음) |
| `UT-GEO-002` | `y=2, z=3` (`z=0` 불가 교선 `(t,2,3)`) | **미구현** | 해당 테스트 없음 |
| `UT-GEO-003` | `x=1, z=0` (`z=0` 평면에 포함된 교선) | **미구현** | 해당 테스트 없음 |
| `UT-GEO-004` | 평행 분리 (`x=0, x=1`, `PARALLEL_DISJOINT` + 빈 교차) | **부분 구현** | `test_p0_geometry_backend.py:157-172` (`classify_planes`만 검증; `intersect_surface_pair` 빈 교차 및 반대 법선 미검증) |
| `UT-GEO-005` | 공면 4사례: A(면적 중첩), B(변 접촉), C(점 접촉) -> `UNSUPPORTED`, D(분리) -> 빈 `SUCCESS` | **부분 구현** | `test_p0_geometry_backend.py:250-327` (A·D만 구현; **B 변 접촉·C 점 접촉·진단 코드·Gray Zone·십자 중첩 반례 누락**) |
| `UT-GEO-006` | 비평행 지지 평면 교차 + 유한 면 미교차 -> 빈 `SUCCESS` | **미구현** | 해당 테스트 없음 |
| `UT-GEO-007` | 두 유한 면 1점 접촉 -> `PointContact` (trace 생성 금지) | **미구현** | 해당 테스트 없음 (`P2-05` 버그 미검출 원인) |
| `UT-GEO-008` | 세 평면 교점 (`x=0.25, y=0.50, z=0.75`) | **구현 완료** | `test_p0_geometry_backend.py:175-199` (스펙 수치 그대로 일치 검증) |
| `UT-GEO-009` | 세 평면 퇴화 (한 직선 공유 시 유일점 미반환) | **미구현** | 해당 테스트 없음 (`P2-09` 버그 미검출 원인) |
| `UT-GEO-010` | `point_in_block`: 큐브 내부/외부/면·모서리·정점, **오목 L자 셸**, **열린 결함 셸 `UNCERTAIN`** | **부분 구현** | `test_p0_geometry_backend.py:784-818` (큐브 중심/외부/면 3건만 구현; **모서리·정점, 오목 L자 셸, 열린 결함 셸 모두 누락** -> `P2-03` 미검출) |
| `UT-GEO-011` | Gray Zone 5개 사례(1~4, 5a/5b) + 명확 이탈점 `SUCCESS(-1)` + `UNCERTAIN_GEOMETRIC_PREDICATE` | **부분 구현** | `test_p0_geometry_backend.py:235-247, 392-437` (사례 1, 3 및 이탈점 `SUCCESS(-1)`만 구현; **사례 2, 4, 5a, 5b 및 진단 코드 검증 모두 누락**) |
| `UT-GEO-012` | 국소 원점 이동 체적 + SV-T05 회전(`z 30°, x 20°`)·대좌표(`<=1e4 m`) 불변 | **구현 완료** | `test_p0_geometry_backend.py:820-852` (단위 이동) + `test_p0_rigid_scale.py:112-133` (SV-T05 회전+`(9000,-9000,0)` 전체 승인; 단 `volume_atol=1e-9` 사용 참고) |
| `UT-SPA-001` | 공간 검색 후보 vs 전수 기하 판정 교차 쌍 일치 | **미구현** | 해당 테스트 없음 (`P2-11` 미검출) |
| `UT-SPA-002` | 자기 쌍 `(A,A)` 및 중복 `(A,B)/(B,A)` 없음 | **미구현** | 해당 테스트 없음 |
| `UT-SPA-003` | 경계 상자 접촉 시 후보 포함 | **미구현** | 해당 테스트 없음 |
| `UT-INT-001` | `A-B`와 `B-A` 공유 교차 결과 + 전역 `TraceId` | **부분 구현** | `test_p0_geometry_backend.py:855-918` (2면 1개 trace만 확인; `A-B`/`B-A` 순서 대칭 및 3면 이상 전역 `TraceId` 유일성·오류 전파 미검증) |
| `UT-INT-002` | 끝점 2개 + 중간 교점 등록, 참여 면·선분 참조 보존 | **부분 구현 (결함 고착)** | `test_p0_geometry_backend.py:440-543` (중간 교점 좌표만 확인; `len(events) == 1`로 끝점 누락을 고착화, `incident_surface_ids`/`incident_trace_ids` 미검증 -> `P2-08`, `P2-12` 미검출) |

---

## 4. 적정하게 구현·검증된 항목 요약

1. **`GeometryBackend` 공개 프로토콜 (`protocol.py`)**: 8개 메서드 및 3개 프로퍼티 시그니처가 `03_DesignSpec.md` §7.1과 완전히 일치함.
2. **백엔드 레지스트리 및 P0 클리핑 미지원 계약 (`registry.py`, `python_backend.py:1227-1242`)**: `"python"` 정상 생성, `"native"`의 조용한 폴백 없는 명시적 `OperationStatus.UNSUPPORTED` 반환, 미등록 이름의 `OperationStatus.FAILED` 반환, `clip_surface_to_block`의 명시적 `UNSUPPORTED` 반환이 스펙과 일치함.
3. **`classify_planes` (`python_backend.py:181-238`)**: `atan2(||n1×n2||, |n1·n2|)` 사용으로 `acos` 회피 및 반대 법선(`-n`) 정상 처리, 각도(`1e-2·δ_θ`, `δ_θ`)·거리(`ε_p`, `10·ε_p`) 3구간 가드, `OperationStatus.UNCERTAIN` + `UNCERTAIN_GEOMETRIC_PREDICATE` 반환(`OperationResult.ok(PlaneRelation.UNCERTAIN)` 금지) 계약이 정확히 구현됨.
4. **비평행 두 평면 교선 기준점 계산 (`python_backend.py:368-406`)**: 두 평면 원점 중점 기준 상대 선형계 + `pinv` 최소노름 해법으로 `z=0` 고정 결함을 구조적으로 회피하고 기준점 평면 잔차를 검산함.
5. **`intersect_traces` 국부 원점 이동 및 AABB 조기 분리 (`python_backend.py:569-608`, `683-693`)**: `first_start` 기준 상대좌표 변환, 대좌표 회전에서 명확히 분리된 선분 쌍의 AABB 조기 `SUCCESS(())` 반환, AABB 중첩 각도 Gray Zone의 `UNCERTAIN` 유지가 단위 테스트(`545-614`)와 함께 잘 검증됨.
6. **`point_in_surface` 3구간 가드 및 2D winding 판정 (`python_backend.py:833-931`)**: `EllipseRegion`/`hole_loops_uv`의 `UNSUPPORTED` 차단, `d_plane > 10·ε_p -> SUCCESS(-1)` 및 `(ε_p, 10·ε_p] -> UNCERTAIN`, 변 거리 3구간 가드, 부호 각도 합(winding) 기반 단순(오목 포함) 다각형 내·외부 판정이 정확함.
7. **`measure_shell` 국소 기준 정점 이동 체적 합산 (`python_backend.py:1045-1056`)**: 첫 삼각형 정점 `v_ref` 기준 상대좌표 사면체 합산으로 `(9000, -9000, 3000)` 대좌표 평행이동 불변성(`UT-GEO-012`)을 달성함.
8. **`point_in_block` Van Oosterom–Strackee 입체각 합 및 열린 셸 방어 (`python_backend.py:1181-1225`)**: 외향 CCW 삼각형에 대한 입체각 부호 규약(`+1` 내부, `0` 외부)이 정확하고, `|winding - 1| <= 1e-3` / `|winding| <= 1e-3` 외 구간을 `UNCERTAIN`으로 중단하여 한 면이 누락된 열린 셸 중심점(`winding = 5/6`)에서 임의 `+1`/`-1` 반환을 방지함(단, `P2-03`·`P2-04` 수정 및 `UT-GEO-010` 테스트 보강 필요).
9. **`SurfaceIntersectionService` 전역 `TraceId` 재부여 및 비성공 전파 (`surface_pairs.py:42-78`)**: 모든 면 쌍 결과를 집계해 `TraceId(0..N-1)`로 재부여하고, 백엔드의 `UNSUPPORTED`/`UNCERTAIN`/`FAILED` 결과를 즉시 중단·전파함.
10. **`TraceNetworkBuilder` revision 일치 및 미지 면 ID 검사 (`trace_network.py:26-38`, `62-74`)**: `REVISION_MISMATCH` 검출 및 `intersect_traces` 비성공 상태 즉시 전파가 정상 동작함.
