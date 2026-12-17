# 05. Solver Integration Specification (`rockblocks-json-npz`, `p4.v1`)

- **대상 독자**: `rockblocks`가 추출한 3D 암반 블록 모델(`result_bundle`)을 읽어 해석하는 외부 DEM / DDA / FEM / 블록 안정성 솔버 개발자
- **교환 포맷**: `rockblocks-json-npz` (현재 버전: `p4.v1`)
- **생성 CLI 옵션**: `--export-result-bundle` (출력 위치: `<output_dir>/result_bundle/`)
  ```bash
  python -m rockblocks.cli <input.json> --output <out_dir> --occt --export-result-bundle
  ```

---

## 1. 번들 파일 구성 (`result_bundle/`)

| 파일명 | 형식 | 역할 |
|---|---|---|
| `manifest.json` | JSON | 포맷 버전, 검증 프로파일, 파일 목록(`file_refs`), SHA-256 체크섬 |
| `model.json` | JSON | 전체 위상·기하(`candidate`), 블록 간 경계/접촉(`interfaces`), 검증 메타(`verification`) |
| `geometry.npz` | NumPy NPZ | 고속 C++/NumPy 로딩용 CSR(offset) 기반 연속 배열 (`float64` / `int64`) |
| `lineage.json` | JSON | 굴착 전 블록 ID → 굴착 후 블록 ID 계보(`unchanged`, `modified`, `split`, `removed`) |

> **권장 로딩 순서**: `manifest.json`에서 `format_name == "rockblocks-json-npz"` 및 `sha256` 검증 후, Python/C++ 솔버 목적에 따라 `model.json` 단독 또는 `geometry.npz` + `model.json["interfaces"]`를 로드한다.

---

## 2. `model.json` 스키마 규약

최상위 키:
- `format_name`: `"rockblocks-json-npz"`
- `format_version`: `"p4.v1"`
- `model_revision`: 예) `"working-v1"`
- `candidate`: 3D 블록 위상·기하 객체
- `interfaces`: 면(`face_id`)별 양측 블록 및 경계 역할 목록
- `verification`: `{"report_ref": "...", "profile_id": "paper-p4"}`

### 2.1 `candidate` 내부 구조
1. **`vertices`**: `[{"vertex_id": int, "xyz": [x, y, z], "incident_surface_ids": [int, ...], ...}]`
   - 단위: 미터(`m`), 직교 오른손 좌표계.
2. **`edges`**: `[{"edge_id": int, "start_vertex_id": int, "end_vertex_id": int, "reverse_edge_id": int, "incident_surface_ids": [int, ...]}]`
   - 유향 모서리(`start_vertex_id` → `end_vertex_id`).
3. **`faces`**: `[{"face_id": int, "support_surface_ids": [int, ...], "outer_loop_edge_ids": [int, ...], "inner_loops": [[int, ...], ...], "source": {"source_ids": [str, ...], "parent_object_refs": [str, ...]}}]`
   - `outer_loop_edge_ids`: 닫힌 외곽 경계 루프. 순서대로 각 `eid`의 `edges[eid].start_vertex_id`를 모으면 3D 다각형 꼭짓점 열이 된다.
   - `inner_loops`: 면 내부 구멍(cavity/터널 관통 구멍 등) 루프 목록.
4. **`shells`**: `[{"shell_id": int, "face_uses": [{"face_use_id": int, "face_id": int, "orientation": 1 | -1}, ...]}]`
   - **`orientation` 규약**:
     - `+1`: `faces[face_id]`의 `outer_loop_edge_ids` 진행 방향(오른손 법칙 법선) 그대로 사용.
     - `-1`: `outer_loop_edge_ids`의 **역순**(법선 반전)으로 사용.
5. **`blocks`**: `[{"block_id": int, "outer_shell_id": int, "cavity_shell_ids": [int, ...]}]`
   - `outer_shell_id`: 블록의 외피 셸(양의 체적).
   - `cavity_shell_ids`: 블록 내부에 공동(빈 공간)이 있는 경우 내피 셸 ID 목록(음의 체적). 블록 순체적 = `V(outer_shell) + sum(V(cavity_shell))`.

### 2.2 `interfaces` 스키마 (솔버 접촉·경계 조건 핵심)
각 항목:
```json
{
  "face_id": 0,
  "side_a": {"block_id": 0, "exterior_region_ref": null},
  "side_b": {"block_id": null, "exterior_region_ref": "exterior"},
  "boundary_roles": ["original_exterior"],
  "source_ids": ["box_X_MIN"]
}
```
솔버는 `boundary_roles` 값에 따라 아래와 같이 경계조건/접촉요소를 생성한다:

| `boundary_roles` 값 | 양측(`side_a`, `side_b`) 의미 | 솔버 매핑 |
|---|---|---|
| `"joint_interface"` | `side_a.block_id != null` 이고 `side_b.block_id != null` | **블록-블록 초기 접촉면 / 절리 요소** (`source_ids`로 절리 세트·마찰각·점착력 등 물성 매핑) |
| `"excavation_free_face"` | 한쪽 블록 ID, 반대쪽 `"exterior_region_ref": "exterior"` | **굴착 자유면** (무응력 경계, 낙반/키블록 판정 대상 자유면) |
| `"original_exterior"` | 한쪽 블록 ID, 반대쪽 `"exterior_region_ref": "exterior"` | **원암 도메인 외곽 경계** (변위 구속 / 원지중 응력 경계조건 대상) |

---

## 3. `geometry.npz` 배열 규약 (고속 C++/NumPy 로딩용)

CSR(`offsets`, 길이 `N+1`) 방식으로 가변 길이 루프·셸을 1차원 연속 `int64` 배열에 패킹한다.

| 키 | Shape | Dtype | 설명 |
|---|---|---|---|
| `vertex_ids` | `(V,)` | `int64` | 정점 ID |
| `vertex_xyz` | `(V, 3)` | `float64` | 3D 좌표 `[x, y, z]` (`m`) |
| `edge_ids` | `(E,)` | `int64` | 유향 모서리 ID |
| `edge_start_vertex_ids` | `(E,)` | `int64` | 시작 정점 ID |
| `edge_end_vertex_ids` | `(E,)` | `int64` | 끝 정점 ID |
| `edge_reverse_ids` | `(E,)` | `int64` | 반대 유향 모서리 ID |
| `face_ids` | `(F,)` | `int64` | 면 ID |
| `outer_loop_edge_ids` | `(L_total,)` | `int64` | 모든 면의 외곽 루프 모서리 ID 연속 배열 |
| `outer_loop_offsets` | `(F + 1,)` | `int64` | `i`번째 면의 루프 구간: `outer_loop_edge_ids[offsets[i] : offsets[i+1]]` |
| `shell_ids` | `(S,)` | `int64` | 셸 ID |
| `shell_face_use_face_ids` | `(U_total,)` | `int64` | 모든 셸의 `face_id` 연속 배열 |
| `shell_face_use_orientations` | `(U_total,)` | `int64` | 각 `face_use`의 방향 (`+1` 또는 `-1`) |
| `shell_face_use_offsets` | `(S + 1,)` | `int64` | `s`번째 셸의 면 구간: `shell_face_use_*[offsets[s] : offsets[s+1]]` |
| `block_ids` | `(B,)` | `int64` | 블록 ID |

> **참고**: `faces[i]`에 `inner_loops`(구멍)가 존재하는 경우(`cavity`/터널 관통 면)에는 `model.json`의 `candidate.faces[i].inner_loops`를 함께 참조한다.

---

## 4. `lineage.json` 스키마 (단계별 굴착 해석 연동용)

```json
{
  "entries": [
    {"parent_block_ids": [0], "child_block_ids": [0], "change_type": "unchanged"},
    {"parent_block_ids": [12], "child_block_ids": [], "change_type": "removed"},
    {"parent_block_ids": [45], "child_block_ids": [41, 42], "change_type": "split"}
  ]
}
```
- `change_type` 열거값: `"unchanged"` | `"modified"` | `"split"` | `"removed"`
- 순차 굴착 해석 시, 이전 스텝의 응력/변위/접촉 상태를 다음 스텝 블록으로 매핑할 때 `parent_block_ids → child_block_ids`를 사용한다.

---

## 5. 솔버 연동 체크리스트
1. `manifest.json`의 `format_name == "rockblocks-json-npz"` 및 SHA-256 확인.
2. `blocks` + `shells` + `faces`로 각 블록의 닫힌 다면체 B-Rep(및 체적·무게중심·관성텐서) 구성 (`orientation == -1`일 때 루프 반전).
3. `interfaces`에서 `boundary_roles`를 기준으로:
   - `"joint_interface"` → 블록 쌍 초기 접촉/절리 요소 생성 (`source_ids`로 물성 매핑).
   - `"excavation_free_face"` → 자유면 경계 설정.
   - `"original_exterior"` → 외곽 경계조건 설정.
4. 단계 굴착 시 `lineage.json`으로 상태 변수 계승.
