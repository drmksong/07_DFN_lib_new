# P1 실제 코드 구현 계획 (Gate E1)

- **작성 일시**: 2026-12-08 +0900
- **선행 기준**: P0 Gate D 완료 (`140 passed`, `compileall` PASS) 및 [P1_Spec_Decisions.md](./P1_Spec_Decisions.md)
- **목적**: `coplanar_overlaps`, `multi_surface_vertices`, `multi_surface_edges`, 대좌표 작업 원점 이동(`allow_origin_shift`), 제한적 복구(`RepairService`)를 의존 순서대로 구현하고 **Gate E1** (`SV-C01~C04`, `SV-D01~D02`, `SV-G01~G05`, `SV-R02`, `IT-005`)을 통과한다.
- **제외 범위 (후속 P2~P5)**: `concave_polygons`, `faces_with_holes`, `multiple_shells`(`SV-M*`), `embed_fractures` 클리핑(`SV-E*`), `excavate`(`SV-X*`), `NativeGeometryBackend`(`SV-B*`)

---

## 실행 원칙

1. **P0 회귀 불변**: 모든 P1 기능은 `Capabilities` / `NormalizationPolicy` / `RepairPolicy`가 명시적으로 허용한 경우에만 활성화되며, 기존 P0 프로파일 140건은 100% 통과를 유지한다.
2. **독립 검증 순서 (Gemini Red → Copilot Green)**: Copilot은 테스트 코드를 작성하지 않고 구현을 완성한다. 각 단계 구현 후 Gemini가 `SV-C*` / `SV-D*` / `SV-G*` / `SV-R02` 또는 단위 반례 테스트를 독립적으로 작성·실행하고 결함 리포트를 제출한다. Copilot은 스펙과 대조한 근본 소스 수정 후 Gemini의 재검증을 받는다.
3. **단위 작업별 로그 기록**: 각 단계(`P1-01` ~ `P1-06`) 완료 시마다 `spec/2026-12-08/WorkLog.md`에 변경 파일과 `pytest` 결과를 기록한다.
4. **Stage B(`Capabilities`) 선행 게이트**: 각 P1 기능(`coplanar_overlaps`, `multi_surface_vertices`, `multi_surface_edges`)은 해당 단계의 구현·검증 완료 전까지 `PythonGeometryBackend.capabilities`에서 `False`로 유지하며, 실행 시작 시 Stage B(`requested_capabilities` vs `backend.capabilities`) 대조에서 미구현 기능 요청 시 `UNSUPPORTED`로 차단되는지 함께 검증한다.

---

## P1-01 — 도메인·정책 확장 및 하이브리드 정확 술어 기반

- **목표**: P1 정책/도메인 스키마 확장 및 `fractions.Fraction` 기반 정확 술어 유틸리티 구축
- **구현 대상**:
  - `src/rockblocks/normalization/policy.py`: `allow_origin_shift: bool = False` 추가
  - `src/rockblocks/domain/working.py`: `WorkingModel.origin_shift_xyz: tuple[float, float, float] | None = None` 추가
  - `src/rockblocks/application/config.py`: `validate_config`에 `allow_origin_shift` 및 `RepairPolicy` P1 허용 코드 검증 정렬
  - `src/rockblocks/geometry/_exact_predicates.py` (신설): `fractions.Fraction` 기반 2D CCW 방향성, 2D 선분 교차, 점-다각형 포함, 3D 평면 부호 판정 Exact Predicate 모듈
  - `src/rockblocks/geometry/backend/python_backend.py`: `float64` 빠른 필터 후 모호 구간에서 Exact Predicate 승격 연결 (단, `position_residual_m`/`angle_rad`에 따른 `UNCERTAIN` 계약 유지)
- **필수 검증**:
  - 기존 `tests/unit/test_p0_common_contracts.py`, `test_p0_geometry_backend.py` 전수 PASS
  - Exact Predicate 단위 테스트(직선 위 공선점·회전된 정밀 교차에서 부호 역전 없음 확인)

---

## P1-02 — 대좌표 원점 이동(`allow_origin_shift`) 및 `SV-R02`

