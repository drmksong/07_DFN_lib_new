# P2 스펙 의사결정 기록 (2026-12-08)

- **목적**: P2 (**Gate E2**: `concave_polygons`, `faces_with_holes`, `multiple_shells`, `nonmanifold_contacts`) 구현 착수 전 확정된 설계 결정을 기록하고, `00_roadmap.md`, `03_DesignSpec.md`, `04_Test_Verification.md` 기준선으로 사용한다.

---

## 1. 오목 다각형 입력·삼각분할 (`concave_polygons=True`) — **확정**

- **Q1-A (삼각분할 알고리즘)**: **옵션 1 (Exact Predicate 보강 Ear Clipping)**
  - `src/rockblocks/geometry/_triangulation.py`의 ear clipping을 유지하되, P1 `fractions.Fraction` 기반 Exact Predicate(`_exact_predicates.py`)를 통해 귀(ear) 볼록성·내부점 포함 판정의 부동소수점 반올림 오판을 차단한다.
- **Q1-B (실패 시 상태 코드 경계)**: **옵션 1 (`FAILED` vs `UNCERTAIN` 분리)**
  - 입력 루프 자기교차, 비평면성, 퇴화 면적, 중복 정점은 `FAILED`(`INPUT_SELF_INTERSECTION` / `DEGENERATE_FACE`).
  - 단순 다각형이지만 수치 잔차 $(\varepsilon_p, 10\varepsilon_p]$ 구간에서 삼각분할/포함 판정이 불확실한 경우 `UNCERTAIN`(`UNCERTAIN_GEOMETRIC_PREDICATE`).
- **Q1-C (오목 암반 외피 `SourceSolid` 허용 여부)**: **옵션 1 (절리·외피 모두 오목 허용)**
  - `concave_polygons=True`일 때 `SourceJoint`와 `SourceSolid` 경계면 모두 단순 오목 다각형 및 오목 다면체 외피(예: L자 암반)를 허용한다(`concave_polygons=False`인 P0/P1에서는 기존 볼록성 차단 유지).

---

## 2. 내부 구멍 표현 및 면 추적 (`faces_with_holes=True`) — **확정**

- **Q2-A (입력 구멍 루프 유효성·포함 규칙)**:
  - 외곽 루프(`outer_loop_uv`)는 CCW, 구멍 루프(`hole_loops_uv`)는 CW 방향으로 정규화한다.
  - 각 구멍 루프는 외곽 루프 내부에 엄격히 포함되어야 하며, 구멍 간 교차·중첩 또는 외곽과의 교차 시 `FAILED`로 차단한다.
- **Q2-B (퇴화 배치 처리)**:
  - 구멍 루프가 외곽 루프 또는 다른 구멍과 변을 공유하면 구멍이 아닌 오목/분할 경계로 정규화하거나 명시적 `FAILED`/`UNSUPPORTED`로 처리한다.
  - 한 정점 접촉(pinch vertex)은 `nonmanifold_contacts` 정책에 따라 허용 또는 차단한다.
- **Q2-C (`FaceTracer` 구멍 루프 배정 및 삼각분할)**:
  - `face_tracing.py`에서 음면적(CW) 내부 닫힌 루프를 외곽 루프 포함 트리로 판정해 `FacePatch.inner_loops`로 배정한다.
  - `_triangulation.py`에 구멍-외곽 브리지(bridge) 연결 후 ear clipping을 수행하는 구멍 지원 삼각분할을 추가해 `point_in_surface`, `measure_shell`, `point_in_block`이 동일하게 지원하도록 한다.

---

## 3. 복수 셸 구조 & 공동(`cavity_shell_ids`) 귀속 (`multiple_shells=True`) — **확정**

- **Q3-A (셸 포함 트리 및 내부 블록/공동 구분)**:
  - 양의 부호 체적($V > 0$, 외향 법선) 셸은 블록의 `outer_shell_id`, 음의 부호 체적($V < 0$, 내향 법선) 셸은 바깥 블록의 `cavity_shell_ids`로 분류한다.
  - 직접 포함(direct containment) 트리를 구성해 바깥 셸 바로 아래 놓인 공동 셸을 해당 블록의 `cavity_shell_ids`에 귀속시키고, 공동 셸과 반대 방향 면을 공유하는 양의 셸(예: `SV-M01`의 사면체 `1/48 m³`)은 독립된 내부 `BlockCandidate`로 생성한다.
  - 블록 체적은 $V(\text{block}) = V(\text{outer}) + \sum V(\text{cavity}_k)$ (음의 부호 체적 합산)으로 산출한다(`SV-M01`: `1 - 1/48 = 47/48 m³`).
