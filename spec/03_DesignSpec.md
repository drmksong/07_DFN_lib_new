# 03. Design Specification
## 유한 절리 기반 암블록 식별 시스템의 코드 생성용 상세 설계

- 문서 ID: RB-03
- 문서 버전: 0.2.1
- 문서 상태: P0 구현 계약·재검증 기준본
- 대응 코드베이스: RB-02 v0.2.1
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

# 1. 문서의 목적과 적용 방법

## 1.1 목적

본 문서는 02에 정의된 파일별로 다음을 명세한다.

1. 파일의 책임.
2. 공개 자료형·클래스·함수.
3. 클래스의 주요 필드.
4. 함수와 메서드의 시그니처.
5. 입력 단위와 배열 형상.
6. 처리 순서.
7. 반환값과 실패 상태.
8. 유지해야 하는 불변조건.
9. 다른 모듈과의 호출 관계.
10. 초기 구현과 확장 구현의 경계.

본 문서는 코드 생성 에이전트가 구조와 정책을 임의로 결정하지 않도록 하는 구현 계약이다.

## 1.2 기준 문서 관계

- 요구사항과 블록의 의미는 01을 따른다.
- 파일 경로와 공개 심볼 이름은 02를 따른다.
- 본 문서는 해당 구조 안에서만 상세화한다.
- 테스트와 시스템 Verification의 합격 기준은 04를 따른다.

본 문서에 없는 새 운영 파일이나 공개 심볼이 필요하면 먼저 02와 본 문서를 함께 수정한다.

비공개 보조 함수와 비공개 작업 클래스는 해당 파일 내부에 추가할 수 있다.

비공개 이름은 `_`로 시작한다.

## 1.3 코드 생성 금지 사항

다음 구현을 금지한다.

- 미지원 기하를 빈 교차로 반환.
- 검사 미구현 상태를 통과로 처리.
- 원본 데이터 수정.
- 입력 순번으로 기하 모호성 해결.
- 근접 거리만으로 정점 통합.
- 자유 끝점을 임의 연결하여 면 생성.
- 임의의 가상 절리 연장.
- 체적 합계만으로 전체 분할 승인.
- 작은 면이나 블록의 자동 삭제.
- 형상 변경 후 기존 검증 보고서 재사용.
- 예외를 광범위하게 잡아 정상 결과 반환.
- `pass`, 임시 상수, 항상 참인 조건으로 운영 기능을 구현한 것처럼 표시.

미구현 기능은 명시적으로 `UNSUPPORTED`를 반환한다.

---

# 2. 구현 범위와 단계

## 2.1 초기 기본 프로파일: P0

최초 구현은 다음 입력을 대상으로 한다.

- 단일 연결 암반 영역.
- 닫힌 볼록 다면체 암반 외피.
- 평면 다각형 경계면.
- 단순 볼록 다각형 유한 절리.
- 구멍 없는 입력 면.
- 비평행 일반 교차와 명확한 평행 분리.
- 세 개 이하의 서로 독립적인 지지 평면으로 정의되는 교차 정점.
- 하나의 경계 셸로 표현할 수 있는 결과 블록.
-  작업 기하(`m` 변환 후) 기준 전역 좌표 크기 $\|\mathbf{x}\|_\infty \le 10^4\text{ m}$ 및 호출자 명시 공차 범위 내의 모델 크기($s \in [10^{-3}, 10^3]$, 특성 길이 $L \in [10^{-3}, 10^3]\text{ m}$).

초기 입력이 볼록하다는 것은 결과 블록이 반드시 볼록하다는 뜻이 아니다.

내부에서 끝나는 절리는 허용한다.

다음 경우는 P0에서 명시적으로 중단하거나 미지원으로 반환한다.

- 공면 면적 중첩.
- 네 개 이상 지지 평면의 동일 점 교차.
- 세 개 이상 지지 평면의 동일 선 공유.
- 구멍이 있는 면.
- 복수 셸을 요구하는 블록.
- 비다양체 접촉.
- 수치적으로 판정 불확실한 교차.
- 해석적 원판·타원판.
- 굴착 불리언.

이 제한은 최종 연구 범위를 축소하는 것이 아니다. 검증 가능한 첫 구현을 정의하는 것이다.

## 2.2 지원 범위 검사

P0 밖의 입력은 다음 두 시점에서 검사한다.

1. 입력만으로 확인할 수 있는 사항은 입력 검사에서 확인.
2. 교차 후 드러나는 사항은 해당 단계에서 확인.

미지원 배치를 일반 배치로 간주하여 계속 진행하지 않는다.

## 2.3 확장 단계

다음은 인터페이스를 유지하며 순차적으로 확장한다.

- P1: 공면 중첩과 다중 교차.
- P2: 오목 입력 면, 내부 구멍, 복수 셸.
- P3: 원본 절리 재배치의 일반화.
- P4: 굴착과 정식 모델 교환(`ResultWriter`/`ResultReader`).
- P5: 사전 프로파일링 기반 선택적 C++ 백엔드.
- P6: 해석기 어댑터 연동(DEM/DDA, 외부 해석기 사양 확정 후 후속 진행).

각 기능이 실제 구현·시험되기 전에는 `Capabilities`에서 활성화하지 않는다.

---

# 3. 공통 구현 규약

## 3.1 Python과 자료형

- Python 3.11 이상.
- NumPy 기반 수치 배열.
- 좌표: `numpy.float64`.
- 연결 인덱스: `numpy.int64`.
- 내부 기본 길이 단위: m.
- 내부 배열 인덱스: 0-based.

시그니처의 `np.ndarray`는 설명의 간결성을 위한 표기다. 구현에서는 가능한 범위에서 `numpy.typing.NDArray`를 사용한다.

## 3.2 배열 형상

| 데이터 | shape |
|---|---|
| 점 또는 벡터 하나 | `(3,)` |
| 3차원 점 목록 | `(N, 3)` |
| 국부 2차원 점 목록 | `(N, 2)` |
| 좌표계 기저 | `(3, 3)` |
| 인덱스 목록 | `(N,)` |

배열 차원이 잘못되면 자동 flatten하거나 임의 reshape하지 않는다.

## 3.3 불변 데이터

확정된 도메인 객체는 원칙적으로 다음을 사용한다.

```python
@dataclass(frozen=True, slots=True)
```

배열은 별도로 복사하고 읽기 전용으로 설정한다.

`frozen=True`만으로 배열 내용까지 불변이 되는 것으로 간주하지 않는다.

가변 builder는 서비스 내부에만 둔다.

## 3.4 단위 변환

`SourceModel`은 입력 단위를 보존할 수 있다.

`NormalizationService.prepare()`에서 작업 기하를 m로 변환한다.

작업 기하 이후의 공차·거리·면적·체적은 각각 다음 단위를 사용한다.

- m
- m²
- m³

변환 배율은 `ChangeRecord`와 실행 기록에 남긴다.

## 3.5 원본과 revision

작업 기하가 변경되면 `model_revision`을 새로 부여한다.

다른 revision의 다음 데이터를 혼합하지 않는다.

- 교차 결과.
- 모서리망.
- 면 배열.
- 블록 후보.
- 검증 보고서.
- 절리 재배치 결과.

## 3.6 예외와 정상 실패

구분은 다음과 같다.

| 상황 | 처리 |
|---|---|
| 지원하지 않는 기하 | `UNSUPPORTED` |
| 수치적으로 판단 불가능 | `UNCERTAIN` |
| 예상 가능한 기하 처리 실패 | `FAILED` |
| 사용자 취소 | `CANCELLED` |
| 설정된 계산 한계 초과 | `RESOURCE_LIMIT` |
| 잘못된 내부 인덱스 등 프로그래밍 결함 | 예외 발생 및 실행 실패 기록 |

공개 API 경계에서 예상하지 못한 예외를 기록할 수는 있지만 성공으로 변환하지 않는다.

---

# 4. 공통 도메인 모델

# 4.1 `domain/ids.py`

## 목적

서로 다른 객체 ID를 타입으로 구분한다.

## 공개 심볼

```python
SourceId = NewType("SourceId", str)

SurfaceId = NewType("SurfaceId", int)
TraceId = NewType("TraceId", int)
VertexId = NewType("VertexId", int)
EdgeId = NewType("EdgeId", int)
FaceId = NewType("FaceId", int)
FaceUseId = NewType("FaceUseId", int)
ShellId = NewType("ShellId", int)
BlockId = NewType("BlockId", int)

GeometryRef = NewType("GeometryRef", str)
```

## 규칙

- ID는 기하적 동일성의 증거가 아니다.
- 모든 영속 참조는 존재하는 객체를 가리켜야 한다.
- 객체 제거 후 ID를 자동 재사용하지 않는다.
- 배열 인덱스와 객체 ID의 대응은 명시적으로 관리한다.

---

# 4.2 `domain/enums.py`

## 공개 열거형

```python
class OperationStatus(Enum):
    SUCCESS = "success"
    UNSUPPORTED = "unsupported"
    UNCERTAIN = "uncertain"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RESOURCE_LIMIT = "resource_limit"


class Severity(Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class CheckStatus(Enum):
    PASS = "pass"
    FAIL = "fail"
    INDETERMINATE = "indeterminate"
    NOT_RUN = "not_run"


class PlaneRelation(Enum):
    NONPARALLEL = "nonparallel"
    PARALLEL_DISJOINT = "parallel_disjoint"
    COPLANAR = "coplanar"
    UNCERTAIN = "uncertain"


class BoundaryRole(Enum):
    JOINT_INTERFACE = "joint_interface"
    ORIGINAL_EXTERIOR = "original_exterior"
    EXCAVATION_FREE_FACE = "excavation_free_face"


class FracturePatchRole(Enum):
    INTERNAL = "internal"
    SHARED_INTERFACE = "shared_interface"
    EXPOSED = "exposed"
    LOWER_DIMENSIONAL_CONTACT = "lower_dimensional_contact"
    UNCERTAIN = "uncertain"
```

하나의 경계면은 여러 `BoundaryRole`을 가질 수 있다.

---

# 4.3 `domain/diagnostics.py`

## 클래스: `Diagnostic`

```python
@dataclass(frozen=True, slots=True)
class Diagnostic:
    code: str
    severity: Severity
    stage: str
    message: str
    object_refs: tuple[str, ...] = ()
    source_ids: tuple[SourceId, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    suggested_actions: tuple[str, ...] = ()
```

## 필드 의미

- `code`: 기계 판독용 안정적인 오류 코드.
- `stage`: 발생 모듈 또는 실행 단계.
- `object_refs`: 관련 내부 객체 참조.
- `source_ids`: 원본 절리·경계 참조.
- `evidence_refs`: 좌표·그림·중간 산출물의 저장 참조.
- `suggested_actions`: 후속 조치 설명.

## 초기 진단 코드

```text
INVALID_CONFIGURATION
INPUT_NONFINITE_COORDINATE
INPUT_INVALID_UNIT
INPUT_OPEN_BOUNDARY
INPUT_DEGENERATE_FACE
INPUT_NONPLANAR_FACE
INPUT_SELF_INTERSECTION
UNSUPPORTED_GEOMETRY
UNSUPPORTED_COPLANAR_OVERLAP
UNSUPPORTED_MULTIPLE_SHELLS
UNSUPPORTED_MULTI_SURFACE_EVENT
UNCERTAIN_GEOMETRIC_PREDICATE
VERTEX_MERGE_CONFLICT
INVALID_EDGE_INCIDENCE
FACE_TRACE_FAILED
BLOCK_TRACE_STALLED
NONMANIFOLD_BOUNDARY
SELF_INTERSECTION
OVERLAPPING_BLOCKS
UNCOVERED_REGION
INTERFACE_INCONSISTENCY
REVISION_MISMATCH
INCOMPLETE_VERIFICATION
REPAIR_LIMIT_EXCEEDED
```

새 코드 추가는 공개 클래스 추가와 구분한다. 코드의 의미는 문서화해야 한다.

---

# 4.4 `domain/results.py`

## 클래스: `OperationResult[T]`

```python
@dataclass(frozen=True, slots=True)
class OperationResult(Generic[T]):
    status: OperationStatus
    value: T | None
    diagnostics: tuple[Diagnostic, ...] = ()
    artifact_refs: tuple[str, ...] = ()

    @property
    def is_success(self) -> bool:
        ...

    @classmethod
    def ok(
        cls,
        value: T | None = None,
        *,
        diagnostics: tuple[Diagnostic, ...] = (),
        artifact_refs: tuple[str, ...] = (),
    ) -> OperationResult[T]:
        ...

    @classmethod
    def stop(
        cls,
        status: OperationStatus,
        *,
        diagnostics: tuple[Diagnostic, ...],
        artifact_refs: tuple[str, ...] = (),
    ) -> OperationResult[T]:
        ...
```

## 불변조건

- `is_success`는 `status == SUCCESS`로 판단한다.
- `value is None`으로 성공·실패를 판정하지 않는다.
- 성공한 무반환 연산은 `SUCCESS + None`을 허용한다.
- 실패 결과는 정상 후속 입력으로 사용할 수 없다.
- 빈 교차는 정상 결과 객체 내부의 빈 컬렉션으로 표현한다.
- `stop()`에 `SUCCESS`를 전달하면 오류다.

---

# 4.5 `domain/geometry.py`

## 클래스: `Plane`

```python
@dataclass(frozen=True, slots=True)
class Plane:
    origin_xyz: np.ndarray
    unit_normal_xyz: np.ndarray
    geometry_ref: GeometryRef | None = None
```

### 조건

- 두 배열의 shape는 `(3,)`.
- 법선은 영벡터가 아니다.
- 법선 길이는 승인된 기준 안에서 1이다.
- 원점과 법선은 읽기 전용이다.

---

## 클래스: `LocalFrame`

```python
@dataclass(frozen=True, slots=True)
class LocalFrame:
    origin_xyz: np.ndarray
    basis_xyz: np.ndarray
```

### 좌표 관례

`basis_xyz`의 각 열에 다음을 저장한다.

1. 국부 x축.
2. 국부 y축.
3. 국부 z축.

국부 z축은 면의 기준 법선이다.

행벡터 계산을 사용한다.

```python
point_local = (point_global - origin_xyz) @ basis_xyz
vector_local = vector_global @ basis_xyz

point_global = point_local @ basis_xyz.T + origin_xyz
vector_global = vector_local @ basis_xyz.T
```

방향벡터에는 원점 이동을 적용하지 않는다.

---

## 클래스: `PolygonRegion`

```python
@dataclass(frozen=True, slots=True)
class PolygonRegion:
    frame: LocalFrame
    outer_loop_uv: np.ndarray
    hole_loops_uv: tuple[np.ndarray, ...] = ()
    geometry_ref: GeometryRef | None = None
```

### 조건

- 각 루프 배열은 `(N, 2)`.
- 마지막 점에 첫 점을 중복 저장하지 않는다.
- 외곽 루프는 국부좌표계에서 CCW.
- 내부 구멍 루프는 CW.
- 입력 어댑터가 반대 방향을 읽었으면 작업 기하 준비 단계에서 정리한다.
- 루프가 단순한지와 구멍 포함 관계는 검사한다.

---

## 클래스: `EllipseRegion`

```python
@dataclass(frozen=True, slots=True)
class EllipseRegion:
    frame: LocalFrame
    semi_major_m: float
    semi_minor_m: float
    geometry_ref: GeometryRef | None = None
```

### 조건

```text
semi_major_m >= semi_minor_m > 0
```

P0에서는 명시적으로 미지원 처리한다.

자동 다각형 근사를 수행하지 않는다.

---

## 자료형: `SurfaceRegion`

```python
SurfaceRegion = PolygonRegion | EllipseRegion
```

---

## 클래스: `GeometryMeasure`

```python
@dataclass(frozen=True, slots=True)
class GeometryMeasure:
    value: float
    unit: str
    method: str
    estimated_abs_error: float | None = None
```

`estimated_abs_error=None`은 오차가 0이라는 뜻이 아니라 평가되지 않았다는 뜻이다.

측정 성공은 형상의 유효성 증거가 아니다.

---

# 4.6 `domain/source.py`

## 클래스

```python
@dataclass(frozen=True, slots=True)
class SourceJoint:
    source_id: SourceId
    region: SurfaceRegion
    property_ref: str | None = None


@dataclass(frozen=True, slots=True)
class SourceBoundaryFace:
    source_id: SourceId
    region: PolygonRegion


@dataclass(frozen=True, slots=True)
class SourceSolid:
    boundary_faces: tuple[SourceBoundaryFace, ...]


@dataclass(frozen=True, slots=True)
class SourceModel:
    solid: SourceSolid
    joints: tuple[SourceJoint, ...]
    length_unit: str
    metadata: Mapping[str, str]
```

## 규칙

- 원본 객체를 수정하지 않는다.
- `SourceId`는 모델 안에서 원본 객체를 유일하게 식별한다.
- 작업용 ID를 원본 ID로 대체하지 않는다.
- 단위 지원 초기값은 `m`, `mm`, `cm`로 제한한다.
- 다른 단위는 명시적으로 거부한다.

---

# 4.7 `domain/provenance.py`

## 클래스

```python
@dataclass(frozen=True, slots=True)
class SourceReference:
    source_ids: tuple[SourceId, ...]
    parent_object_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ChangeRecord:
    change_id: str
    policy_id: str
    operation_code: str
    source_ids: tuple[SourceId, ...]
    affected_object_refs: tuple[str, ...]
    before_artifact_ref: str | None
    after_artifact_ref: str | None
    max_displacement_m: float
    description: str
```

## 규칙

- 여러 원본에서 유래한 객체는 모든 관련 원본 ID를 보존한다.
- 단위 변환과 좌표 보정을 구분한다.
- `max_displacement_m`는 해당 연산의 의미에 맞게 기록한다.
- 단위 변환을 실제 지질 형상 이동으로 해석하지 않는다.

---

# 4.8 `domain/working.py`

## 클래스

```python
@dataclass(frozen=True, slots=True)
class CuttingSurface:
    surface_id: SurfaceId
    region: SurfaceRegion
    source: SourceReference
    boundary_roles: frozenset[BoundaryRole]


@dataclass(frozen=True, slots=True)
class WorkingModel:
    model_revision: str
    surfaces: tuple[CuttingSurface, ...]
    source_model_ref: str
    change_records: tuple[ChangeRecord, ...]
    origin_shift_xyz: tuple[float, float, float] | None = None
```

## 규칙

- 내부 단위는 m.
- 일반 절리의 `boundary_roles`는 빈 집합이다.
- 암반 외부 경계는 `ORIGINAL_EXTERIOR`를 갖는다.
- 경계와 절리가 겹치는 확장 사례에서는 복수 출처와 역할을 보존한다.
- P1 대좌표 원점 이동 시 `WorkingModel`·`CandidateBlockSystem`·`ValidatedBlockSystem` 내부 연산은 작업 좌표계를 유지하고 `origin_shift_xyz` 및 `ChangeRecord(operation_code="ORIGIN_SHIFT")`에 원점 이동량을 구조화 기록한다.
- SurfaceId 조회용 맵은 서비스 내부에서 구성할 수 있다.

---

# 4.9 `domain/intersections.py`

## 클래스

```python
@dataclass(frozen=True, slots=True)
class IntersectionTrace:
    trace_id: TraceId
    start_xyz: np.ndarray
    end_xyz: np.ndarray
    surface_ids: tuple[SurfaceId, ...]
    geometry_ref: GeometryRef | None = None


@dataclass(frozen=True, slots=True)
class PointContact:
    xyz: np.ndarray
    surface_ids: tuple[SurfaceId, ...]
    geometry_ref: GeometryRef | None = None


@dataclass(frozen=True, slots=True)
class CoplanarOverlap:
    surface_ids: tuple[SurfaceId, ...]
    region: SurfaceRegion


@dataclass(frozen=True, slots=True)
class SurfaceIntersectionSet:
    traces: tuple[IntersectionTrace, ...]
    point_contacts: tuple[PointContact, ...]
    coplanar_overlaps: tuple[CoplanarOverlap, ...]
    model_revision: str


@dataclass(frozen=True, slots=True)
class IntersectionEvent:
    xyz: np.ndarray
    incident_surface_ids: tuple[SurfaceId, ...]
    incident_trace_ids: tuple[TraceId, ...]
    geometry_ref: GeometryRef | None = None


@dataclass(frozen=True, slots=True)
class TraceNetwork:
    traces: tuple[IntersectionTrace, ...]
    events: tuple[IntersectionEvent, ...]
    model_revision: str


@dataclass(frozen=True, slots=True)
class SurfaceClipResult:
    area_regions: tuple[SurfaceRegion, ...]
    line_contacts_xyz: tuple[np.ndarray, ...]
    point_contacts_xyz: tuple[np.ndarray, ...]
```

