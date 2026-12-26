# 05. Solver Integration & I/O Specification (`rockblocks-json-npz`, `p4.v1`)

- **대상 독자**: `rockblocks`가 생성·검증한 3D 암반 블록 시스템을 연동해 해석하는 블록 거동 프로그램(DEM / DDA / FEM / 블록 안정성·동적 거동 솔버) 개발자
- **교환 포맷**: `rockblocks-json-npz` / 스키마 버전 **`p4.v1`** (pipeline phase 4, version 1)
- **정본 구현 파일**:
  - 입력 어댑터: [model_io.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/adapters/input/model_io.py)
  - 번들 I/O 어댑터: [result_io.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/adapters/output/result_io.py)
  - 솔버 어댑터 프로토콜: [protocol.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/adapters/solvers/protocol.py)
  - 열거형/도메인 계약: [enums.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/domain/enums.py), [blocks.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/domain/blocks.py), [topology.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/domain/topology.py), [embedding.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/domain/embedding.py), [excavation.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/domain/excavation.py)
  - 공개 API / CLI: [public.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/api/public.py), [cli.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/cli.py)
  - 지표 / 시각화 출력: [metrics.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/adapters/output/metrics.py), [export.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/adapters/visualization/export.py)
  - 실측 번들 예시: `out/tundemo_204_brep/result_bundle/`
  - 입력 JSON 예시: [example_hdcloudjnt_tundemo_204.json](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/examples/example_hdcloudjnt_tundemo_204.json)

---

## 1. 연동 개요 및 실행 인터페이스

### 1.1 전체 데이터 흐름
```text
[입력 모델 JSON / CSV]
        │  JsonModelReader / CsvJointReader / FileModelReader
        ▼
[rockblocks 엔진: BRep(기본) 또는 BSP&Merge(검증 오라클)]
  └─ 독립 14-check 4-Pillar 검증 게이트 (SUCCESS / FAIL / UNCERTAIN / UNSUPPORTED)
  └─ (선택) 비분리 절리 재임베딩 (embedding.json)
  └─ (선택) OCCT 3D 굴착 Boolean 차집합 + 계보 추적 (lineage.json)
        │  BundleResultWriter (--export-result-bundle)
        ▼
[<output_dir>/result_bundle/]   ← rockblocks-json-npz (p4.v1)
  ├─ manifest.json   (필수: 버전·SHA-256 체크섬·검증 메타)
  ├─ model.json      (필수: 전체 B-Rep 위상·interfaces·inner_loops·역할)
  ├─ geometry.npz    (필수: float64/int64 CSR 연속 배열, allow_pickle=False)
  ├─ embedding.json  (선택: 비관통·내부 절리 패치)
  └─ lineage.json    (선택: 굴착 전→후 블록 계보)
        │  BundleResultReader 또는 외부 C++/Rust/Python 로더
        ▼
[블록 거동 해석 프로그램 (DEM / DDA / 블록 안정성 솔버)]
```

### 1.2 CLI 실행 (`rockblocks-paper` / `python -m rockblocks.cli`)
```bash
python -m rockblocks.cli <input.json|input.csv> -o <out_dir> \
  [--config <run_config.json>] \
  [--extraction-mode brep|infinite-merge] \
  [--occt] \
  [--build-order joints_then_tunnel|tunnel_then_joints] \
  [--embed-fractures | --no-embed-fractures] \
  [--export-result-bundle] \
  [--fast-verify] \
  [--infinite-joints] \
  [--qt-viewer [--qt-run-app]]
```
- **주의**: `<out_dir>` 및 `<out_dir>/result_bundle/`은 **미리 존재하지 않는 새 디렉터리**여야 함(덮어쓰기 방지).
- 성공 시 `stdout`으로 JSON 요약(`status`, `stage_durations_s`, `metrics_json`, `metrics_csv`, `vtk_manifest`, `qt_viewer_started`) 출력, 종료 코드 `0`. 실패 시 `stderr`로 진단 JSON 출력, 종료 코드 `1`.