- **Q3-B (공유 인터페이스 `SharedInterface` 구성)**:
  - `interfaces.py`에서 `cavity_shell_ids`에 속한 `FacePatch`도 바깥 블록(`side_a`)과 내부 블록(`side_b`)을 연결하는 `SharedInterface`(`JOINT_INTERFACE`)로 정상 생성한다.
- **Q3-C (경계 접촉 포함 모호성)**:
  - 내부 셸이 외곽 셸 경계에 점·선으로 접촉하더라도 엄격한 내부 대표점(`_find_interior_point`)으로 포함 관계를 판정하며, 대표점이 경계 불확실 대역 $(\varepsilon_p, 10\varepsilon_p]$에 놓이면 `UNCERTAIN`을 반환한다.

---

## 4. 비다양체 접촉(`nonmanifold_contacts=True`) & 체적 연결성 — **확정**

- **Q4-A (정상 비다양체 접촉 vs 결함 구분)**:
  - 두 블록 또는 셸이 한 정점(pinch vertex)이나 한 모서리(pinch edge)에서만 만나는 접촉은 `nonmanifold_contacts=True`일 때 정상 접촉으로 허용한다(`nonmanifold_contacts=False`에서는 기존 `NONMANIFOLD_TOPOLOGY` 차단 유지).
- **Q4-B (면 그래프 vs 체적 연결성 분리)**:
  - `block_checks.py`의 `check_block_connectedness`는 한 정점/한 모서리에서만 스치는 두 분리 체적을 단일 블록으로 오인하지 않도록 **면 공유(또는 셸 단일 성분) + 공동 셸 내부 연결성** 기준으로 검증한다.

---

## 5. 독립 검증기(`system_checks.py`) 비볼록·복수 셸 일반화 — **확정**

- **Q5-A (`check_interior_overlaps` 비볼록/공동 셸 지원)**:
  - 두 블록 중 하나라도 비볼록이거나 `cavity_shell_ids`를 갖는 경우:
    1. 두 블록의 모든 면 패치 쌍 사이에서 엄격 내부 관통(piercing)이 없는지 검사하고,
    2. 각 블록의 엄격 내부 대표점(및 면 인접 내부 표본)이 상대 블록의 `point_in_block == -1`(외부)인지 검증해, `SV-M01`(`47/48` 주변 암반 vs `1/48` 내부 사면체)처럼 AABB가 완전히 겹쳐도 실제 내부 비중첩이면 `PASS`, 실제 중첩이면 `FAIL(OVERLAPPING_BLOCKS)`로 판정한다.
- **Q5-B (`check_coverage` 및 `_build_reference_regions` 일반화)**:
  - `hole_loops_uv`를 가진 절리는 2D 차집합 커버리지 판정 시 구멍 영역을 제외한다.
  - 오목 암반 외피(`concave_polygons=True`)일 때는 외피 경계 AABB 기반 초기 셀을 외피 절단면으로 분할한 뒤 엄격 내부 표본(`point_in_solid`)으로 암반 외부 셀을 제거해 기준 영역을 구성한다.
# P2 스펙 의사결정 기록 (2026-12-08)

- **목적**: P2 (**Gate E2**: `concave_polygons`, `faces_with_holes`, `multiple_shells`, `nonmanifold_contacts`) 구현 착수 전 사용자 선택으로 확정된 설계 결정을 기록한다.

---

## 1. 오목 다각형 입력·삼각분할 (`concave_polygons=True`) — **확정**

- **Q1-A (삼각분할 알고리즘)**: **기존 ear clipping 유지 + Exact Predicate(`fractions.Fraction`) 보강**
  - `src/rockblocks/geometry/_triangulation.py`의 ear clipping을 유지하되, P1 Exact Predicate(`_exact_predicates.py`)로 귀(ear) 볼록성·내부점 포함 판정의 부동소수점 반올림 오판을 차단한다.
- **Q1-B (실패 시 상태 코드 기준)**: **자기교차·퇴화는 `FAILED`, 수치 잔차 밴드 모호성만 `UNCERTAIN`**
  - 입력 자기교차, 비평면성, 퇴화 면적, 중복 정점은 `FAILED`(`INPUT_SELF_INTERSECTION` / `DEGENERATE_FACE`).
  - 단순 다각형이지만 $(\varepsilon_p, 10\varepsilon_p]$ 잔차 구간에서 삼각분할/포함 판정이 모호한 경우 `UNCERTAIN`(`UNCERTAIN_GEOMETRIC_PREDICATE`).
