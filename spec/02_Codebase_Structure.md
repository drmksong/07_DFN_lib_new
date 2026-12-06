
# 02. Codebase Structure
## 유한 절리 기반 암블록 식별 시스템의 정식 코드베이스 구조

- 문서 ID: RB-02
- 문서 버전: 0.2.1
- 문서 상태: P0 구조 기준본
- 패키지 이름: `rockblocks`
- 주 구현 언어: Python
- 선택적 확장 언어: C++
- 기준 문헌: Tian et al. (2026), Chapter 3

관련 문서:

- `01_System_Specification.md`
- `02_Codebase_Structure.md`
- `03_DesignSpec.md`
- `04_Test_Verification.md`

---

# 1. 문서의 목적과 우선 범위

## 1.1 목적

본 문서는 다음 항목의 유일한 구조 기준이다.

1. 저장소의 디렉터리 구조.
2. Python 모듈의 정확한 파일 경로.
3. 파일별 책임.
4. 파일별 공개 클래스·함수·자료형 이름.
5. 모듈 사이의 허용 의존 관계.
6. Python과 C++ 구현의 연결 위치.
7. 구현 단계별 파일 구성.

본 문서는 함수의 전체 시그니처나 클래스의 전체 필드를 정의하지 않는다. 해당 내용은 본 문서의 경로와 공개 심볼을 그대로 사용하여 `03_design_spec.md`에서 정의한다.

## 1.2 문서별 책임

| 문서 | 책임 |
|---|---|
| `01_spec.md` | 연구 요구사항, 블록 정의, 적용 범위, 알고리즘 원칙 |
| `02_codebase_structure.md` | 디렉터리·파일·공개 심볼·모듈 책임·의존 관계 |
| `03_design_spec.md` | 클래스 필드, 함수 시그니처, 자료형, 처리 계약, 호출 순서 |
| `04_test_and_verification.md` | 구현 기능 테스트와 전체 시스템 Verification |

## 1.3 충돌 처리

문서 사이에 충돌이 있으면 구현자가 임의로 선택하지 않는다.

- 요구사항 충돌은 01을 기준으로 해결한다.
- 경로·파일·공개 심볼 충돌은 02를 기준으로 해결한다.
- 상세 데이터 계약 충돌은 03에서 해결한다.
- 시험과 합격 기준 충돌은 04에서 해결한다.
- 해결 후 관련 문서를 함께 갱신한다.

03에서 새 파일이나 공개 심볼이 필요하면 먼저 02를 수정한다.

최신 작성 시점만을 이유로 다른 문서의 계약을 자동 무효화하지 않는다.

## 1.4 이전 초안과의 관계

본 문서는 이전 대화에서 작성한 코드베이스 구조 초안을 대체한다.

특히 다음을 확정한다.

- 코드 구조는 본 문서의 파일 목록을 따른다.
- `compute/`는 사용하지 않는다.
- Python/C++ 계산 구현 선택은 `geometry/backend/`에서 관리한다.
- 공통 데이터 모델은 `domain/`에만 정의한다.
- 실행 중 결과 검사는 `verification/`에서 수행한다.
- 연구·개발용 시험 코드는 저장소 최상위 `tests/`에 둔다.

기존 초안의 클래스나 파일을 본 문서와 병행하여 생성하지 않는다.

---

# 2. 시스템 구성 원칙

## 2.1 원본과 작업 데이터 분리

원본 모델은 변경하지 않는다.

정규화, 교차, 분할, dead-end 정리 및 복구는 작업 모델이나 단계별 산출물에 적용한다.

원본과 작업 데이터의 대응 관계를 보존한다.

## 2.2 기하와 위상 분리

- 기하: 좌표, 평면, 유한 면 영역, 교차 위치, 거리.
- 위상: 정점·모서리·면·셸·블록의 연결 관계.

기하적으로 가까운 객체를 위상적으로 같은 객체로 간주하는 판단은 명시적인 정책을 거친다.

## 2.3 검출·검증·복구 분리

- 검출: 블록 후보 구성.
- 검증: 후보와 체적 분할의 유효성 검사.
- 복구: 허용된 정책에 따른 작업 모델 변경.

복구 후에는 관련 단계를 재실행하고 재검증한다.

검증기는 검사 중 후보 형상을 수정하지 않는다.

## 2.4 미관통 절리 사후 재배치

블록 검출에 필요하지 않은 dead-end 요소는 검출용 데이터에서 제외할 수 있다.

블록 확정 후 원본 절리를 다시 배치하고 블록별로 잘라 기록한다.

검출 과정에서 발생한 잔여 조각을 내부 절리의 원본으로 사용하지 않는다.

## 2.5 공통 인터페이스

인접 블록은 가능한 한 동일한 면 패치를 반대 방향으로 참조한다.

블록별로 독립 생성한 면을 거리 기준으로 사후 매칭하는 방식을 기본 구조로 삼지 않는다.

## 2.6 명시적 미지원

초기 구현이 지원하지 않는 배치는 다음과 같이 처리한다.

- 미지원.
- 판정 불확실.
- 처리 실패.

미지원 기하를 조용히 생략하거나 빈 교차로 반환하지 않는다.

최종 연구 목표와 초기 구현 범위는 별도로 기록한다.

---

# 3. 기술 구성

## 3.1 Python 우선 구현

Python으로 기준 구현을 작성한다.

성능 측정 후 필요한 계산만 선택적으로 C++로 이전한다.

Python 구현을 비교 기준으로 유지하되, Python 결과 자체를 정답으로 간주하지 않는다.

## 3.2 기하 계산 백엔드

기하 계산 백엔드는 다음을 담당한다.

- 기하 판정.
- 교차 기하 생성.
- 영역 제한과 클리핑.
- 지원 범위 안의 포함 관계 및 불리언 연산.
- 향후 필요한 배치 계산.

백엔드는 다음 위치에서 선택한다.

```text
rockblocks/geometry/backend/
```

초기 Python 백엔드와 향후 C++ 백엔드는 동일한 공개 계약을 따른다.

## 3.3 백엔드와 연구 알고리즘의 경계

백엔드는 기하 연산을 제공한다.

다음 정책은 백엔드에 숨기지 않는다.