## 규칙

- `surface_ids`를 항상 2개로 제한하지 않는다.
- P0에서는 일반 교차선분이 2개 면에 속한다.
- 확장 후에는 동일 기하에 여러 면이 연결될 수 있다.
- 교차점의 표시 좌표만으로 동일성을 결정하지 않는다.
- 점 접촉과 길이를 갖는 선분을 구분한다.

---

# 4.10 `domain/topology.py`

## 클래스

```python
@dataclass(frozen=True, slots=True)
class Vertex:
    vertex_id: VertexId
    xyz: np.ndarray
    incident_surface_ids: tuple[SurfaceId, ...]
    incident_trace_ids: tuple[TraceId, ...]
    geometry_ref: GeometryRef | None = None


@dataclass(frozen=True, slots=True)
class VertexTable:
    vertices: tuple[Vertex, ...]
    model_revision: str


@dataclass(frozen=True, slots=True)
class DirectedEdge:
    edge_id: EdgeId
    start_vertex_id: VertexId
    end_vertex_id: VertexId
    reverse_edge_id: EdgeId
    incident_surface_ids: tuple[SurfaceId, ...]


@dataclass(frozen=True, slots=True)
class EdgeLoop:
    edge_ids: tuple[EdgeId, ...]


@dataclass(frozen=True, slots=True)
class FacePatch:
    face_id: FaceId
    support_surface_ids: tuple[SurfaceId, ...]
    outer_loop: EdgeLoop
    inner_loops: tuple[EdgeLoop, ...]
    source: SourceReference


@dataclass(frozen=True, slots=True)
class FaceUse:
    face_use_id: FaceUseId
    face_id: FaceId
    orientation: int


@dataclass(frozen=True, slots=True)
class EdgeNetwork:
    vertices: VertexTable
    edges: tuple[DirectedEdge, ...]
    trace_edge_ids: Mapping[TraceId, tuple[EdgeId, ...]]
    model_revision: str


@dataclass(frozen=True, slots=True)
class SurfaceEdgeView:
    network: EdgeNetwork
    active_edge_ids_by_surface: Mapping[SurfaceId, tuple[EdgeId, ...]]
    excluded_edge_ids_by_surface: Mapping[SurfaceId, tuple[EdgeId, ...]]


@dataclass(frozen=True, slots=True)
class FaceArrangement:
    network: EdgeNetwork
    faces: tuple[FacePatch, ...]
    model_revision: str
```


## 방향 규칙

- `FacePatch.outer_loop`는 해당 면의 기준 법선이 향하는 쪽에서 면을 바라볼 때 반시계 방향(CCW)으로 정의한다.
- `FaceUse.orientation`은 `+1` 또는 `-1`만 허용한다.
- `orientation=+1`이면 면 패치의 기준 방향을 그대로 사용한다.
- `orientation=-1`이면 루프를 구성하는 모서리의 순서를 뒤집고, 각 모서리를 역방향 모서리로 교체한다.
- 모서리 순서를 유지한 채 역방향 모서리로만 교체하면 일반적으로 연결된 루프가 유지되지 않는다.

예:

기준 루프:
    A→B, B→C, C→A

역방향 루프:
    A→C, C→B, B→A

두 루프는 같은 경계를 서로 반대 방향으로 순회한다.
루프의 시작 위치는 순환 이동할 수 있다.

## 모델의 불변조건

- 동일한 기하 선분에 대해 서로 반대 방향인 두 모서리를 한 쌍으로 유지한다.
- 역방향 모서리의 역방향은 원래 모서리여야 한다.
    reverse(reverse(edge)) == edge
- 모서리의 시작 정점과 끝 정점은 달라야 한다.
- 면별 모서리 활성·비활성 상태는 `SurfaceEdgeView`에서 관리한다.
- 한 면에서 제외한 모서리를 전체 `EdgeNetwork`에서 무조건 삭제하지 않는다.
- 같은 기하 모서리가 다른 면에서는 유효한 경계를 구성할 수 있으므로, 면별 사용 상태와 전역 모서리의 존재를 구분한다.


---

# 4.11 `domain/blocks.py`

## 클래스

```python
@dataclass(frozen=True, slots=True)
class Shell:
    shell_id: ShellId
    face_uses: tuple[FaceUse, ...]


@dataclass(frozen=True, slots=True)
class BlockCandidate:
    block_id: BlockId
    outer_shell_id: ShellId
    cavity_shell_ids: tuple[ShellId, ...]


@dataclass(frozen=True, slots=True)
class CandidateBlockSystem:
    arrangement: FaceArrangement
    shells: tuple[Shell, ...]
    blocks: tuple[BlockCandidate, ...]
    model_revision: str


@dataclass(frozen=True, slots=True)
class RegionSide:
    block_id: BlockId | None
    exterior_region_ref: str | None


@dataclass(frozen=True, slots=True)
class SharedInterface:
    face_id: FaceId
    side_a: RegionSide
    side_b: RegionSide
    boundary_roles: frozenset[BoundaryRole]
    source_ids: tuple[SourceId, ...]


@dataclass(frozen=True, slots=True)
class ValidatedBlockSystem:
    candidate_system: CandidateBlockSystem
    interfaces: tuple[SharedInterface, ...]
    verification_report_ref: str
    verification_profile_id: str
```

## 규칙

- `RegionSide`는 블록 또는 외부 영역 중 하나만 지정한다.
- 블록의 최종 외피 법선은 암반에서 바깥쪽을 향한다.
- 공동 셸의 법선은 암반에서 공동 쪽을 향한다.
- P0에서 복수 셸이 필요하면 미지원 처리한다.
- 승인 객체의 수동 생성을 운영 흐름에서 사용하지 않는다.

---

# 4.12 `domain/verification.py`

## 클래스

```python
@dataclass(frozen=True, slots=True)
class CheckResult:
    check_id: str
    status: CheckStatus
    method: str
    diagnostics: tuple[Diagnostic, ...] = ()
    evidence_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class VerificationProfile:
    profile_id: str
    required_check_ids: tuple[str, ...]
    maximum_reference_cells: int


@dataclass(frozen=True, slots=True)
class VerificationReport:
    profile_id: str
    model_revision: str
    checks: tuple[CheckResult, ...]
```

## 규칙

- 검사 미실행은 `NOT_RUN`.
- 검사 알고리즘이 판단하지 못하면 `INDETERMINATE`.
- `PASS`는 실제로 해당 검사를 수행하고 기준을 만족한 경우에만 사용한다.
- 검증 프로파일을 바꾸어도 검사 ID의 의미를 바꾸지 않는다.

---

# 4.13 `domain/embedding.py`

## 클래스

```python
@dataclass(frozen=True, slots=True)
class EmbeddedFracturePatch:
    patch_ref: str
    block_id: BlockId
    source_joint_id: SourceId
    region: SurfaceRegion
    role: FracturePatchRole
    interface_face_id: FaceId | None


@dataclass(frozen=True, slots=True)
class FractureEmbeddingResult:
    model_revision: str
    patches: tuple[EmbeddedFracturePatch, ...]
    lower_dimensional_contact_refs: tuple[str, ...]
```

하나의 원본 절리가 여러 블록과 여러 패치로 나뉠 수 있다.

공유 절리면은 공통 인터페이스를 참조한다.

---

# 4.14 `domain/excavation.py`

## 클래스

```python
@dataclass(frozen=True, slots=True)
class ExcavationRequest:
    stage_id: str
    excavation_solid: SourceSolid
    length_unit: str


@dataclass(frozen=True, slots=True)
class BlockLineageEntry:
    parent_block_ids: tuple[BlockId, ...]
    child_block_ids: tuple[BlockId, ...]
    change_type: str


@dataclass(frozen=True, slots=True)
class ExcavationCandidateResult:
    candidate_system: CandidateBlockSystem
    lineage: tuple[BlockLineageEntry, ...]
```

`change_type`의 초기 허용값:

```text
unchanged
modified
removed
split
```

굴착 결과는 승인 전 후보이다.

---

# 5. 설정과 실행 문맥

# 5.1 `normalization/policy.py`

## 클래스: `NormalizationPolicy`

```python
@dataclass(frozen=True, slots=True)
class NormalizationPolicy:
    policy_id: str
    allow_coordinate_changes: bool
    allow_vertex_snapping: bool
    allow_coplanar_consolidation: bool
    require_source_compatibility: bool
    allow_origin_shift: bool = False
```

P0 기본 정책:

```text
allow_coordinate_changes = False
allow_vertex_snapping = False
allow_coplanar_consolidation = False
require_source_compatibility = True
allow_origin_shift = False
```

동일 교차 사건을 공유 객체로 구성하는 것은 반드시 좌표 이동을 뜻하지 않는다.

---

# 5.2 `repair/policy.py`

## 클래스: `RepairPolicy`

```python
@dataclass(frozen=True, slots=True)
class RepairPolicy:
    policy_id: str
    enabled: bool
    maximum_attempts: int
    maximum_displacement_m: float
    allowed_operation_codes: tuple[str, ...]
```

P0 기본값은 복구 비활성이다.

정수 한계는 0 이상이어야 한다.

---

# 5.3 `application/config.py`

## 클래스: `Capabilities`

```python
@dataclass(frozen=True, slots=True)
class Capabilities:
    analytic_discs: bool
    concave_polygons: bool
    coplanar_overlaps: bool
    multi_surface_vertices: bool
    multi_surface_edges: bool
    faces_with_holes: bool
    multiple_shells: bool
    nonmanifold_contacts: bool
    excavation: bool
```

### 의미

- `concave_polygons`는 오목한 입력 면 지원을 뜻한다.
- 추적 결과의 단순 오목 면 처리와 구분하여 문서화한다.
- `multi_surface_vertices`는 일반적인 세 면 교차를 초과하는 배치를 뜻한다.
- 실제 기능을 시험하기 전에는 `True`로 두지 않는다.

## 클래스: `ToleranceConfig`

```python
@dataclass(frozen=True, slots=True)
class ToleranceConfig:
    position_residual_m: float
    angle_rad: float
    degenerate_area_m2: float
    degenerate_volume_m3: float
    snap_limit_m: float
    volume_comparison_abs_m3: float
    volume_comparison_rel: float
```

### 규칙

- 모든 값은 유한한 비음수.
- 공차 사이에 암묵적인 대입을 하지 않는다.
- 작은 면적·체적은 자동 삭제 기준이 아니다.
- `snap_limit_m=1e-6`은 보정 정책에서 채택할 수 있는 후보값이다.
- P0 입력 보존 모드에서는 설정에 값이 있어도 snapping을 실행하지 않는다.

### P0 지원 스케일 및 모델 크기별 공차 정책

* **암묵적 자동 스케일링 금지:** 운영 코드(`NormalizationService`, `GeometryBackend`, 검증기)는 입력 모델의 크기에 따라 `ToleranceConfig` 값을 내부적으로 자동 재조정하지 않는다. 공차는 항상 호출자가 작업 기하(`m`, `m²`, `m³`) 기준으로 명시 전달한다.
* **단위 변환과의 관계:** `SourceModel`이 `mm` 또는 `cm` 단위이더라도 `NormalizationService.prepare()`가 작업 기하를 `m`로 변환하므로, `ToleranceConfig`는 변환된 `m` 기준 크기에 맞춰 지정한다.
* **P0 선언 좌표·크기 지원 범위 (작업 기하 `m` 기준):**
  * **전역 좌표 크기:** $\max \|\mathbf{x}\|_\infty \le 10^4\text{ m}$ (소규모 평행이동 `SV-R01` 및 `SV-R04` 최대 배율 $s = 10^3$의 절리 외곽 좌표 포함).
  * **대좌표($> 10^4\text{ m}$, 예: `SV-R02` $10^6\text{ m}$):** 작업 원점 이동(origin shift) 및 역변환 정책은 **Gate E(P1)**에서 별도 설계한다. P0에서 대좌표 입력으로 잔차 검산을 통과하지 못하면 공차를 완화하지 않고 `UNCERTAIN`으로 중단한다.
* **호출자용 차원 비례 공차 구성 기준 (기준 배율 $s = L / L_0$, $L_0 = 1\text{ m}$):**
  단위 정육면체 기본값 외의 크기($s \in [10^{-3}, 10^3]$)를 실행할 때, 호출자는 물리 차원에 따라 다음과 같이 명시적으로 공차를 구성한다.
  * 길이 차원 ($s^1$): `position_residual_m` $= 10^{-10}\cdot s$, `snap_limit_m` $= 10^{-6}\cdot s$ (단, P0 입력 보존 모드에서 비활성)
  * 무차원 ($s^0$): `angle_rad` $= 10^{-10}$, `volume_comparison_rel` $= 10^{-9}$ (배율과 무관하게 유지)
  * 면적 차원 ($s^2$): `degenerate_area_m2` $= 10^{-14}\cdot s^2$
  * 체적 차원 ($s^3$): `degenerate_volume_m3` $= 10^{-14}\cdot s^3$, `volume_comparison_abs_m3` $= 10^{-10}\cdot s^3$
* **새 공개 심볼 미추가:** 위 비례 공식은 P0 운영 패키지(`application/config.py`)에 별도 헬퍼 함수를 추가하지 않고, 호출자 및 테스트 픽스처의 명시적 설정 규칙으로만 유지한다.


## 클래스: `RunConfig`

```python
@dataclass(frozen=True, slots=True)
class RunConfig:
    geometry_backend: str
    requested_capabilities: Capabilities
    tolerances: ToleranceConfig
    normalization_policy: NormalizationPolicy
    repair_policy: RepairPolicy
    verification_profile: VerificationProfile
    save_checkpoints: bool
    maximum_trace_steps: int
```

## 함수

```python
def validate_config(config: RunConfig) -> tuple[Diagnostic, ...]:
    ...
```

### 검사

- 공차 유효성.
- 음수 반복 한계.
- 중복 검사 ID.
- 빈 프로파일 ID.
- 보정 금지 상태에서 snapping 허용 등 설정 충돌.
- 최대 추적 횟수의 양수 여부.

이 함수는 백엔드를 생성하지 않는다.

백엔드 기능과 요청 기능의 비교는 파이프라인 초기화에서 수행한다.

---

# 5.4 `application/context.py`

## 클래스: `CancellationToken`

```python
class CancellationToken:
    def cancel(self) -> None:
        ...

    @property
    def is_cancelled(self) -> bool:
        ...
```

## 클래스: `RunContext`

```python
@dataclass(slots=True)
class RunContext:
    run_id: str
    config: RunConfig
    artifact_store: ArtifactStore
    event_sink: EventSink
    cancellation: CancellationToken
```

### 규칙

- 실행별로 하나 생성한다.
- 전역 singleton으로 만들지 않는다.
- 기하 백엔드나 중간 모델을 숨겨서 저장하지 않는다.
- 서비스는 필요한 의존 객체를 생성자로 받는다.

---

# 5.5 `application/results.py`

## 클래스

```python
@dataclass(frozen=True, slots=True)
class ReconstructionRunResult:
    status: OperationStatus
    working_model: WorkingModel | None
    candidate_system: CandidateBlockSystem | None
    validated_system: ValidatedBlockSystem | None
    diagnostics: tuple[Diagnostic, ...]
    verification_report_ref: str | None
    run_manifest_ref: str
```

### 규칙

`status=SUCCESS`인 기본 `reconstruct()` 결과는 승인된 시스템을 포함해야 한다.

후보 생성까지만 성공하고 검증이 미완료이면 전체 재구성 성공으로 표시하지 않는다.

디버깅을 위해 후보와 작업 모델을 반환할 수 있다.

---

# 6. 배열과 좌표변환

# 6.1 `geometry/arrays.py`

## 함수

```python
def readonly_float_array(
    value: ArrayLike,
    *,
    expected_shape: tuple[int | None, ...],
) -> np.ndarray:
    ...


def readonly_index_array(
    value: ArrayLike,
    *,
    expected_shape: tuple[int | None, ...],
) -> np.ndarray:
    ...


def require_finite(array: np.ndarray, *, name: str) -> None:
    ...
```

## 처리 순서

1. 입력을 지정 자료형 배열로 복사.
2. 차원 수 검사.
3. `None`이 아닌 축 길이 검사.
4. 유한값 검사.
5. 메모리 소유권 확인.
6. 읽기 전용 설정.
7. 반환.

정수 배열 변환 시 소수값을 조용히 버리지 않는다.

예를 들어 `[1.2, 2.0]`을 `[1, 2]`로 변환하지 않는다.

---

# 6.2 `geometry/transforms.py`

## 함수

```python
def build_frame(
    plane: Plane,
    preferred_axis: np.ndarray | None = None,
) -> OperationResult[LocalFrame]:
    ...


def points_to_local(
    points_xyz: np.ndarray,
    frame: LocalFrame,
) -> np.ndarray:
    ...


def points_to_global(
    points_local: np.ndarray,
    frame: LocalFrame,
) -> np.ndarray:
    ...


def vectors_to_local(
    vectors_xyz: np.ndarray,
    frame: LocalFrame,
) -> np.ndarray:
    ...


def vectors_to_global(
    vectors_local: np.ndarray,
    frame: LocalFrame,
) -> np.ndarray:
    ...
```

## 배열 계약

변환 함수는 `(N, 3)` 배열을 받는다.

단일 점은 호출자가 `(1, 3)`으로 전달한다.

결과는 새 배열이다.

## `build_frame()` 기본 알고리즘

1. 법선 길이 검사.
2. 법선 정규화.
3. `preferred_axis`가 있으면 법선 방향 성분을 제거.
4. 남은 축이 유효하지 않으면 보조축 선택.
5. 보조축은 법선과 가장 덜 평행한 전체좌표축 선택.
6. 첫 번째 면내 축 구성.
7. 두 번째 면내 축을 외적으로 구성.
8. 직교성·단위 길이·우수 좌표계 확인.

동률의 축 선택은 고정된 x, y, z 우선순위를 사용해도 된다. 이는 표현 기준의 선택이며, 실제 체적 분할을 바꾸면 안 된다.

---

# 7. 기하 백엔드

# 7.1 `geometry/backend/protocol.py`

## 인터페이스: `GeometryBackend`

다음 메서드를 공개 계약으로 정의한다.

```python
class GeometryBackend(Protocol):
    @property
    def name(self) -> str:
        ...

    @property
    def version(self) -> str:
        ...

    @property
    def capabilities(self) -> Capabilities:
        ...

    def classify_planes(
        self,
        first: Plane,
        second: Plane,
    ) -> OperationResult[PlaneRelation]:
        ...

    def intersect_surface_pair(
        self,
        first: CuttingSurface,
        second: CuttingSurface,
        *,
        model_revision: str,
    ) -> OperationResult[SurfaceIntersectionSet]:
        ...

    def intersect_traces(
        self,
        first: IntersectionTrace,
        second: IntersectionTrace,
        support: CuttingSurface,
    ) -> OperationResult[tuple[IntersectionEvent, ...]]:
        ...

    def solve_three_planes(
        self,
        planes: tuple[Plane, Plane, Plane],
    ) -> OperationResult[np.ndarray]:
        ...

    def point_in_surface(
        self,
        point_xyz: np.ndarray,
        surface: SurfaceRegion,
    ) -> OperationResult[int]:
        ...

    def measure_shell(
        self,
        shell: Shell,
        arrangement: FaceArrangement,
    ) -> OperationResult[GeometryMeasure]:
        ...

    def point_in_block(
        self,
        point_xyz: np.ndarray,
        block: BlockCandidate,
        system: CandidateBlockSystem,
    ) -> OperationResult[int]:
        ...

    def clip_surface_to_block(
        self,
        surface: SurfaceRegion,
        block: BlockCandidate,
        system: CandidateBlockSystem,
    ) -> OperationResult[SurfaceClipResult]:
        ...
```