### 1.3 Python Public API (`import rockblocks`)
| 함수 / 클래스 | 역할 |
|---|---|
| `JsonModelReader().read(path)` / `.read_bundle(path)` | JSON 입력 읽기 (`SourceModel` 또는 굴착 요청 포함 `ModelInputBundle`) |
| `CsvJointReader(base_source_model=..., length_unit=..., exterior=...).read(path)` | CSV 절리 테이블 읽기 |
| `FileModelReader(...).read(path)` / `.read_bundle(path)` | 확장자(`.json`/`.csv`) 자동 분기 |
| `reconstruct(source, config, *, output_directory, extraction_mode="brep")` | 블록 추출 + 검증 (`"brep"` \| `"infinite-merge"`) |
| `verify(candidate, working, config, *, output_directory)` | 독립 검증 게이트 단독 실행 |
| `embed_fractures(source, working, validated, config, *, output_directory)` | 비분리 내부 절리 재임베딩 |
| `excavate_and_validate(validated, request, config, working=None, *, output_directory, source=None, embed_fractures_after=False)` | 단일 단계 굴착 + 재검증 + 계보 |
| `excavate_sequence(validated, requests, config, working=None, *, output_directory, source=None, embed_fractures_after=False)` | 다단계 순차 굴착 |
| `export_result_bundle(validated, embedding=None, destination=None, *, lineage=None, output_directory=None)` | `result_bundle/` 원자적(atomic) 저장 |
| `BundleResultReader().read_bundle(source)` | 무결성 검증 후 `ImportedResultBundle(validated, embedding, lineage, manifest)` 반환 |
| `import_result_bundle(source)` | `ValidatedBlockSystem`만 반환 (임베딩/리니지 불필요 시) |
| `run_paper_experiment(...)` | 입력→추출→굴착→지표→VTK→번들 통합 파이프라인 |

### 1.4 외부 솔버 어댑터 프로토콜 (`SolverAdapter`)
직접 Python 어댑터를 붙일 경우 [protocol.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/adapters/solvers/protocol.py)의 두 메서드를 구현합니다:
- `inspect_compatibility(validated: ValidatedBlockSystem, embedding: FractureEmbeddingResult | None) -> CompatibilityReport`
  - 반환 필드: `compatible: bool`, `diagnostics: tuple[Diagnostic, ...]`, `required_transformations: tuple[str, ...]`, `unsupported_features: tuple[str, ...]`
- `export(validated, embedding, destination: Path) -> OperationResult[ExportManifest]`

---

## 2. 입력 인터페이스 규격 (`model_io.py`)

### 2.1 공통 규칙
- **허용 길이 단위**: `"m"`, `"mm"`, `"cm"` (`length_unit`, `unit`, `units.length`, `geometry.length_unit`에서 탐색; 충돌 시 오류). DLO 형식(`domain` + `tunnel` + `known_joints`/`jointsets`)이고 단위 미기재 시 `"m"` 기본값.
- **좌표계**: 오른손 직교 좌표계 `(X, Y, Z)`. 모든 수치 필드는 유한 실수(`NaN`/`Inf` 금지).
- **ID 중복/충돌 금지**: 절리 `source_id` 간 중복 및 경계면 `source_id`와 충돌 불가.

### 2.2 JSON 입력 주요 구조
- **도메인(외곽 암반)** — 다음 중 하나:
  - `box` / `box3d` / `domain` (또는 `geometry.domain`): `min_xyz`+`max_xyz`, 또는 `x_min`/`y_min`/`z_min` + `x_length`/`y_length`/`z_length` (또는 `x_max`/`y_max`/`z_max`).
  - `boundary_faces` / `exterior_faces` / `exterior` / `solid`: 각 면 객체에 `source_id`(선택), `points_xyz`(최소 3점), `normal_xyz`(선택 힌트).