- 블록의 정의.
- 정규화와 복구 허용 여부.
- 원본 절리 보존.
- 블록 후보 승인.
- 검증 프로파일.
- 해석기 출력 정책.

면·블록 추적은 우선 Python 모듈에서 구현한다.

향후 위상 추적 자체를 C++로 이전해야 하면 별도 설계 결정을 거쳐 본 문서와 03을 함께 수정한다.

## 3.4 수치 데이터

- 좌표 배열 기본형: 64비트 부동소수점.
- 연결 인덱스 배열 기본형: 64비트 정수.
- 내부 길이 기본 단위: m.
- 내부 배열 인덱스: 0부터 시작.

이 저장 형식만으로 강건한 기하 판정이 보장되는 것은 아니다.

정확 판정이나 고정밀 연산을 위한 백엔드 내부 표현을 허용한다.

---

# 4. 정식 저장소 구조

아래 목록은 정식 구조 기준이다.

```text
project-root/
├── README.md
├── LICENSE
├── CITATION.cff
├── CONTRIBUTING.md
├── CHANGELOG.md
├── pyproject.toml
├── .gitignore
│
├── docs/
│   ├── 01_spec.md
│   ├── 02_codebase_structure.md
│   ├── 03_design_spec.md
│   ├── 04_test_and_verification.md
│   ├── decisions/
│   ├── algorithms/
│   ├── data_formats/
│   ├── user_guide/
│   └── references/
│
├── src/
│   └── rockblocks/
│       ├── __init__.py
│       │
│       ├── api/
│       │   ├── __init__.py
│       │   └── public.py
│       │
│       ├── application/
│       │   ├── __init__.py
│       │   ├── config.py
│       │   ├── context.py
│       │   ├── pipeline.py
│       │   └── results.py
│       │
│       ├── domain/
│       │   ├── __init__.py
│       │   ├── ids.py
│       │   ├── enums.py
│       │   ├── diagnostics.py
│       │   ├── results.py
│       │   ├── geometry.py
│       │   ├── source.py
│       │   ├── provenance.py
│       │   ├── working.py
│       │   ├── intersections.py
│       │   ├── topology.py
│       │   ├── blocks.py
│       │   ├── verification.py
│       │   ├── embedding.py
│       │   └── excavation.py
│       │
│       ├── geometry/
│       │   ├── __init__.py
│       │   ├── arrays.py
│       │   ├── transforms.py
│       │   ├── spatial_index.py
│       │   └── backend/
│       │       ├── __init__.py
│       │       ├── protocol.py
│       │       ├── registry.py
│       │       ├── python_backend.py
│       │       └── native_backend.py
│       │
│       ├── normalization/
│       │   ├── __init__.py
│       │   ├── policy.py
│       │   └── service.py
│       │
│       ├── intersections/
│       │   ├── __init__.py
│       │   ├── surface_pairs.py
│       │   └── trace_network.py
│       │
│       ├── topology/
│       │   ├── __init__.py
│       │   ├── vertices.py
│       │   ├── edges.py
│       │   └── interfaces.py
│       │
│       ├── reconstruction/
│       │   ├── __init__.py
│       │   ├── edge_cleanup.py
│       │   ├── face_tracing.py
│       │   ├── face_cleanup.py
│       │   ├── block_tracing.py
│       │   ├── shell_grouping.py
│       │   └── region_classification.py
│       │
│       ├── verification/
│       │   ├── __init__.py
│       │   ├── input_checks.py
│       │   ├── geometry_checks.py
│       │   ├── topology_checks.py
│       │   ├── block_checks.py
│       │   ├── system_checks.py
│       │   └── service.py
│       │
│       ├── repair/
│       │   ├── __init__.py
│       │   ├── policy.py
│       │   └── service.py
│       │
│       ├── fracture_embedding/
│       │   ├── __init__.py
│       │   └── service.py
│       │
│       ├── excavation/
│       │   ├── __init__.py
│       │   └── service.py
│       │
│       ├── postprocessing/
│       │   ├── __init__.py
│       │   └── statistics.py
│       │
│       ├── adapters/
│       │   ├── __init__.py
│       │   ├── input/
│       │   │   ├── __init__.py
│       │   │   └── model_io.py
│       │   ├── output/
│       │   │   ├── __init__.py
│       │   │   └── result_io.py
│       │   ├── visualization/
│       │   │   ├── __init__.py
│       │   │   └── export.py
│       │   └── solvers/
│       │       ├── __init__.py
│       │       └── protocol.py
│       │
│       └── observability/
│           ├── __init__.py
│           ├── artifacts.py
│           ├── events.py
│           └── reporting.py
│
├── cpp/
│   ├── CMakeLists.txt
│   ├── include/
│   │   └── rockblocks/
│   ├── src/
│   ├── bindings/
│   └── tests/
│
├── schemas/
├── configs/
├── tests/
│   ├── conftest.py
│   ├── unit/
│   ├── integration/
│   ├── system_verification/
│   │   ├── reference_cases/
│   │   ├── invariance/
│   │   ├── degeneracies/
│   │   └── backend_equivalence/
│   ├── regression/
│   └── fixtures/
│
├── examples/
├── benchmarks/
├── scripts/
└── runs/
```

## 4.1 구조 생성 시점

`cpp/`와 C++ 빌드 설정은 C++ 도입 시점에 생성한다.

`native_backend.py`는 인터페이스를 먼저 정의할 수 있지만, 확장 모듈이 없는 상태에서는 미지원 상태를 명시한다.

나머지 파일도 구현 단계에 맞춰 생성한다. 모든 파일에 의미 없는 빈 구현을 한 번에 작성할 필요는 없다.

## 4.2 파일 추가 규칙

본 목록 밖의 운영 코드 파일이 필요하면 다음 순서로 처리한다.

1. 파일의 필요성과 책임을 확인한다.
2. 기존 파일과 책임이 겹치는지 확인한다.
3. 02에 경로와 공개 심볼을 추가한다.
4. 03에 상세 계약을 추가한다.
5. 대응 시험을 04에 연결한다.
6. 구현한다.

---

# 5. 공통 데이터 모델: `domain/`

## 5.1 역할

`domain/`은 모듈 사이에서 교환하는 자료형을 정의한다.