## P0 고체 연산 경계 (Gate D 연동)

* P0의 `GeometryBackend` 공개 계약은 고체 포함 판정(`point_in_block`)과 셸 체적 측정(`measure_shell`)만 제공하며, 일반 3D 고체 중첩·차집합 불리언 메서드는 포함하지 않는다.
* Gate D의 `check_duplicate_blocks`, `check_interior_overlaps`, `check_coverage`는 §24.2에 따라 `verification/system_checks.py`의 비공개 볼록 셀 평면 분할 보조 연산과 `backend.point_in_block()`·`backend.measure_shell()` 조합으로 수행한다.
* 일반 3D 고체 차집합 메서드는 P4(굴착) 착수 시 `GeometryBackend` 확장 계약으로 추가한다.

## 위치 판정 반환값

`point_in_surface()`와 `point_in_block()`는 판정에 성공한 경우 다음 값을 반환한다.

```text
-1: 외부
 0: 경계 위
+1: 내부
```

각 함수의 판정 대상은 다음과 같다.

- `point_in_surface()`: 유한 면 영역에 대한 점의 위치를 판정한다. 면의 내부는 체적 내부가 아니라 면 영역 안쪽을 의미한다.
- `point_in_block()`: 블록의 고체 영역에 대한 점의 위치를 판정한다.

수치적 불확실성으로 내부·외부·경계를 구분할 수 없으면 `UNCERTAIN` 상태를 반환한다.

판정 불확실성을 경계 위에 있다는 뜻의 성공값 `0`으로 대체하지 않는다.

## 국소 ID와 전역 ID

`intersect_surface_pair()`가 반환하는 `IntersectionTrace.trace_id`는 해당 함수 호출의 반환 결과 안에서만 유효한 국소 ID이다.

서로 다른 면 쌍의 교차 결과에서는 같은 국소 ID가 반복될 수 있다.

`SurfaceIntersectionService`는 모든 면 쌍의 결과를 집계하면서 다음을 수행한다.

1. 각 교차선분에 집계 결과 전체에서 유일한 전역 `TraceId`를 부여한다.
2. 국소 ID를 참조하는 내부 관계가 있으면 새 전역 ID로 함께 변환한다.
3. 변환된 참조가 실제 교차선분을 가리키는지 검사한다.
4. 전역 ID로 정리된 결과만 다음 단계에 전달한다.

국소 ID와 전역 ID를 혼용하지 않는다.

전역 ID의 유일성 범위는 해당 작업 모델 revision의 교차 결과 전체이다. 다른 실행이나 revision에서도 같은 ID가 같은 기하를 뜻한다고 가정하지 않는다.


---

# 7.2 `geometry/backend/registry.py`

## 함수

```python
def create_geometry_backend(
    config: RunConfig,
) -> OperationResult[GeometryBackend]:
    ...
```

## 동작

- `"python"`이면 `PythonGeometryBackend` 생성.
- `"native"`이면 `NativeGeometryBackend` 생성 시도.
- 등록되지 않은 이름은 설정 오류.
- native가 없을 때 Python으로 조용히 대체하지 않음.

생성자는 공차 설정을 명시적으로 전달받는다.

---

# 7.3 `geometry/backend/python_backend.py`

## 클래스

```python
class PythonGeometryBackend:
    def __init__(self, tolerances: ToleranceConfig) -> None:
        ...
```

## 내부 상태

- 읽기 전용 공차 설정.
- 버전 문자열.
- 실제 지원 기능.
- 필요한 경우 내부 기하 참조 저장소.

실행 중 공차를 변경하지 않는다.

## P0 필수 구현

## P0 수치 판정 전략 (`float64_residual_guarded`)

P0의 `PythonGeometryBackend`는 외부 정확 판정·정확 구성 라이브러리(예: Shewchuk predicates, CGAL, 다중정밀도 유리수 커널 등)를 도입하지 않고, **IEEE 754 `float64` 연산 + 3구간 잔차·조건수 가드(Residual & Conditioning Guard)**를 단일 전략으로 고정한다. P0에서 생성되는 모든 도메인 객체의 `geometry_ref`는 `None`으로 둔다.

* **기준 공차 참조:** 거리 기준은 $\varepsilon_p = \text{ToleranceConfig.position\_residual\_m}$, 각도 기준은 $\delta_\theta = \text{ToleranceConfig.angle\_rad}$만 명시적으로 사용한다.
* **공통 3구간 판정 원칙 (불확실 대역 분리):**
  * **거리 판정:** $d \le \varepsilon_p$이면 일치·경계 접촉, $d > 10\,\varepsilon_p$이면 명확 분리·양의 길이, $\varepsilon_p < d \le 10\,\varepsilon_p$이면 **`UNCERTAIN`**(`UNCERTAIN_GEOMETRIC_PREDICATE`).
  * **각도·평행성 판정:** $\theta \le 10^{-2}\,\delta_\theta$이면 평행·공선(회전 시 `float64` 반올림 오차 $\sim 10^{-15}$ 흡수), $\theta > \delta_\theta$이면 명확 비평행, $10^{-2}\,\delta_\theta < \theta \le \delta_\theta$이면 **`UNCERTAIN`**(`UNCERTAIN_GEOMETRIC_PREDICATE`).
* **연산별 필수 잔차·조건수 가드 (A~H):**
  * **A. 평면 관계(`classify_planes`) 및 교선:**
    * 각도는 $\theta = \operatorname{atan2}(\|\mathbf{n}_1 \times \mathbf{n}_2\|,\, |\mathbf{n}_1 \cdot \mathbf{n}_2|) \in [0, \pi/2]$로 계산한다(`acos` 직접 사용 금지).
    * $\theta \le 10^{-2}\,\delta_\theta$이면 $d = \max(|(\mathbf{o}_2 - \mathbf{o}_1)\cdot\mathbf{n}_1|,\, |(\mathbf{o}_1 - \mathbf{o}_2)\cdot\mathbf{n}_2|)$에 거리 3구간 규칙을 적용한다. $d \le \varepsilon_p$이면 `OperationStatus.SUCCESS`와 `PlaneRelation.COPLANAR`, $d > 10\,\varepsilon_p$이면 `OperationStatus.SUCCESS`와 `PlaneRelation.PARALLEL_DISJOINT`를 반환한다. $(\varepsilon_p, 10\,\varepsilon_p]$에서는 `PlaneRelation.UNCERTAIN` 값을 성공으로 반환하지 않고 `OperationStatus.UNCERTAIN` 및 `UNCERTAIN_GEOMETRIC_PREDICATE`로 중단한다. (`intersect_surface_pair`에서는 두 유한 다각형의 모든 정점-평면 거리로 공면·분리 일관성을 재확인한다.)
    * $\theta > \delta_\theta$이면 두 면 원점 중점으로 국부 원점을 이동해 2×2 보조 연립방정식을 푼 뒤, 복원된 기준점 $\mathbf{p}_0$의 평면 잔차 $\max(|\mathbf{n}_1\cdot(\mathbf{p}_0-\mathbf{o}_1)|,\, |\mathbf{n}_2\cdot(\mathbf{p}_0-\mathbf{o}_2)|) \le \varepsilon_p$를 검산한다. 초과 시 **`UNCERTAIN`**.
  * **B. 볼록 다각형과 직선의 교차:** 단위 방향 직선 $\mathbf{q}(t) = \mathbf{p}_0 + t\hat{\mathbf{d}}$(호장 단위 `m`)의 최종 공통 구간 길이 $\Delta t = t_{\max} - t_{\min}$에 대해:
    * $\Delta t < -\varepsilon_p$: 빈 교차 (`SUCCESS`, 빈 결과).
    * $|\Delta t| \le \varepsilon_p$: 점 접촉 (`PointContact`, 중점의 두 지지 평면 잔차 $\le \varepsilon_p$ 검산).
    * $\varepsilon_p < \Delta t \le 10\,\varepsilon_p$: **`UNCERTAIN`**.
    * $\Delta t > 10\,\varepsilon_p$: 정상 교차선분 (`IntersectionTrace`, 양 끝점의 두 지지 평면 잔차 $\le \varepsilon_p$ 검산).
  * **C. 같은 면의 선분 교차(`intersect_traces`):** 국부 2D 단위 방향 외적 $|c| = |\hat{\mathbf{u}}_1 \times \hat{\mathbf{u}}_2|$에 각도 3구간 규칙을 적용한다. 비평행 교점은 두 선분 구간 투영 잔차와 3D 지지 평면 잔차가 모두 $\le \varepsilon_p$일 때만 승인한다. 공선 중첩 길이가 $10\,\varepsilon_p$를 초과하면 P0 다중 공유 모서리 후보이므로 **`UNSUPPORTED`**, 수직 거리나 중첩 길이가 불확실 대역 $(\varepsilon_p, 10\,\varepsilon_p]$에 들면 **`UNCERTAIN`**을 반환한다.
  * **D. 세 평면 교점(`solve_three_planes`):**
    * 기준 원점 $\mathbf{o}_{\text{ref}} = \frac{1}{3}(\mathbf{o}_1 + \mathbf{o}_2 + \mathbf{o}_3)$으로 이동한 선형계 $A\,\Delta\mathbf{x} = \mathbf{b}'$의 특잇값 $\sigma_1 \ge \sigma_2 \ge \sigma_3 \ge 0$을 구한다.
    * $\sigma_3 \le 10^{-2}\,\delta_\theta\,\sigma_1$: 최소제곱해의 최대 평면 잔차 $r_{\text{ls}} \le \varepsilon_p$이면 퇴화 공유 배치(**`UNSUPPORTED`**, `UNSUPPORTED_MULTI_SURFACE_EVENT`), $r_{\text{ls}} > \varepsilon_p$이면 불능 연립방정식(**`FAILED`**).
    * $10^{-2}\,\delta_\theta\,\sigma_1 < \sigma_3 \le \delta_\theta\,\sigma_1$: 불량 조건(**`UNCERTAIN`**, `UNCERTAIN_GEOMETRIC_PREDICATE`).
    * $\sigma_3 > \delta_\theta\,\sigma_1$: 해 $\mathbf{x} = \mathbf{o}_{\text{ref}} + \Delta\mathbf{x}$의 3개 평면 잔차 $r_{\max} = \max_{i=1,2,3}|(\mathbf{x} - \mathbf{o}_i)\cdot\mathbf{n}_i| \le \varepsilon_p$이면 **`SUCCESS`**, 초과 시 **`UNCERTAIN`**.
* **E·F·G 연산의 3구간 가드 및 국부 원점 정합 보완:**
  * **E. `point_in_surface`:** 먼저 3D 입력점 $\mathbf{p}$와 지지 평면 사이의 수직 거리 $d_{\text{plane}}$을 계산한다. $d_{\text{plane}} > 10\,\varepsilon_p$이면 `-1`(외부), $\varepsilon_p < d_{\text{plane}} \le 10\,\varepsilon_p$이면 **`UNCERTAIN`**, $d_{\text{plane}} \le \varepsilon_p$이면 국부 2D 좌표로 투영한 뒤 외곽 변 최단 거리 $d_{\text{edge}}$에 거리 3구간 규칙을 적용한다($\le \varepsilon_p \Rightarrow 0$, $(\varepsilon_p, 10\,\varepsilon_p] \Rightarrow \texttt{UNCERTAIN}$, $> 10\,\varepsilon_p \Rightarrow$ 2D 부호 각도 합 판정).
  * **F. `measure_shell`:** `ear clipping` 삼각분할 후, 평행이동 시 유효숫자 손실을 막기 위해 셸의 기준 정점 $\mathbf{v}_{\text{ref}}$로 모든 정점을 이동한 상대 좌표 $\tilde{\mathbf{v}}_i = \mathbf{v}_i - \mathbf{v}_{\text{ref}}$로 방향성 체적 $V = \frac{1}{6}\sum_k \tilde{\mathbf{v}}_{k,0} \cdot (\tilde{\mathbf{v}}_{k,1} \times \tilde{\mathbf{v}}_{k,2})$를 합산한다. 반환 `GeometryMeasure`는 `unit="m^3"`, `method="float64_ear_clipping_signed_tetrahedra"`, `estimated_abs_error=None`으로 기록한다.
  * **G. `point_in_block`:** 경계 삼각형 최단 유클리드 거리 $d_{\min}$에 거리 3구간 규칙을 적용한다($d_{\min} \le \varepsilon_p \Rightarrow 0$, $\varepsilon_p < d_{\min} \le 10\,\varepsilon_p \Rightarrow \texttt{UNCERTAIN}$, $d_{\min} > 10\,\varepsilon_p \Rightarrow$ Van Oosterom–Strackee 입체각 합 판정).
  * **H. `clip_surface_to_block`:** P0에서는 볼록·오목 블록을 구분하지 않고 일괄 `UNSUPPORTED`를 반환한다. P3 절리 재배치 단계에서 일반 블록 클리핑과 함께 도입한다.

## 수치적 한계 및 후속 확장 경계

* `float64_residual_guarded`는 P0 지원 범위에서 부동소수점 오차에 의한 조용한 오판을 차단하기 위한 가드이며, 모든 퇴화 배치에 대한 수학적 정확 판정기(Exact Predicate)를 대체하지 않는다.
* 불확실 대역에 진입한 입력은 공차를 자동 완화하지 않고 `UNCERTAIN`으로 중단한다.
* 외부 정확 판정·정확 구성 커널 도입은 **Gate E(P1, 다중 교차 설계 시)** 또는 **Gate G(P5, `NativeGeometryBackend`)**에서 `GeometryBackend` 구현체와 `GeometryRef`를 통해 별도 설계한다.
* **P1 하이브리드 정확 술어 승격 규약:** P1 Pure Python 구현에서는 `float64` 빠른 필터 이후 모호/임계 쌍(2D 선분 교차, CCW 방향성, 공면 포함, 평면 부호 판정)에 Python 표준 `fractions.Fraction` 기반 Exact Predicate를 적용해 반올림 역전을 제거한다. 단, 입력 공차(`position_residual_m`, `angle_rad`)에 따른 `UNCERTAIN` 대역 계약은 유지하며, 도메인 좌표 저장(`float64`, `geometry_ref=None`)과 호환된다.
* `measure_shell`과 `ShellGrouper`의 방향성 체적은 모두 P0 좌표 범위 전체에서 같은 국소 원점 이동 규칙을 사용한다. 절대좌표 기반 누적은 허용하지 않으며, 회전과 $\|\mathbf{x}\|_\infty \le 10^4$ m 이동 조합에서도 체적 합 검증이 통과해야 한다.

---

# 7.4 `geometry/backend/native_backend.py`

## 클래스

```python
class NativeGeometryBackend:
    def __init__(self, tolerances: ToleranceConfig) -> None:
        ...
```

## 역할

- `rockblocks._native` 확장 모듈 로드.
- 배열 계약 확인.
- C++ 결과를 공통 자료형으로 변환.
- C++ 예외와 진단 상태 변환.

## 초기 동작

확장 모듈이 없으면 생성 단계에서 명시적 미지원 결과를 반환하도록 registry가 처리한다.

이 파일에 별도의 Python 대체 알고리즘을 중복 구현하지 않는다.

---

# 8. 공간 검색

# 8.1 `geometry/spatial_index.py`

## 인터페이스

```python
class SpatialIndex(Protocol):
    def candidate_surface_pairs(
        self,
        surfaces: Sequence[CuttingSurface],
        *,
        expansion_m: float,
    ) -> tuple[tuple[SurfaceId, SurfaceId], ...]:
        ...

    def candidate_blocks_for_surface(
        self,
        surface: SurfaceRegion,
        system: CandidateBlockSystem,
    ) -> tuple[BlockId, ...]:
        ...
```

## 클래스: `BoundingBoxIndex`

P0에서는 AABB 기반 전수 비교를 사용해도 된다.

AABB는 각 좌표축의 최소·최대 좌표로 만든 경계 상자다.

### 규칙

- 쌍은 중복 없이 반환.
- 자기 자신과의 쌍 제외.
- 보정 모드에서는 허용 이동량을 고려하여 상자 확장.
- 포함 가능성을 보수적으로 판단.
- 최종 교차 판정으로 취급하지 않음.

---

# 9. 정규화 서비스

# 9.1 `normalization/service.py`

## 클래스: `VertexMergeProposal`

```python
@dataclass(frozen=True, slots=True)
class VertexMergeProposal:
    proposal_id: str
    event_indices: tuple[int, ...]
    proposed_xyz: np.ndarray
    incident_surface_ids: tuple[SurfaceId, ...]
    maximum_displacement_m: float
    constraint_residual_m: float
    policy_id: str
```

## 클래스: `NormalizationService`

```python
class NormalizationService:
    def __init__(self, backend: GeometryBackend) -> None:
        ...

    def prepare(
        self,
        source: SourceModel,
        policy: NormalizationPolicy,
        context: RunContext,
    ) -> OperationResult[WorkingModel]:
        ...

    def propose_vertex_merge(
        self,
        events: Sequence[IntersectionEvent],
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[tuple[VertexMergeProposal, ...]]:
        ...

    def apply_vertex_merge(
        self,
        proposal: VertexMergeProposal,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[WorkingModel]:
        ...
```

## `prepare()` 처리 순서

1. 단위 확인.
2. m 기준 작업 형상 복사.
3. 루프 방향 정리.
4. 지지 평면과 국부좌표 확인.
5. 경계면 역할 부여.
6. SurfaceId 부여.
7. 원본 참조 연결.
8. 변경 기록 구성.
9. revision 부여.

P0에서 좌표 보정은 하지 않는다.

## 정점 보정

P0에서는 `propose_vertex_merge()`가 다음을 구분한다.

- 실제 보정이 필요하지 않음: 빈 제안 성공.
- 보정이 필요하지만 정책상 금지: 진단과 실패 또는 불확실.
- 아직 구현되지 않은 보정: 미지원.

`apply_vertex_merge()`는 제안만 보고 모든 교차 데이터를 부분 수정하지 않는다.

작업 기하의 변경이 필요하면 새 revision을 만들고 교차 계산을 재실행한다.

교차 좌표만 옮기고 관련 면은 그대로 두는 불일치 보정을 금지한다.

## P1 확장 규약 (공면·다중 교차·원점 이동)

1. **작업 원점 이동(`allow_origin_shift=True`)**:
   - `check_source_model()`은 `allow_origin_shift=True`이면 전역 좌표 $10^4\text{ m}$ 상한 차단을 유예하고, 암반 외피(`solid.boundary_faces`) 전체 정점의 AABB 중심 $\mathbf{o}_{\text{work}} = \frac{1}{2}(\mathbf{x}_{\min} + \mathbf{x}_{\max})$ 이동 후 상대 범위 $\|\mathbf{x} - \mathbf{o}_{\text{work}}\|_\infty \le 10^4\text{ m}$를 검사한다.
   - `NormalizationService`는 모든 `origin_xyz`에서 $\mathbf{o}_{\text{work}}$를 빼고 `WorkingModel.origin_shift_xyz` 및 `ChangeRecord(operation_code="ORIGIN_SHIFT")`를 기록한다.
2. **공면 2D 오버레이(`allow_coplanar_consolidation=True`, `coplanar_overlaps=True`)**:
   - 동일 지지 평면(`PlaneRelation.COPLANAR`)에 속한 `CuttingSurface`들을 공통 2D 프레임에 투영해 비중첩 2D 셀로 선분할하고 `source_ids`와 `boundary_roles`(`ORIGINAL_EXTERIOR` 우선 보존)를 합집합으로 병합한다.
   - 합집합 결과 오목 영역이나 구멍이 생기면 2D 볼록 셀로 분해하며, 인접 분할 셀 간 공면 이음새(seam)가 남는 경우 `SurfaceIntersectionService`가 해당 이음새 선분을 `IntersectionTrace`로 방출해 `EdgeNetwork`가 끊어지지 않도록 한다.
   - 간극 경계는 변 접촉($g=0$ 또는 $\le \varepsilon_p$) 폐쇄, 점 접촉 암교 유지, $g \in (\varepsilon_p, 10\varepsilon_p]$ `UNCERTAIN`, $g > 10\varepsilon_p$ 암교 보존으로 처리한다.
