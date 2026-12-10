# P4-03 코드 리뷰 및 독립 테스트 감사 보고서 (최종 PASS)

- 작성일: 2026-12-10
- 대상 단계: **P4-03** 굴착 후 재구성·독립 검증·절리 재배치 (`SV-X05` & 다단계 순차 굴착)
- 최종 판정: **PASS (P4-03 4/4 통과, 전체 242 passed)**

---

## 1. 최종 검증 결과

1. **P4-03 독립 테스트 스위트**
   - 명령: `/opt/homebrew/Caskroom/miniforge/base/envs/dlo-cq/bin/python -m pytest tests/system_verification/excavation/test_p4_03_pipeline.py -vv`
   - 결과: **4 passed in 3.07s**
   - 통과 항목:
     - `test_sv_x05_excavation_removes_joint_interface_separates_free_faces_and_embeds_internal_fracture`: **PASS**
     - `test_p4_03_partial_interface_resplit_when_top_half_excavated`: **PASS**
     - `test_p4_03_sequential_tunnel_excavation_with_directory_isolation_and_embedding`: **PASS**
     - `test_p4_03_disabled_excavation_capability_remains_unsupported`: **PASS**

2. **전체 회귀 및 컴파일 검증**
   - 명령: `/opt/homebrew/Caskroom/miniforge/base/envs/dlo-cq/bin/python -m pytest -q && /opt/homebrew/Caskroom/miniforge/base/envs/dlo-cq/bin/python -m compileall -q src tests`
   - 결과: **242 passed in 70.86s (0:01:10)**, `compileall` 정상 종료 (exit code 0)

---

## 2. Gemini 직접 해결 내역 (잔여 결함 조치)

1. **`src/rockblocks/excavation/carving.py`**
   - **`append_chunk` 공유 면 방향 부호 보정**: 기존 `FaceId` 재사용 시 저장된 대표 법선(`face_normal_by_geometry_key[face_key]`)과 현재 면 법선(`cleaned_normal`)의 내적 부호로 `FaceUse.orientation`(`+1` / `-1`)을 결정하도록 수정.
   - **`_shell_chunk` 방향 복원**: `face_use.orientation < 0` 인 경우 점 순서를 역전하여 각 셸 청크가 항상 외향 법선을 갖도록 보정.
   - **`_through_tunnel_y_residual` 및 `hole_profile` 적용 조건 제한**: 터널 단면 `hole_xz`가 블록 `(x, z)` 경계 내부에 엄격히 포함될 때만 관통 홀/캐비티 분기를 사용하도록 제한(경계를 걸치는 터널은 일반 차집합 분기로 전달).
   - **`_subtract_convex_solid_from_chunk` 추가 및 `_convex_difference` 연동**: 블록 경계면(`face_normal` 유지)에서 볼록 굴착체를 2D 차집합하고, 굴착체 면을 역방향 법선으로 블록 단면과 교차하여 `EXCAVATION_FREE_FACE`를 생성함으로써 비볼록 다단계 순차 굴착(`advance_1` → `advance_2`)을 단일 연결 블록으로 정확히 처리.
   - **`SurfaceId` 충돌 방지**: `_build_candidate_system`에 `initial_surface_id` 인자를 도입하고 `carve_candidate_system`에서 기존 `support_surface_ids` 최대값 이후(`max(1000, next_surface_id)`)부터 새 `SurfaceId`를 할당해 순차 굴착 시 working surface provenance 불일치 해소.
2. **`src/rockblocks/api/public.py`**
   - **`_promote_working_model`의 stale `FaceId` 역할 상속 제거**: `carve()`가 `FaceId`를 0부터 재번호 매긴 후 이전 `old_interface_by_face.get(face.face_id)`를 조회하던 문제를 제거.