알고리즘 서비스, 파일 저장, 외부 기하 라이브러리 호출을 수행하지 않는다.

외부 기하 라이브러리 전용 객체를 공통 모델의 필수 필드로 사용하지 않는다.

## 5.2 파일 및 공개 심볼

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `domain/ids.py` | `SourceId`, `SurfaceId`, `TraceId`, `VertexId`, `EdgeId`, `FaceId`, `FaceUseId`, `ShellId`, `BlockId`, `GeometryRef` | 객체 식별자 타입 |
| `domain/enums.py` | `OperationStatus`, `Severity`, `CheckStatus`, `PlaneRelation`, `BoundaryRole`, `FracturePatchRole` | 공통 상태·관계 분류 |
| `domain/diagnostics.py` | `Diagnostic` | 오류·경고·불확실성 기록 |
| `domain/results.py` | `OperationResult` | 공통 연산 반환형 |
| `domain/geometry.py` | `Plane`, `LocalFrame`, `PolygonRegion`, `EllipseRegion`, `SurfaceRegion`, `GeometryMeasure` | 공통 기하와 측정 결과 |
| `domain/source.py` | `SourceJoint`, `SourceBoundaryFace`, `SourceSolid`, `SourceModel` | 변경하지 않는 원본 모델 |
| `domain/provenance.py` | `SourceReference`, `ChangeRecord` | 원본 귀속과 변경 이력 |
| `domain/working.py` | `CuttingSurface`, `WorkingModel` | 작업 절단면과 작업 모델 |
| `domain/intersections.py` | `IntersectionTrace`, `PointContact`, `CoplanarOverlap`, `SurfaceIntersectionSet`, `IntersectionEvent`, `TraceNetwork`, `SurfaceClipResult` | 교차 및 클리핑 결과 |
| `domain/topology.py` | `Vertex`, `VertexTable`, `DirectedEdge`, `EdgeLoop`, `FacePatch`, `FaceUse`, `EdgeNetwork`, `SurfaceEdgeView`, `FaceArrangement` | 공통 위상 구조 |
| `domain/blocks.py` | `Shell`, `BlockCandidate`, `CandidateBlockSystem`, `RegionSide`, `SharedInterface`, `ValidatedBlockSystem` | 블록·셸·영역 인접성 |
| `domain/verification.py` | `CheckResult`, `VerificationProfile`, `VerificationReport` | 검증 계약과 결과 |
| `domain/embedding.py` | `EmbeddedFracturePatch`, `FractureEmbeddingResult` | 블록별 절리 재배치 결과 |
| `domain/excavation.py` | `ExcavationRequest`, `BlockLineageEntry`, `ExcavationCandidateResult` | 굴착 요청과 계보 |

## 5.3 공통 반환형의 기본 결정

공통 반환형 이름은 다음으로 통일한다.

```text
OperationResult
```

`StageResult`, `ComputeResult` 등 같은 목적의 별도 공통 반환형을 중복 생성하지 않는다.

성공은 값이 있는 성공과 값이 없는 성공을 모두 허용한다.

따라서 다음 두 상태를 구분한다.

- 성공했지만 추가 반환값이 없음.
- 실패하여 정상 반환값이 없음.

판정은 `value is None`이 아니라 명시적인 상태 필드로 수행한다.

빈 교차는 성공한 교차 결과 안에 표현한다.

## 5.4 자료형 정의 위치

다음 원칙을 따른다.

- 여러 모듈이 공유하는 결과: `domain/`.
- 한 서비스 내부에서만 사용하는 작업 자료형: 해당 서비스 파일의 비공개 타입.
- 서비스 사이에 전달하는 중간 산출물: 해당 생산 모듈의 명시적 공개 타입.
- 설정: `application/config.py` 또는 해당 정책 파일.
- 실행 문맥: `application/context.py`.

같은 클래스 이름을 여러 파일에서 재정의하지 않는다.

## 5.5 후보와 승인 결과

- `CandidateBlockSystem`: 검증 전 또는 검증 중인 블록 시스템.
- `ValidatedBlockSystem`: 지정한 검증 프로파일의 필수 검사를 통과한 시스템.

`ValidatedBlockSystem`이라는 이름은 모든 입력에 대한 수학적 증명이 완료되었다는 뜻이 아니다.

검증 서비스의 승인 절차를 통해서만 생성하는 것을 원칙으로 한다.

---

# 6. 기하 연산 계층: `geometry/`

## 6.1 파일 및 공개 심볼

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `geometry/arrays.py` | `readonly_float_array`, `readonly_index_array`, `require_finite` | 배열 소유권·자료형·shape·유한값 검사 |
| `geometry/transforms.py` | `build_frame`, `points_to_local`, `points_to_global`, `vectors_to_local`, `vectors_to_global` | 좌표계 구성과 점·벡터 변환 |
| `geometry/spatial_index.py` | `SpatialIndex`, `BoundingBoxIndex` | 보수적인 공간 후보 검색 |
| `geometry/backend/protocol.py` | `GeometryBackend` | 기하 계산 백엔드 계약 |
| `geometry/backend/registry.py` | `create_geometry_backend` | 백엔드 선택과 초기화 |
| `geometry/backend/python_backend.py` | `PythonGeometryBackend` | Python 기하 계산 구현 |
| `geometry/backend/native_backend.py` | `NativeGeometryBackend` | 선택적 C++ 확장 연결 |

## 6.2 백엔드에서 제공할 연산 범주

03에서 다음 연산의 메서드 계약을 정의한다.

- 지지 평면 관계 판정.
- 비평행 유한 면 교차.
- 공면 유한 면 교차.
- 면 위 선분 관계 판정과 교차.
- 유한 면 포함 관계.
- 면·셸·블록의 기하 측정.
- 절리와 블록의 클리핑.
-  지원 범위 안의 고체 포함 판정(`point_in_block`), 및 후속 확장(P4 굴착)의 고체 중첩·차집합 연산. (P0의 시스템 중첩·누락 검증은 `verification/system_checks.py`의 비공개 기준 셀 분할 보조 연산과 백엔드의 `point_in_block`·`measure_shell` 조합으로 수행한다.)
- 면과 모서리 주변의 강건한 순서 판정에 필요한 기본 연산.