- **Q1-C (오목 입력 허용 범위)**: **초기 암반 외피(`SourceSolid`)는 볼록 유지, 절리 다각형(`SourceJoint`) 및 재구성 면·블록의 오목 구성 허용**
  - 굴착(터널)에 의한 오목 암반은 P4 `excavate`에서 다루며, P2에서는 초기 `SourceSolid`의 볼록성을 유지하고 절리 및 재구성 면 패치·블록의 오목 구성을 지원한다.

---

## 2. 내부 구멍 표현 및 면 추적 (`faces_with_holes=True`) — **확정**

- **Q2-A (외곽 루프와 구멍 루프 포함·방향 규칙)**: **외곽 CCW / 구멍 CW 정규화 + 엄격 포함·구멍 간 비중첩만 허용 (위반 시 `FAILED`)**
- **Q2-B (퇴화 배치 처리)**: **구멍이 외곽 또는 다른 구멍과 변을 공유하면 `FAILED`, 한 점 접촉만 `nonmanifold_contacts` 설정에 따라 허용/차단**
- **Q2-C (삼각분할 방식)**: **구멍-외곽 브리지(bridge) 연결 후 ear clipping 삼각분할**
  - `face_tracing.py`에서 음면적(CW) 내부 닫힌 루프를 외곽 루프 포함 트리로 판정해 `FacePatch.inner_loops`로 배정하고, `_triangulation.py`의 bridge + ear clipping을 통해 `point_in_surface`, `measure_shell`, `point_in_block`이 일관되게 동작하도록 한다.

---

## 3. 복수 셸 구조 & 공동(`cavity_shell_ids`) 귀속 (`multiple_shells=True`) — **확정**

- **Q3-A (공동 셸 방향 및 귀속·체적 규칙)**: **법선 방향 그대로 부호 체적 유지 및 합산**
  - 양의 부호 체적($V > 0$, 외향 법선) 셸은 블록의 `outer_shell_id`, 음의 부호 체적($V < 0$, 내향 법선) 셸은 직접 포함(direct containment) 상위 블록의 `cavity_shell_ids`로 귀속시킨다.
  - 블록 체적은 $V(\text{block}) = V(\text{outer}) + \sum V(\text{cavity}_k)$로 부호 그대로 합산한다(`SV-M01`: 내부 사면체 `+1/48 m³`, 주변 암반 `1 + (-1/48) = 47/48 m³`).
  - `interfaces.py`에서 공동 셸의 면 패치도 양쪽 블록(`side_a`/`side_b`)을 연결하는 정상 `SharedInterface`(`JOINT_INTERFACE`)로 구성한다.
- **Q3-B (점·선 접촉 포함 모호성)**: **엄격 내부 대표점으로 포함 트리 판정 (대표점이 경계 불확실 대역이면 `UNCERTAIN`)**

---

## 4. 비다양체 접촉(`nonmanifold_contacts=True`) & 체적 연결성 — **확정**

- **Q4-A (정상 접촉 vs 결함 기준)**: **서로 다른 두 블록 간 점·선 접촉만 허용, 한 블록 내부 자기접촉(pinch)은 `NONMANIFOLD_TOPOLOGY` 차단**
- **Q4-B (면 그래프 vs 체적 연결성 분리)**: **`check_block_connectedness`에서 면 공유/체적 내부 연결성 기준으로 점·모서리만 스치는 분리 체적 차단**

---

## 5. 독립 검증기(`system_checks.py`) 비볼록·복수 셸 일반화 — **확정**

- **Q5-A (`check_interior_overlaps` 비볼록/공동 셸 판정)**: **면-면 내부 관통 검사 + 엄격 내부 표본점(`point_in_block`) 상호 외부 확인**
  - 두 블록 중 하나라도 비볼록이거나 `cavity_shell_ids`를 가질 때, AABB가 겹치더라도 면 패치 간 엄격 관통이 없고 각 블록의 엄격 내부 표본점이 상대 블록 외부(`-1`)이면 `PASS`(`SV-M01` 주변 암반 `47/48` vs 내부 사면체 `1/48` 통과), 실제 중첩 시 `FAIL(OVERLAPPING_BLOCKS)`로 판정한다.
- **Q5-B (`check_coverage` 기준 영역·커버리지 일반화)**: **구멍 있는 절리(`hole_loops_uv`)는 2D 차집합 커버리지에서 구멍 영역만 제외 (초기 암반 외피 볼록 분할 유지)**