- **절리 목록**: `joints` / `fractures` / `known_joints` / `manual_joints` (최상위 또는 `geometry.*`).
  - 식별자: `source_id` \| `joint_id` \| `id` \| `name` (없으면 `J0000` 자동 부여).
  - 중심점: `center` \| `center_xyz` \| (`center_x`, `center_y`, `center_z`) \| (`x`, `y`, `z`).
  - 방향(법선) — 아래 중 하나:
    - `normal` / `normal_xyz` (`[nx, ny, nz]`) 또는 개별 `nx`, `ny`, `nz`.
    - `dip_deg` (`0 ≤ dip ≤ 90`), `dip_direction_deg` (별칭 `dip`, `dip_direction`):
      ```text
      n = (-sin(dd) * sin(dip),  -cos(dd) * sin(dip),  cos(dip))   (단위 법선화)
      ```
  - 형상(`shape`, 생략 시 키로 자동 추론):
    - `circle` / `disc` / `disk`: `radius`(`radius_m`), `segments`(`n_sides`, 기본 `32`, `≥ 3`) → 다각형 이산화
    - `ellipse` / `elliptical`: `semi_major`(`a`), `semi_minor`(`b`), `segments`(기본 `32`, `≥ 3`) → 다각형 이산화
    - `rectangle` / `rect`: `width`(`width_m`), `height`(`height_m`)
    - `polygon` / `poly`: `outer_loop_uv`(`points_uv`, ≥ 3점) 또는 `points_xyz`(`vertices_xyz`)
  - 선택 물성 연결 키: `property_ref` (`str | None`)
- **굴착 단계(선택)**: `excavation_sequence` / `excavation_stages` / `excavations` / `stages` / `tunnel` (최상위 또는 `geometry.*`).
  - `stage_id`(없으면 `stage_001` 자동), `length`(`length_m`/`tunnel_length_m`), `axis`(`"x"|"y"|"z"` 또는 `[vx, vy, vz]`, 기본 `"z"`), `axis_angle_deg`(기본 `0.0`), `center`(`center_x/y/z`), `origin_shift_xyz`(선택).
  - 단면: `tunnel_polygon_xz_m`(또는 `polygon_2d_m`, `profile_xz_m`) **또는** 원형 근사(`radius`, `n_sides`).
- **빌드 순서(`build_order`)**: `"joints_then_tunnel"` 또는 `"tunnel_then_joints"`.

### 2.3 CSV 절리 테이블 입력 (`CsvJointReader`)
- 평면 테이블(`csv.DictReader`)로 각 행을 `_joint_from_payload` 규칙대로 파싱.
- 도메인 제공 방식: `base_source_model` 인자, `exterior` 인자, 또는 CSV 컬럼에 `x_min, y_min, z_min, x_length, y_length, z_length` 포함.
- 단위 컬럼(`length_unit` / `unit`)이 없고 `(center_x, center_y, center_z, dip_deg, dip_direction_deg, radius)`가 모두 있으면 `"m"`로 가정.

---

## 3. 출력 번들 규격 (`result_bundle/`, `rockblocks-json-npz`, `p4.v1`)

> **보안·무결성 원칙**: 모든 JSON은 `allow_nan=False`, UTF-8, 임시 파일 작성 후 원자적 교체(`atomic replace`). `geometry.npz`는 **반드시 `allow_pickle=False`** 로 읽으며 숫자형(`i`/`u`/`f`) dtype만 허용.

### 3.1 파일 구성

| 파일 | 필수 여부 | 역할 |
|---|---|---|
| `manifest.json` | 필수 | 포맷·버전·검증 프로파일·`file_refs`·`sha256` 체크섬·`optional_sections`·`limitations` |
| `model.json` | 필수 | 전체 B-Rep 위상(`candidate`), 블록 간/경계 인터페이스(`interfaces`), `inner_loops`, 검증 메타 |
| `geometry.npz` | 필수 | 고속 로딩용 CSR 연속 숫자 배열 (`float64` / `int64`, 14개 키) |
| `embedding.json` | 선택 | 비분리·내부 절리 패치(`EmbeddedFracturePatch`) 및 저차원 접촉 참조 |
| `lineage.json` | 선택 | 굴착 전 → 굴착 후 블록 ID 계보(`unchanged`/`modified`/`split`/`removed`) |

### 3.2 `manifest.json` 스키마 (실측 `tundemo_204` 기준)
```json
{
  "format_name": "rockblocks-json-npz",
  "format_version": "p4.v1",
  "model_revision": "working-v1",
  "verification_profile_id": "paper-p4",
  "verification_report_ref": "verification_report.json",
  "file_refs": ["model.json", "geometry.npz", "lineage.json"],
  "sha256": {
    "model.json": "<64-hex>",
    "geometry.npz": "<64-hex>",
    "lineage.json": "<64-hex>"
  },
  "optional_sections": ["lineage"],
  "limitations": [
    "Restored validated systems preserve stored approval metadata",
    "Reading a bundle is not equivalent to rerunning verification"
  ]
}
```
> **중요**: 번들을 읽는 행위 자체는 14-check 검증을 재실행하는 것과 같지 않습니다(`manifest["limitations"]`). 솔버 측은 최소한 `format_name`, `format_version`, `sha256`, `model_revision` 일치를 확인해야 합니다.

