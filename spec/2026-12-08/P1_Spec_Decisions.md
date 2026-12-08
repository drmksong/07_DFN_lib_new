# P1 스펙 의사결정 기록 (2026-12-08)

- **목적**: P1(공면·다중 교차·강건성) 구현 착수 전 확정된 설계 결정을 기록하고, 이후 `01_System_Specification.md`, `03_DesignSpec.md`, `04_Test_Verification.md`에 반영하기 위한 기준 문서.

---

## 1. 공면 다각형 분할·통합 방식 (`coplanar_overlaps`) — **확정**

- **Q1-A (처리 단계)**: **옵션 1 (공통 평면별 2D Overlay 선분할 + `source_ids` 누적)**
  - 동일 평면으로 판정된 `CuttingSurface`들을 공통 2D 프레임에 투영해 비중첩 2D 셀로 선분할하고, 각 셀의 `SourceReference.source_ids`에 덮이는 모든 입력 면 ID를 결정론적 순서로 누적하여 `WorkingModel`을 재구성(`ChangeRecord` 기록).
- **Q1-B (분할 결과 오목/구멍 처리, P2 이전 경계)**: **옵션 1 (2D 볼록 셀 분해)**
  - 2D 오버레이 결과 오목하거나 구멍이 생기는 경우에도 각 `CuttingSurface` 패치는 2D 볼록 셀로 분해해 유지.
  - 내부 분할선(seam)은 동일 평면 내 2D 분할선일 뿐 새로운 3D 가상 절리면이 아니므로, `BlockTracer`에서 이면각 $\pi$(공면 연장)로 처리되어 물리적 블록 분할을 왜곡하지 않음.
- **Q1-C-1 (`ORIGINAL_EXTERIOR` + 절리 공면 중첩)**: **옵션 1 (외피 역할 유지 + `source_ids` 병합)**
  - 통합 패치의 `boundary_roles`는 합집합(`ORIGINAL_EXTERIOR` 유지)으로 보존하고 `source_ids`에 양쪽 출처를 결정론적 정렬로 모두 기록.
- **Q1-C-2 (변·점 접촉 및 간극 경계)**: **옵션 1 (3구간 유지)**
  - 변 접촉($g=0$ 또는 $\le \varepsilon_p$)은 공유 모서리 병합(폐쇄, `SV-C04`), 점 접촉은 공유 정점만 병합(암교 유지), $g \in (\varepsilon_p, 10\varepsilon_p]$은 `UNCERTAIN`, $g > 10\varepsilon_p$($10^{-6}\text{ m}$ 포함)는 암교 보존(`SV-C03`).

---

## 2. 다중 교차 처리 (`multi_surface_vertices`, `multi_surface_edges`) — **확정**

- **Q2-A (4면 이상 동점 교차, `SV-D01`)**: **옵션 1 (최선 조건 3면 주해 + 잔여 평면 잔차 검산)**
  - 특잇값 조건($\sigma_3/\sigma_1$)이 가장 좋은 3면 조합으로 `solve_three_planes()` 해 $\mathbf{x}^*$를 산출하고, 나머지 모든 평면의 거리 잔차 $|(\mathbf{x}^* - \mathbf{o}_k)\cdot\mathbf{n}_k|$를 3구간 가드($\le \varepsilon_p$ 확정 / $(\varepsilon_p, 10\varepsilon_p]$ `UNCERTAIN` / $> 10\varepsilon_p$ 분리)로 판정. 동률 조합은 기하 키로 결정론적 선택.
- **Q2-B (3면 이상 공유선, `SV-D02`)**: **옵션 1 (동일 직선 위 공선 `IntersectionTrace`의 1D 구간 분할 통합)**
  - 동일 직선 위 공선 선분들의 끝점 파라미터 $t$로 1D 소구간 분할 후, 각 소구간을 지나는 모든 면의 `surface_id`를 `incident_surface_ids`에 합쳐 단일 `(fwd, rev)` 모서리 쌍 생성.