- **목표**: $10^4\text{ m}$ 이상 대좌표 입력 시 명시적 작업 원점 이동 및 `ChangeRecord("ORIGIN_SHIFT")` 기록
- **구현 대상**:
  - `src/rockblocks/verification/input_checks.py`: `allow_origin_shift=True` 시 전역 상한 대신 AABB 중심 이동 후 상대 범위($\le 10^4\text{ m}$) 검사
  - `src/rockblocks/normalization/service.py`: 암반 외피 전체 정점의 AABB 중심 $\mathbf{o}_{\text{work}} = \frac{1}{2}(\mathbf{x}_{\min} + \mathbf{x}_{\max})$ 산출, 좌표 이동, `WorkingModel.origin_shift_xyz` 및 `ChangeRecord("ORIGIN_SHIFT")` 기록
- **필수 검증**:
  - `SV-R02`: `allow_origin_shift=False`일 때 기존 `UNCERTAIN_COORDINATE_RANGE` 회귀 PASS
  - `SV-R02` (`allow_origin_shift=True` 프로파일): `(1e6, -1e6, 1e6) m` 이동 모델 승인(`SUCCESS`), 체적 `[0.5, 0.5]`, `ChangeRecord("ORIGIN_SHIFT")` 존재 확인

---

## P1-03 — 공면 2D 오버레이·볼록 셀 분해 및 이음새 처리 (`coplanar_overlaps`)

- **목표**: 동일 평면 절리 중복·분할·변/점 접촉·암교 통로(`SV-C01`~`SV-C04`) 지원
- **구현 대상**:
  - `src/rockblocks/normalization/coplanar.py` (신설) 및 `normalization/service.py`:
    - `PlaneRelation.COPLANAR` 그룹별 공통 2D 프레임 투영
    - 2D 평면 오버레이 선분할 + `source_ids` 누적 + `boundary_roles`(`ORIGINAL_EXTERIOR` 우선 보존) 병합
    - 합집합 결과 오목/구멍 발생 시 2D 볼록 셀 분해
    - 변 접촉($g \le \varepsilon_p$) 병합, 점 접촉 공유 정점 처리, $(\varepsilon_p, 10\varepsilon_p]$ `UNCERTAIN`, $g > 10\varepsilon_p$ 암교 분리 유지
  - `src/rockblocks/intersections/surface_pairs.py`: 인접 공면 분할 셀 간 이음새(seam) 선분을 명시적 `IntersectionTrace`로 방출 (**중요 제한**: 이음새 trace는 새로운 `SourceJoint`나 새로운 3D 절리면/절단 평면이 아닌 **동일 평면 내부의 위상 분할선**으로만 취급하며, `BlockTracer` 이면각 $\pi$ 공면 연장 및 동일 평면 출처 규약을 유지)
  - `src/rockblocks/geometry/backend/python_backend.py`: P1-03 검증 완료 후 `capabilities.coplanar_overlaps=True` 활성화 (Stage B 대조 검증 포함)
- **필수 검증**:
  - `SV-C01` (중복 절리 → 블록 2개, 양쪽 `source_id` 보존)
  - `SV-C02` (분할 패치 → 동일 분할, 출처 보존)
  - `SV-C03` ($g \in \{10^{-3}, 10^{-5}, 10^{-6}\}$ → 블록 1개 암교 보존) & `SV-C04` ($g=0$ → 블록 2개 폐쇄)

---

## P1-04 — 다중 교차(`SV-D01`, `SV-D02`) 및 정점 통합 정책

- **목표**: 4면 이상 동점, 3면 이상 공유선, 동일 사건 해석해 대표점 및 연쇄 근접 차단
- **구현 대상**:
  - `src/rockblocks/topology/vertices.py`:
    - 4면 이상 동점: 특잇값 조건($\sigma_3/\sigma_1$) 최선 3면 조합으로 `solve_three_planes()` 해 $\mathbf{x}^*$ 산출 + 잔여 평면 3구간 잔차 검산
    - 동일 지지면 조합 중복 이벤트는 평면 해석해로 통합, 연쇄 근접(`A-B-C`) 클러스터 지름/잔차 초과 시 `VERTEX_MERGE_CONFLICT`
  - `src/rockblocks/topology/edges.py`:
    - 동일 직선 위 공선 `IntersectionTrace`를 1D 파라미터 구간으로 분할·통합해 단일 `(fwd, rev)` 모서리 쌍 및 `incident_surface_ids` 합집합 생성
  - `src/rockblocks/reconstruction/block_tracing.py`:
    - `multi_surface_edges=True` 시 셸 내부 모서리 2회 상쇄 유지 + 서로 다른 블록 셸 간 공유 모서리 재사용 허용
    - `(FaceId, orientation)` 단위 사용 추적 및 최소 양의 회전각($\theta_i$) 다중 쐐기 선택
