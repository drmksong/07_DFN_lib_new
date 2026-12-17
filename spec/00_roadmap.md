## P0 — 기본 구현

상태: P0 Gate D 구현·시스템 합격 검증 완료 (2026-12-08 최종 재검증: `140 passed`, `compileall` PASS)

상세 계획은 [2026-12-06 P0 구현 계획](./2026-12-06/P0_ImplementationPlan.md)을 따른다.

### P0 구현 단계

| 단계 | 구현 범위 | 선행 단계 | 필수 합격 기준 |
|---|---|---|---|
| P0-01 | 시험 기반·도메인 계약·설정·공통 반환형 | 없음 | Gate A PASS; 원본 불변성, 배열/단위 규칙, OperationResult 시험 PASS |
| P0-02 | Python 기하 백엔드 P0 연산 | P0-01 | 면 교차, 선분 교차, 세 평면 교점, 포함 판정과 수치 가드 시험 PASS |
| P0-03 | 교차선분망·정점·모서리·면 추적 기반 | P0-02 | TraceNetwork, EdgeNetwork, FaceTracer와 면 면적 시험 PASS |
| P0-04 | dead-end 정리·면 정리·셸 추적·영역 분류 | P0-03 | 면 선택과 셸 추적 시험 PASS; SV-T00~T05 후보 생성 PASS |
| P0-05 | 운영 검증기·독립 기준 분할·승인 게이트 | P0-04 | 누락·중첩·폐합·검증 미실행 차단 시험 PASS |
| P0-06 | 표준 파이프라인·공개 API·실행 산출물 | P0-05 | 공개 흐름에서 후보와 승인 구분; manifest/검증 보고서 실제 파일 생성 PASS |
| P0-07 | P0 전체 합격 검증 | P0-06 | SV-T00~T06, SV-R01/R03/R04, 결정론 키, P0 좌표 상한 내 국소 원점 체적 시험 PASS |

### P0 고정 범위

- 볼록 암반 외피와 단순 볼록 다각형 유한 절리
- 일반 비평행 교차와 명확한 평행 분리
- 세 개 이하 지지 평면으로 정의되는 교차 정점
- 하나의 경계 셸로 표현 가능한 블록
- `float64_residual_guarded` 수치 전략
- 방향성 입체각 합 기반 블록 내부점 판정
- 회전각 기반 면 선택과 결정론적 전순서 키
- JSON + NPZ 실행 산출물
- 필수 검사를 모두 PASS한 경우에만 승인

### P0 제외 범위

- 공면 면적 중첩과 다중 교차
- 오목 입력 면과 내부 구멍
- 복수 셸
- 원본 절리 재배치
- 굴착과 해석기 연동
- 해석적 원판·타원판
- 선택적 C++ 백엔드

기준 문서:

- [P0 구현 범위](./03_DesignSpec.md)
- [P0 시험 게이트](./04_Test_Verification.md)
- [P0 코드 구조](./02_Codebase_Structure.md)


## P1 — 공면·다중 교차·강건성

상태: **P1 Gate E1 구현·시스템 합격 검증 완료 (2026-12-08: `181 passed`, `compileall` PASS)** — 상세 결정은 [P1 스펙 의사결정 기록](./2026-12-08/P1_Spec_Decisions.md), 구현 계획은 [P1 구현 계획](./2026-12-08/P1_ImplementationPlan.md)을 따른다.

**확정 결정 요약**

- 공면 다각형 분할 방식 (`coplanar_overlaps=True`)
  - 공통 평면별 2D 오버레이 선분할 + `source_ids` 누적(`ORIGINAL_EXTERIOR` 역할 합집합 보존)
  - 오목/구멍 발생 시 2D 볼록 셀 분해(내부 seam은 공면 연장 처리, 필요 시 seam trace 방출)
  - 변 접촉($g=0$) 폐쇄, 점 접촉(암교 유지), $g \in (\varepsilon_p, 10\varepsilon_p]$ `UNCERTAIN`, $g > 10\varepsilon_p$ 암교 보존
- 다중 교차 처리 (`multi_surface_vertices=True`, `multi_surface_edges=True`)
  - 4개 이상 지지 평면 동점: 최선 조건 3면 주해 + 잔여 평면 3구간 잔차 검산
  - 3개 이상 지지 평면 공유선: 1D 구간 분할(Overlay) 통합, 셸 내부 2회 상쇄 유지 + `(FaceId, orientation)` 단위 전역 최소 회전각 다중 쐐기 선택
- 정점 통합 정책
  - 동일 교차 사건 대표점은 지지 평면 방정식 해석해 사용
  - 입력 보존 모드(`allow_coordinate_changes=False`) vs 보정 허용 모드 엄격 분리, 연쇄 근접(`A-B-C`) 한계 초과 시 병합 금지