### 3.3 `model.json` 스키마

최상위 키: `format_name`, `format_version`, `model_revision`, `candidate`, `interfaces`, `verification` (`report_ref`, `profile_id`).

#### `candidate` 내부 구조
| 키 | 원소 구조 |
|---|---|
| `model_revision` | `str` (`manifest.model_revision`과 동일해야 함) |
| `vertex_table_model_revision`, `edge_network_model_revision`, `face_arrangement_model_revision` | `str` |
| `vertices` | `{"vertex_id": int, "xyz": [float, float, float], "incident_surface_ids": [int, ...], "incident_trace_ids": [int, ...], "geometry_ref": str \| null}` |
| `edges` | `{"edge_id": int, "start_vertex_id": int, "end_vertex_id": int, "reverse_edge_id": int, "incident_surface_ids": [int, ...]}` (`start != end`, `edge_id != reverse_edge_id`) |
| `trace_edges` | `{"trace_id": int, "edge_ids": [int, ...]}` (교선 트레이스별 모서리 매핑, 빈 배열 가능) |
| `faces` | `{"face_id": int, "support_surface_ids": [int, ...], "outer_loop_edge_ids": [int, ...], "inner_loops": [[int, ...], ...], "source": {"source_ids": [str, ...], "parent_object_refs": [str, ...]}}` |
| `shells` | `{"shell_id": int, "face_uses": [{"face_use_id": int, "face_id": int, "orientation": 1 \| -1}, ...]}` |
| `blocks` | `{"block_id": int, "outer_shell_id": int, "cavity_shell_ids": [int, ...]}` |