- **Q2-C (다중 공유 모서리 순환 선택 및 상쇄)**: **옵션 1 (셸 내부 2회 상쇄 유지 + 전역 최소 회전각 $\theta_i$ 다중 쐐기 선택)**
  - 한 셸 내부에서는 모든 모서리가 정확히 2회(+1, -1)만 사용되도록 유지하고, 서로 다른 블록 셸 간에는 공유 모서리 재사용을 허용. `BlockTracer`는 최소 양의 회전각($\theta_i$)으로 인접 쐐기 블록을 순차 추적(실제 동률 시에만 `UNSUPPORTED`/`UNCERTAIN`).

---

## 3. 정점 통합 정책 및 대표점 선택 (`VertexRegistry`, `NormalizationService`) — **확정**

- **Q3-A (대표점 선택 규칙)**: **옵션 1 (지지 평면 방정식 해석해 사용)**
  - 중복 이벤트 좌표를 단순 평균내지 않고 지지 평면 교점(`solve_three_planes` 또는 Q2-A 최선 3면 해)을 재계산해 유일 대표점 $\mathbf{x}^*$ 결정 및 평면 잔차 검산.
- **Q3-B (근접 사건 병합 허용 기준)**: **옵션 1 (입력 보존 vs 보정 모드 분리)**
  - 입력 보존 모드(`allow_coordinate_changes=False`): 잔차 $\le \varepsilon_p$인 동일 지지면 사건만 통합, $\varepsilon_p$ 초과 불일치나 타 출처 근접 사건은 병합 금지(`SV-G01` 암교 보호).
  - 보정 허용 모드(`allow_coordinate_changes=True`, `allow_vertex_snapping=True`, `require_source_compatibility=True`): 동일 지지면 사건의 계산 불일치(`SV-G02`)에 한해 `snap_limit_m` / `maximum_displacement_m` 이내에서 평면 제약 해로 보정 제안, 타 출처 실제 간극(`SV-G03`)은 병합 금지, 블록/통로 파괴 보정(`SV-G05`)은 자동 적용 거부.
- **Q3-C (연쇄 근접 `A-B-C` 처리)**: **옵션 1 (클러스터 지름·제약 잔차 초과 시 연쇄 병합 금지)**
  - 연결 성분 내 모든 점이 단일 대표점 $\mathbf{x}^*$로부터 허용 한계 내일 때만 통합하고, 초과 시 `FAILED(VERTEX_MERGE_CONFLICT)` / `UNCERTAIN` 중단.

---

## 4. 정확 판정·구성 커널 도입 방식 — **확정**

- **Q4-A (도입 수준)**: **옵션 1 (하이브리드 2단 전략: `float64` 빠른 필터 + Python `fractions.Fraction` 기반 Exact Predicate 승격)**
  - 외부 C++ 의존성 없이 순수 Python 표준 라이브러리 기반 정확 술어로 2D 선분 교차·CCW 방향성·공면 포함·평면 부호 판정의 반올림 역전을 방지하고, 도메인 좌표 저장은 `float64` 및 `geometry_ref=None` 호환 유지.
- **Q4-B (`UNCERTAIN` 대역 유지 여부)**: **옵션 1 (`UNCERTAIN` 가드 유지)**
  - 입력 공차(`position_residual_m`, `angle_rad`)에 따른 불확실 대역 계약(`UT-GEO-011`, `SV-R02`, `SV-G01`)은 유지하고, 정확 술어는 계산 과정의 부동소수점 반올림 오판 및 순서 의존성 제거에 적용.

---

## 5. $10^4\text{ m}$ 이상 대좌표 처리 (`SV-R02`) — **확정**

- **Q5-A (원점 이동 허용 제어)**: **옵션 1 (`NormalizationPolicy` 명시적 설정 제어)**
  - `allow_coordinate_changes=False` / `allow_origin_shift=False`인 엄격한 입력 보존 모드(기존 P0 계약)에서는 $10^4\text{ m}$ 초과 시 `UNCERTAIN_COORDINATE_RANGE` 유지. 원점 이동이 명시적으로 허용된 정책에서만 작업 원점 이동 수행(실행 프로파일에 의한 하위 호환 유지).