미지원 연산은 명시적인 상태로 반환한다.

## 6.3 백엔드 책임의 제한

`GeometryBackend`는 다음을 결정하지 않는다.

- 절리 가상 연장.
- 실제 간극의 자동 폐쇄.
- 블록 후보 승인.
- 작은 블록 삭제.
- 복구 정책.
- 물성 충돌 해결.

## 6.4 좌표변환 규칙

점과 방향벡터는 별도 함수로 변환한다.

- 점: 원점 이동과 회전.
- 방향벡터: 회전만 적용.

행벡터·열벡터 관례는 03에서 하나로 확정한다.

## 6.5 공간 검색 규칙

공간 검색은 최종 기하 판정이 아니다.

실제 교차 가능성이 있는 대상을 누락하지 않는 후보 검색을 수행해야 한다.

단순한 전수 검색 구현을 기준 구현으로 사용할 수 있다.

---

# 7. 정규화: `normalization/`

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `normalization/policy.py` | `NormalizationPolicy` | 좌표 보정과 입력 정리의 허용 범위 |
| `normalization/service.py` | `NormalizationService`, `VertexMergeProposal` | 작업 모델 준비와 제약된 정점 통합안 |

## 7.1 처리 범위

- 원본에서 작업 모델 생성.
- 단위와 좌표 기준 정리.
- 승인된 중복·공면 정규화.
- 정점 통합 제안.
- 보정 적용과 변경 기록.

## 7.2 금지 사항

- 근접 거리만으로 무조건 병합.
- 먼저 발견한 정점을 무조건 대표점으로 선택.
- 원본 모델 덮어쓰기.
- 보정에 따른 위상 변화를 기록 없이 적용.

## 7.3 복구 모듈과의 구분

- 정규화: 실행 정책에 따라 기하를 준비하는 과정.
- 복구: 검출·검증에서 보고된 결함에 대응하는 과정.

복구는 필요한 경우 정규화 서비스를 호출할 수 있다.

정규화 서비스는 복구 반복을 스스로 제어하지 않는다.

---

# 8. 교차 관계 구성: `intersections/`

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `intersections/surface_pairs.py` | `SurfaceIntersectionService` | 유한 면 사이의 공통 교차 관계 구성 |
| `intersections/trace_network.py` | `TraceNetworkBuilder` | 교차선분의 교점·끝점·중첩 사건 구성 |

## 8.1 `SurfaceIntersectionService`

주요 처리:

1. 후보 면 쌍 검색.
2. 지지 평면 관계 판정.
3. 비평행·평행·공면 분기.
4. 실제 유한 영역의 교차 구성.
5. 공유 교차 객체 저장.
6. 원본 귀속과 진단 기록.

## 8.2 `TraceNetworkBuilder`

주요 처리:

- 면별 교차선분 관계 계산.
- 선분 끝점 수집.
- 중간 교점 수집.
- 동일 선 중첩 구간 처리.
- 다중 교차 사건 구성.

## 8.3 기본 계약

- 교차 없음과 계산 실패를 구분한다.
- 오목 면에서 여러 교차 구간을 허용한다.
- 교차선분은 실제 유한 면 내부로 제한한다.
- A–B와 B–A에 대해 서로 다른 최종 교차 형상을 유지하지 않는다.

---

# 9. 위상망 구성: `topology/`

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `topology/vertices.py` | `VertexRegistry` | 교차 사건을 전역 정점으로 연결 |
| `topology/edges.py` | `EdgeNetworkBuilder` | 정점 분할에 따른 방향성 모서리망 구성 |
| `topology/interfaces.py` | `InterfaceBuilder` | 면 패치의 양쪽 영역과 경계 역할 연결 |

## 9.1 정점 구성

정점 동일성은 세 절단면 ID 조합만으로 확정하지 않는다.

다음 관계를 보존한다.

- 참여하는 전체 절단면.
- 관련 교차선분.
- 기하 판정 근거.
- 원본 출처.

## 9.2 모서리 구성

- 교차선분을 모든 유효 정점에서 분할한다.
- 각 기본 모서리에 역방향 모서리를 구성한다.
- 역방향 관계와 관련 면을 저장한다.
- 모서리 정렬에 전체좌표계의 x값만을 고정 사용하지 않는다.

## 9.3 공통 인터페이스 구성

`InterfaceBuilder`는 이미 구성된 공통 면 패치의 영역 귀속을 연결한다.

이 단계에서 새로운 교차를 몰래 계산하거나 블록 경계를 변경하지 않는다.

공통 면 분할이 잘못되었다면 상위 단계의 결함으로 보고하고 해당 단계를 재실행한다.

---

# 10. 면·블록 재구성: `reconstruction/`

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `reconstruction/edge_cleanup.py` | `EdgeCleanupService` | 면별 검출용 dead-end 모서리 정리 |
| `reconstruction/face_tracing.py` | `FaceTracer` | 방향성 모서리로 면 패치 추적 |
| `reconstruction/face_cleanup.py` | `FaceCleanupService`, `FaceCleanupResult` | 면 후보 분류와 비기여 요소 정리 |
| `reconstruction/block_tracing.py` | `BlockTracer`, `EdgeCancellationBucket` | 방향성 면 추적과 국소 셸 폐합 후보 구성 |
| `reconstruction/shell_grouping.py` | `ShellGrouper`, `ShellGroupingResult` | 셸 연결·포함 관계 구성 |
| `reconstruction/region_classification.py` | `RegionClassifier` | 암반 내부·외부 영역과 블록 후보 분류 |

## 10.1 면별 활성 상태

한 면에서 dead-end인 모서리가 다른 면에서는 필요한 경계일 수 있다.

따라서 원래 `EdgeNetwork`를 직접 삭제하기보다 `SurfaceEdgeView`로 면별 활성 상태를 관리한다.

## 10.2 면 추적

- 국부좌표계에서 일관된 회전 순서를 구성한다.
- 외곽 루프와 내부 구멍을 구분한다.
- 시작 정점 복귀만으로 유효 면을 확정하지 않는다.
- 자유 끝점을 임의 연결하지 않는다.

## 10.3 면 정리