3. **다중 교차 및 정점 통합(`multi_surface_vertices=True`, `multi_surface_edges=True`)**:
   - 4면 이상 동점 교차: 특잇값 조건($\sigma_3/\sigma_1$)이 가장 좋은 3면 조합의 `solve_three_planes()` 해 $\mathbf{x}^*$를 산출하고, 잔여 평면 거리 잔차를 3구간 가드로 검산한다. 동일 교차 사건 중복은 평면 해석해로 통합하며, 연쇄 근접(`A-B-C`) 클러스터 지름/잔차 초과 시 `VERTEX_MERGE_CONFLICT`로 병합을 금지한다.
   - 3면 이상 공유선: 동일 직선 위 공선 `IntersectionTrace`를 1D 파라미터 구간으로 분할·통합해 단일 `(fwd, rev)` 모서리 쌍과 `incident_surface_ids` 합집합을 생성한다.
   - `BlockTracer`는 셸 내부 모서리 2회 상쇄를 유지하되 서로 다른 블록 셸 간 공유 모서리 재사용을 허용하고, 사용 추적은 `(FaceId, orientation)` 단위로 수행하며 최소 양의 회전각($\theta_i$) 다중 쐐기를 선택한다.

---

# 10. 유한 면 교차 서비스

# 10.1 `intersections/surface_pairs.py`

## 클래스

```python
class SurfaceIntersectionService:
    def __init__(
        self,
        backend: GeometryBackend,
        spatial_index: SpatialIndex,
    ) -> None:
        ...

    def build(
        self,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[SurfaceIntersectionSet]:
        ...
```

## 처리

1. 취소 상태 확인.
2. 후보 면 쌍 검색.
3. 각 쌍에 백엔드 호출.
4. 실패·불확실·미지원 즉시 기록.
5. 정상 결과 집계.
6. 전역 TraceId 재부여.
7. 관련 SurfaceId와 출처 확인.
8. 같은 revision으로 반환.

## 공면 처리 (P0 판정 경계)

두 지지 평면이 `COPLANAR`일 때 공유 국부 2D 좌표계에서 두 유한 볼록 다각형 사이의 최단 거리 $d_{\text{2D}}$를 계산한다($\varepsilon_p = \text{ToleranceConfig.position\_residual\_m}$).
* $d_{\text{2D}} \le \varepsilon_p$ (면적 중첩, 1D 변 접촉, 0D 점 접촉 모두 포함): P0에서는 공면 통합을 수행하지 않으므로 일괄 **`UNSUPPORTED`**(`UNSUPPORTED_COPLANAR_OVERLAP`)을 반환한다. (빈 교차 `SUCCESS`로 처리 금지.)
* $\varepsilon_p < d_{\text{2D}} \le 10\,\varepsilon_p$: **`UNCERTAIN`**(`UNCERTAIN_GEOMETRIC_PREDICATE`)을 반환한다.
* $d_{\text{2D}} > 10\,\varepsilon_p$ (명확히 분리된 공면 패치): 빈 교차 **`SUCCESS`**를 반환하여 실제 암교 통로를 보존한다.
평행 분리(`PARALLEL_DISJOINT`) 면 쌍은 항상 빈 교차 **`SUCCESS`**로 처리한다.


# 10.2 `intersections/trace_network.py`

## 클래스

```python
class TraceNetworkBuilder:
    def __init__(self, backend: GeometryBackend) -> None:
        ...

    def build(
        self,
        working: WorkingModel,
        intersections: SurfaceIntersectionSet,
        context: RunContext,
    ) -> OperationResult[TraceNetwork]:
        ...
```

## 처리

1. revision 일치 확인.
2. 면별 TraceId 목록 구성.
3. 각 선분 끝점을 사건으로 등록.
4. 같은 면 위 선분 쌍 교차.
5. 참여 면·선분 관계 결합.
6. 다중 교차·동일 선 공유 진단.
7. 사건 목록 반환.

## 중요 계약

- 사건 등록은 아직 전역 정점 병합이 아니다.
- 동일 교점을 여러 경로에서 계산할 수 있다.
- 그 동일성은 `VertexRegistry`에서 명시적으로 정리한다.
- 원래 선분의 끝점도 작업 사건으로 보존한다.
- 끝점이 블록 정점이 되는지는 후속 단계에서 결정한다.

---

# 11. 정점과 모서리

# 11.1 `topology/vertices.py`

## 클래스

```python
class VertexRegistry:
    def __init__(
        self,
        backend: GeometryBackend,
        normalization: NormalizationService,
    ) -> None:
        ...

    def build(
        self,
        trace_network: TraceNetwork,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[VertexTable]:
        ...
```

## P0 사건 동일성 규칙

다음 순서로 처리한다.

1. 동일한 교차 계산 객체에서 공유된 사건은 동일 참조로 연결.
2. 독립적인 세 지지 평면으로 정의되는 사건은 세 평면의 공통 해를 기준으로 재검산.
3. 같은 세 평면 사건인지 확인.
4. 좌표 잔차와 각 선분 포함 범위 확인.
5. 승인된 경우에만 하나의 정점으로 연결.

이 규칙은 세 면 ID만 같으면 무조건 병합한다는 뜻이 아니다.

세 평면이 유일한 점을 정의하는지 먼저 확인한다.

끝점 사건처럼 세 평면만으로 정의되지 않는 경우에는 생성 출처를 유지한다.

서로 다른 출처의 근접 끝점을 거리만으로 합치지 않는다.

## P0 정점 동일성 및 다중 교차 판정 규칙

1. **삼중 교점 정규화 (`UT-VTX-001`):** 3개 지지 면 조합 `frozenset({S_a, S_b, S_c})`로 사건을 묶고 `solve_three_planes()` 해 $\mathbf{x}^*$로 단일 전역 정점을 확정한다. 그룹 내 사건 좌표 편차가 $\varepsilon_p$ 초과 $10\,\varepsilon_p$ 이하이면 `UNCERTAIN`, $10\,\varepsilon_p$ 초과이면 `FAILED`(`VERTEX_MERGE_CONFLICT`)을 반환한다. 세 평면이 한 선을 공유하면 `UNSUPPORTED`(`UNSUPPORTED_MULTI_SURFACE_EVENT`)을 전파한다.
2. **선분 끝점 연결:** 2개 지지 면 $(S_a, S_b)$의 끝점 사건은 해당 두 면을 포함하는 삼중 교점과 거리 $\le \varepsilon_p$일 때만 그 정점에 위상적으로 귀속시키고(좌표 보정 없음), 거리가 $(\varepsilon_p, 10\,\varepsilon_p]$이면 `UNCERTAIN`, $> 10\,\varepsilon_p$이면 독립 끝점 정점으로 유지한다.
3. **4면 이상 동일 점 교차 감지 (`UT-VTX-004`, `SV-D01`):** 모든 확정 정점 $\mathbf{v}$에 대해 참여 면 집합 외의 절단면 $S_d$와의 평면 수직 거리 $d_{\text{plane}}$ 및 유한 면 포함 여부를 검사한다.
   * $d_{\text{plane}} \le \varepsilon_p$이고 $\mathbf{v}$가 $S_d$ 내부 또는 경계($d_{\text{edge}} \le \varepsilon_p$)에 놓이면 **`UNSUPPORTED`**(`UNSUPPORTED_MULTI_SURFACE_EVENT`).
   * $\varepsilon_p < d_{\text{plane}} \le 10\,\varepsilon_p$(또는 `point_in_surface`가 `UNCERTAIN`)이면 **`UNCERTAIN`**(`UNCERTAIN_GEOMETRIC_PREDICATE`).
4. **서로 다른 출처 정점의 근접 판정 (`UT-VTX-002`):** 서로 다른 출처의 두 정점 $\mathbf{v}_1, \mathbf{v}_2$ 사이 거리가 $\le \varepsilon_p$이면 **`UNSUPPORTED`**(`UNSUPPORTED_MULTI_SURFACE_EVENT`), $(\varepsilon_p, 10\,\varepsilon_p]$이면 **`UNCERTAIN`**, $> 10\,\varepsilon_p$이면 거리만으로 통합하지 않고 별개 정점으로 유지한다.

---

# 11.2 `topology/edges.py`

## 클래스

```python
class EdgeNetworkBuilder:
    def build(
        self,
        trace_network: TraceNetwork,
        vertices: VertexTable,
        context: RunContext,
    ) -> OperationResult[EdgeNetwork]:
        ...
```

## 처리

1. 각 trace에 속한 정점 검색.
2. 교선 진행 매개변수 계산.
3. 정점 정렬.
4. 동일 위치 또는 순서 충돌 검사.
5. 인접 정점 사이에 모서리 생성.
6. 역방향 모서리 생성.
7. trace와 모서리 대응 기록.

## 불변조건

- 모서리 길이는 양수.
- 시작점과 끝점은 다름.
- 역방향 관계는 상호 참조.
- 모서리 내부에 미분할 교점이 없음.
-  P0에서는 서로 다른 두 `TraceId`가 동일한 무방향 정점 쌍 $\{v_a, v_b\}$ 사이의 모서리를 중복 생성할 경우, 자동 통합이나 덮어쓰기를 금지하고 **`UNSUPPORTED`**(`UNSUPPORTED_MULTI_SURFACE_EVENT`)을 반환한다. (P1 다중 면 공유 모서리 지원 시 `incident_surface_ids` 통합 규칙으로 확장한다.)
- 통합 시 원본 관계를 보존.

---

# 12. 면별 dead-end 정리

# 12.1 `reconstruction/edge_cleanup.py`

## 클래스

```python
class EdgeCleanupService:
    def build_active_view(
        self,
        network: EdgeNetwork,
        context: RunContext,
    ) -> OperationResult[SurfaceEdgeView]:
        ...
```

## 기본 알고리즘

면별로 다음을 수행한다.

1. 방향을 제외한 기본 모서리 그래프 구성.
2. 각 정점의 활성 모서리 차수 계산.
3. 차수 0 또는 1의 말단 요소를 큐에 등록.
4. 말단 모서리의 양방향 사용을 해당 면에서 비활성화.
5. 이웃 정점 차수 갱신.
6. 새 말단이 생기면 큐에 추가.
7. 더 이상 제거할 말단이 없으면 종료.

## 제한

이 과정은 명백한 말단 가지를 정리한다.

다음까지 자동 보장하지 않는다.

- 모든 모서리가 닫힌 단순 루프에 속함.
- 모든 루프가 체적 분리에 기여함.
- 모든 비분리 절리가 제거됨.

남은 브리지나 복잡한 경계 보행은 면 추적에서 추가 판정한다.

## 출력

- 면별 활성 모서리.
- 면별 제외 모서리.
- 제거 사유 진단.

원본 절리와 원래 모서리망은 변경하지 않는다.

---

# 13. 면 추적

# 13.1 `reconstruction/face_tracing.py`

## 클래스

```python
class FaceTracer:
    def __init__(self, backend: GeometryBackend) -> None:
        ...

    def trace(
        self,
        active_view: SurfaceEdgeView,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[FaceArrangement]:
        ...
```

## 내부 비공개 함수

권장 이름:

```text
_order_outgoing_edges
_next_edge_for_left_face
_trace_boundary_walk
_classify_boundary_walks
_build_face_patch
```

이 이름은 외부 공개 API가 아니다.

## 방향 규칙

국부좌표계에서 추적 영역을 진행 모서리의 왼쪽에 둔다.

정점에서 나가는 모서리들을 CCW로 정렬한다.

현재 모서리가 `u → v`이면:

1. v에서 역방향 `v → u`의 위치를 찾는다.
2. 그 위치의 바로 시계방향에 있는 활성 모서리를 다음 모서리로 선택한다.
3. 같은 규칙을 반복한다.

이 규칙과 최종 루프 방향은 단위시험으로 확인한다.

## 종료

시작 방향성 모서리와 같은 상태로 복귀하면 경계 보행 완료.

시작 정점에 도착했다는 사실만으로 종료하지 않는다.

다음은 오류다.

- 중간 상태 반복.
- 다음 모서리 없음.
- 사용 관계 충돌.
- 최대 추적 횟수 초과.

## 루프 분류

- 양의 부호 면적: 유계 영역의 외곽 후보.
- 음의 부호 면적: 외부 complement 또는 내부 구멍 경계 후보.
- 거의 0 면적: 퇴화 또는 불확실.

면적 부호만으로 모든 포함 관계를 결정하지 않는다.

분리된 루프의 중첩·포함 관계를 검사한다.

P0에서 구멍을 요구하는 면 배열이 발견되면 명시적으로 미지원 처리한다.

P0에서 입력 다각형 자체에 구멍이 없고 trace arrangement이 유한 볼록 면 영역을 분할하는 경우, unmatched negative loop를 단순히 무시하지 않고 다음 두 조건을 모두 확인한다.

1. 각 negative 방향성 모서리는 trace arrangement에서 유효한 positive `FacePatch`의 반대 방향 모서리로 상쇄된다.
2. 루프 전체가 원래 `PolygonRegion.outer_loop_uv` 내부 또는 경계에 속하며, positive patch들의 평면 영역 합집합과 원본 유효 영역을 일치시킨다.

두 조건을 만족한 negative loop는 P0 bounded planar arrangement의 외부 complement로 분류한다. 한 조건이라도 검증하지 못하면 hole, 자기접촉 또는 비단순 arrangement으로 보고 `UNSUPPORTED` 또는 `UNCERTAIN`을 반환한다. 이 규칙은 P2 hole·복수 영역 지원으로 자동 승격되지 않으며 P2에서 별도 포함 관계 계약을 확정한다.

## 면 영역 승인 조건

- 루프 폐합.
- 자기교차 없음.
- 실제 절단면 내부.
- 동일 모서리의 잘못된 반복 없음.
- 면적이 유효.
- 외곽·구멍 관계 일관성.

원본 절리의 경계를 임의 모서리로 추가하여 분리면을 닫지 않는다.

---

# 14. 면 후보 정리

# 14.1 `reconstruction/face_cleanup.py`

## 클래스: `FaceCleanupResult`

```python
@dataclass(frozen=True, slots=True)
class FaceCleanupResult:
    arrangement: FaceArrangement
    active_face_ids: tuple[FaceId, ...]
    excluded_face_ids: tuple[FaceId, ...]
    unresolved_face_ids: tuple[FaceId, ...]
```

## 클래스: `FaceCleanupService`

```python
class FaceCleanupService:
    def classify(
        self,
        arrangement: FaceArrangement,
        context: RunContext,
    ) -> OperationResult[FaceCleanupResult]:
        ...
```

## 초기 정리 규칙

기본 모서리별로 해당 모서리를 사용하는 서로 다른 활성 면 패치를 센다.

어떤 면의 한 경계 모서리를 공유하는 다른 활성 면이 전혀 없으면 해당 면은 닫힌 다면체의 면이 될 수 없다.

그 면을 제외하고 반복한다.

순차 선택 순서에 의존하지 않도록 한 반복에서 제거할 면들을 먼저 수집한 뒤 동시에 적용한다.

## 제한

이 규칙은 폐합 불가능한 명백한 면을 제거한다.

모든 잔존 면이 실제 블록을 분리한다고 보장하지 않는다.

국소 규칙으로 결론 내릴 수 없는 경우 `unresolved_face_ids`에 기록하고 후속 영역 분류에서 확인한다.

작업 면의 제외 기록은 내부 절리 보존의 대체물이 아니다.

---

# 15. 셸 추적과 모서리 상쇄

# 15.1 `reconstruction/block_tracing.py`

## 클래스: `EdgeCancellationBucket`

```python
class EdgeCancellationBucket:
    def __init__(self, network: EdgeNetwork) -> None:
        ...

    def add_face_use(
        self,
        face_use: FaceUse,
        arrangement: FaceArrangement,
    ) -> OperationResult[None]:
        ...

    def unmatched_uses(self) -> Mapping[EdgeId, int]:
        ...

    def is_empty(self) -> bool:
        ...
```

## 내부 표현

각 기본 모서리 쌍에 대해 방향성 사용 횟수를 보관한다.

개념적으로 다음과 같다.

```text
기준방향 사용 횟수 - 역방향 사용 횟수
```

추가로 각 사용의 FaceUse 출처를 보존한다.

같은 방향이 비정상적으로 여러 번 사용되면 단순 상쇄로 숨기지 않는다.

## 역방향 면 사용

`orientation=-1`인 경우:

1. 루프 순서를 뒤집는다.
2. 각 모서리를 역방향 모서리로 교체한다.

두 작업을 모두 수행한다.

---

## 클래스: `BlockTracer`

```python
class BlockTracer:
    def __init__(self, backend: GeometryBackend) -> None:
        ...

    def trace_shells(
        self,
        cleanup: FaceCleanupResult,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[tuple[Shell, ...]]:
        ...
```

## 초기화

각 활성 면 패치마다 두 방향의 면 사용을 준비한다.

각 방향성 면 사용은 하나의 국소 체적 측면을 나타낸다.

## 다음 면(Next Surface)의 명시적 정의

- **정의:** 현재 셸의 경계를 이루는 기준 방향성 면 사용(`current_face_use`)의 미상쇄 경계 모서리 $\mathbf{e}$를 공유하면서, 기준 면의 바깥 법선($\mathbf{n}_0$) 반대편에 위치한 국소 암반 체적(Interior Rock Volume)을 빈틈없이 이어 닫는 인접 방향성 면 사용(`next_face_use`)을 뜻한다.
    
- **공학적 의미:** 현재 모서리 $\mathbf{e}$에 수직인 단면에서 기준 면의 내부 방향 벡터 $\mathbf{r}_0$로부터 암반 내부 공간을 가로질러 회전할 때, 가장 먼저 만나는 경계면의 체적 측면을 선택하는 규칙이다.
    

## P0 후보 필터링 및 자기 반전 배제 규칙

미상쇄 방향성 모서리 $\mathbf{e}$에 대해 다음 순서로 유효 후보군을 확정한다.

1. **역방향 모서리 일치:** 기본 모서리 `base_edge(e)`의 역방향 모서리($-\mathbf{e}$)를 경계 루프에 포함하는 활성 `FaceUse`만 1차 후보로 수집한다.
    
2. **자기 반전 원천 배제(Self-Reversal Exclusion):** 현재 기준 면의 반대 방향 사용 `(current_face_use.face_id, -current_face_use.orientation)`은 각도 계산 전 단계에서 후보군에서 즉시 제외한다. 막다른 내부 절리 끝단 등에서 유일한 후보가 자기 자신인 경우 0두께 칼집(Slit) 블록이 생성되는 것을 원천 차단하기 위함이다.
    
3. **P0 다중 공유 모서리 제한:** P0 프로파일(`Capabilities.multi_surface_edges = False`)에서는 하나의 기본 모서리를 3개 이상의 서로 다른 지지 평면이 동시에 공유하는 배치를 지원하지 않는다. 후보 자체의 서로 다른 지지 평면 개수가 아니라 **현재 기준 `FaceUse`의 지지 평면을 제외한 나머지 후보 지지 평면**을 센다. 현재 면과 같은 평면의 공면 연장 패치는 정상 후보 경합 과정에서 허용하되, 비공면 후보 지지 평면이 2개 이상 남으면 P0 다중 공유 모서리이므로 임의 선택하지 않고 `UNSUPPORTED`를 반환한다. 공면 중복 패치 자체의 구조적 동률은 별도 공면 규칙에 따라 `UNSUPPORTED`한다.
    

## 회전각($\theta$) 계산 및 각도 구간별 P0 판정 기준

기준 면의 바깥 법선 $\mathbf{n}_0$, 현재 진행 모서리의 단위 방향 벡터 $\mathbf{e}$, 후보 면의 바깥 법선 $\mathbf{n}_i$에 대해 각 면의 안쪽 수직 벡터를 다음과 같이 정의한다.

```python
r0 = cross(n0, e)      # 기준 면 내부로 향하는 단위 수직 벡터
ri = cross(ni, -e)     # 후보 면 내부로 향하는 단위 수직 벡터
```

