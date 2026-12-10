# 2026-12-10 WorkLog

## P4-03 / P4-04 세부 결정(Q6, Q7) 확정
- **시각**: 2026-12-10 +0900
- **결정 내용**:
  - **Q6 (`P4-03`)**: 기존 `excavate()` 유지 + `excavate_and_validate(...)` 및 `excavate_sequence(...)` (`step_{idx:03d}_{stage_id}` 디렉터리 격리) 공개 API 추가.
  - **Q7 (`P4-04`)**: `ValidatedBlockSystem` 필수 + `FractureEmbeddingResult` / `BlockLineageEntry` 선택(optional) 수록 `JSON + NPZ` 번들(`export_result_bundle` / `import_result_bundle`), 향후 스키마 변경 및 P6 어댑터 연동을 고려해 `format_version`·선택 섹션 분리.
- **업데이트 문서**: [P4 스펙 결정사항](../2026-12-09/P4_Spec_Decisions.md), [P4 구현 계획](../2026-12-09/P4_ImplementationPlan.md)

## P4-03 프로덕션 구현 완료
- **시각**: 2026-12-10 +0900
- **작업 범위**: P4-03 프로덕션 코드만 구현했다.
- **구현 내용**:
  - 굴착 후보 면 참조 정리와 오래된 면·블록 참조 제거를 위한 후보 재구성 서비스를 추가했다.
  - `excavate_and_validate(...)`로 후보 재구성 → 인터페이스 구성 → 검증 → 승인 승격을 연결했다.
  - `excavate_sequence(...)`와 단계 격리 디렉터리, 단계별 승인 시스템 전달을 추가했다.
  - `EXCAVATION_FREE_FACE`를 `JOINT_INTERFACE`와 구분해 인터페이스 구성·검증·절리 재배치에서 보존했다.
  - 패키지 공개 API와 P4-03 결과 자료형을 추가했다.
- **핸드오프**: `spec/2026-12-10/P4-03_Handoff.md`
- **검증 상태**: 테스트 파일을 추가하거나 수정하지 않았고 테스트 스위트를 실행하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: PASS
- `git diff --check`: PASS
- 스펙 문서와 P4 스펙 결정사항은 변경하지 않았다.
- **다음 상태**: 독립 검증자가 P4-03을 감사하고 P4-04 착수 가능 여부를 판정한다.

## P4-03 감사 결함 조치 완료
- **시각**: 2026-12-10 +0900
- **조치 범위**:
  - `excavate_and_validate(...)` 검증 경로에 입력 소스 모델 또는 사전 검증 입력 근거를 전달하도록 수정했다.
  - 굴착 후보의 면 모서리를 전역 후보 정점 기준으로 분할하고 중복 면 패치를 제거하도록 수정했다.
  - 후보에 잔존 블록이 없으면 셸과 면을 모두 제거하고, 오래된 셸 참조가 남지 않도록 재구성했다.
  - 순차 굴착 격리 디렉터리를 `step_001`부터 시작하도록 수정했다.
- **검증 상태**:
  - 테스트 파일을 추가하거나 수정하지 않았고 테스트 스위트는 실행하지 않았다.
  - `conda run -n dlo-cq python -m compileall -q src`: PASS
  - `git diff --check`: PASS
- **다음 상태**: 독립 검증자가 P4-03 감사 테스트를 재실행해 결함 해소 여부를 판정한다.

## P4-03 독립 테스트 및 결함 보고
- **시각**: 2026-12-10 +0900
- **추가 파일**: [P4-03 독립 테스트](../../tests/system_verification/excavation/test_p4_03_pipeline.py), [P4-03 감사 보고서](./P4-03_Audit_Report.md)
- **실행 결과**: `pytest tests/system_verification/excavation/test_p4_03_pipeline.py -v` → `1 passed, 3 failed in 1.35s`
- **발견된 결함 3건**:
  1. `VerificationService.verify()` 호출 시 `source_model` / `input.source_model` 근거 누락.
  2. 굴착 후 재구성 블록의 면 교차 검증 실패.
  3. 굴착 후 재구성 셸의 모서리 폐합 실패로 후속 검사 연쇄 스킵.