국소적으로 명백한 비기여 면을 정리한다.

다른 면과 모서리를 공유한다는 이유만으로 체적 분리가 성립한다고 판단하지 않는다.

전역 판정이 필요한 면은 별도 상태로 보존한다.

## 10.4 블록 추적

Tian §3.5의 방향성 면 선택과 미상쇄 모서리 관리 원리를 사용한다.

`EdgeCancellationBucket`은 방향성 사용 횟수와 출처를 관리한다.

단순 집합으로 중복 사용을 조용히 제거하지 않는다.

## 10.5 셸과 블록 구분

- 셸: 연결된 경계면 집합.
- 블록: 하나의 암반 내부 연결 영역과 그 경계 셸들.

한 셸이 곧 하나의 블록이라고 가정하지 않는다.

내부 공동이 있는 블록은 여러 셸을 가질 수 있다.

## 10.6 후보와 검증

미상쇄 모서리가 없으면 폐합 후보를 얻은 것이다.

다음은 별도 검증 대상이다.

- 자기교차.
- 내부 연결성.
- 유효 체적.
- 공동 귀속.
- 블록 중복.
- 체적 중첩.
- 공간 누락.

---

# 11. 실행 중 결과 검증: `verification/`

## 11.1 역할

개별 실행의 입력·중간 결과·블록 시스템을 검사한다.

시스템을 다양한 시험 사례로 평가하는 `tests/system_verification/`와 구분한다.

## 11.2 파일 및 공개 심볼

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `verification/input_checks.py` | `check_source_model` | 입력 모델의 기본 유효성 |
| `verification/geometry_checks.py` | `check_geometric_incidence`, `check_self_intersections` | 기하 일치와 자기교차 |
| `verification/topology_checks.py` | `check_edge_reversals`, `check_shell_closure`, `check_vertex_neighborhoods` | 연결·역방향·폐합·정점 주변 구조 |
| `verification/block_checks.py` | `check_block_volumes`, `check_block_connectedness`, `check_shell_orientation` | 블록별 체적·연결·방향 |
| `verification/system_checks.py` | `check_duplicate_blocks`, `check_interior_overlaps`, `check_coverage`, `check_volume_balance`, `check_interface_consistency` | 전체 분할과 인접성 |
| `verification/service.py` | `VerificationService` | 검사 실행·보고서 구성·후보 승인 |

## 11.3 검증 자료형 위치

다음 자료형은 `domain/verification.py`에만 정의한다.

- `CheckResult`
- `VerificationProfile`
- `VerificationReport`

`verification/` 내부에 같은 자료형을 다시 정의하지 않는다.

## 11.4 검사 결과

검사 상태는 다음을 구분한다.

- 통과.
- 실패.
- 판정 불확실.
- 미실행.

필수 검사의 불확실·미실행 상태를 통과로 간주하지 않는다.

## 11.5 승인

`VerificationService`가 요구 프로파일의 모든 필수 검사를 확인한 뒤 `ValidatedBlockSystem`을 생성한다.

결과 형상이 변경되면 해당 승인을 다시 사용하지 않는다.

## 11.6 독립성

가능한 경우 검출기의 추적 논리를 그대로 반복하지 않는 방법을 사용한다.

검증기 또한 기능 테스트와 결함 주입 시험의 대상이다.

---

# 12. 복구: `repair/`

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `repair/policy.py` | `RepairPolicy` | 허용 연산·이동량·반복 한계 |
| `repair/service.py` | `RepairService`, `RepairProposal` | 복구안 제안과 작업 모델 변경 |

## 12.1 기본 동작

자동 복구는 명시적으로 허용한 경우에만 실행한다.

복구 서비스는 다음을 반환한다.

- 복구안.
- 변경된 작업 모델.
- 변경 이력.
- 영향받는 단계.
- 진단.

## 12.2 파이프라인과의 관계

복구 서비스는 파이프라인을 직접 재귀 호출하지 않는다.

재실행·재검증·반복 종료는 `application/pipeline.py`에서 관리한다.

## 12.3 금지 사항

별도 승인 없이 다음을 수행하지 않는다.

- 절리 가상 연장.
- 가상 폐합면 생성.
- 실제 암교 제거.
- 작은 블록 삭제.
- 물성 충돌 임의 해결.

---

# 13. 절리 사후 재배치: `fracture_embedding/`

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `fracture_embedding/service.py` | `FractureEmbeddingService` | 원본 절리의 블록별 클리핑과 귀속 |

결과 자료형은 `domain/embedding.py`에 둔다.

## 13.1 입력

- 원본 모델.
- 승인된 작업 기하와 변경 기록.
- 검증된 블록 시스템.

## 13.2 출력

- 내부 절리 패치.
- 공유 인터페이스 대응.
- 외부 노출 관계.
- 점·선 접촉.
- 원본 절리 ID.

## 13.3 원칙

블록 검출 중 제거한 잔여 조각을 사용하지 않는다.

블록과 절리가 동일한 작업 기하 기준을 사용하도록 한다.

---

# 14. 굴착: `excavation/`

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `excavation/service.py` | `ExcavationService` | 굴착 차집합과 잔존 블록 후보 구성 |

자료형은 `domain/excavation.py`에 둔다.

## 14.1 처리 범위

- 굴착 공간 검사.
- 영향받는 블록 선정.
- 잔존 영역 구성.
- 연결 영역 재분할.
- 자유면 출처 기록.
- 부모·자식 블록 계보.

## 14.2 반환 상태

굴착 서비스의 출력은 재검증 전 후보이다.

굴착 결과를 곧바로 검증 완료 시스템으로 반환하지 않는다.

## 14.3 후속 처리

- 공통 검증 서비스로 재검증.
- 공유 인터페이스 재구성.
- 영향받는 절리 재배치.
- 계보와 결과 저장.

---

# 15. 선택적 후처리: `postprocessing/`

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `postprocessing/statistics.py` | `BlockStatistics`, `summarize_blocks` | 검증된 블록의 통계 요약 |

## 15.1 기본 통계

- 블록 수.
- 개별·총 체적.
- 크기 분포.
- 구현된 형상 지표.
- 절리 재배치 결과의 요약.

## 15.2 제한

