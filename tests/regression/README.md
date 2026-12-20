# 회귀 시험 대장 (Regression Ledger)

`spec/04_Test_Verification.md` §19.2 형식에 따라 발견·수정된 회귀 결함을 기록합니다.

---

## REG-001 — `SV-M01` `allow_multi_pair=True` + `multi_surface_edges=False` 역방향 후보 혼입

- **회귀 ID**: `REG-001`
- **발견 버전**: 커밋 `4d524f3` (2026-12-17 이후 2026-12-20 전체 테스트 스위트 실행 시 검출)
- **원인**: `nonmanifold_contacts=True`(→ `allow_multi_pair=True`)이면서 `multi_surface_edges=False`인 조합에서, `BlockTracer.trace_shells`가 `source_face_use`를 후보 필터링 *이후*에 계산하여 `(source_face_use.face_id, -source_face_use.orientation)`(`angle == 0`)가 primary 후보 목록에 혼입되었고 `UNSUPPORTED_COPLANAR_OVERLAP`으로 중단됨.
- **최소 입력**: 단위 정육면체(`[0, 1]^3`) 내부 사면체 공동(`SV-M01`), `multiple_shells=True, nonmanifold_contacts=True, multi_surface_edges=False`.
- **재현 명령**: `python -m pytest -v tests/regression/test_reg_001_sv_m01_allow_multi_pair_reverse_candidate.py`
- **기대 결과**: `OperationStatus.SUCCESS`, 블록 2개(공동 포함 외곽 블록 `47/48 m³` + 내부 사면체 `1/48 m³`), 총 체적 `1.0 m³`, `VerificationService` 전 항목 `PASS`.
- **수정 위치**: `src/rockblocks/reconstruction/block_tracing.py` (`BlockTracer.trace_shells` — 2026-12-20 작업 트리 반영).
- **관련 RQ**: RQ1 (수밀성), RQ3 (암교·내부 절리 보존)
- **관련 Test/Verification ID**: `SV-M01`, `SV-E01`~`SV-E03`, `test_p2_multiple_shells.py`, `test_p3_02_clipping.py`

---

## REG-002 — `tundemo_204` `k=23` `float64` `+1e-16` 오차로 인한 `0°`/`2π` 핀치 역접힘 및 분할면 소실

- **회귀 ID**: `REG-002`
- **발견 버전**: `tundemo_204` `k=23` 이분 탐색 중 발견 (커밋 `6596b7e`, 2026-12-18 수정)
- **원인**: 핀치 모서리 쌍 매칭(`_split_pinched_shell_uses`)에서 동일 면의 앞/뒷면(`pos.face_id == neg.face_id`) 이면각이 `atan2` 부동소수점 오차 `+1e-16`으로 `angle > 0.0` 조건을 통과하여 최소 각도로 오매칭되었고, 후속 슬릿 제거 과정에서 실제 블록 분할면이 소실됨(`352` → `351`블록).
- **최소 입력**: `tundemo_204` 상위 `k=23` 절리 집합 (`scripts/bisect_k_tundemo204.py`).
- **재현 명령**: `python scripts/bisect_k_tundemo204.py` (실모델 이분 탐색) / `python -m pytest -v tests/unit/test_p0_reconstruction.py`
- **기대 결과**: 동일 면 앞/뒷면 배제 및 `angle_tolerance` 기반 `0°`/`2π` 필터링으로 `k=23` (`352`블록) 및 전체 `k=26` (`567`블록)에서 M1 vs M2 완전 일치.
- **수정 위치**: `src/rockblocks/reconstruction/block_tracing.py` (`_split_pinched_shell_uses`, 커밋 `6596b7e`).
- **관련 RQ**: RQ1 (수밀성), RQ2 (결정론적 유일성)
- **관련 Test/Verification ID**: `SV-D01`, `SV-D02`, `M1 vs M2` 교차 검증

---

## REG-003 — `tundemo_204` 2D 외곽 여집합(Exterior Complement) 꼭짓점 핀치 자기교차 오판

- **회귀 ID**: `REG-003`
- **발견 버전**: `tundemo_204` 유한절리 B-Rep 재구성 중 발견 (커밋 `4d524f3`, 2026-12-17 수정)
- **원인**: 2D 평면 교선망에서 두 유효 다각형 면이 꼭짓점 하나를 공유할 때 외곽 여집합 루프(`signed_area < 0`)가 해당 꼭짓점을 두 번 방문하는데, 끝점 공유(`dist == 0.0`)까지 선분 자기교차로 판정하여 정상 면 추적이 `FACE_TRACE_FAILED`로 중단됨.
- **최소 입력**: 꼭짓점 핀치가 발생하는 `tundemo_204` 평면 배치.
- **재현 명령**: `python -m pytest -v tests/unit/test_p0_reconstruction.py` (단위 회귀) 및 `tundemo_204` B-Rep 실행.
- **기대 결과**: 양의 면적 블록 면과 내부 구멍의 엄격한 단순 다각형 검사는 유지하되, 외곽 여집합(`exterior_negative`)에 한해 꼭짓점 공유 핀치를 허용하여 `FACE_TRACE_FAILED` 없이 정상 완료.
- **수정 위치**: `src/rockblocks/reconstruction/face_tracing.py` (커밋 `4d524f3`).
- **관련 RQ**: RQ1 (수밀성), RQ2 (결정론적 유일성)
- **관련 Test/Verification ID**: `UT-FAC-005`, `UT-FAC-006`, `tundemo_204` B-Rep

---

## REG-004 — M1 `reference_oracle.py` 비공면 경사 절리 투영 및 대칭 평면 중복 제거 오류

- **회귀 ID**: `REG-004`
- **발견 버전**: M1/M2 교차 검증 구축 중 발견 (커밋 `a29f1e6` / `4d524f3`, 2026-12-15~17 수정)
- **원인**: (1) 유한절리 피복 판정 시 비공면(non-coplanar) 큰 경사 절리를 대상 평면에 2D 투영해 미피복 면을 `covered=True`로 오판; (2) 평면 중복 제거 시 법선 부호를 지운 `abs(dot)` 비교로 `y=±9`, `z=±9` 같은 대칭 평행 평면을 병합; (3) 공유 면적 확인 없이 비인접 셀을 오병합.
- **최소 입력**: 대칭 평행 경계/비공면 경사 절리를 포함하는 `tundemo_204` 및 `T05`.
- **재현 명령**: `python -m pytest -v tests/unit/test_m2_merged_finite_extraction.py -k "not tundemo_204"` / `tests/unit/test_m3_extraction_mode_cli_pipeline.py`
- **기대 결과**: `if not coplanar: return []`, 부호 있는 `dot_signed` 분리, `shared_area > area_tolerance and not covered` 조건으로 M1과 M2의 블록 수·체적·인터페이스 면적 1:1 일치.
- **수정 위치**: `src/rockblocks/verification/reference_oracle.py` (커밋 `a29f1e6` / `4d524f3`).
- **관련 RQ**: RQ1 (수밀성), RQ2 (결정론적 유일성), RQ3 (암교 보존)
- **관련 Test/Verification ID**: `M1 vs M2` 교차 검증 (`T00`~`T06`, `tundemo_204`)