- 정확 판정·구성 커널 도입 방식
  - `float64` 빠른 필터 + Python 표준 `fractions.Fraction` 기반 Exact Predicate 승격 (`UNCERTAIN` 대역 계약 유지)
- $10^4\,m$ 이상의 좌표 처리
  - `NormalizationPolicy.allow_origin_shift` 명시적 제어, 암반 외피 전체 정점 AABB 중심 작업 원점 산출
  - 내부 승인 모델은 작업 좌표 유지 + `WorkingModel.origin_shift_xyz` 및 `ChangeRecord("ORIGIN_SHIFT")` 기록
- 제한적 정규화와 복구
  - 허용 연산: `RECOMPUTE_SHARED_VERTEX`, `ALIGN_COPLANAR_BOUNDARY` 2종 한정
  - `maximum_attempts=2`, `maximum_displacement_m <= snap_limit_m`, 교차 단계부터 전체 재실행·재검증
  - 암교 폐쇄/얇은 블록 소멸 등 파괴적 보정안(`SV-G05`) 자동 적용 전면 거부
- 독립 누락·중첩 검증의 일반화
  - 고유 지지 평면 단위 1회 절단 + 2D 합집합 커버리지 판정
  - `maximum_reference_cells=1000` 기본 유지(초과 시 `INDETERMINATE`), 볼록 반공간 교집합 3D 중첩 판정 유지

근거: [03_DesignSpec.md](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/spec/03_DesignSpec.md:134), [03_DesignSpec.md](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/spec/03_DesignSpec.md:1494)

---

## P2 — 오목 구성·내부 구멍·복수 셸

상태: **P2 스펙 결정 확정 (2026-12-08)** — 상세 결정은 [P2 스펙 의사결정 기록](./2026-12-08/P2_Spec_Decisions.md), 구현 계획은 [P2 구현 계획](./2026-12-08/P2_ImplementationPlan.md)을 따른다.

**확정 결정 요약**

- 오목 다각형 입력·삼각분할 (`concave_polygons=True`)
  - Exact Predicate 보강 ear clipping 유지, 자기교차·퇴화는 `FAILED` / 수치 잔차 모호성만 `UNCERTAIN`
  - 초기 암반 외피(`SourceSolid`)는 볼록 유지, 절리 다각형(`SourceJoint`) 및 재구성 면·블록의 오목 구성 허용
- 내부 구멍 표현 및 면 추적 (`faces_with_holes=True`)
  - 외곽 CCW / 구멍 CW 정규화, 엄격 포함·구멍 간 비중첩(변 공유 `FAILED`, 점 접촉 `nonmanifold_contacts` 연계), 구멍-외곽 bridge + ear clipping 삼각분할
- 복수 셸 구조 & 공동 귀속 (`multiple_shells=True`, `SV-M01~M02`)
  - 법선 방향 그대로 부호 체적(`+` 외곽 셸 / `-` 공동 `cavity_shell_ids`) 유지·합산, 엄격 내부 대표점으로 포함 판정(`UNCERTAIN` 가드)
- 비다양체 접촉 (`nonmanifold_contacts=True`) & 체적 연결성 분리
  - 블록 간 점·선 접촉만 허용(블록 내부 자기접촉 차단), `check_block_connectedness`의 면 공유/체적 내부 연결성 기준 분리
- 독립 검증기 일반화 (`system_checks.py`)
  - 비볼록/공동 셸 `check_interior_overlaps`(면 관통 + 엄격 내부 표본점 상호 외부 확인), 구멍 제외 2D 차집합 커버리지

근거: [03_DesignSpec.md](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/spec/03_DesignSpec.md:136), [03_DesignSpec.md](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/spec/03_DesignSpec.md:2478)

---

## P3 — 원본 절리 재배치

**우선 결정**

- 원본 절리와 승인된 작업 기하의 대응 형식
- 블록별 절리 패치 분할 규칙
  - 내부
  - 공유 인터페이스
  - 노출면
  - 점·선 접촉
- 일반 고체 클리핑 알고리즘
  - 볼록과 오목 블록을 모두 지원할지
  - 차집합 연산의 범위
- 원본 절리 연장 금지와 실제 유한 범위 처리
- 재배치 실패와 블록 승인 상태의 분리
- 결과 저장 형식
  - `EmbeddedFracturePatch`
  - 원본 절리 출처 참조
  - 인터페이스 면 참조

근거: [03_DesignSpec.md](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/spec/03_DesignSpec.md:136), [03_DesignSpec.md](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/spec/03_DesignSpec.md:3423)

---

## P4 — 굴착과 정식 모델 교환

> *(참고: DEM/DDA 해석기 어댑터 연동은 외부 해석기 개발 완료 후 **P6**으로 분리·연기한다.)*

**우선 결정**

- 굴착 공간 표현
  - 폐합 여부
  - 방향
  - 자기교차 금지 조건