모서리 진행 방향 $\mathbf{e}$를 회전축으로 하여 $\mathbf{r}_0$에서 $\mathbf{r}_i$까지 암반 내부 공간을 가로지르는 회전각 $\theta_i \in [0, 2\pi)$는 다음과 같이 산출한다.

```python
theta_i = atan2(
    dot(e, cross(ri, r0)),
    dot(r0, ri),
)
if theta_i < 0.0:
    theta_i += 2.0 * pi
```

산출된 $\theta_i$는 허용 각도 오차 $\delta_\theta = \text{ToleranceConfig.angle\_rad}$를 기준으로 다음 4개 구간으로 분류하여 판정한다.

| **각도 구간 (θi​)**                                            | **기하학적 상태**                      | **P0 운영 판정 및 처리 지침**                                                                                                                                                         |
| ---------------------------------------------------------- | -------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| $[0,\, \delta_\theta)$ 또는 $(2\pi - \delta_\theta,\, 2\pi)$ | **퇴화·중복·영각(Zero-Angle) 쐐기**      | 자기 반전 배제 후에도 이 구간에 후보가 존재할 때, 동일 지지 평면의 공면 중복 패치에 의한 경우 **`UNSUPPORTED`**, 비평행 면 사이의 $\delta_\theta$ 미만 극미세 쐐기인 경우 **`UNCERTAIN`**, 중복 면 등록 등 내부 불변조건 위반인 경우 `FAILED`를 반환한다. |
| $[\delta_\theta,\, \pi - \delta_\theta)$                   | **볼록 쐐기(Convex Wedge)**          | 정상 후보로 승인한다. 일반 볼록 모서리 전이에 해당한다.                                                                                                                                             |
| $[\pi - \delta_\theta,\, \pi + \delta_\theta]$             | **공면 연장(Coplanar Continuation)** | 정상 후보로 승인한다. 유한 절리가 면 중간에서 멈춰 동일 평면 위에서 두 면 패치가 이어지는 경우(예: `SV-T01`)에 해당한다.                                                                                                  |
| $(\pi + \delta_\theta,\, 2\pi - \delta_\theta]$            | **오목 쐐기(Concave Wedge)**         | 정상 후보로 승인한다. 내부 절리 종료 또는 굴착 경계로 인해 암반 안쪽으로 꺾이는 오목 모서리 전이에 해당한다.                                                                                                              |

- **최종 선택 규칙:** 위 정상 구간($[\delta_\theta, 2\pi - \delta_\theta]$)에 속하는 유효 후보 중 **$\theta_i$가 가장 작은 후보**를 다음 면으로 선택한다.
- **동률 및 모호성 결정 규칙:** 두 개 이상의 후보가 $\delta_\theta$ 이내의 각도 차이를 보여 순서를 확정할 수 없는 경우, 입력 ID나 배열 인덱스로 임의 선택하지 않는다. 경합 후보들이 동일 지지 평면(공면) 또는 3개 이상 지지 평면의 동일 모서리 공유로 발생한 구조적 동률이면 `UNSUPPORTED`를, 서로 다른 지지 평면 사이의 수치적 근접($\vert{}\theta_i - \theta_j\vert{} < \delta_\theta$)으로 발생한 동률이면 `UNCERTAIN`을 결정론적으로 반환한다.
    

## 미상쇄 모서리 선택 우선순위 (탐색 순서 결정론)

셸 추적 중 `EdgeCancellationBucket`에 여러 개의 미상쇄 모서리가 동시에 남아 있을 때, 탐색 정체(`BLOCK_TRACE_STALLED`)와 경로 분기를 최소화하기 위해 다음 우선순위로 다음 기준 모서리를 선택한다.

1. **미상쇄 모서리 결정론적 선택:** `EdgeCancellationBucket`에 남은 미상쇄 방향성 모서리 중 다음 우선순위 연산에 따라 다음 기준 모서리 $\mathbf{e}$를 유일하게 확정한다.
   * **1순위 (확정 전이 모서리):** 자기 반전 배제 후 유효 후보 면 사용이 **정확히 1개**만 존재하는 미상쇄 모서리를 최우선으로 선택한다. (단일 다양체 블록의 정상 경계 모서리는 모두 이 조건에 해당한다.)
   * **2순위 (정규화된 위상 순환 순서 — Anchored Frontier Loop Walk):** 1순위 모서리가 둘 이상이거나 2순위(다중 후보 모서리)만 남은 경우, 아래 3단계 결정론적 타이브레이커를 순서대로 적용하여 유일한 기준 모서리를 선택한다. 저장된 루프의 0번 인덱스, 입력 `EdgeId`·`FaceId` 문자열, 해시 순회 순서에는 절대 의존하지 않는다.
     1. **기준 앵커 기반 경계 루프 순환:** 직전에 셸에 추가된 `FaceUse`의 외향 법선 기준 CCW 경계 루프를 따라 아직 상쇄되지 않은 첫 번째 모서리를 선택한다. 이때 순회 시작 앵커는 저장 인덱스가 아니라 다음과 같이 기하·위상적으로 고정한다.
        * **전이로 편입된 면:** 직전 단계에서 셸과 상쇄 결합한 진입 공유 모서리(`e_in`)의 바로 다음 모서리부터 순회한다.
        * **셸 추적 시작 시드 면:** 진입 모서리가 없으므로 아래 정규 경계 루프 $L_{\text{fwd}}$의 첫 번째 방향성 모서리($v_{\min} \to v_{\min+1}$)부터 순회한다.
     2. **셸 편입 순(FIFO Frontier):** 직전 면의 경계 모서리가 모두 상쇄된 경우, 현재 셸에 `FaceUse`가 편입된 선입선출(FIFO) 순서상 가장 먼저 편입된 면으로 이동하여 해당 면의 최초 편입 앵커(`e_in` 또는 시드 면의 $v_{\min} \to v_{\min+1}$)부터 위 1번 루프 순환을 적용한다.
     3. **방향 정규화 기하 전순서 키(Orientation-Canonical Geometric Total-Order Key):** 동일 우선순위 레벨의 모서리 또는 셸 추적 시작 시드 `FaceUse`를 유일하게 선택해야 할 경우, 무방향 기하 키를 먼저 비교하고 명시적 방향 비트를 후순위로 분리하는 아래 규칙을 적용한다.
        * **공통 좌표 정규화 및 양자화:**
          * 부호 있는 0 정규화: `norm_zero(c) = +0.0 if c == 0.0 else float64(c)`
          * 원시 좌표 튜플: `R(v) = (norm_zero(x), norm_zero(y), norm_zero(z))`
          * 양자화 좌표 튜플: 격자 간격 $h = \text{ToleranceConfig.position\_residual\_m}$에 대해 $h > 0$이고 비교 대상 집합의 모든 좌표 성분이 $|c| / h \le 2^{52}$일 때 **`q(c) = floor(norm_zero(c) / h + 0.5)`**로 `Q(v) = (q(x), q(y), q(z))`를 계산한다. $h = 0$이거나 $|c| / h > 2^{52}$이면 비교 대상 전체에서 `Q` 성분을 생략하고 `R` 성분만 사용한다.
          * 정점 전순서 키: `K_V(v) = (Q(v), R(v))` (사전순 비교)
        * **모서리 전순서 키 (`K_edge(e)`, 방향성 모서리 $v_{\text{start}} \to v_{\text{end}}$):**
          * $K_V(v_{\text{start}}) == K_V(v_{\text{end}})$이면 영길이 퇴화 모서리 불변조건 위반이므로 **`FAILED`**를 반환한다.
          * 두 끝점을 $K_V$ 순으로 정렬하여 $(v_{\text{lo}}, v_{\text{hi}})$를 구하고($K_V(v_{\text{lo}}) < K_V(v_{\text{hi}})$), 방향 비트를 `edge_dir_bit = 0`($v_{\text{start}} = v_{\text{lo}}$) 또는 `1`($v_{\text{start}} = v_{\text{hi}}$)로 정의한다.
          * **무방향 모서리 기하 키:** `(Q(v_lo), Q(v_hi), R(v_lo), R(v_hi))` (방향 반전에 완전 불변)
          * **최종 유향 모서리 키:** `K_edge(e) = (Q(v_lo), Q(v_hi), R(v_lo), R(v_hi), edge_dir_bit)`
        * **면 사용(`FaceUse`) 전순서 키 (`K_face_use(u)`, 시드 선택 및 동일 모서리 공유 해소):**
          * `FaceUse`의 외향 단위 법선 $\mathbf{n}_{\text{use}}$ 기준 CCW 정점 순환 $L = (v_0, \dots, v_{m-1})$에서 $K_V(v)$가 최소인 정점 $v_{\min}$을 구한다. (동일 루프 내 $K_V$가 같은 중복 정점이 존재하면 자기접촉 퇴화 루프이므로 **`FAILED`**를 반환한다.)
          * $v_{\min}$에서 시작하는 정방향 순환 $L_{\text{fwd}} = (v_{\min}, v_{\min+1}, \dots, v_{\min-1})$과 역방향 순환 $L_{\text{rev}} = (v_{\min}, v_{\min-1}, \dots, v_{\min+1})$을 구성한다.
          * 시퀀스 키 `S(L) = (tuple(Q(v) for v in L), tuple(R(v) for v in L))`를 표준 사전순(앞 원소부터 비교하며 한쪽이 접두사이면 짧은 시퀀스가 선행)으로 비교하여:
            * `S(L_fwd) < S(L_rev)`이면 `loop_geom = L_fwd`, `loop_dir_bit = 0`
            * `S(L_rev) < S(L_fwd)`이면 `loop_geom = L_rev`, `loop_dir_bit = 1`
          * **무방향 경계 루프 기하 키:** `S(loop_geom)` (시작 정점 순환 및 순회 방향 반전에 완전 불변)
          * **최종 유향 면 사용 키:** `K_face_use(u) = (S(loop_geom), loop_dir_bit, Q(n_use), R(n_use))`
        * **최종 잔여 동률 중단 규칙:** `K_edge` 또는 `K_face_use`가 비트 단위까지 완전히 일치하는 서로 다른 후보가 남으면 기하·방향 완전 중복 상태이므로 ID 문자열로 임의 선택하지 않는다. 서로 다른 공면 입력 출처의 중복이면 **`UNSUPPORTED`**, 동일 출처의 내부 중복 생성(불변조건 위반)이면 **`FAILED`**를 결정론적으로 반환한다.
        * **격자 경계점 해석:** 동일 `float64` 좌표의 순열·명명 변경·루프 시작점 회전·법선 반전에 대해서는 경계점($(k + 0.5)h$)에서도 100% 동일한 키와 물리적 시드 선택을 보장한다. 서로 다른 백엔드 연산의 미세 부동소수점 편차로 경계점 양측이 갈려 탐색 순서만 달라지는 경우는 허용하되, 최종 체적 분할 결과는 불변이어야 한다.

## 메인 셸 추적 반복 절차

다음 순서를 한 반복으로 고정한다.

1. 위 `Anchored Frontier Loop Walk`와 기하 전순서 키로 유일한 시작 `FaceUse` 또는 미상쇄 기준 모서리를 선택한다.
2. 해당 모서리의 회전각 후보 규칙을 적용해 유일한 다음 `FaceUse`를 선택한다. 후보 0개는 `BLOCK_TRACE_STALLED`, 구조적 다중 후보는 `UNSUPPORTED`, 수치적 동률은 `UNCERTAIN`이다.
3. `(face_id, orientation)` 중복 사용과 동일 물리 `FaceId`의 양방향 재사용을 검사한다. 모호성이나 불변조건 위반은 임의 선택하지 않는다.
4. 선택한 `FaceUse`에 대해 `EdgeCancellationBucket.add_face_use()`를 호출해 상쇄 상태를 갱신한다. `is_empty()`이면 셸 후보를 완료하고, 아니면 다음 미상쇄 모서리로 반복한다.

반복 상태가 진행 없이 재현되면 `BLOCK_TRACE_STALLED`, `RunConfig.maximum_trace_steps` 초과는 `RESOURCE_LIMIT`로 종료한다.

## 면 사용의 중복 방지

방향성 면 사용은 다음 두 요소의 조합으로 식별한다.

```text
(face_id, orientation)
```

같은 면 패치를 같은 방향으로 하나의 셸에 두 번 추가하지 않는다.

이미 사용한 면 사용이 다시 필요해지는 경우 다음을 검사한다.

- 셸 추적이 정상적으로 닫히는 상황인가?
- 같은 영역을 중복 추적하고 있는가?
- 비다양체 연결 또는 잘못된 면 선택인가?

단순히 중복 면 사용을 무시하고 계속 진행하지 않는다.

## 셸 후보 완료 조건

다음 조건을 모두 만족하면 하나의 셸 후보를 반환한다.

- 미상쇄 모서리가 없다.
- 같은 방향성 면 사용을 부적절하게 반복하지 않았다.
- 모든 면 사용이 모서리를 통해 하나로 연결되어 있다.
- 추적 중 모호한 면 선택이 발생하지 않았다.

이 조건은 셸 후보의 조합적 폐합 조건이다.

다음 성질은 별도 검증 대상이다.

- 자기교차 부재.
- 유효한 체적.
- 내부·외부의 올바른 방향.
- 하나의 블록에 대한 귀속.
- 내부 공동의 처리.
- 전체 블록 시스템의 완전성.

## 전체 추적 종료 조건

모든 활성 방향성 면 사용이 다음 중 하나로 분류되면 종료한다.

- 셸 후보에 배정됨.
- 비분리 요소로 별도 분류됨.
- 명시적인 미해결 요소로 보고됨.

미해결 요소가 있는 상태를 정상적인 전체 추적 성공으로 반환하지 않는다.

## 무한 반복 방지

다음 상태를 추적한다.

```text
현재 시작 면 사용
현재 추가 후보 면 사용
현재 미상쇄 모서리 상태
현재 셸에 포함된 면 사용 목록
```

동일한 추적 상태가 진행 없이 반복되면 `BLOCK_TRACE_STALLED`를 반환한다.

`RunConfig.maximum_trace_steps`를 초과하면 `RESOURCE_LIMIT`을 반환한다.

## 출력

정상 출력:

```python
OperationResult[tuple[Shell, ...]]
```

실패 시 다음 정보를 진단 산출물에 남긴다.

- 시작 면 사용.
- 현재 셸의 면 사용.
- 미상쇄 모서리.
- 선택 가능한 후보 면.
- 마지막으로 계산한 순환 순서.
- 적용한 방향 규칙.

---

# 16. 셸 그룹화

# 16.1 `reconstruction/shell_grouping.py`

## 목적

추적한 셸의 연결·방향·포함 관계를 조사하고, 영역 분류에 필요한 정보를 구성한다.

셸과 블록을 같은 객체로 취급하지 않는다.

## 허용 의존

- `domain`
- `geometry`
- `application.context`

`application.pipeline`을 import하지 않는다.

## 클래스: `ShellGroupingResult`

```python
@dataclass(frozen=True, slots=True)
class ShellGroupingResult:
    shells: tuple[Shell, ...]
    signed_volume_m3_by_shell: Mapping[ShellId, float]
    contained_shell_ids_by_shell: Mapping[ShellId, tuple[ShellId, ...]]
    interior_point_xyz_by_shell: Mapping[ShellId, np.ndarray]
    model_revision: str
```

## 필드 정의

### `shells`

그룹화 단계에서 조사한 모든 방향성 셸이다.

### `signed_volume_m3_by_shell`

각 셸의 방향성 체적이다.

- 양수·음수의 의미는 최종 외향 법선 관례와 일치해야 한다.
- 부호만으로 내부·외부 영역을 확정하지 않는다.
- 자기교차 셸에서는 체적 계산값이 있어도 유효 고체라는 뜻이 아니다.

### `contained_shell_ids_by_shell`

각 셸이 둘러싼 공간 안에 포함되는 다른 셸의 ID 목록이다.

서로 반대 방향으로 같은 기하 경계를 사용하는 셸은 일반적인 포함 관계와 구분한다.

### `interior_point_xyz_by_shell`

각 셸이 둘러싼 유계 공간 내부에 있다고 검증한 대표점이다.

대표점을 안정적으로 찾지 못한 경우에는 임의 좌표를 저장하지 않는다. 해당 연산을 `UNCERTAIN` 또는 `FAILED`로 종료한다.

## 클래스: `ShellGrouper`

```python
class ShellGrouper:
    def __init__(self, backend: GeometryBackend) -> None:
        ...

    def group(
        self,
        shells: Sequence[Shell],
        arrangement: FaceArrangement,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[ShellGroupingResult]:
        ...
```

## 처리 순서

1. 모델 revision 일치 여부 확인.
2. 각 셸의 면 참조 검사.
3. 셸 내부 면 연결 검사.
4. 방향성 체적 계산.
5. 기하적으로 동일하고 방향만 반대인 셸 관계 조사.
6. 유계 공간의 내부 대표점 구성.
7. 셸 사이의 분리·포함·교차 관계 조사.
8. 포함 관계 목록 구성.
9. 지원 프로파일 확인.
10. 결과 반환.

## 내부 대표점 구성 원칙 (P0 확정 알고리즘)
다음 값을 검증 없이 내부점으로 절대 사용하지 않는다: 모든 정점의 평균, 경계면 중심의 평균, 경계 상자의 중심, 임의의 절리 교점.

P0에서는 다음 **결정론적 내향 법선 이진 축소 탐색(Deterministic Inward-Normal Halving)**으로 단일 고정한다.
1. **방향성 체적 확인:** `measure_shell()`로 방향성 체적 $V$를 계산한다. $|V| \le \text{ToleranceConfig.degenerate\_volume\_m3}$이면 유효 유계 영역을 확정할 수 없으므로 `UNCERTAIN`을 반환한다. 유계 공간 내부를 향하는 방향 부호를 $s = +1$($V > 0$) 또는 $s = -1$($V < 0$)로 설정한다.
2. **삼각형 결정론적 정렬:** 셸의 모든 면을 `ear clipping`으로 삼각분할한 뒤, 면적 $A_k \le \text{ToleranceConfig.degenerate\_area\_m2}$인 퇴화 삼각형을 제외하고 **면적 내림차순**으로 정렬한다. 면적 동률 시 삼각형 세 정점의 정규 기하 키(`K_V` 오름차순)로 유일하게 정렬한다.
3. **내향 오프셋 후보 생성 및 교차 검증:** 정렬된 삼각형 $T_k$마다 무게중심 $\mathbf{c}_k = \frac{1}{3}(\mathbf{v}_0 + \mathbf{v}_1 + \mathbf{v}_2)$, 내접원 반지름 $r_{\text{in},k} = \frac{2A_k}{P_k}$, 내향 단위 법선 $\mathbf{n}_{\text{in},k} = -s \cdot \mathbf{n}_{\text{use},k}$를 구한다.
   * 초기 오프셋 $t_0 = \min(0.25\, r_{\text{in},k},\; 0.25\, L_{\text{bbox}})$($L_{\text{bbox}}$는 셸 AABB 최단 축 길이)에서 시작하여 $t_m = t_0 \cdot 2^{-m}$ ($m = 0, 1, \dots, 40$)을 순차 시도한다.
   * 하한 $t_{\min} = 10 \cdot \text{ToleranceConfig.position\_residual\_m}$ 이하로 줄어들면(`position_residual_m == 0.0`이면 $m = 40$까지 시도 후) 다음 삼각형으로 넘어간다.
   * 후보점 $\mathbf{p}_m = \mathbf{c}_k + t_m \mathbf{n}_{\text{in},k}$에 대해 §7.3 G의 경계거리 및 입체각 합 판정을 수행하여, $d_{\min}(\mathbf{p}_m, \partial S) > 10 \cdot \text{ToleranceConfig.position\_residual\_m}$이면서 $|W_{\text{shell}}(\mathbf{p}_m) - s| \le 10^{-3}$을 만족하는 **첫 번째 후보점**을 `interior_point_xyz_by_shell`로 확정한다.
4. **안전 중단:** 모든 삼각형에서 검증된 내부점을 찾지 못하면 임의 좌표를 반환하지 않고 **`UNCERTAIN`**으로 종료한다.


## P0 제한

P0는 복수 셸을 요구하는 블록을 지원하지 않는다.

다음 상황은 조용히 생략하지 않는다.