## P4-03 잔존 셸 면 분할 조치
- **시각**: 2026-12-10 +0900
- **원인 조치**:
  - `carve()` 후보에 남는 공면 삼각형·사각형 조각을 평면·출처 기준으로 병합했다.
  - 동일 평면에서 정확히 중복된 면 패치를 제거해 셸 내부 중복 면 사용을 줄였다.
  - 후보 면 경계 모서리를 전역 정점 기준으로 분할해 공면 조각의 T-junction을 정리했다.
- **검증 상태**:
  - 독립 감사 테스트는 별도로 실행한다.
  - 이번 세션에서는 테스트 스위트를 실행하지 않았다.
  - `conda run -n dlo-cq python -m compileall -q src`: PASS
  - `git diff --check`: PASS

## P4-03 5차 감사 잔존 체적·커버리지 조치
- **시각**: 2026-12-10 +0900
- **조치 내용**:
  - `excavate_and_validate()` 검증 호출에 굴착 전 후보 시스템과 작업 좌표계로 정렬된 굴착 솔리드를 전달했다.
  - `VerificationService.verify()`에 굴착 전후 검증 근거를 전달하는 선택 인자를 추가했다.
  - `system.coverage`에 굴착 전후 후보 정점과 굴착 솔리드 엄격 내부 포함 여부를 검사하는 굴착 전용 경로를 추가했다.
  - `system.volume_balance`에 굴착 전후 셸 체적을 실제로 측정해 비교하는 굴착 전용 경로를 추가했다.
- **검증 상태**:
  - 독립 감사 테스트는 별도로 실행한다.
  - 이번 세션에서는 테스트 스위트를 실행하지 않았다.
  - `conda run -n dlo-cq python -m compileall -q src`: PASS
  - Pylance 진단 오류 없음
  - `git diff --check`: PASS

## P4-03 8차 마지막 공유면 방향 조치
- **시각**: 2026-12-10 +0900
- **조치 내용**:
  - 순차 터널의 공유 `FaceId` 재사용 분기에서 면 법선과 각 블록 중심의 내적을 계산했다.
  - 면 법선이 블록 내부를 향하면 `FaceUse.orientation=-1`, 외부를 향하면 `+1`로 설정했다.
  - 동일 `FaceId`를 공유하는 좌우 블록이 동일 부호를 가지지 않도록 보정했다.
- **검증 상태**:
  - 독립 감사 테스트는 별도로 실행한다.
  - 이번 세션에서는 테스트 스위트를 실행하지 않았다.
  - `conda run -n dlo-cq python -m compileall -q src`: PASS
  - Pylance 진단 오류 없음
  - `git diff --check`: PASS

## P4-03 7차 감사 결함 조치
- **시각**: 2026-12-10 +0900
- **조치 내용**:
  - `check_shell_closure()`와 `check_vertex_neighborhoods()`에 `allow_holes` 인자를 추가해 `context` 미정의 `NameError`를 제거했다.
  - `VerificationService`와 블록 사전조건 검사에 홀 면 지원 설정을 전달했다.
  - 후보 셸 빌더에 동일 기하 면을 하나의 `FaceId`로 재사용하는 공유면 매칭을 추가했다.
  - 공유면의 두 셸 사용 방향을 면 법선의 반대 여부에 따라 `1/-1`로 부여했다.
- **검증 상태**:
  - 독립 감사 테스트는 별도로 실행한다.
  - 이번 세션에서는 테스트 스위트를 실행하지 않았다.
  - `conda run -n dlo-cq python -m compileall -q src`: PASS
  - Pylance 진단 오류 없음
  - `git diff --check`: PASS