- 고체 차집합 연산
  - 블록마다 제거할지
  - 잔존 연결 성분을 어떻게 분리할지
- 계보 데이터 계약
  - unchanged
  - modified
  - removed
  - split
- 굴착 후 재검증 흐름
  - 후보 생성
  - 인터페이스 재구성
  - 검증
  - 승인
  - 절리 재배치
- 자유면과 기존 절리면의 출처 분리
- 정식 모델 교환 형식
  - `ResultWriter`/`ResultReader`
  - JSON, NPZ 또는 별도 형식
  - 정식 스키마 버전 및 무결성 정책

근거: [03_DesignSpec.md](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/spec/03_DesignSpec.md:137), [03_DesignSpec.md](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/spec/03_DesignSpec.md:3440), [03_DesignSpec.md](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/spec/03_DesignSpec.md:3653)

---

## P5 — 방식 A: C++ 코어 백엔드 + 멀티코어 병렬화 + 단일 실행파일 배포

> *(학술 연구 및 빠른 반복 검증에 최적화된 5단계: 연산 병목 코어만 C++20 + OpenMP로 포팅하고, 기존 Python 입출력·VTK·Qt 어댑터 및 pytest 회귀 체계를 유지한 채 단일 실행파일로 패키징한다. 세부 계획: `spec/2026-12-18/Phase5_CPP_Core_Plan.md`)*

**우선 결정**

- 사전 프로파일링 및 포팅 대상 선정 로직 (**필수 선행**)
  - 대규모 DFN + 굴착 벤치마크 스위트 정의 (`tundemo_204`, `368` 등)
  - 단계별/함수별 실행 시간(`cProfile` / `perf_counter`) 및 호출 빈도·NumPy 오버헤드 측정
  - 정량적 포팅 선정 기준(시간 점유율 임계치, FFI 호출 오버헤드 대비 순이득)으로 핫스팟 확정
- 이전 범위 (코어 엔진 중심)
  - `verification` (`check_self_intersections`, `check_interior_overlaps`, `check_system_coverage`), `block_tracing`, `face_tracing`, `shell_grouping`, `reference_oracle` (BSP 분할·병합), `occt_carving` (터널 단면 필터 + OpenMP 멀티코어 굴착)
- 네이티브 모듈 인터페이스
  - `pybind11` / `nanobind` 기반 배열 소유권·연속 메모리·수명 계약 및 예외/진단 변환
- 의미 동등성 기준
  - 교차 관계, 위상 연결, 체적 분할, 원본 귀속, 오류 상태, 허용 오차(tolerances) 100% 보존
- 빌드·단일 실행파일 배포 범위
  - 지원 운영체제 (macOS Apple Silicon / Windows / Linux)
  - native 미탑재 시 Python 백엔드 fallback 동작
  - **PyInstaller / Nuitka** 기반 Python 런타임 + C++ 확장 모듈(`.so`/`.pyd`) + OCCT 포함 단일 실행파일 배포

근거: [03_DesignSpec.md](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/spec/03_DesignSpec.md:138), [03_DesignSpec.md](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/spec/03_DesignSpec.md:4321)

---

## P6 — 방식 B: 100% 순수 C++ 전체 포팅 및 해석기 연동 (후속, 충분한 공수 확보 후 진행)

> *(방식 A 완료 및 학술 검증 안정화 이후, 충분한 개발 여건·공수가 확보되었을 때 Python 의존성을 완전히 제거한 순수 네이티브 C++ 전체 포팅과 외부 DEM/DDA 해석기 연동을 진행한다. 세부 계획: `spec/2026-12-18/Phase6_Pure_CPP_Solver_Plan.md`)*

**우선 결정**

- 100% 순수 C++ 전체 포팅 (방식 B)
  - JSON/DXF 입출력(`nlohmann/json`, `libdxfrw`), 네이티브 OCCT C++ API, VTK/Qt6 C++ 시각화, CMake 크로스플랫폼 빌드 및 C++ 테스트 스위트(Catch2/GTest) 이식
- 해석기별 compatibility 정책 및 어댑터 범위
  - DEM/DDA 중 우선 대상, 동적 접촉과 초기 인접성의 분리
  - 절리 패치(`EmbeddedFracturePatch`)·자유면·계보의 해석기 입력 매핑

---

## 단계 간 공통 결정

- 현재 제외 범위와의 경계
  - P2의 오목 구성은 이번 사용자 요청 범위에서 제외
  - P3 절리 재배치와 P5 C++도 제외
- P1에서도 사용할 결정 규칙
  - 정확 판정 백엔드 도입 시 기존 `geometry_ref=None`과의 호환
  - 새 기능 활성화 시 `Capabilities`와 시험 게이트 갱신
  - 형상 변경 후 검증 보고서 재사용 금지
  - 미지원 기능을 지원 목록에 포함 금지