통계 함수는 형상과 위상을 변경하지 않는다.

작은 블록 병합은 본 파일에 포함하지 않는다. 향후 도입 시 별도 모듈과 재검증 절차를 정식 추가한다.

---

# 16. 설정과 실행 제어: `application/`

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `application/config.py` | `Capabilities`, `ToleranceConfig`, `RunConfig`, `validate_config` | 기능·공차·실행 설정 |
| `application/context.py` | `RunContext`, `CancellationToken` | 실행 문맥과 취소 요청 |
| `application/results.py` | `ReconstructionRunResult` | 고수준 실행 결과 |
| `application/pipeline.py` | `ReconstructionPipeline` | 의존 서비스 구성과 단계 실행 |

## 16.1 설정

`RunConfig`는 다음 정책을 조합한다.

- 기하 백엔드 선택.
- 기능 프로파일.
- 공차.
- 정규화 정책.
- 검증 프로파일.
- 복구 정책.
- 산출물 저장 정책.

선택한 기능이 실제 백엔드 능력보다 크면 실행 시작 시 보고한다.

## 16.2 실행 문맥

`RunContext`는 다음을 제공한다.

- 실행 ID.
- 설정.
- 산출물 저장소.
- 이벤트 기록기.
- 취소 상태.

계산 데이터와 전역 변경 상태를 숨겨 두는 용도로 사용하지 않는다.

## 16.3 파이프라인

파이프라인은 서비스를 연결하지만 기하 알고리즘을 직접 구현하지 않는다.

단계 실패를 확인하고, 필요한 경우 허용된 복구 후 관련 단계부터 다시 실행한다.

---

# 17. 외부 공개 API: `api/`

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `api/public.py` | `reconstruct`, `verify`, `embed_fractures`, `excavate` | 사용자용 고수준 호출 |

## 17.1 최상위 패키지 공개 항목

`rockblocks/__init__.py`는 다음만 기본 공개한다.

```text
reconstruct
verify
embed_fractures
excavate

SourceModel
RunConfig
ReconstructionRunResult
```

그 밖의 자료형은 해당 모듈에서 명시적으로 import한다.

## 17.2 제한

- API 함수에 기하 계산을 중복 작성하지 않는다.
- 문자열 경로와 모델 객체를 하나의 인자로 무분별하게 혼용하지 않는다.
- 파일 읽기는 입력 어댑터가 담당한다.
- 후보와 검증 완료 결과를 구분한다.

---

# 18. 입출력과 외부 연결: `adapters/`

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `adapters/input/model_io.py` | `ModelReader` | 외부 입력을 원본 모델로 변환하는 계약 |
| `adapters/output/result_io.py` | `ResultWriter`, `ResultReader`, `ExportManifest` | 공통 결과 저장·복원 계약 |
| `adapters/visualization/export.py` | `VisualizationExporter` | 표시용 형상 출력 계약 |
| `adapters/solvers/protocol.py` | `SolverAdapter`, `CompatibilityReport` | 해석기 호환성 검사와 출력 계약 |

## 18.1 초기 원칙

실제 파일 형식을 정하기 전에는 여러 형식의 구현 파일을 임의 생성하지 않는다.

JSON, HDF5, VTK 등 구체적인 형식을 채택하면 다음을 함께 추가한다.

- 02의 파일 목록.
- 03의 직렬화 계약.
- `schemas/`의 스키마 또는 형식 설명.
- 04의 저장·복원 시험.

## 18.2 시각화와 해석 기하

시각화용 삼각분할이나 근사 결과를 원래 해석 기하로 되돌려 사용하지 않는다.

표시용 기하와 계산용 기하를 구분한다.

## 18.3 해석기 어댑터

다음을 검사한다.

- 오목 블록 지원.
- 내부 절리 지원.
- 면·접촉 표현.
- 물성.
- 단위.
- 필요한 형상 변환.

미지원 정보를 조용히 생략하지 않는다.

---

# 19. 실행 기록과 산출물: `observability/`

| 파일 | 공개 심볼 | 책임 |
|---|---|---|
| `observability/artifacts.py` | `ArtifactStore`, `FileArtifactStore` | 실행 산출물 저장 계약과 파일 기반 구현 |
| `observability/events.py` | `StageEvent`, `EventSink`, `LoggingEventSink` | 단계별 실행 이벤트 |
| `observability/reporting.py` | `write_run_manifest`, `write_verification_summary` | 실행·검증 보고서 생성 |

## 19.1 기록 항목

- 입력 식별 정보.
- 설정과 공차.
- 코드 버전.
- 기하 백엔드와 버전.
- 작업 모델 revision.
- 단계별 객체 수.
- 진단.
- 복구 이력.
- 수행한 검증 항목.
- 최종 상태.

## 19.2 실행 디렉터리

```text
runs/<run_id>/
├── manifest/
├── configuration/
├── input_summary/
├── normalization/
├── checkpoints/
├── candidate_system/
├── validated_system/
├── embedded_fractures/
├── excavation/
├── verification/
├── diagnostics/
├── repair_history/
└── exports/
```

실제 파일 형식은 03의 입출력 계약에서 정한다.

P0에서는 `03 §31.1`의 경량 레이아웃을 사용한다. 실행 루트 바로 아래에 `manifest.json`, `verification_report.json`, 선택적 `verification_summary.md`, 단계별 `checkpoints/`를 기록하며 위 전체 하위 디렉터리 구조는 P1 이후 기능별 산출물 확장 기준이다.

실패 시 후보 산출물을 저장할 수 있지만 승인 결과와 다른 경로에 둔다.

---

# 20. 의존 관계

## 20.1 기본 계층

```text
외부 사용자
    ↓
api
    ↓
application
    ↓
알고리즘 서비스
    ↓
geometry / 공통 domain
```

알고리즘 서비스에는 다음이 포함된다.

```text
normalization
intersections
topology
reconstruction
verification
repair
fracture_embedding
excavation
postprocessing
```

## 20.2 허용 의존 관계