#### ★ 필수 기하 규약: 면 꼭짓점 추출 및 셸 법선 방향
[block_checks.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/verification/block_checks.py#L42-L58)와 **동일한 규칙**을 따라야 법선 반전 버그가 없습니다:
```python
ordered_edge_ids = face["outer_loop_edge_ids"]
if orientation == -1:
    ordered_edge_ids = list(reversed(ordered_edge_ids))
poly_vids = [
    edge_by_id[eid]["start_vertex_id"] if orientation == 1
    else edge_by_id[eid]["end_vertex_id"]
    for eid in ordered_edge_ids
]
```
- **`outer_shell_id` (외피 셸)**: 오른손 법칙 기준 **바깥쪽 법선**, 부호 있는 체적 **`V_outer > 0`**.
- **`cavity_shell_ids` (내부 공동 셸)**: **공동 내부(바위 바깥쪽)를 향하는 법선**, 부호 있는 체적 **`V_cavity < 0`**.
- **블록 순체적**: `V_net = V(outer_shell) + sum(V(cavity_shell)) > 0`.
- **구멍이 있는 면 (`inner_loops`)**: 터널 관통면/공동 접촉면 등 내부 루프는 `outer_loop`와 반대 감김으로 삼각분할/적분 처리.

#### `interfaces` 스키마 (초기 접촉·경계 조건 매핑 핵심)
```json
{
  "face_id": 0,
  "side_a": {"block_id": 0, "exterior_region_ref": null},
  "side_b": {"block_id": null, "exterior_region_ref": "exterior"},
  "boundary_roles": ["original_exterior"],
  "source_ids": ["box_X_MIN"]
}
```
- `RegionSide` 불변식: `block_id`와 `exterior_region_ref` 중 **정확히 하나만** non-null.
- `boundary_roles`: 정렬된 `str` 배열(일반적으로 1개, 구조상 다중 역할 가능).

| `boundary_roles` 값 | 양측 의미 | 솔버 매핑 |
|---|---|---|
| `"joint_interface"` | `side_a.block_id != null` ∧ `side_b.block_id != null` | **초기 블록–블록 접촉면 / 절리 요소** (`source_ids`로 절리 물성 매핑) |
| `"excavation_free_face"` | 한쪽 블록 ID, 반대쪽 `"exterior_region_ref": "exterior"` | **굴착 자유면** (무응력 경계, 키블록/낙반 판정 대상) |
| `"original_exterior"` | 한쪽 블록 ID, 반대쪽 `"exterior_region_ref": "exterior"` | **원암 도메인 외곽 경계** (변위 구속 / 원지중 응력 경계) |

### 3.4 `geometry.npz` 배열 규약 (CSR 연속 배열, 14개 키)

> **주의**:
> - `outer_loop_offsets`·`shell_face_use_offsets`는 **`face_ids` / `shell_ids` 배열 내 인덱스**를 기준으로 함(ID가 0부터 연속이라는 가정 금지 — 반드시 ID→인덱스 룩업 맵 사용).
> - **`inner_loops`(면 내부 구멍)는 `geometry.npz`에 포함되지 않음** → 구멍이 있는 면이 존재하면 반드시 `model.json["candidate"]["faces"][i]["inner_loops"]`를 함께 읽어야 함.

| 키 | Shape | Dtype | 설명 |
|---|---|---|---|
| `vertex_xyz` | `(V, 3)` | `float64` | 3D 정점 좌표 `[x, y, z]` (`m`) |
| `vertex_ids` | `(V,)` | `int64` | 정점 ID |
| `edge_ids` | `(E,)` | `int64` | 유향 모서리 ID |
| `edge_start_vertex_ids` | `(E,)` | `int64` | 모서리 시작 정점 ID |
| `edge_end_vertex_ids` | `(E,)` | `int64` | 모서리 끝 정점 ID |
| `edge_reverse_ids` | `(E,)` | `int64` | 반대 방향 모서리 ID |
| `face_ids` | `(F,)` | `int64` | 면 ID |
| `outer_loop_edge_ids` | `(L_total,)` | `int64` | 전 면의 외곽 루프 모서리 ID 연결 배열 |
| `outer_loop_offsets` | `(F + 1,)` | `int64` | `i`번째 면: `[offsets[i] : offsets[i+1]]` |
| `shell_ids` | `(S,)` | `int64` | 셸 ID |
| `shell_face_use_face_ids` | `(U_total,)` | `int64` | 전 셸의 `face_id` 연결 배열 |
| `shell_face_use_orientations` | `(U_total,)` | `int64` | 각 `face_use` 방향 (`+1` 또는 `-1`) |
| `shell_face_use_offsets` | `(S + 1,)` | `int64` | `s`번째 셸: `[offsets[s] : offsets[s+1]]` |
| `block_ids` | `(B,)` | `int64` | 블록 ID |

### 3.5 `embedding.json` 스키마 (선택, 비분리/내부 절리 패치)
```json
{
  "model_revision": "working-v1",
  "patches": [
    {
      "patch_ref": "patch_0001",
      "block_id": 12,
      "source_joint_id": "J0003",
      "role": "internal",
      "interface_face_id": null,
      "region": {
        "type": "polygon",
        "origin_xyz": [x, y, z],
        "basis_xyz": [[ux, vx, nx], [uy, vy, ny], [uz, vz, nz]],
        "outer_loop_uv": [[u0, v0], [u1, v1], ...],
        "hole_loops_uv": [],
        "geometry_ref": null
      }
    }
  ],
  "lower_dimensional_contact_refs": []
}
```
- `region.type == "ellipse"`일 때는 `outer_loop_uv`/`hole_loops_uv` 대신 `semi_major_m`, `semi_minor_m` 사용.
- `basis_xyz`는 `3×3` 열벡터 `[u, v, n]` 기준 직교 행렬 (`p_3d = origin_xyz + basis_xyz[:, :2] @ uv`).
- `role` 열거값 (`FracturePatchRole`):
  - `"internal"`: 블록 내부에 완전히/부분적으로 포함된 비분리 절리 (암교 파괴/수리전도도 모델링용)
  - `"shared_interface"`: 기존 블록 간 공유면(`interface_face_id` 참조)과 일치
  - `"exposed"`: 자유면/외곽면에 노출된 패치
  - `"lower_dimensional_contact"`: 선/점 등 저차원 접촉 참조
  - `"uncertain"`: 판별 불확실

### 3.6 `lineage.json` 스키마 (선택, 단계별 굴착 계보)
```json
{
  "entries": [
    {"parent_block_ids": [0], "child_block_ids": [0], "change_type": "unchanged"},
    {"parent_block_ids": [12], "child_block_ids": [], "change_type": "removed"},
    {"parent_block_ids": [45], "child_block_ids": [41, 42], "change_type": "split"},
    {"parent_block_ids": [7], "child_block_ids": [7], "change_type": "modified"}
  ]
}
```
- `change_type` 허용 값: `"unchanged"` | `"modified"` | `"split"` | `"removed"`.
- 다단계 굴착 해석 시 이전 스텝의 응력·속도·변위·손상 상태 변수를 다음 스텝 블록으로 보간/계승할 때 `parent_block_ids → child_block_ids` 사용.

---

## 4. 부수 출력물 및 상태·오류 코드

### 4.1 부수 출력물 (파이프라인 실행 시 자동 생성)
- **`paper_metrics/metrics.json` & `metrics.csv`**: `block_count`, `block_volume_statistics`(`minimum_m3`, `maximum_m3`, `mean_m3`, `total_m3`), `rock_volume_conservation`(`original_rock_volume_m3`, `delta_m3`, `relative`), `cavity_or_concave_block_count`, `boundary_roles`(`face_count`, `area_m2`), `fracture_reembedding_area_balance`(`source_area_m2`, `patch_area_m2_by_role`, `patch_area_total_m2`, `preservation_rate`), `lineage_distribution`, `verification_gate_pass`, `stage_durations_s`, `metric_limitations`.
- **`vtk/visualization.vtm`** (+ 레이어별 `.vtp`): ParaView/PyVista 시각화용 삼각화 메쉬 (`VisualizationMeshBundle`). **주의**: 해석용 정본 기하는 VTK가 아니라 `result_bundle/` (`model.json` + `geometry.npz`)을 사용해야 함.

### 4.2 주요 열거형 및 `BundleResultReader` 오류 코드
- `OperationStatus`: `"success"` | `"unsupported"` | `"uncertain"` | `"failed"` | `"cancelled"` | `"resource_limit"`
- `CheckStatus`: `"pass"` | `"fail"` | `"indeterminate"` | `"not_run"`
- `Severity`: `"info"` | `"warning"` | `"error"`
- `BundleResultReader` 진단 코드:
  - `FORMAT_MISMATCH`: `format_name != "rockblocks-json-npz"` 또는 `format_version != "p4.v1"`
  - `CHECKSUM_MISMATCH`: `sha256` 불일치 (파일 손상/변조)
  - `REVISION_MISMATCH`: `manifest.model_revision != model.model_revision`
  - `FAILED`: 필수 파일/키/배열 누락, 지원하지 않는 dtype, JSON 파싱 실패 등

---

## 5. 참조 로더 예제 (Python, 외부 솔버 독립 구현용)

```python
import hashlib, json
from pathlib import Path
import numpy as np

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def load_rockblocks_bundle(bundle_dir: Path) -> dict:
    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["format_name"] == "rockblocks-json-npz"
    assert manifest["format_version"] == "p4.v1"

    # 1. SHA-256 무결성 검증
    for rel in manifest["file_refs"]:
        assert sha256_file(bundle_dir / rel) == manifest["sha256"][rel], f"Checksum mismatch: {rel}"

    # 2. 토폴로지/인터페이스 및 연속 배열 로드 (pickle 금지)
    model = json.loads((bundle_dir / "model.json").read_text(encoding="utf-8"))
    assert model["model_revision"] == manifest["model_revision"]
    with np.load(bundle_dir / "geometry.npz", allow_pickle=False) as z:
        geom = {k: z[k].copy() for k in z.files}

    # 3. ID -> 인덱스 맵 (비연속 ID 대비)
    v_xyz = {int(vid): geom["vertex_xyz"][i] for i, vid in enumerate(geom["vertex_ids"])}
    e_map = {
        int(eid): (int(geom["edge_start_vertex_ids"][i]), int(geom["edge_end_vertex_ids"][i]))
        for i, eid in enumerate(geom["edge_ids"])
    }
    faces = {int(f["face_id"]): f for f in model["candidate"]["faces"]}
    shells = {int(s["shell_id"]): s for s in model["candidate"]["shells"]}

    def face_outer_polygon(face_id: int, orientation: int) -> np.ndarray:
        eids = faces[face_id]["outer_loop_edge_ids"]
        if orientation == -1:
            eids = list(reversed(eids))
        vids = [e_map[e][0] if orientation == 1 else e_map[e][1] for e in eids]
        return np.vstack([v_xyz[v] for v in vids])  # (N, 3) float64

    # 4. 인터페이스 분류 (O(1) 접촉/경계 초기화)
    contacts, free_faces, exteriors = [], [], []
    for itf in model["interfaces"]:
        roles = set(itf["boundary_roles"])
        if "joint_interface" in roles:
            contacts.append((itf["face_id"], itf["side_a"]["block_id"], itf["side_b"]["block_id"], itf["source_ids"]))
        if "excavation_free_face" in roles:
            blk = itf["side_a"]["block_id"] if itf["side_a"]["block_id"] is not None else itf["side_b"]["block_id"]
            free_faces.append((itf["face_id"], blk, itf["source_ids"]))
        if "original_exterior" in roles:
            blk = itf["side_a"]["block_id"] if itf["side_a"]["block_id"] is not None else itf["side_b"]["block_id"]
            exteriors.append((itf["face_id"], blk, itf["source_ids"]))

    # 5. 선택 파일 로드
    embedding = None
    if "embedding" in manifest.get("optional_sections", ()):
        embedding = json.loads((bundle_dir / "embedding.json").read_text(encoding="utf-8"))
    lineage = None
    if "lineage" in manifest.get("optional_sections", ()):
        lineage = json.loads((bundle_dir / "lineage.json").read_text(encoding="utf-8"))

    return dict(
        manifest=manifest, model=model, geom=geom,
        v_xyz=v_xyz, e_map=e_map, faces=faces, shells=shells,
        face_outer_polygon=face_outer_polygon,
        contacts=contacts, free_faces=free_faces, exteriors=exteriors,
        embedding=embedding, lineage=lineage,
    )
```

---

## 6. 실측 번들 예시 (`out/tundemo_204_brep/result_bundle/`)
- **크기**: `model.json` `3.6 MB`, `geometry.npz` `411 KB`, `lineage.json` `79 KB`, `manifest.json` `765 B`
- **엔티티 수**: `vertices=1,247`, `edges=5,968`, `trace_edges=0`, `faces=2,294`, `shells=557`, `blocks=557`, `lineage entries=567` (굴착 전 567 → 굴착 후 557)
- **검증 메타**: `verification_profile_id="paper-p4"`, `model_revision="working-v1"`
- **참조 로더 실측 대조값** (5절 코드 실행 결과): `SHA-256 OK`, `neg_blocks=0`, `V_total=6,539.2006 m³`, `joint_interface=1,444`, `excavation_free_face=417`, `original_exterior=433`, `inner_loop_faces=0` (`1,444 + 417 + 433 = 2,294`)

---

## 7. 솔버 연동 체크리스트
1. `manifest.json`의 `format_name == "rockblocks-json-npz"`, `format_version == "p4.v1"`, 전 파일 `sha256`, `model_revision` 일치 확인.
2. `geometry.npz` 로딩 시 `allow_pickle=False` 강제 및 숫자형 dtype 확인; ID→인덱스 룩업 테이블 생성.
3. 각 블록(`outer_shell_id` / `cavity_shell_ids`) 구성 시 **`orientation == -1` 루프 반전 + `end_vertex_id` 규칙** 적용 → `V_outer > 0`, `V_cavity < 0` 재확인.
4. `faces[i]["inner_loops"]`가 비어 있지 않은 경우 `model.json` 기준으로 내부 구멍 처리.
5. `interfaces`의 `boundary_roles`로 초기 블록 접촉(`joint_interface`), 굴착 자유면(`excavation_free_face`), 도메인 외곽(`original_exterior`)을 직접 매핑 (`source_ids`로 절리 물성 연결).
6. `embedding.json` 존재 시 비분리 절리 패치를 `block_id`·`role`·`basis_xyz` 기준으로 블록 속성/수리·파괴 모델에 반영.
7. 단계 굴착 시 `lineage.json`의 `parent_block_ids → child_block_ids` 및 `change_type`으로 상태 변수 계승.