- **Q5-B (작업 원점 산출 규칙)**: **옵션 1 (암반 외피 전체 정점 AABB 중심 `0.5 * (min_xyz + max_xyz)`)**
  - 경계면 순서, 다각형 시작 정점, 법선 반전에 불변.
- **Q5-C (승인 모델 좌표계 및 역변환 기록)**: **옵션 1 (내부 승인 모델 작업 좌표 유지 + `ChangeRecord(operation_code="ORIGIN_SHIFT")` 기록)**
  - `WorkingModel`·`CandidateBlockSystem`·`ValidatedBlockSystem` 내부 연산은 작업 좌표로 유지해 ULP 손실을 방지하고, `ChangeRecord`에 원점 이동량·역변환 정보를 기록(외부 내보내기 시 역변환 가능).

---

## 6. 제한적 정규화 및 복구 (`RepairService`) — **확정**

- **Q6-A (허용 연산 코드)**: **옵션 1 (`RECOMPUTE_SHARED_VERTEX`, `ALIGN_COPLANAR_BOUNDARY` 2종 한정)**
  - 동일 교차 사건의 중복 계산 불일치(`SV-G02`) 평면 제약 재계산 및 동일 출처 공면 경계 정합만 허용. 타 출처 실제 암교(`SV-G01`, `SV-G03`) 병합 금지.
- **Q6-B (반복 상한 및 재실행 범위)**: **옵션 1 (`maximum_attempts = 2`, `maximum_displacement_m <= snap_limit_m` + 교차 단계부터 전체 재실행)**
  - 적용 시 새 `WorkingModel`(새 `model_revision`) 및 `ChangeRecord` 생성 후 교차 단계부터 전체 재실행 및 모든 필수 검사 재실행(`SV-G04`). 동일 실패 반복 또는 상한 초과 시 즉시 중단(`IT-005`).
- **Q6-C (파괴적 보정안 차단, `SV-G05`)**: **옵션 1 (자동 적용 전면 거부 + 진단·`repair_history.json` 기록)**
  - 암교 폐쇄나 얇은 실제 블록 소멸 등 파괴적 보정은 `FAILED(REPAIR_POLICY_VIOLATION)`로 거부하고 미적용 보정안의 진단 근거를 이력에 기록.

---

## 7. 독립 누락·중첩 검증 일반화 (`system_checks.py`) — **확정**

- **Q7-A (공면 패치 분할 및 공통 면 판정)**: **옵션 1 (고유 지지 평면 단위 1회 절단 + 2D 합집합 커버리지 판정)**
  - `SV-C01`/`C02`/`C04`의 셀 폭발 및 맞붙은 패치 폐쇄 판정을 정확히 처리하기 위해 고유 평면 단위로 절단하고, 공통 면 개방/폐쇄는 해당 평면 위 모든 공면 패치의 2D 합집합으로 판정. (평면 동치 판정은 정규화/교차 단계와 동일한 공차·방식을 사용해 불일치 리스크를 통제)
- **Q7-B (`maximum_reference_cells` 자원 한계)**: **옵션 1 (기본값 `1000` 유지 + 초과 시 `INDETERMINATE (RESOURCE_LIMIT)`)**
  - 설정으로 상한 조정 가능하되, 초과 시 검증 통과로 처리하지 않고 `INDETERMINATE` 중단. (추후 고밀도 DFN을 위해 셀 교차 가지치기·상한 조정 여지 유지)
- **Q7-C (일반 3D 중첩 검사)**: **옵션 1 (볼록 반공간 교집합 판정 유지 + 비볼록 후보는 `INDETERMINATE` 차단)**
  - P1 범위에서는 볼록 다면체 반공간 교집합으로 3D 중첩을 정확히 판정하고, 비볼록 후보는 `INDETERMINATE`로 차단(일반 비볼록 3D 메쉬 불리언은 P2로 이관).