| 모듈 | 허용되는 주요 내부 의존 |
|---|---|
| `domain` | `domain` 내부의 하위 자료형 |
| `geometry` | `domain`, 선택적 기하·수치 라이브러리 |
| `observability` | `domain`, 표준 라이브러리 |
| `application/config.py` | `domain`, 정규화·복구 정책 정의 |
| `application/context.py` | 설정, 실행 기록 인터페이스 |
| `normalization` | `domain`, `geometry`, 실행 문맥 |
| `intersections` | `domain`, `geometry`, 실행 문맥 |
| `topology` | `domain`, `geometry`, 실행 문맥 |
| `reconstruction` | `domain`, `geometry`, 같은 패키지의 선행 결과형, 실행 문맥 |
| `verification` | `domain`, `geometry`, 실행 문맥 |
| `repair` | `domain`, `geometry`, `normalization`, 실행 문맥 |
| `fracture_embedding` | `domain`, `geometry`, 실행 문맥 |
| `excavation` | `domain`, `geometry`, 필요한 재구성 서비스, 실행 문맥 |
| `postprocessing` | `domain`, `geometry` |
| `adapters` | `domain`, 필요한 기하 표현·검증 계약 |
| `application/pipeline.py` | 서비스와 실행 기록 모듈 |
| `api` | `application`, 필요한 공통 자료형 |

## 20.3 의존 제한

- `domain/`은 서비스 모듈을 import하지 않는다.
- `geometry/`는 블록 재구성 서비스를 import하지 않는다.
- 검증기는 검출기의 비공개 임시 상태에 의존하지 않는다.
- 서비스는 `application/pipeline.py`를 import하지 않는다.
- 설정·문맥 참조 때문에 파이프라인을 import하지 않는다.
- 해석기별 객체를 공통 도메인 모델에 넣지 않는다.
- 순환 import를 숨기기 위한 임의의 함수 내부 import를 기본 해결책으로 사용하지 않는다.

## 20.4 도메인 내부 참조

순환 참조를 줄이기 위해 객체 전체보다 ID와 명시적 조회 구조를 사용한다.

특히 `ValidatedBlockSystem`은 검증 서비스가 생성하지만, 자료형 정의 자체는 `domain/blocks.py`에 둔다.

검증 보고서는 별도 공통 자료형으로 관리한다.

---

# 21. 표준 실행 흐름

```text
1. 설정·백엔드 능력 검사
2. 원본 입력 검사
3. 작업 모델 준비
4. 유한 면 교차
5. 교차선분망 구성
6. 전역 정점 구성
7. 방향성 모서리망 구성
8. 면별 dead-end 정리
9. 면 패치 추적
10. 면 후보 정리
11. 셸 추적
12. 셸 그룹화
13. 영역·블록 후보 분류
14. 공통 인터페이스 구성
15. 독립 검증
16. 후보 승인
17. 선택적 원본 절리 재배치
18. 결과·보고서 저장
```

실패 시 다음 흐름을 사용할 수 있다.

```text
실패 진단
    ↓
허용된 복구안 생성
    ↓
작업 모델 변경 및 revision 갱신
    ↓
영향받는 단계부터 재실행
    ↓
재검증
```

고정점에 도달하지 못하거나 반복 한계를 초과하면 중단한다.

굴착 후에는 후보 재구성·인터페이스 구성·검증·절리 재배치를 다시 수행한다.

---

# 22. 테스트와 전체 시스템 Verification 구조

## 22.1 기능 테스트

```text
tests/unit/
tests/integration/
```

목적:

- 함수·클래스·모듈의 계약 확인.
- 정상·경계·실패 경로 확인.
- 모듈 간 데이터 전달 확인.

예:

- 점과 벡터의 좌표변환.
- 역방향 모서리.
- 교차 없음과 실패 구분.
- 버킷 상쇄.
- 설정 유효성.
- API 실행 연결.

## 22.2 전체 시스템 Verification

```text
tests/system_verification/
├── reference_cases/
├── invariance/
├── degeneracies/
└── backend_equivalence/
```

| 경로 | 목적 |
|---|---|
| `reference_cases/` | 기대 블록과 연결 관계가 명확한 기준 사례 |
| `invariance/` | 입력 순서·방향·이동·회전 변화에 대한 평가 |
| `degeneracies/` | 공면·다중 교차·미세 간극·접촉 배치 |
| `backend_equivalence/` | Python/C++ 등 백엔드 의미 동등성 |

기능 테스트 통과를 전체 시스템 Verification 통과로 간주하지 않는다.

## 22.3 회귀 시험

```text
tests/regression/
```

발견한 결함은 최소 재현 사례와 함께 등록한다.

단순 코드 오류와 시스템 성질의 오류를 모두 포함할 수 있다.

## 22.4 시험 파일 추가

구체적인 시험 파일 이름과 시험 함수는 04에서 정의한다.

04는 본 문서의 시험 디렉터리 안에서 상세화한다.

새로운 시험 디렉터리가 필요하면 02도 함께 갱신한다.

## 22.5 성능 평가

```text
benchmarks/
```

정확성 검증과 성능 평가를 분리한다.

실행 시간이 짧다는 이유로 정확성이 확보된 것으로 판단하지 않는다.

---

# 23. 문서·설정·스키마 관리

## 23.1 `docs/decisions/`

주요 설계 선택을 기록한다.

예:

- Python 버전.
- 기하 백엔드.
- 좌표·배열 관례.
- 정점 동일성.
- 공차와 보정.
- 면 방향.
- 셸 표현.
- C++ 도입.

결정 기록은 근거, 대안, 영향, 관련 문서 변경을 포함한다.

## 23.2 `docs/algorithms/`

알고리즘별 상세 설명을 둔다.

02의 모듈 구조를 변경하지 않고 수학적 설명·의사코드·반례를 보충한다.

## 23.3 `configs/`

버전 관리되는 실행 설정과 예제 설정을 둔다.

각 실행에서 최종 적용 설정을 별도로 저장한다.

## 23.4 `schemas/`

채택한 입력·결과 형식의 스키마와 버전 정보를 둔다.

직렬화 형식은 공통 데이터 모델과 구분한다.

## 23.5 `docs/references/`

Tian 논문과 구현의 대응 관계를 기록한다.

- 논문 기반.
- 구현 구체화.
- 수정·확장.

재배포 권한이 없는 논문 PDF와 자료를 저장소에 포함하지 않는다.

---

