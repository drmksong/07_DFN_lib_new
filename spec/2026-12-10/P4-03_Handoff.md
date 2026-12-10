# P4-03 구현 핸드오프

- 작성 시각: 2026-12-10 +0900
- 단계: **P4-03** 굴착 후 재구성·독립 검증·절리 재배치 파이프라인 연결
- 역할: Copilot은 프로덕션 코드 구현과 핸드오프 작성까지 담당했다. 독립 테스트 작성·실행과 감사 판정은 별도 검증 주체가 수행한다.
- 기준: [P4 구현 계획](../2026-12-09/P4_ImplementationPlan.md), [P4 스펙 결정사항](../2026-12-09/P4_Spec_Decisions.md)

## 구현 변경

- `src/rockblocks/reconstruction/excavation.py`
  - 굴착 후보에서 블록이 실제 사용하는 면만 남기고 제거된 면·블록의 오래된 면 참조를 정리한다.
  - 면을 두 블록 이상 사용하면 과다 참조로 진단하고 후보 승격을 차단한다.
- `src/rockblocks/api/public.py`
  - `excavate_and_validate(...)`를 추가해 후보 차집합 재구성, 인터페이스 구성, 검증 리포트 생성, 승인 승격을 단일 흐름으로 연결했다.
  - `embed_fractures_after=True`일 때 승인된 시스템에 대해 선택적 절리 재배치를 실행한다.
  - `excavate_sequence(...)`를 추가해 각 단계의 승인된 `ValidatedBlockSystem`을 다음 단계 입력으로 전달하고 `step_{idx:03d}_{stage_id}` 디렉터리에 격리한다.
- `src/rockblocks/domain/excavation.py`
  - `ExcavationValidationResult`와 `ExcavationSequenceResult`를 추가해 후보, 승인 시스템, 작업 모델, 절리 재배치 결과와 단계 계보를 반환한다.
- `src/rockblocks/topology/interfaces.py`, `src/rockblocks/verification/system_checks.py`
  - `EXCAVATION_FREE_FACE` 단일 외부면 역할을 지원하고 `JOINT_INTERFACE`와 구분해 승인 검증한다.
- `src/rockblocks/fracture_embedding/service.py`
  - 절리 재배치에서 굴착 자유면을 노출면(`EXPOSED`)으로 분류하고 자유면·절리면 역할 충돌을 차단한다.
- `src/rockblocks/__init__.py`
  - 새 공개 API와 결과 자료형을 패키지 기본 공개 항목에 추가했다.

## 범위 경계

- 기존 `excavate(...)` 계약은 유지했다.
- 후보만 생성하는 기존 API는 검증 완료를 의미하지 않는다.
- P4-04의 `JSON + NPZ` 번들 입출력은 이번 단계에서 구현하지 않았다.
- 테스트 파일은 추가하거나 수정하지 않았다.
- 스펙 문서는 변경하지 않았다.

## 검증 상태

- 사용자의 명시적 요청에 따라 테스트 스위트와 테스트 파일을 실행·추가하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: PASS
- `git diff --check`: PASS

## P4-03 감사 결함 조치

- 작성 시각: 2026-12-10 +0900
- 결함 1 조치: `excavate_and_validate(...)` 검증 호출에 `source_model`과 사전 검증 입력 근거를 전달한다.
- 결함 2 조치: 굴착 후보 면을 전역 후보 정점에 대해 모서리 분할하고 중복 면 패치가 셸에 재사용되지 않도록 정리한다.
- 결함 3 조치: 제거된 블록의 셸·면 참조를 제거하고 잔존 블록만 쉘 구성에 포함한다.
- 순차 굴착 디렉터리의 단계 번호를 `step_001`부터 시작하도록 통일했다.
- 독립 감사 테스트는 별도 검증 주체가 재실행한다.

## 잔존 셸 면 분할 조치

- 작성 시각: 2026-12-10 +0900
- 원인 조치: 굴착 후보의 공면 삼각형·사각형 조각을 모서리 기준으로 병합하고 정확히 중복된 면을 제거하도록 셸 후보 빌더를 보완했다.
- 검증 상태: 독립 감사 테스트는 별도로 실행하며 이번 세션에서는 테스트를 실행하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: PASS
- `git diff --check`: PASS

## 감사 실측: 잔존 직육면체 6면 복원

- 작성 시각: 2026-12-10 +0900
- 실측 원인: 잔존 직육면체 셸에 `face_uses=7`이 남고 공유 모서리가 정방향 중복으로 사용되어 폐합에 실패했다.
- 수정 힌트 조치: 축평행 잔존 셀을 `_box_chunk()`으로 정확히 6면 재생성하고, 각 면의 원본 출처를 같은 평면에서 복사했다.
- 검증 상태: 독립 감사 테스트는 별도로 실행하며 이번 세션에서는 테스트를 실행하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: PASS
- `git diff --check`: PASS

## 4차 감사 실폐 원인 조치

- 작성 시각: 2026-12-10 +0900
- 불리언 범위 조치: 일반 격자 차집합에서 굴착 좌표를 블록 경계로 클램핑하고 `블록 내부 AND NOT 굴착 내부` 셀만 잔존 후보에 남겼다.
- 터널 개방면 조치: 터널이 블록의 `y_min` 또는 `y_max` 외곽면에 닿으면 별도 공동 셸을 붙이지 않고 외곽 셸 잔존 면을 생성하도록 분기했다.
- 오목 블록 검증 조치: 굴착 자유면이 포함된 재검증에서는 원본 외부면을 블록 내부 중심 기준으로 외향 법선 정렬하도록 볼록 지배성 검사를 보완했다.
- 검증 상태: 독립 감사 테스트는 별도로 실행하며 이번 세션에서는 테스트를 실행하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: PASS
- `git diff --check`: PASS

## 6차 잔존 오목 블록·터널 관통면 조치

- 작성 시각: 2026-12-10 +0900
- 오목 잔존 블록 조치: 내부 접촉면을 제외한 외부 사각형면만으로 격자 잔존 컴포넌트 셸을 재생성했다.
- 터널 관통면 조치: 터널 경계면에 실제 `inner_loops`를 포함해 터널 벽면과 단일 외곽 셸을 연결하도록 보강했다.
- 검증 상태: 독립 감사 테스트는 별도로 실행하며 이번 세션에서는 테스트를 실행하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: PASS
- Pylance 진단 오류 없음
- `git diff --check`: PASS

## 8차 마지막 공유면 방향 조치

- 작성 시각: 2026-12-10 +0900
- 조치 내용: 공유 `FaceId` 재사용 시 면 법선과 블록 중심의 내적을 계산해 `FaceUse.orientation`을 외향 기준 반대 부호로 설정했다.
- 검증 상태: 독립 감사 테스트는 별도로 실행하며 이번 세션에서는 테스트를 실행하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: PASS
- Pylance 진단 오류 없음
- `git diff --check`: PASS

## 7차 감사 결함 조치

- 작성 시각: 2026-12-10 +0900
- `NameError` 조치: 셸 폐합 검사가 홀 면 지원 설정을 명시 인자로 받도록 수정했다.
- 공유면 조치: 후보 셸 빌더가 동일 기하 면을 하나의 `FaceId`로 재사용하고 좌우 셸의 `FaceUse.orientation`을 반대로 부여했다.
- 검증 상태: 독립 감사 테스트는 별도로 실행하며 이번 세션에서는 테스트를 실행하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: PASS
- Pylance 진단 오류 없음
- `git diff --check`: PASS