## P4-03 6차 잔존 오목 블록·터널 관통면 조치
- **시각**: 2026-12-10 +0900
- **조치 내용**:
  - 일반 격자 잔존 블록을 블록 내부 접촉면이 없는 외부 사각형면만 남기는 경계 셸로 재생성했다.
  - 터널이 블록 경계면에 닿아 관통하는 경우 `ChunkFace.inner_loops`를 사용해 외곽 면의 구멍과 터널 벽면을 단일 외곽 셸로 연결하도록 보강했다.
  - 오목 잔존 블록의 공면 내부 접촉면을 차단하고 후보 면 루프를 전역 모서리로 구성했다.
- **검증 상태**:
  - 독립 감사 테스트는 별도로 실행한다.
  - 이번 세션에서는 테스트 스위트를 실행하지 않았다.
  - `conda run -n dlo-cq python -m compileall -q src`: PASS
  - Pylance 진단 오류 없음
  - `git diff --check`: PASS

## P4-03 4차 감사 실폐 원인 조치
- **시각**: 2026-12-10 +0900
- **조치 내용**:
  - 일반 3D 차집합 격자 경계를 굴착 좌표가 아닌 블록 경계로 클램핑하고 잔존 셀 중심이 굴착 내부인지 함께 제한했다.
  - 터널이 블록의 `y_min` 또는 `y_max`에 닿는 경우 별도 공동 셸을 사용하지 않고 외곽 셸 잔존 면을 생성하도록 분기했다.
  - 굴착 자유면이 포함된 재검증에서 원본 외부면을 블록 내부 중심 기준으로 외향 법선 정렬하도록 오목 블록 볼록 지배성 검사를 보완했다.
- **검증 상태**:
  - 독립 감사 테스트는 별도로 실행한다.
  - 이번 세션에서는 테스트 스위트를 실행하지 않았다.
  - `conda run -n dlo-cq python -m compileall -q src`: PASS
  - `git diff --check`: PASS

## P4-03 감사 실측 및 잔존 직육면체 조치
- **시각**: 2026-12-10 +0900
- **실측 원인**:
  - 잔존 직육면체 셸에 면 7개가 남고 모서리 방향이 정방향 중복되어 셸 폐합에 실패했다.
- **수정 힌트 조치**:
  - 축평행 잔존 셀을 `_box_chunk()`으로 정확히 6면 재생성했다.
  - 재생성 면의 원본 출처와 자유면 출처를 같은 평면의 원본 면에서 복사했다.
  - 일반 오목 또는 비축평행 후보는 기존 후처리 경로를 유지했다.
- **검증 상태**:
  - 독립 감사 테스트는 별도로 실행한다.
  - 이번 세션에서는 테스트 스위트를 실행하지 않았다.
  - `conda run -n dlo-cq python -m compileall -q src`: PASS
  - `git diff --check`: PASS

## P4-04 정식 모델 교환 형식 구현 완료
- **시각**: 2026-12-10 +0900
- **작업 범위**: P4-04 프로덕션 코드만 구현했다.
- **구현 내용**:
  - `BundleResultWriter`와 `BundleResultReader`를 구현해 JSON+NPZ 번들 저장과 복원을 연결했다.
  - `ValidatedBlockSystem` 필수, `FractureEmbeddingResult` / `BlockLineageEntry` 선택 섹션과 SHA-256 매니페스트를 구현했다.
  - `export_result_bundle(...)`와 `import_result_bundle(...)` 공개 API를 추가했다.
- **핸드오프**: [P4-04 핸드오프](./P4-04_Handoff.md)
- **검증 상태**:
  - 테스트 파일을 추가하거나 수정하지 않았다.
  - 독립 테스트 스위트는 실행하지 않았다.
  - 소스 컴파일 PASS
  - Pylance 진단 오류 없음
  - `git diff --check` PASS
  - 승인 모델 필수 번들 왕복, 모델 변조 차단, 계보 왕복, 절리 재배치 왕복 PASS
- **다음 상태**: 독립 검증자가 P4-04 구현과 Gate F 전수 검증을 감사한다.