- 내부에 독립적인 폐합 블록이 존재함.
- 그 주변 암반을 표현하기 위해 공동 셸이 필요함.
- 셸 사이의 점·선 접촉으로 포함 관계가 모호함.

이 경우 `UNSUPPORTED_MULTIPLE_SHELLS` 또는 관련 미지원 진단을 반환한다.

## 출력 조건

- 모든 ShellId가 유효하다.
- 셸 포함 관계가 자기 자신을 포함하지 않는다.
- 잘못된 포함 순환이 없다.
- 대표점은 해당 유계 공간 내부임이 확인되었다.
- 미지원 포함 관계를 정상 그룹으로 반환하지 않는다.

---

# 17. 영역과 블록 후보 분류

# 17.1 `reconstruction/region_classification.py`

## 목적

방향성 셸을 실제 암반 영역과 외부 영역으로 구분하여 블록 후보를 생성한다.

## 클래스: `RegionClassifier`

```python
class RegionClassifier:
    def __init__(self, backend: GeometryBackend) -> None:
        ...

    def classify(
        self,
        grouping: ShellGroupingResult,
        arrangement: FaceArrangement,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[CandidateBlockSystem]:
        ...
```

## 처리 순서

1. revision 일치 확인.
2. 원래 암반 외피의 내부·외부 기준 확인.
3. 각 셸의 유계 공간과 방향 조사.
4. 암반 내부에 속하는 영역 후보 선정.
5. 동일 경계를 반대 방향으로 사용한 외부 후보 구분.
6. 필요 시 외곽·공동 셸 연결.
7. 내부 연결 영역별 BlockCandidate 생성.
8. 최종 블록 외피 방향 통일.
9. 블록·셸 참조 검사.
10. 후보 시스템 반환.

## P0 분류 규칙

P0에서는 단일 셸로 표현되는 블록만 생성한다.

- 외부 공간을 블록으로 반환하지 않는다.
- 동일한 기하 경계의 반대 방향 셸을 두 개의 암블록으로 세지 않는다.
- 내부에 있는 다른 셸을 단순 삭제하여 P0에 맞추지 않는다.
- 복수 셸이 필요하면 미지원으로 종료한다.

## 후보 방향 통일

블록 외피의 법선은 암반에서 바깥쪽을 향하도록 한다.

방향을 바꿀 때는 다음을 모두 갱신한다.

- FaceUse.orientation.
- 면 경계의 방향성 사용.
- 셸의 방향성 체적 해석.

원본 FacePatch의 기하 기준 방향은 변경하지 않아도 된다.

## 중복 후보

동일한 후보로 의심되는 경우 다음을 조사한다.

- 같은 면 패치 사용.
- 셸의 기하적 경계 일치.
- 둘러싸는 체적 영역의 일치.

ID 또는 정렬된 면 번호가 같다는 조건만으로 모든 중복을 판단하지 않는다.

중복 후보가 발생한 이유를 진단한다. 단순 삭제만으로 검출 알고리즘의 결함을 숨기지 않는다.

## 출력

```python
OperationResult[CandidateBlockSystem]
```

이 결과는 아직 검증 전이다.

체적 중첩·누락·수밀성 검증을 통과하기 전에는 `ValidatedBlockSystem`으로 변환하지 않는다.

---

# 18. 공유 인터페이스 구성

# 18.1 `topology/interfaces.py`

## 목적

이미 구성된 면 패치의 양쪽에 어떤 블록 또는 외부 공간이 존재하는지 기록한다.

이 단계는 기하 생성 단계가 아니라 영역 귀속 단계다.

## 클래스: `InterfaceBuilder`

```python
class InterfaceBuilder:
    def build(
        self,
        system: CandidateBlockSystem,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[tuple[SharedInterface, ...]]:
        ...
```

## 처리 순서

1. 모든 블록의 셸과 FaceUse를 조사한다.
2. FaceId별 사용 블록과 방향을 집계한다.
3. 실제 작업 절단면에서 경계 역할과 원본 출처를 조회한다.
4. 양쪽 영역을 결정한다.
5. SharedInterface 생성.
6. 미배정·과다 사용·방향 충돌 검사.

## 정상적인 면 사용

### 내부 공유면

- 서로 다른 두 블록이 같은 FacePatch를 사용한다.
- 두 FaceUse의 방향은 반대다.
- 경계 역할에 `JOINT_INTERFACE`를 기록한다.

### 원래 외부 경계

- 암반 블록 한 개와 외부 공간이 면을 공유한다.
- 역할은 `ORIGINAL_EXTERIOR`다.

### 굴착 자유면

- 암반 블록 한 개와 굴착 공간이 면을 공유한다.
- 역할은 `EXCAVATION_FREE_FACE`다.
- 실제 굴착 기능 도입 전에는 생성하지 않는다.

## 오류 또는 별도 판정

다음 상황을 정상 공유면으로 처리하지 않는다.

- 두 블록이 같은 방향으로 면을 사용.
- 세 개 이상 블록이 동일한 면적 패치 전체를 사용.
- 한 면 일부만 공유되는데 하나의 전체 면으로 기록.
- 일반 절리 경계가 한쪽 블록만 갖고 외부 경계 출처도 없음.
- 같은 블록의 내부 절리를 두 블록 사이의 접촉면으로 기록.

## 기하 변경 금지

부분 공유가 발견되면 해당 면을 이 단계에서 임의 분할하지 않는다.

공통 면 분할이 불완전하다는 진단을 반환하고 면 배열 구성 단계부터 재실행한다.

---

# 19. 실행 중 검증의 공통 계약

## 19.1 검사 함수의 반환형

이후 모든 `check_*()` 함수는 다음을 반환한다.

```python
CheckResult
```

예상 가능한 미지원 검사는 다음처럼 반환한다.

```text
status = INDETERMINATE
method = 실제 시도한 방법 또는 미지원 설명
diagnostics = 미지원 원인
```

검사 함수를 호출하지 않았으면 보고서에서 `NOT_RUN`으로 기록한다.

## 19.2 필수 검사 ID

```text
input.source_model
geometry.incidence
geometry.self_intersections
topology.edge_reversals
topology.shell_closure
topology.vertex_neighborhoods
block.volumes
block.connectedness
block.shell_orientation
system.duplicate_blocks
system.interior_overlaps
system.coverage
system.volume_balance
system.interface_consistency
```

## 19.3 검사와 증명의 구분

`PASS`는 해당 검사 방법과 지원 범위 안에서 기준을 만족했다는 뜻이다.

검사 몇 개의 통과를 모든 가능한 입력에 대한 정확성 증명으로 표현하지 않는다.

무작위 점 검사나 시각적 확인은 보조 증거다. 전체 공간의 완전성 검사를 대체하지 않는다.

---

# 20. 입력 검사

# 20.1 `verification/input_checks.py`

## 함수

```python
def check_source_model(
    source: SourceModel,
    context: RunContext,
) -> CheckResult:
    ...
```

## P0 검사 항목

1. 입력 단위가 지원 목록에 존재.
2. 모든 좌표가 유한값.
3. 원본 ID 중복 없음.
4. 각 다각형에 최소 세 개의 서로 다른 정점 존재.
5. 연속 중복 정점 없음.
6. 외곽 루프 자기교차 없음.
7. 입력 면의 평면성.
8. 입력 암반 외피의 폐합.
9. 외피 방향의 일관성.
10. 암반 영역의 볼록성.
11. 입력 절리 다각형의 볼록성.
12. 미지원 면 구멍·해석적 타원판 여부.
13. 명확한 영면적·영체적 형상 여부.

## 원본 외피의 공유 정점

원본 경계면이 동일한 정점을 별도 배열에 저장할 수 있다.

P0에서는 다음을 허용한다.

- 좌표가 정확히 같은 원본 경계 정점을 같은 기하 위치로 확인.
- 동일한 원본 경계 연결 정보가 제공된 경우 해당 참조 사용.

공차 이내라는 이유만으로 열린 외피를 자동 폐합하지 않는다.

근접하지만 일치하지 않는 외피는 진단하고 정규화 정책으로 처리한다.

## 결과

- 유효한 P0 입력: PASS.
- 명백한 잘못된 입력: FAIL.
- 유효할 수 있지만 현재 프로파일 밖: INDETERMINATE와 미지원 진단.
- 수치적으로 판단 불가: INDETERMINATE.

---

# 21. 기하 검사

# 21.1 `verification/geometry_checks.py`

## 함수: `check_geometric_incidence`

```python
def check_geometric_incidence(
    system: CandidateBlockSystem,
    working: WorkingModel,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    ...
```

## 검사

- 정점이 관련 지지 평면에 부합하는가?
- 모서리가 참조 정점들을 연결하는가?
- 모서리가 관련 유한 면 안에 있는가?
- 면 패치가 원래 유한 절리 범위를 벗어나지 않는가?
- 공유 기하가 서로 모순되지 않는가?
- revision이 일치하는가?

위치 잔차를 기록한다.

잔차가 작다는 이유만으로 잘못된 위상 연결을 승인하지 않는다.

---

## 함수: `check_self_intersections`

```python
def check_self_intersections(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    ...
```

## 검사

블록별로 다음을 조사한다.

- 인접하지 않은 경계면의 잘못된 관통.
- 같은 면의 자기교차.
- 허용되지 않은 면적 중첩.
- 비다양체 자기접촉.

## 허용 접촉과의 구분

정상적으로 공유하는 다음 관계를 결함으로 세지 않는다.

- 동일한 모서리.
- 동일한 정점.
- 두 블록 사이의 공통 인터페이스.

단, 같은 블록 외피의 비인접 면이 예상하지 않은 선·점 접촉을 만들면 P0에서는 별도 진단한다.

검사할 수 없는 배치를 정상으로 간주하지 않는다.

---

# 22. 위상 검사

# 22.1 `verification/topology_checks.py`

## 함수: `check_edge_reversals`

```python
def check_edge_reversals(
    network: EdgeNetwork,
) -> CheckResult:
    ...
```

### 검사

각 모서리 e에 대해:

```text
reverse(e)가 존재한다.
reverse(e)의 시작점은 e의 끝점이다.
reverse(e)의 끝점은 e의 시작점이다.
reverse(reverse(e))는 e다.
e의 시작점과 끝점은 다르다.
```

---

## 함수: `check_shell_closure`

```python
def check_shell_closure(
    system: CandidateBlockSystem,
) -> CheckResult:
    ...
```

### 검사

각 셸 안에서 기본 모서리별 방향성 사용을 집계한다.

P0 다양체 셸은 각 기본 모서리를 정확히 두 번, 서로 반대 방향으로 사용해야 한다.

다음 두 조건을 모두 확인한다.

1. 방향성 사용 합이 상쇄됨.
2. 전체 사용 횟수가 정확히 두 번임.

네 번 사용되어 합계만 0이 된 경우를 정상으로 승인하지 않는다.

---

## 함수: `check_vertex_neighborhoods`

```python
def check_vertex_neighborhoods(
    system: CandidateBlockSystem,
) -> CheckResult:
    ...
```

### 공학적 의미

한 정점 주변의 면들이 정상적인 하나의 외피 조각으로 연결되는지 검사한다.

모서리 사용 횟수만 맞지만 정점에서 여러 표면이 비정상적으로 붙어 있는 경우를 검출한다.

### 구현 방향

각 셸의 정점마다 다음을 구성한다.

- 해당 정점에 닿는 면 사용.
- 면 사용 사이의 공유 모서리 연결.

P0의 정상적인 닫힌 외피에서는 정점 주위 연결이 하나의 순환 구조를 이뤄야 한다.

여러 순환이 한 정점에서만 붙거나 연결이 끊기면 실패 또는 미지원이다.

---

# 23. 블록별 검사

# 23.1 `verification/block_checks.py`

## 함수: `check_block_volumes`

```python
def check_block_volumes(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    ...
```

### 검사

- 체적이 유한한가?
- 블록 체적이 양수인가?
- 공동 셸을 지원하는 경우 차감이 올바른가?
- 체적 계산 방법이 해당 면 형상을 지원하는가?

`degenerate_volume_m3`보다 작은 양의 블록은 자동 삭제하지 않는다.

이 경우 실제 작은 블록과 수치적 불확실성을 구분하기 위한 진단을 남긴다.

설정한 측정 방법으로 양의 체적을 신뢰성 있게 확인하지 못하면 INDETERMINATE다.

---

## 함수: `check_block_connectedness`

```python
def check_block_connectedness(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    ...
```

### 검사 목표

하나의 BlockCandidate가 하나의 체적 내부 연결 영역에 해당하는지 확인한다.

면 연결 그래프의 연결성은 필요한 검사지만 체적 연결성 전체를 대체하지 않는다.

### P0 처리

단일 셸이 다음을 모두 만족하는 지원 범위에서 체적 연결성을 판정한다.

- 닫힌 경계.
- 정상적인 정점·모서리 주변 구조.
- 자기교차 부재.
- 유효한 내부·외부 분리.
- 내부 영역을 안정적으로 판정할 수 있음.

해당 전제나 판정 방법이 구현되지 않았으면 단순 면 그래프 연결만 확인하고 PASS를 반환하지 않는다.

---

## 함수: `check_shell_orientation`

```python
def check_shell_orientation(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    ...
```

### 검사

- 인접 면의 모서리 사용이 반대 방향인가?
- 외곽 셸의 법선이 블록 바깥쪽을 향하는가?
- 공동 셸을 지원하면 법선이 공동 쪽을 향하는가?
- 체적 부호와 방향 정의가 일치하는가?

체적 부호만 확인하고 자기교차 셸을 정상으로 승인하지 않는다.

---

# 24. 전체 시스템 검사

# 24.1 `verification/system_checks.py`

## 함수 시그니처

```python
def check_duplicate_blocks(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    ...


def check_interior_overlaps(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    ...


def check_coverage(
    system: CandidateBlockSystem,
    working: WorkingModel,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    ...


def check_volume_balance(
    system: CandidateBlockSystem,
    working: WorkingModel,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    ...


def check_interface_consistency(
    system: CandidateBlockSystem,
    interfaces: Sequence[SharedInterface],
    working: WorkingModel,
    context: RunContext,
) -> CheckResult:
    ...
```

## `check_duplicate_blocks()`

동일한 체적 영역을 두 번 반환했는지 검사한다.

일차 후보 검색에는 다음을 사용할 수 있다.

- 경계 상자.
- 체적.
- 공통 면 사용.
- 정규화된 경계 표현.

최종 중복 판정은 단순 해시나 체적 일치만으로 수행하지 않는다.

## `check_interior_overlaps()`

서로 다른 블록의 체적 내부가 겹치는지 검사한다.

다음은 체적 중첩으로 세지 않는다.

- 정상적인 공유면.
- 경계의 공유 모서리.
- 경계의 공유 정점.

면 접촉과 양의 체적 중첩을 구분하지 못하면 INDETERMINATE다.

## `check_coverage()`

입력 암반 내부에 어느 블록에도 속하지 않는 체적 영역이 남는지 검사한다.

또한 출력 블록이 원래 암반 영역 밖으로 나갔는지 검사한다.

총 체적 비교와 별개의 검사다.

## `check_volume_balance()`

입력 암반 체적과 블록 체적 합을 비교한다.

차이를 다음과 같이 평가한다.

```text
허용 차이 =
    절대 체적 비교 기준
    + 상대 체적 비교 기준 × 입력 암반 체적
```

이 식은 총량 비교용이다.

다음 성질을 대신 증명하지 않는다.

- 누락 없음.
- 중첩 없음.
- 블록 연결성.
- 실제 절리에 따른 최대 분할.

## `check_interface_consistency()`

다음을 검사한다.

- 모든 인터페이스의 FaceId가 존재.
- 참조 블록이 존재.
- 공유면 양쪽의 FaceUse 방향이 반대.
- 외부 경계 역할과 실제 사용 관계가 일치.
- 같은 면적 패치에 과도한 블록 귀속이 없음.
- 원본 절리·경계 출처가 유효.
- 인터페이스와 시스템 revision이 일관됨.

---

## 24.2 P0의 독립 분할 검사 방법

초기 소규모 사례에 대해서는 검출기의 셸 추적과 다른 방식의 기준 분할을 구성할 수 있다.

이 방법은 `system_checks.py`의 비공개 보조 코드로 구현한다.

별도의 공개 클래스나 운영 파일을 추가하지 않는다.

### 목적

Tian 기반 면·셸 추적과 독립적인 방식으로 다음을 비교한다.

- 실제 블록 개수.
- 체적 내부 중첩.
- 미배정 공간.
- 비분리 절리에 의한 연결 유지.

### 기본 아이디어

1. 유한 절리의 지지 평면으로 원래 볼록 암반을 작은 볼록 셀로 임시 분할한다.
2. 인접 셀 사이의 공통 면을 조사한다.
3. 그 면이 실제 유한 절리로 완전히 차단되지 않았다면 두 셀을 연결한다.
4. 연결된 셀 그룹을 실제 블록의 기준 영역으로 사용한다.

여기서 지지 평면의 무한 연장은 임시 검증 셀을 만들기 위한 것이다.

가상 연장으로 생긴 경계를 최종 블록 경계로 사용하지 않는다.

실제 유한 절리가 없는 부분에서는 반드시 셀 연결을 복원한다.

### 공통 면의 통과 가능성

공통 면에서 실제 절리가 덮지 않은 열린 면적이 있으면 양쪽 셀을 연결한다.

점이나 선만 남은 경우에는 체적 내부를 연결하는 열린 통로로 간주하지 않는다.

남은 통로가 실제 양의 폭을 갖는지 수치적으로 판단하지 못하면 INDETERMINATE다.

### 결과 비교

기준 셀 그룹과 후보 블록의 공간 대응을 비교한다.

단순히 두 결과의 블록 수만 비교하지 않는다.

각 기준 영역이 다음을 만족하는지 확인한다.

- 정확히 하나의 후보 블록에 대응.
- 후보 블록 밖으로 누락된 체적 없음.
- 여러 후보가 같은 내부 체적을 점유하지 않음.
- 하나의 후보가 서로 다른 기준 영역을 잘못 합치지 않음.

### 자원 제한

지지 평면 배열은 작은 셀 수가 빠르게 증가할 수 있다.

`VerificationProfile.maximum_reference_cells`를 초과하면 중단하고 INDETERMINATE를 반환한다.

한계 초과를 검증 통과로 처리하지 않는다.

### 구현 전제

이 방법에는 다음 기본 연산이 필요하다.

- 볼록 다면체의 평면 분할.
- 공통 면 구성.
- 실제 유한 절리의 면적 범위 비교.
- 후보 블록과 기준 셀의 공간 대응 검사.

이 연산을 올바르게 구현하지 못한 상태에서는 대체 샘플링만 수행하고 완전 검증으로 표시하지 않는다.

### P1 일반화 규약

- 공면 패치가 포함된 경우 기준 셀 분할은 **고유 지지 평면(Plane) 단위로 1회만 절단**하고, 인접 셀 공통 면의 개방/폐쇄 여부는 해당 평면 위 모든 공면 패치의 2D 합집합 커버리지로 판정한다.
- `maximum_reference_cells`(기본 `1000`) 초과 시 `CheckStatus.INDETERMINATE` (`RESOURCE_LIMIT`) 중단 원칙을 유지한다.
- `check_interior_overlaps`는 P1 볼록 블록 범위에서 3D 반공간 교집합 판정을 유지하고, 비볼록 후보는 `INDETERMINATE`로 차단한다.

---

# 25. 검증 서비스와 승인

# 25.1 `verification/service.py`

## 클래스: `VerificationService`

```python
class VerificationService:
    def __init__(self, backend: GeometryBackend) -> None:
        ...

    def verify(
        self,
        system: CandidateBlockSystem,
        interfaces: Sequence[SharedInterface],
        working: WorkingModel,
        profile: VerificationProfile,
        context: RunContext,
    ) -> VerificationReport:
        ...

    def approve(
        self,
        system: CandidateBlockSystem,
        interfaces: Sequence[SharedInterface],
        report: VerificationReport,
        context: RunContext,
    ) -> OperationResult[ValidatedBlockSystem]:
        ...
```

## `verify()` 처리