- **필수 검증**:
  - Red 테스트 작성 전 `SV-D01` 기준 분할 fixture 사전 고정: 선택된 4개 평면 좌표에 대해 **기대 블록 수, 각 블록 체적, 블록 인접 관계 그래프, 각 면의 출처(`source_ids`)**를 `tests/fixtures/`에 먼저 확정
  - `SV-D01` (4면 동점: 정점 1개, 관련 면 ID 4개 이상, 순서 무관 정점 증식 없음 + 고정 기준 분할 1:1 공간/체적/인접성 일치)
  - `SV-D02` (3면 이상 공유선: 유령 쐐기 블록 없음, 입력 순서 불변성)
  - `PythonGeometryBackend.capabilities`의 `multi_surface_vertices`, `multi_surface_edges` 활성화 및 Stage B 대조 확인

---

## P1-05 — 제한적 복구(`RepairService`) 및 파이프라인 반복 제어 (`SV-G01`~`SV-G05`, `IT-005`)

- **목표**: 동일 사건 계산 불일치의 안전 복구 및 파괴적 보정안 차단
- **구현 대상**:
  - `src/rockblocks/repair/service.py`:
    - 허용 연산 `RECOMPUTE_SHARED_VERTEX`, `ALIGN_COPLANAR_BOUNDARY` 구현
    - 타 출처 실제 간극(`SV-G01`, `SV-G03`) 병합 금지, 한계(`maximum_displacement_m <= snap_limit_m`) 초과 거부
    - 암교 폐쇄/얇은 실제 블록 소멸 등 파괴적 보정안(`SV-G05`) 자동 적용 거부(`REPAIR_POLICY_VIOLATION`) 및 진단 기록
  - `src/rockblocks/application/pipeline.py`:
    - 복구 루프(`maximum_attempts=2`, 동일 실패 반복 시 즉시 중단 `IT-005`)
    - 적용 시 새 `WorkingModel`(새 `model_revision`), `ChangeRecord`, `repair_history.json` 기록 후 교차 단계부터 전체 재실행·재검증(`SV-G04`)
    - **파괴적 보정 재검증 필수 Gate**: 보정 전후 비교를 통해 얇은 실제 블록 소멸 또는 열려 있던 암교 통로 폐쇄(`SV-G05`)가 발생하지 않았는지 수정 후 재검증 필수 항목으로 검사(발생 시 승인 차단)
- **필수 검증**:
  - `SV-G01`~`SV-G05`, `IT-005`

---

## P1-06 — 독립 검증기 일반화 & Gate E1 최종 합격 검증

- **목표**: 공면·다중 교차 환경에서 `system_checks.py` 완전성 확보 및 Gate E1 전체 통과
- **구현 대상**:
  - `src/rockblocks/verification/system_checks.py`:
    - `_build_reference_cells`: 고유 지지 평면(Plane) 단위 1회 절단 + 인접 셀 공통 면의 공면 패치 2D 합집합 커버리지 판정
    - `maximum_reference_cells=1000` 초과 시 `INDETERMINATE (RESOURCE_LIMIT)` 유지
    - `check_interior_overlaps`: 볼록 반공간 교집합 유지 + 비볼록 후보 `INDETERMINATE`
- **Gate E1 최종 합격 기준**:
  - `tests/system_verification`에 `test_p1_coplanar.py` (`SV-C01~C04`), `test_p1_degeneracies.py` (`SV-D01~D02`), `test_p1_repair_and_gaps.py` (`SV-G01~G05`), `SV-R02` (P1 + P0), 확장 불변성(`SV-I01~I04` 공면/다중교차 변형) 전수 PASS
  - 기존 P0 140개 테스트 전수 PASS, `SKIPPED` 0건, `compileall` PASS
