

### 총평: **핵심 구현·검증은 95% 이상 안정화되었으나, 테스트 코드·설정에 보완해야 할 결함 9건(중요 4건, 경미 5건)이 남아 있습니다.**

어제·오늘 보강으로 주요 검증기 결함(`UT-VER-001~009`, `UT-VER-006` 누락·중첩 동시 검출, 핀치 정점, 비중심 사면체 중첩, 체크포인트 JSON+NPZ, 공간 1:1 대응 검증 등)은 정상 작동하지만, **"테스트 자체의 무결성"** 기준으로 아래 항목들이 발견되었습니다.

---

### 1. 반드시 수정해야 할 테스트·설정 결함 (High / Medium — 4건)

1. **[High] 조건부 `if` 단언으로 실제 `FAILED`를 숨기는 거짓 통과(Vacuous Pass) — `UT-FAC-003`**
   - **위치**: [test_p0_reconstruction.py L1084-1108](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/tests/unit/test_p0_reconstruction.py#L1084-L1108) (`test_ut_fac_001_002_003_triangle_concave_and_early_vertex_revisit`)
   - **결함 내용**: 정점 `0` 하나만 공유하는 두 삼각형(8자형 배치)에 대해 `bt_res = FaceTracer(backend).trace(...)`를 호출한 뒤 다음과 같이 작성되어 있습니다.
     ```python
     if bt_res.is_success and bt_res.value is not None:
         assert all(len(f.outer_loop.edge_ids) == 3 for f in bt_res.value.faces)
     ```
   - **실제 런타임 확인 결과**: 외곽 음수 보완 루프(6개 모서리)가 정점 `0`을 두 번 거치면서 [face_tracing.py L481-490](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/reconstruction/face_tracing.py#L481-L490)의 2D 자기교차 판정에 걸려 **`bt_res.status == OperationStatus.FAILED` (`value=None`)**를 반환하고 있습니다. 즉 `if`문이 거짓이 되어 **단언문 0개로 조용히 통과**하고 있으며([04_Test_Verification.md §26.2](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/spec/04_Test_Verification.md#L2990-L3017) 위반), `UT-FAC-003`(시작 정점 조기 복귀 방지)이 실제로는 검증되지 않고 있습니다.

2. **[High] 명세 표준 명령(`python -m pytest`) 실행 시 즉시 `ModuleNotFoundError` 발생**
   - **위치**: [pyproject.toml L20-22](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/pyproject.toml#L20-L22)
   - **결함 내용**: `package-dir = {"" = "src"}` 구조인데 `pythonpath = ["."]`만 등록되어 있고 `"src"`가 누락되어 있습니다.
   - **실제 재현 결과**: `07_DFN_lib_new` 폴더에서 [04_Test_Verification.md §23](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/spec/04_Test_Verification.md#L2839-L2859)의 표준 명령 `python -m pytest`를 `PYTHONPATH` 수동 지정 없이 실행하면 `tests/conftest.py:7`에서 `ModuleNotFoundError: No module named 'rockblocks'`(exit code 4)로 즉시 중단됩니다. (`pythonpath = ["src", "."]`로 수정 필요)

3. **[Medium] 시스템 검증 프로파일(`P0_REQUIRED_CHECK_IDS`)에서 `input.source_model` 누락 (13개 vs 명세 14개)**
   - **위치**: [builders.py L21-35, L103-107](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/tests/fixtures/builders.py#L21-L35)
   - **결함 내용**: [03_DesignSpec.md §19.2](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/spec/03_DesignSpec.md#L2546-L2563)는 P0 필수 검사를 `input.source_model` 포함 **14개**로 정의하고, [pipeline.py L632-634](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/application/pipeline.py#L632-L634)도 이미 이를 전달하도록 구현되어 있습니다. 그러나 `builders.py`의 `P0_REQUIRED_CHECK_IDS`에 `"input.source_model"`이 빠져 **13개**만 설정되어 있어, 모든 시스템 검증(`SV-T00~T06`, `SV-I*`, `SV-R*`)의 승인 리포트에서 `input.source_model` 기록·검증이 생략되고 있습니다.

4. **[Medium] 공용 검증 헬퍼(`assertions.py`)의 소형 스케일 공차 고정 및 고정 자릿수 반올림(`np.round(..., 12)`) 결함**
   - **위치**: [assertions.py L133-135, L234](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/tests/fixtures/assertions.py#L133-L135), [test_p0_input_representation.py L56](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/tests/system_verification/invariance/test_p0_input_representation.py#L56)
   - **결함 ① (`max(length_scale, 1.0)`)**: `tol = 1e-9 * max(length_scale, 1.0) * 10.0` 때문에 `length_scale < 1.0`(예: `SV-R04`의 `scale=1e-3`)일 때 공차가 축소되지 않고 `1e-8 m`로 고정됩니다(`1e-3` 스케일 공차 `1e-13 m` 대비 10만 배 느슨해지며, 더 작은 스케일에서는 정상 내부점이 `_strictly_inside`에서 오탈락).
   - **결함 ② (`np.round(..., 12)`)**: `_convex_blocks`가 `vertex_id` 대신 `np.round(..., 12)` 좌표 반올림으로 중복 정점을 합쳐서, 대좌표(`9000 m`, float64 ULP ≈ `2e-12 m`)에서는 동일 정점이 반올림 경계에서 쪼개져 중심점을 왜곡할 수 있습니다. 또한 `_partition_signature`의 `np.round(volumes, 12) == ...` 비교는 [04_Test_Verification.md §26.3](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/spec/04_Test_Verification.md#L3018-L3043)(반올림 일치 대신 `allclose` 공차 비교) 위반입니다.

---

### 2. 경미한 테스트 미비점 (Low — 5건)

5. **`@pytest.mark.native` 마커 미부착**: [04_Test_Verification.md §23 L2855](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/spec/04_Test_Verification.md#L2855)의 `python -m pytest -m native` 실행 시, `NativeGeometryBackend` 테스트([test_p0_geometry_backend.py L104, L1356](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/tests/unit/test_p0_geometry_backend.py#L1356))에 `native` 마커가 없어 `0 collected`(exit code 5)가 됩니다.
6. **`UT-SPA-001` 전수 대조 축소 및 디버그 잔재**: [test_p0_geometry_backend.py L1348-1355](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/tests/unit/test_p0_geometry_backend.py#L1348-L1355)가 다수 유한 면의 `BoundingBoxIndex` 후보 쌍 vs $O(N^2)$ 전수 교차 쌍 무누락 대조 대신 축정렬 사각형 3개만 검사하며, [L1035](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/tests/unit/test_p0_geometry_backend.py#L1035)에 `... if False else ...` 죽은 분기가 남아 있습니다.
7. **재구성 테스트의 비공개 메서드 의존 및 `UT-BLK-004a`·`UT-FAC-001` 세부 누락**: [test_p0_reconstruction.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/tests/unit/test_p0_reconstruction.py#L666-L751)에서 각도 동률·양자화 테스트가 비공개 `_candidate_result`, `_face_use_key` 호출에 의존하며, `UT-BLK-004a`(내부 슬릿 끝단 자기반전 배제 후 정체) 케이스와 `UT-FAC-001`([L1041-1055](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/tests/unit/test_p0_reconstruction.py#L1041-L1055))의 사각형 동시 배치·양의 면적 방향 단언이 빠져 있습니다.
8. **`test_p0_verification.py`의 간이 `TempArtifactStore` 및 `check_block_volumes` 결함 테스트 부재**: [test_p0_verification.py L91-115](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/tests/unit/test_p0_verification.py#L91-L115)가 운영 `FileArtifactStore` 대신 `TempArtifactStore`를 써서 단위 테스트 리포트 JSON에서 `artifact_schema_version` 검증이 빠지며, 14개 검사 중 `block.volumes`(영체적/누락 셸 → `INDETERMINATE`/`FAIL`)에 대한 부정 테스트만 빠져 있습니다.
9. **`_assert_outward_shells`의 원점 기준 합산 판정**: [test_p0_input_representation.py L62-75](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/tests/system_verification/invariance/test_p0_input_representation.py#L62-L75)가 개별 면 외향성 확인이나 국소 기준점 이동 없이 원점 기준 부호 체적 총합 `> 0`만 확인합니다.

---

원하시면 위 **중요 4건(또는 경미 5건 포함 전체 9건)**까지 깔끔하게 수정·검증하고 로그에 반영해 P0를 완전히 마감해 드릴까요?