1. profile ID 확인.
2. revision 일치 확인.
3. 필수 검사 ID가 알려진 검사인지 확인.
4. 선행 검사의 유효성 확인.
5. 실행 가능한 검사 수행.
6. 선행 실패로 실행하지 못한 검사는 NOT_RUN으로 기록.
7. 전체 보고서 반환.

등록되지 않은 검사 ID는 설정 오류다.

## `approve()` 조건

다음 조건을 모두 만족해야 한다.

- 보고서와 후보의 revision 일치.
- 보고서의 profile ID가 요청과 일치.
- 모든 필수 검사가 존재.
- 모든 필수 검사가 PASS.
- 인터페이스와 후보가 같은 결과를 참조.
- 검사 후 형상이 변경되지 않음.

조건을 만족하지 않으면 `INCOMPLETE_VERIFICATION` 또는 해당 진단으로 실패한다.

## 보고서 참조

승인 전에 보고서를 산출물 저장소에 저장한다.

`ValidatedBlockSystem.verification_report_ref`에는 실제 저장된 보고서를 가리키는 참조를 기록한다.

존재하지 않는 임시 문자열을 보고서 참조로 사용하지 않는다.

## 승인 범위

승인은 해당 검증 프로파일에 한정된다.

예를 들어 구조 검사만 통과한 결과를 전체 공간 분할 검증 완료로 표시하지 않는다.

---

# 26. 복구 서비스

# 26.1 `repair/service.py`

## 클래스: `RepairProposal`

```python
@dataclass(frozen=True, slots=True)
class RepairProposal:
    proposal_id: str
    operation_code: str
    affected_object_refs: tuple[str, ...]
    source_ids: tuple[SourceId, ...]
    change_artifact_ref: str
    affected_stage_names: tuple[str, ...]
    maximum_displacement_m: float
    rationale: str
```

`change_artifact_ref`는 적용할 변경 내용을 담은 실제 산출물을 참조한다.

변경 내용을 해석할 수 없는 연산 코드는 적용하지 않는다.

## 클래스: `RepairService`

```python
class RepairService:
    def __init__(
        self,
        backend: GeometryBackend,
        normalization: NormalizationService,
    ) -> None:
        ...

    def propose(
        self,
        working: WorkingModel,
        diagnostics: Sequence[Diagnostic],
        policy: RepairPolicy,
        context: RunContext,
    ) -> OperationResult[tuple[RepairProposal, ...]]:
        ...

    def apply(
        self,
        proposal: RepairProposal,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[WorkingModel]:
        ...
```

## P0 동작

- 복구 비활성: 파이프라인에서 복구를 호출하지 않는다.
- 복구 활성이나 적용 연산 미구현: UNSUPPORTED.
- 허용 정책 밖의 연산: 실패와 정책 위반 진단.

복구가 없다는 이유로 원래 실패를 성공으로 바꾸지 않는다.

## 적용 조건

- 정책이 해당 연산을 허용.
- 이동량이 허용 범위 안.
- 입력 revision이 제안 생성 시점과 일치.
- 관련 원본 참조가 존재.
- 변경 내용이 완전하게 정의됨.

## 적용 결과

- 새 WorkingModel.
- 새 revision.
- 추가 ChangeRecord.

부분적으로 바뀐 교차망만 반환하지 않는다.

교차 관계에 영향을 주는 변경이면 교차 단계부터 다시 실행한다.

## 반복 제어

복구 서비스는 전체 파이프라인을 호출하지 않는다.

반복·재실행·종료는 `ReconstructionPipeline`이 관리한다.

다음 경우 중단한다.

- maximum_attempts 초과.
- 같은 실패 상태 반복.
- 허용 이동량 초과.
- 지원되지 않는 위상 변경 필요.
- 서로 다른 분할을 만드는 복구안 사이에서 선택 근거가 없음.

## P1 제한적 복구 규약 (`RepairPolicy.enabled=True`)

- 허용 연산 코드: `("RECOMPUTE_SHARED_VERTEX", "ALIGN_COPLANAR_BOUNDARY")` 2종 한정. 타 출처 실제 암교(`SV-G01`, `SV-G03`) 병합은 금지한다.
- 기본 반복 상한 `maximum_attempts = 2`, `maximum_displacement_m <= snap_limit_m`. 적용 시 새 `WorkingModel`(새 `model_revision`) 및 `ChangeRecord` 생성 후 교차 단계부터 전체 재실행·재검증(`SV-G04`)을 수행한다.
- 암교 폐쇄나 얇은 실제 블록 소멸 등 파괴적 보정안(`SV-G05`)은 자동 적용을 전면 거부(`FAILED`, `REPAIR_POLICY_VIOLATION`)하고 미적용 보정안의 진단 근거를 `repair_history.json`에 기록한다.

---

# 27. 원본 절리 사후 재배치

# 27.1 `fracture_embedding/service.py`

## 클래스: `FractureEmbeddingService`

```python
class FractureEmbeddingService:
    def __init__(
        self,
        backend: GeometryBackend,
        spatial_index: SpatialIndex,
    ) -> None:
        ...

    def embed(
        self,
        source: SourceModel,
        working: WorkingModel,
        validated: ValidatedBlockSystem,
        context: RunContext,
    ) -> OperationResult[FractureEmbeddingResult]:
        ...
```

## 전제

- 블록 시스템이 지정 프로파일로 승인됨.
- 원본 모델과 작업 모델의 대응이 존재.
- 원본 절리를 작업 기하 기준으로 재구성할 수 있음.
- model revision 일치.
- 백엔드가 필요한 클리핑을 지원.

## 처리 순서

1. 원본 절리 선택.
2. 단위 변환과 승인된 변경 기록 적용.
3. 관련 블록 후보 검색.
4. 블록별 절리 클리핑.
5. 면적 패치와 점·선 접촉 분리.
6. 면적 패치의 연결 부분 분리.
7. 내부·공유 경계·노출 관계 분류.
8. 원본 절리 ID 연결.
9. 결과 저장.

## 블록별 패치 분류

### INTERNAL

양쪽이 같은 블록의 암반 내부에 속하는 비분리 절리다.

### SHARED_INTERFACE

이미 구성된 두 블록의 공통 경계에 해당한다.

`interface_face_id`를 기록한다.

### EXPOSED

원래 외부 경계 또는 굴착 자유면과 일치하거나 그 노출 관계를 갖는 부분이다.

패치 안에서 관계가 달라지면 분할한다.

### LOWER_DIMENSIONAL_CONTACT

면적 없이 점 또는 선으로만 블록과 만난다.

면적 패치 목록에 억지로 넣지 않고 별도 산출물로 기록한다.

### UNCERTAIN

관계를 확정할 수 없는 부분이다.

정상 완료가 필요한 요청에서는 이를 무시하지 않는다.

## 금지

- 검출 중 제거한 조각의 복원.
- 원본 절리의 임의 연장.
- 한 절리 전체에 관통 여부 하나만 부여.
- 서로 다른 revision의 기하 혼합.
- 클리핑 미지원 상태에서 경계 상자 교차만으로 절리 패치 생성.

## P0 처리

일반 블록 클리핑이 미구현이면 해당 기능은 UNSUPPORTED다.

P0 블록 재구성 성공 여부와 절리 재배치 성공 여부는 구분한다.

별도의 `embed_fractures()` 호출이 실패했다고 이미 검증한 블록 형상이 자동으로 무효가 되는 것은 아니다.

다만 “내부 절리까지 완성된 결과”로 출력해서는 안 된다.

---

# 28. 굴착 서비스

# 28.1 `excavation/service.py`

## 클래스: `ExcavationService`

```python
class ExcavationService:
    def __init__(self, backend: GeometryBackend) -> None:
        ...

    def carve(
        self,
        validated: ValidatedBlockSystem,
        request: ExcavationRequest,
        context: RunContext,
    ) -> OperationResult[ExcavationCandidateResult]:
        ...
```

## P0 동작

P0에서는 항상 명시적인 UNSUPPORTED를 반환한다.

정상적인 빈 블록 시스템을 반환하여 “전부 굴착됨”으로 처리하지 않는다.

## 확장 구현 처리 순서

1. 굴착 공간 단위 확인.
2. 굴착 공간 폐합·방향·자기교차 검사.
3. 블록 시스템과 동일 좌표·단위 기준으로 변환.
4. 영향받는 블록 검색.
5. 블록에서 굴착 공간 제거.
6. 체적을 갖는 잔존 영역 구성.
7. 잔존 영역의 연결 성분 분리.
8. 새 블록 후보 구성.
9. 기존 면과 새 굴착면의 출처 기록.
10. 부모·자식 블록 계보 구성.
11. 후보 결과 반환.

## 계보

### unchanged

영역이 변하지 않음.

### modified

체적 일부가 제거되었으나 하나의 블록으로 남음.

### removed

잔존 체적 없음.

### split

하나의 부모가 여러 자식 블록으로 분리됨.

## 필수 후속 작업

굴착 결과는 아직 검증 전이다.

후속 흐름은 다음과 같다.

```text
굴착 후보
    ↓
공통 인터페이스 재구성
    ↓
독립 검증
    ↓
승인
    ↓
영향받는 원본 절리 재배치
```

기존 인접성 정보를 새 블록에 무조건 복사하지 않는다.

---

# 29. 통계 후처리

# 29.1 `postprocessing/statistics.py`

## 클래스: `BlockStatistics`

```python
@dataclass(frozen=True, slots=True)
class BlockStatistics:
    model_revision: str
    block_count: int
    volume_m3_by_block: Mapping[BlockId, float]
    total_volume_m3: float
    minimum_volume_m3: float | None
    maximum_volume_m3: float | None
    median_volume_m3: float | None
```

## 함수

```python
def summarize_blocks(
    validated: ValidatedBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> OperationResult[BlockStatistics]:
    ...
```

## 규칙

- 입력 시스템을 변경하지 않는다.
- 블록 병합·삭제를 수행하지 않는다.
- 체적 측정 실패를 0으로 대체하지 않는다.
- 빈 블록 시스템을 허용하는 상황에서는 최소·최대·중앙값을 None으로 둔다.
- 빈 시스템의 허용 여부는 상위 작업의 의미에 따라 판단한다.

형상 지표와 절리 통계의 추가 필드는 향후 문서 변경 후 도입한다.

---

# 30. 입출력 어댑터

# 30.1 `adapters/input/model_io.py`

## 인터페이스: `ModelReader`

```python
class ModelReader(Protocol):
    def read(
        self,
        path: Path,
    ) -> OperationResult[SourceModel]:
        ...
```

## 책임

외부 형식을 공통 원본 모델로 변환한다.

## 제한

- 기하 보정을 수행하지 않는다.
- 누락된 단위를 임의로 m로 가정하지 않는다.
- 잘못된 좌표를 0으로 대체하지 않는다.
- 파일 형식 해석 성공과 기하 유효성을 구분한다.

실제 입력 형식 구현은 별도 02·03 변경 후 추가한다.

초기 기능 테스트는 SourceModel을 직접 생성하여 실행할 수 있다.

---

# 30.2 `adapters/output/result_io.py`

## 클래스: `ExportManifest`

```python
@dataclass(frozen=True, slots=True)
class ExportManifest:
    format_name: str
    format_version: str
    model_revision: str
    file_refs: tuple[str, ...]
    limitations: tuple[str, ...]
```

## 인터페이스: `ResultWriter`

```python
class ResultWriter(Protocol):
    def write(
        self,
        validated: ValidatedBlockSystem,
        embedding: FractureEmbeddingResult | None,
        destination: Path,
    ) -> OperationResult[ExportManifest]:
        ...
```

## 인터페이스: `ResultReader`

```python
class ResultReader(Protocol):
    def read(
        self,
        source: Path,
    ) -> OperationResult[ValidatedBlockSystem]:
        ...
```

## 저장 결과의 승인 해석

파일에서 복원한 `ValidatedBlockSystem`은 저장 당시의 승인 기록을 갖는 결과다.

파일을 읽었다는 사실이 현재 코드로 재검증되었다는 뜻은 아니다.

다음을 보존한다.

- 검증 프로파일.
- 보고서 참조.
- 원래 코드·백엔드 정보.
- 모델 revision.
- 데이터 형식 버전.
- **P0 영속성 경계:** P0에서는 `ResultReader` 기반의 디스크 복원 및 재승인 절차를 구현하지 않으므로 `ValidatedBlockSystem` 데이터형에 실행 메타데이터 필드를 중복 추가하지 않는다. 코드·백엔드 버전, 스키마 버전(`artifact_schema_version`), 원본·작업 `model_revision`, 검증 보고서 참조는 실행 매니페스트(`manifest.json`)에서 통합 관리하며, Gate F(P4)에서 정식 `ResultReader`를 도입할 때 영속 메타데이터 래퍼 또는 필드 확장을 확정한다.

외부에서 수정된 결과나 출처를 확인할 수 없는 결과는 신뢰된 승인 결과로 자동 처리하지 않는다.

필요하면 후보로 복원한 뒤 재검증하는 확장 절차를 별도 명세한다.

## P0 구현 범위와 교환 형식 결정

* **P0 고정 범위 (`adapters/` 전체 공통):** P0에서는 `adapters/input/model_io.py`, `adapters/output/result_io.py`, `adapters/visualization/export.py`, `adapters/solvers/protocol.py`에 명시된 **Protocol 인터페이스와 데이터클래스(`ExportManifest`, `CompatibilityReport`)만 구현**한다.
* 구체적인 외부 파일 파서, 정식 모델 교환 형식 구현체, 시각화 내보내기 구현체, DEM/DDA 해석기 어댑터는 P0에 포함하지 않는다.
* P0의 입력 모델 생성은 Python 코드에서 `SourceModel`을 직접 구성하여 수행하며, 실행 결과·중간 산출물 저장은 `observability.artifacts.FileArtifactStore`의 `JSON + NPZ` 실행 산출물 규격(§31)으로 일원화한다.
* **정식 교환 형식(ResultWriter/ResultReader 구현체) 결정 시점:** Gate F(P4, 굴착 및 해석기 연동) 착수 직전에 대상 해석기 요구사항과 함께 별도 스키마 문서 및 02·03 개정으로 확정한다.

---

# 30.3 `adapters/visualization/export.py`

## 인터페이스: `VisualizationExporter`

```python
class VisualizationExporter(Protocol):
    def export(
        self,
        system: CandidateBlockSystem,
        destination: Path,
    ) -> OperationResult[ExportManifest]:
        ...
```

## 규칙

- 후보도 표시할 수 있지만 미검증임을 기록한다.
- 표시용 삼각분할은 원래 면 패치를 변경하지 않는다.
- 근사한 표시 기하를 계산 입력으로 되돌려 사용하지 않는다.
- 객체 ID와 원본 ID를 가능한 범위에서 보존한다.

---

# 30.4 `adapters/solvers/protocol.py`

## 클래스: `CompatibilityReport`

```python
@dataclass(frozen=True, slots=True)
class CompatibilityReport:
    compatible: bool
    diagnostics: tuple[Diagnostic, ...]
    required_transformations: tuple[str, ...]
    unsupported_features: tuple[str, ...]
```

## 인터페이스: `SolverAdapter`

```python
class SolverAdapter(Protocol):
    def inspect_compatibility(
        self,
        validated: ValidatedBlockSystem,
        embedding: FractureEmbeddingResult | None,
    ) -> CompatibilityReport:
        ...

    def export(
        self,
        validated: ValidatedBlockSystem,
        embedding: FractureEmbeddingResult | None,
        destination: Path,
    ) -> OperationResult[ExportManifest]:
        ...
```

## 규칙

- 내부 절리 미지원을 조용히 무시하지 않는다.
- 오목 블록 분해가 필요하면 변환 요구로 보고한다.
- 초기 인접성과 해석 중 동적 접촉을 구분한다.
- 형상을 변경하는 변환은 파생 모델로 취급하고 필요한 재검증을 수행한다.
- 구체적 DEM/DDA 프로그램 어댑터는 후속 문서 변경 후 추가한다.

---

# 31. 실행 산출물 저장

# 31.1 `observability/artifacts.py`

## 인터페이스: `ArtifactStore`

```python
class ArtifactStore(Protocol):
    def write_json(
        self,
        relative_path: str,
        payload: Mapping[str, object],
    ) -> str:
        ...

    def write_arrays(
        self,
        relative_path: str,
        arrays: Mapping[str, np.ndarray],
    ) -> str:
        ...

    def write_text(
        self,
        relative_path: str,
        text: str,
    ) -> str:
        ...
```

## 클래스: `FileArtifactStore`

```python
class FileArtifactStore:
    def __init__(self, root_directory: Path) -> None:
        ...
```

## 초기 저장 방식

- 작은 구조화 기록: JSON.
- 수치 배열: NPZ.
- 사람이 읽는 설명: UTF-8 텍스트 또는 Markdown.

이 저장 방식은 실행 기록용이다. 정식 모델 교환 형식과 동일시하지 않는다.

## 경로 규칙

- relative_path는 실행 루트 내부의 상대 경로.
- `..`로 실행 루트 밖에 쓰는 경로 금지.
- 가능하면 임시 파일 작성 후 원자적 교체.
- 반환 참조는 실제 생성된 산출물을 가리킴.
- 필수 산출물 쓰기 실패를 성공으로 숨기지 않음.

## JSON 규칙

- Enum은 명시적인 문자열 값으로 변환.
- 배열은 대규모 JSON 목록으로 무조건 변환하지 않음.
- NaN과 무한대를 정상 JSON 수치로 저장하지 않음.
- 객체를 임의 문자열로 바꾸는 기본 직렬화에 의존하지 않음.

## P0 실행 산출물 표준 규격 (`JSON + NPZ`)

P0의 `FileArtifactStore`는 실행 루트(`output_directory`) 내부에 다음 고정 규격으로 산출물을 기록한다.

* **표준 디렉터리 레이아웃:**
  * `manifest.json`: 최종 실행 매니페스트 (`write_run_manifest`).
  * `verification_report.json`: 검증 보고서 구조화 원본 (`write_verification_summary`).
  * `verification_summary.md`: 사람 판독용 검증 요약(선택적 보조 산출물).
  * `checkpoints/<stage_name>.json` 및 `checkpoints/<stage_name>.npz`: `RunConfig.save_checkpoints=True` 또는 단계 실패·중단 시 저장하는 중간 상태 및 수치 배열.
* **JSON 직렬화 강제 규칙:**
  * UTF-8 인코딩, `allow_nan=False`를 강제한다(`NaN`, `Infinity`, `-Infinity` 포함 시 즉시 예외 또는 저장 실패).
  * 모든 최상위 JSON 객체에 `artifact_schema_version: "p0.v1"` 필드를 포함한다.
  * `Enum`은 `.value` 문자열, `Path`는 실행 루트 기준 POSIX 상대 경로 문자열, `NewType` 식별자는 원시 문자열/정수로 명시 변환한다.
  * `numpy.ndarray`는 JSON에 직접 직렬화하지 않고 대응하는 `.npz` 파일로 저장한 뒤, JSON에는 해당 `.npz` 상대 경로와 배열 키 이름(`array_ref`)만 기록한다.
* **NPZ 배열 저장 규칙:**
  * `np.savez`를 사용하며(확장자 `.npz` 고정), 저장 대상 배열은 `float64` 또는 `int64` 등 명시적 수치 `dtype`만 허용한다(`dtype=object` 및 `pickle` 저장 금지).
* **경로·원자적 쓰기 규칙:**
  * `relative_path`는 절대 경로 및 `..` 세그먼트를 거부하고, 최종 resolve 경로가 `root_directory` 하위에 있는지 검증한다.
  * 같은 디렉터리 내 임시 파일에 기록 후 `os.replace()`로 원자적 교체하며, 기존 파일 덮어쓰기 정책은 호출자(`reconstruct`의 출력 디렉터리 비중복 원칙) 규칙을 따른다.

---

# 32. 실행 이벤트

# 32.1 `observability/events.py`

## 클래스: `StageEvent`

```python
@dataclass(frozen=True, slots=True)
class StageEvent:
    run_id: str
    stage_name: str
    event_type: str
    timestamp_utc: str
    model_revision: str | None
    object_counts: Mapping[str, int]
    duration_seconds: float | None
    diagnostic_codes: tuple[str, ...]
```