# 24. Python/C++ 연결 구조

## 24.1 Python 호출 경로

```text
알고리즘 서비스
    ↓
GeometryBackend 계약
    ↓
PythonGeometryBackend
```

## 24.2 C++ 호출 경로

```text
알고리즘 서비스
    ↓
GeometryBackend 계약
    ↓
NativeGeometryBackend
    ↓
rockblocks._native 확장 모듈
    ↓
C++ 구현
```

`rockblocks._native`는 빌드가 생성하는 확장 모듈 이름이다.

동일 이름의 Python 구현 파일을 별도로 작성하지 않는다.

## 24.3 백엔드 선택

`create_geometry_backend()`에서 선택한다.

사용자가 C++를 요청했는데 확장 모듈이 없으면 명시적으로 알린다.

Python으로의 자동 대체를 기본 동작으로 숨기지 않는다.

## 24.4 이전 전제

C++ 이전 전에 다음이 준비되어야 한다.

- 명확한 입력·출력 계약.
- 기능 테스트.
- 시스템 기준 사례.
- 실제 병목 측정.
- 백엔드 동등성 비교 방법.

언어 변경 때문에 공차·병합·실패 정책이 달라지지 않도록 한다.

---

# 25. 구현 단계

## Phase A — 공통 기반

대상:

- `domain/`
- 설정과 실행 문맥.
- 배열·좌표변환.
- 기하 백엔드 계약.
- 진단과 산출물 저장.

완료 목표:

- 자료형 계약.
- 원본 불변성.
- 단위·좌표 처리.
- 성공·실패·빈 결과 구분.

## Phase B — 일반 배치 기준 구현

대상:

- Python 기하 백엔드의 기본 연산.
- 교차.
- 정점·모서리.
- 면·블록 추적.
- 기본 검증.
- 표준 파이프라인.

완료 목표:

- 01과 04에서 정의한 초기 기준 사례.
- 미지원 배치의 명시적 검출.
- 미검증 후보와 승인 결과 분리.

## Phase C — 강건성 확장

대상:

- 공면 중첩.
- 다중 교차.
- 정규화 고도화.
- 독립적인 공간 분할 검사.
- 제한적 복구.
- 입력 순서 불변성.

## Phase D — 연구 확장

대상:

- 내부 구멍.
- 다중 셸.
- 원본 절리 재배치.
- 굴착과 계보.
- 해석기 연결.

다중 셸과 절리 재배치의 실제 구현 순서는 기준 사례와 활용 필요에 따라 조정할 수 있다. 조정은 기능 범위와 의존 조건을 위반하지 않아야 한다.

## Phase E — 선택적 성능 확장

대상:

- 병목 연산의 C++ 구현.
- Python/C++ 동등성.
- 대규모 성능 평가.
- 배포.

단계가 늦다는 이유로 초기부터 필요한 미지원 진단을 생략하지 않는다.

---

# 26. 코드 생성 규칙

Copilot을 포함한 코드 생성 도구는 다음을 따른다.

1. 본 문서의 경로와 공개 심볼을 그대로 사용한다.
2. 동일 개념의 클래스·함수를 다른 위치에 중복 생성하지 않는다.
3. 상세 시그니처는 03을 따른다.
4. 03에 필요한 자료형이 02에 없으면 먼저 문서 충돌로 보고한다.
5. 미구현 기능을 성공 결과로 반환하지 않는다.
6. 미지원 기하를 빈 교차로 반환하지 않는다.
7. 검증 미실행을 통과로 표시하지 않는다.
8. 원본 모델을 수정하지 않는다.
9. 기하 보정과 복구를 숨겨진 부수효과로 수행하지 않는다.
10. 내부 도우미는 비공개로 정의한다.
11. 새로운 파일·공개 심볼은 문서 갱신 후 추가한다.
12. 입력 순서나 임의 ID로 기하 모호성을 해결하지 않는다.
13. 구현되지 않은 기능은 지원 능력에 포함하지 않는다.
14. 형상 변경 후 기존 검증 결과를 재사용하지 않는다.
15. 임시 휴리스틱을 증명된 알고리즘처럼 문서화하지 않는다.

---

# 27. 03 Design Spec 작성 계약

03은 본 문서의 파일 순서를 따라 작성한다.

각 파일에 대해 다음을 정의한다.

```text
1. 정확한 파일 경로
2. 목적
3. 허용 import
4. 공개 자료형·클래스·함수
5. 필드와 변수
6. 함수·메서드 시그니처
7. 입력 단위와 배열 shape
8. 전제조건
9. 처리 순서
10. 반환값과 상태
11. 유지해야 할 불변조건
12. 실패·미지원 조건
13. 변경 가능 여부
14. 관련 기능 테스트
```

03에서 본 문서와 다른 디렉터리 트리를 다시 정의하지 않는다.

전체 구조를 설명할 필요가 있으면 본 문서를 참조한다.

---

# 28. 본 기준본의 일관성 점검

후속 문서와 구현을 승인하기 전에 다음을 확인한다.

- [ ] 모든 운영 파일이 본 목록에 있다.
- [ ] 모든 공개 심볼의 정의 위치가 하나이다.
- [ ] 03의 파일 경로가 본 문서와 일치한다.
- [ ] 03의 공개 심볼 이름이 본 문서와 일치한다.
- [ ] 자료형 참조가 모두 정의되어 있다.
- [ ] 순환 의존이 없다.
- [ ] 백엔드와 연구 정책의 책임이 분리되어 있다.
- [ ] 원본·작업·후보·승인 상태가 구분되어 있다.
- [ ] 기능 테스트와 시스템 Verification이 구분되어 있다.
- [ ] 미지원 기능이 정상 구현처럼 표시되지 않는다.
- [ ] Python/C++ 경계가 한 곳에서 관리된다.
- [ ] 구조 변경이 관련 문서에 함께 반영되어 있다.

---

# Reference

Tian, Z., Zheng, J., Guo, J., Hu, J., Wang, K., Han, J., & Nie, Y. (2026).
Universal conversion framework for characterizing rock mass structures:
From joint systems to block systems with adaptability to multiple joint model types.
Computers and Geotechnics, 190, 107746.

DOI: 10.1016/j.compgeo.2025.107746