## event_type

```text
started
completed
stopped
failed
```

## 인터페이스: `EventSink`

```python
class EventSink(Protocol):
    def emit(self, event: StageEvent) -> None:
        ...
```

## 클래스: `LoggingEventSink`

표준 로깅 기능을 사용해 구조화된 이벤트를 기록한다.

전역 로깅 설정을 import 시점에 변경하지 않는다.

실행 시간이 0 또는 아직 측정되지 않은 경우를 구분한다.

---

# 33. 보고서 생성

# 33.1 `observability/reporting.py`

## 함수

```python
def write_run_manifest(
    result: ReconstructionRunResult,
    context: RunContext,
) -> str:
    ...


def write_verification_summary(
    report: VerificationReport,
    context: RunContext,
) -> str:
    ...
```

## 반환값

실제로 저장한 보고서의 산출물 참조 문자열.

## P0 기본 파일 경로

* `write_run_manifest()`는 실행 루트 기준 `"manifest.json"`에 저장하고 해당 상대 경로 참조를 반환한다.
* `write_verification_summary()`는 실행 루트 기준 `"verification_report.json"`에 구조화 보고서를 저장하고 해당 상대 경로 참조를 반환한다.

## 실행 보고서 항목

- run_id.
- 설정.
- 코드·백엔드 버전.
- 지원 기능.
- 모델 revision.
- 실행 단계.
- 최종 상태.
- 후보 및 승인 결과의 존재 여부.
- 진단 요약.
- 검증 보고서 참조.
- 복구 이력 참조.

## 검증 보고서 항목

각 검사별로 다음을 표시한다.

```text
검사 ID
수행 여부
상태
방법
진단
증거 참조
```

미실행과 판정 불확실을 통과로 표시하지 않는다.

## 순환 import 방지

타입 힌트를 위해 `application.results`가 필요하면 `TYPE_CHECKING`과 지연된 타입 표기를 사용할 수 있다.

실제 런타임 의존 관계를 숨기는 용도로 사용하지 않는다.

---

# 34. 표준 파이프라인

# 34.1 `application/pipeline.py`

## 클래스: `ReconstructionPipeline`

```python
class ReconstructionPipeline:
    def __init__(
        self,
        backend: GeometryBackend,
        spatial_index: SpatialIndex,
    ) -> None:
        ...

    def run(
        self,
        source: SourceModel,
        context: RunContext,
    ) -> ReconstructionRunResult:
        ...
```

## 생성자 책임

전달받은 백엔드와 공간 검색기를 사용하여 필요한 서비스를 구성한다.

서비스가 각자 다른 공차나 백엔드를 임의 생성하지 않도록 한다.

## 표준 처리 순서

```text
A. 설정 검사
B. 백엔드 기능 확인
C. 입력 검사
D. 작업 모델 준비
E. 유한 면 교차
F. 교차선분망 구성
G. 전역 정점 구성
H. 방향성 모서리망 구성
I. 면별 dead-end 정리
J. 면 패치 추적
K. 면 후보 정리
L. 셸 추적
M. 셸 그룹화
N. 영역·블록 후보 분류
O. 공유 인터페이스 구성
P. 독립 검증
Q. 승인
R. 보고서·결과 저장
```

## 호출 결과 확인

각 단계 직후 다음을 수행한다.

1. OperationResult.status 확인.
2. 실패면 정상 후속 단계 중단.
3. 진단과 부분 산출물 저장.
4. 허용된 복구 가능성 조사.
5. 복구하지 않으면 종료 결과 구성.

`value`가 존재한다는 이유로 실패 상태를 무시하지 않는다.

## 입력 검사 처리

`check_source_model()`이 다음 상태이면:

- PASS: 진행.
- FAIL: FAILED.
- INDETERMINATE: 진단에 따라 UNSUPPORTED 또는 UNCERTAIN.
- NOT_RUN: 내부 실행 오류로 처리.

## 재구성 성공 조건

기본 `reconstruct()`의 성공은 다음을 뜻한다.

- 블록 후보 생성.
- 인터페이스 구성.
- 요청 검증 프로파일 통과.
- 승인 결과 생성.
- 필수 보고서 저장.

후보 생성만 완료된 경우 전체 성공으로 반환하지 않는다.

## 절리 재배치

기본 `reconstruct()`는 블록 식별과 승인까지 수행한다.

절리 재배치는 별도의 `embed_fractures()` 호출로 수행한다.

이는 절리 재배치 기능의 미지원이 초기 블록 검출 개발을 불필요하게 막지 않도록 하기 위한 분리다.

상위 사용자 작업에서 두 기능을 순차 호출할 수 있다.

## 복구 재실행

P0에서는 교차나 위상에 영향을 주는 복구 후 D 단계부터 보수적으로 다시 실행해도 된다.

부분 재실행 최적화는 후속 기능이다.

변경 영향이 불명확한 상태에서 기존 교차·셸 결과를 재사용하지 않는다.

## 체크포인트

`save_checkpoints=True`이면 각 주요 단계에서 다음을 기록한다.

- 단계 이름.
- 입력 revision.
- 설정 참조.
- 객체 수.
- 산출물 참조.
- 진단.

초기 구현은 체크포인트 저장만 수행할 수 있다.

저장 기능이 있다는 이유로 자동 재개·캐시 재사용 기능까지 구현된 것으로 표시하지 않는다.

---

# 35. 공개 API

# 35.1 `api/public.py`

## 함수: `reconstruct`

```python
def reconstruct(
    source: SourceModel,
    config: RunConfig,
    *,
    output_directory: Path,
) -> ReconstructionRunResult:
    ...
```

### 처리

1. 실행 ID 생성.
2. 산출물 저장소 생성.
3. 이벤트 기록기 생성.
4. RunContext 생성.
5. 기하 백엔드 생성.
6. 공간 검색기 생성.
7. 파이프라인 실행.
8. 최종 실행 기록 저장.
9. 결과 반환.

### 제한

- 공개 API에 교차·블록 알고리즘을 직접 작성하지 않는다.
- 출력 경로를 암묵적으로 덮어쓰지 않는다.
- 백엔드 생성 실패를 Python 기본값으로 숨기지 않는다.

---

## 함수: `verify`

```python
def verify(
    candidate: CandidateBlockSystem,
    working: WorkingModel,
    config: RunConfig,
    *,
    output_directory: Path,
) -> OperationResult[VerificationReport]:
    ...
```

### 처리

1. 실행 문맥과 백엔드 준비.
2. 후보·작업 모델 revision 확인.
3. InterfaceBuilder 실행.
4. VerificationService.verify() 실행.
5. 보고서 저장.
6. 결과 반환.

### 반환 해석

이 함수의 OperationResult가 SUCCESS라는 것은 검증 절차를 정상 수행하고 보고서를 생성했다는 뜻이다.

모든 검사가 PASS라는 뜻은 아니다.

실제 합격 여부는 VerificationReport에서 확인한다.

검증기 자체를 실행하지 못했으면 실패 또는 미지원 상태다.

---

## 함수: `embed_fractures`

```python
def embed_fractures(
    source: SourceModel,
    working: WorkingModel,
    validated: ValidatedBlockSystem,
    config: RunConfig,
    *,
    output_directory: Path,
) -> OperationResult[FractureEmbeddingResult]:
    ...
```

### 처리

- 입력 관계 확인.
- 백엔드와 실행 문맥 준비.
- FractureEmbeddingService 호출.
- 결과와 제한사항 저장.

---

## 함수: `excavate`

```python
def excavate(
    validated: ValidatedBlockSystem,
    request: ExcavationRequest,
    config: RunConfig,
    *,
    output_directory: Path,
) -> OperationResult[ExcavationCandidateResult]:
    ...
```

### 반환

굴착 후 재검증 전 후보를 반환한다.

이 함수의 SUCCESS를 “굴착 결과 검증 완료”로 해석하지 않는다.

P0에서는 UNSUPPORTED다.

---

# 35.2 패키지 공개 항목

`rockblocks/__init__.py`는 다음만 기본 재노출한다.

```python
from rockblocks.api.public import (
    reconstruct,
    verify,
    embed_fractures,
    excavate,
)

from rockblocks.domain.source import SourceModel
from rockblocks.application.config import RunConfig
from rockblocks.application.results import ReconstructionRunResult
```

`__all__`도 위 이름에 맞춘다.

하위 패키지의 `__init__.py`는 모든 내부 모듈을 일괄 import하지 않는다.

---

# 36. 의존성 주입과 import 규칙

## 36.1 서비스 생성

서비스는 필요한 의존 객체를 생성자로 받는다.

예:

```python
service = SurfaceIntersectionService(
    backend=backend,
    spatial_index=spatial_index,
)
```

서비스 내부에서 설정을 읽어 새로운 백엔드를 임의 생성하지 않는다.

## 36.2 실행 문맥

RunContext는 실행 기록·취소·설정을 전달한다.

다음 객체를 숨겨서 보관하는 서비스 로케이터로 사용하지 않는다.

- 전역 정점 테이블.
- 현재 블록 후보.
- 임의의 기하 백엔드.
- 이전 revision의 결과.

## 36.3 순환 참조 방지

- domain은 서비스 import 금지.
- geometry는 reconstruction import 금지.
- 서비스는 pipeline import 금지.
- verification은 검출기의 비공개 builder import 금지.
- 보고용 타입 참조는 TYPE_CHECKING을 사용할 수 있음.

순환 import가 발생하면 먼저 책임 배치를 검토한다.

---

# 37. 취소·자원 제한·반복 종료

## 37.1 취소 확인 지점

최소한 다음 반복에서 취소를 확인한다.

- 면 쌍 처리.
- 선분 쌍 처리.
- 면 추적.
- 셸 추적.
- 블록 쌍 검사.
- 기준 셀 분할.
- 절리–블록 클리핑.

취소를 확인하면 CANCELLED를 반환한다.

## 37.2 추적 단계 한계

면·셸 추적은 다음을 모두 사용한다.

- 방문 상태 검사.
- 유한 객체 수에 기반한 논리적 종료 조건.
- maximum_trace_steps 보호 한계.

단순히 최대 횟수를 크게 설정하는 것으로 무한 반복 문제를 해결했다고 간주하지 않는다.

## 37.3 기준 셀 한계

독립 기준 분할은 `maximum_reference_cells`를 준수한다.

한계를 초과하면 해당 검사는 INDETERMINATE다.

## 37.4 복구 한계

maximum_attempts를 초과하면 복구를 중단한다.

이전과 같은 실패를 반복하면 횟수가 남아 있어도 중단할 수 있다.

---

# 38. 기능 테스트 연결

본 장은 구현 코드의 기능 테스트 대상을 정의한다.

구체적인 좌표·기대값·합격 기준은 04에서 작성한다.

| 파일 또는 기능 | 필수 기능 테스트 |
|---|---|
| OperationResult | 성공 무반환, 성공 값 반환, 실패, 잘못된 상태 |
| 배열 검사 | shape, 정수 변환, NaN, 무한대, 읽기 전용 |
| 좌표변환 | 점·벡터 차이, 왕복 변환, 회전 |
| 평면 교선 | z=0 적용 가능·불가능 사례 |
| 유한 면 교차 | 분리, 선분, 점 접촉, 평행 |
| VertexRegistry | 동일 사건 공유, 근접 별개 사건, 다중 교차 미지원 |
| EdgeNetworkBuilder | 순서, 역방향, 중간 교점 분할 |
| EdgeCleanupService | 말단 가지, 반복 제거, 면별 활성 상태 |
| FaceTracer | 삼각형, 사각형, 오목 루프, 열린 경계 |
| FaceCleanupService | 고립 면, 연쇄 제외, unresolved 상태 |
| EdgeCancellationBucket | 정상 상쇄, 같은 방향 중복, 역면 사용 |
| BlockTracer | 쐐기, 직육면체, 정체, 동률 |
| ShellGrouper | 단일 셸, 반대 방향, 내부 셸 미지원 |
| InterfaceBuilder | 두 블록 공유면, 외부면, 방향 충돌 |
| VerificationService | 검사 누락, 불확실, revision 불일치, 승인 |
| RepairService | 비활성, 허용 연산, 한계, 새 revision |
| 절리 재배치 | 원본 사용, 내부 패치, 공유면, 미지원 |
| 굴착 | P0 미지원, 잘못된 빈 성공 방지 |
| 산출물 저장 | 실제 파일, 잘못된 경로, 저장 실패 |
| 공개 API | 정상 연결, 단계 실패 전달, 후보와 승인 구분 |

---

# 39. 전체 시스템 Verification 연결

다음은 단일 함수의 동작보다 전체 시스템 성질을 평가한다.

- 수밀성.
- 블록 개수와 실제 공간 분할.
- 체적 보존.
- 미배정 공간.
- 블록 내부 중첩.
- 동일 블록 중복.
- 원본 절리 범위 보존.
- 실제 암교 연결성 보존.
- 입력 순서 변화.
- 절리 법선 반전.
- 다각형 정점 순서 반전.
- 전체 모델 평행이동.
- 전체 모델 회전.
- 공면·다중 교차.
- 미세 간극과 의도적 보정.
- 절리 재배치.
- 굴착 전후 계보.
- Python/C++ 의미 동등성.

좌표 또는 내부 ID가 완전히 같아야 한다는 요구와 동일한 체적 분할이어야 한다는 요구를 구분한다.

시스템 Verification이 실패하면 관련 기능 테스트가 모두 통과해도 전체 결과를 적합하다고 판단하지 않는다.

---

# 40. Python/C++ 연결 계약

## 40.1 초기 범위

PythonGeometryBackend로 먼저 구현한다.

C++ 도입은 실제 병목 측정 이후 수행한다.

## 40.2 이전 단위

가능한 이전 단위:

- 면 쌍 일괄 교차.
- 선분 일괄 교차.
- 포함 판정.
- 면·셸 측정.
- 클리핑.
- 지원 범위 안의 고체 불리언.

위상 추적 전체를 이전하려면 02와 본 문서를 별도로 수정한다.

## 40.3 동일 의미 요구

다음은 Python과 C++에서 일치해야 한다.

- 입력 단위.
- 경계 포함 규칙.
- 판정 불확실 처리.
- 공차 정책.
- 출력 관계의 의미.
- 기하 보정 허용 여부.
- 오류 분류.

비트 단위 좌표 일치를 일반적인 필수 조건으로 두지는 않는다.

그러나 작은 좌표 차이를 이유로 블록 연결성 차이를 허용하지 않는다.

## 40.4 메모리 계약

바인딩마다 다음을 문서화한다.

- 배열 shape.
- 자료형.
- 연속 메모리 요구.
- 복사 여부.
- 읽기·쓰기 권한.
- 메모리 소유자.
- 반환 배열 수명.

Python 입력을 C++에서 몰래 수정하지 않는다.

---

# 41. 구현 순서와 완료 기준

## 단계 1 — 데이터·실행 계약

구현:

- domain 전체의 자료형.
- 설정과 정책.
- OperationResult.
- 배열 검사.
- 좌표변환.
- 실행 기록 기본 기능.

완료:

- 미정의 타입 없음.
- 순환 import 없음.
- 원본 불변성.
- 성공·실패·빈 결과 구분.
- 점·벡터 변환 시험 통과.

## 단계 2 — 기하·교차

구현:

- Python 백엔드의 P0 연산.
- 공간 후보 검색.
- 면 교차.
- 교차선분망.
- 정점·모서리.

완료:

- 일반 교차 사례 통과.
- 평행·공면 분기 구분.
- 미지원 배치 명시.
- 교차선분의 실제 유한 범위 제한.

## 단계 3 — 면·셸·영역

구현:

- dead-end 정리.
- 면 추적.
- 면 정리.
- 셸 추적.
- 셸 그룹화.
- 영역 분류.
- 인터페이스.

완료:

- 최소 후보 사례 구성.
- 열린 경계 검출.
- 추적 종료.
- 방향 규칙 확인.
- 복수 셸 요구 시 명시적 미지원.

## 단계 4 — 검증·승인

구현:

- 블록별 검사.
- 시스템 검사.
- 소규모 독립 기준 분할.
- 검증 서비스.
- 승인.

완료:

- 검사 미구현 자동 통과 없음.
- 누락·중첩과 체적 합계 검사 구분.
- 요구 프로파일 통과 시에만 승인.
- 결함 주입 사례에서 검증기 실패 검출.

## 단계 5 — 공개 API

구현:

- 표준 파이프라인.
- 공개 API.
- 결과·보고서 저장.

완료:

- 기본 사례의 전체 실행.
- 단계 실패의 정확한 전달.
- 실패 후보와 승인 결과 구분.
- 실행 재현에 필요한 기록 저장.

## 단계 6 — 확장

- 정규화·복구.
- 공면·다중 교차.
- 구멍·복수 셸.
- 절리 사후 재배치.
- 굴착.
- 해석기 연결.
- 선택적 C++.

---

# 42. 코드 생성 에이전트의 작업 절차

코드 생성 에이전트는 파일마다 다음 순서를 따른다.

1. 02에서 파일 경로와 공개 심볼 확인.
2. 본 문서에서 상세 계약 확인.
3. 관련 도메인 타입 먼저 확인.
4. 필요한 import만 작성.
5. 자료형과 입력 검사를 구현.
6. 정상 경로 구현.
7. 미지원·불확실·실패 경로 구현.
8. 원본 변경 여부 확인.
9. 기능 테스트 작성.
10. 정적 검사와 테스트 실행.
11. 문서 계약과 구현 차이 보고.

다음 상황에서는 임의 구현하지 않고 질문 또는 설계 변경 요청을 남긴다.

- 필요한 공개 타입이 없음.
- 시그니처 사이에 모순이 있음.
- 미정의 기하 판정이 필요함.
- 결과를 검증할 방법이 없음.
- 지원 범위를 넘어서는 형상이 발견됨.
- 복구가 실제 체적 분할을 바꿀 수 있음.

---

# 43. 최종 일관성 점검표

- [ ] 02에 없는 운영 파일이 추가되지 않았다.
- [ ] 공개 심볼 이름이 02와 일치한다.
- [ ] 동일 자료형을 여러 파일에 중복 정의하지 않았다.
- [ ] 함수 시그니처가 본 문서와 일치한다.
- [ ] 모든 참조 타입이 정의되어 있다.
- [ ] 배열 shape와 단위가 명시되어 있다.
- [ ] 원본과 작업 기하가 분리되어 있다.
- [ ] 후보와 승인 결과가 구분되어 있다.
- [ ] model revision을 검사한다.
- [ ] 미지원과 빈 교차가 구분되어 있다.
- [ ] 점·벡터 변환이 분리되어 있다.
- [ ] dead-end 제거가 원본 삭제로 연결되지 않는다.
- [ ] 회전각 후보 규칙의 방향 시험이 존재한다.
- [ ] 구조적 동률과 수치적 동률이 각각 `UNSUPPORTED`/`UNCERTAIN`으로 구분된다.
- [ ] `UT-BLK-005a~d` 결정론 키와 Anchored Frontier Loop가 구현과 일치한다.
- [ ] `measure_shell`과 `ShellGrouper` 방향성 체적이 국소 원점 이동으로 계산된다.
- [ ] P0 좌표 상한 내 회전+평행이동 체적 합 시험이 통과한다.
- [ ] unmatched negative loop의 exterior-complement 조건이 명시적으로 검증된다.
- [ ] 단순 모서리 상쇄만으로 블록을 승인하지 않는다.
- [ ] 체적 보존만으로 전체 분할을 승인하지 않는다.
- [ ] 미실행·불확실 검사를 통과로 처리하지 않는다.
- [ ] 복구 후 재실행·재검증한다.
- [ ] 기능 테스트와 시스템 Verification을 구분한다.
- [ ] Python/C++ 의미 계약이 일관된다.
- [ ] 문서 설명은 한국어 문어체로 통일되어 있다.

---

# Reference

Tian, Z., Zheng, J., Guo, J., Hu, J., Wang, K., Han, J., & Nie, Y. (2026).
Universal conversion framework for characterizing rock mass structures:
From joint systems to block systems with adaptability to multiple joint model types.
Computers and Geotechnics, 190, 107746.

DOI: 10.1016/j.compgeo.2025.107746
