# P0 실제 코드 구현 계획

- 문서 기준 시각: 2026-12-06 13:58:28 +0900
- 상태: P0-01~P0-07 완료
- 최신 갱신: 2026-12-06 22:49 +0900
- 목적: P0 Gate A~D를 의존 순서대로 구현하고, 기준 사례와 필수 검증을 통과한다.
- 제외 범위: P1 이후 강건성 확장, P2 오목/구멍/복수 셸, P3 절리 재배치, P4 굴착/해석기, P5 C++ 백엔드

## 실행 원칙

1. 스펙의 파일 경로와 공개 심볼을 그대로 사용한다.
2. 원본 모델은 읽기 전용으로 유지한다.
3. 작업 기하와 후보 시스템의 revision을 분리한다.
4. 미구현 기하를 빈 교차나 정상 승인으로 변환하지 않는다.
5. 기능 테스트와 시스템 Verification을 분리한다.
6. Gate 통과 전 다음 Gate의 교차 알고리즘 확장에 진입하지 않는다.

## P0-01 — 시험 기반·공통 도메인 계약

목표:

- 도메인 타입과 공통 상태를 완성한다.
- 배열 소유권, 좌표 변환, 설정, 실행 기록의 기반을 만든다.

구현 대상:

- `domain/ids.py`
- `domain/enums.py`
- `domain/results.py`
- `domain/diagnostics.py`
- `domain/geometry.py`
- `domain/source.py`
- `domain/working.py`
- `geometry/arrays.py`
- `geometry/transforms.py`
- `application/config.py`
- `application/context.py`

필수 검증:

- `UT-DOM-*`, `UT-RES-*`, `UT-ARR-*`, `UT-TRN-*`
- 원본 배열 불변성
- 점과 방향벡터의 변환 차이
- 빈 교차와 실패 상태 구분
- 잘못된 `OperationStatus.SUCCESS` stop 호출 차단

Gate 완료 기준:

- 공개 타입 미정의 없음
- 순환 import 없음
- P0 기본 설정이 명시적으로 전달됨

## P0-02 — Python 기하 백엔드와 교차 연산

목표:

- P0 지원 범위만 구현하고 나머지는 명시적으로 미지원 또는 불확실로 반환한다.

구현 대상:

- `geometry/backend/protocol.py`
- `geometry/backend/registry.py`
- `geometry/backend/python_backend.py`
- `geometry/spatial_index.py`
- `intersections/surface_pairs.py`
- `intersections/trace_network.py`

필수 검증:

- `UT-GEO-001`~`UT-GEO-011`
- 평행, 공면, 비평행 분기
- 볼록 다각형과 직선 교차
- 선분 교차와 점 접촉
- 세 평면 교점의 잔차·조건수 가드
- 수치 불확실 대역의 `UNCERTAIN`
- 공면 중첩의 `UNSUPPORTED`
- 블록 내부점의 입체각 합 계약

Gate 완료 기준:

- 일반 비평행 교차 사례 PASS
- 미지원 기하가 빈 교차로 변환되지 않음
- 공차 근처가 임의 참·거짓으로 판정되지 않음

## P0-03 — 교차망·위상 구성

목표:

- 교차선분을 전역 정점과 방향성 모서리로 구조화한다.

구현 대상:

- `topology/vertices.py`
- `topology/edges.py`
- `topology/interfaces.py`
- `intersections/trace_network.py`

필수 검증:

- `UT-VTX-*`
- `UT-EDG-*`
- `UT-INT-*`
- 국소 TraceId의 전역 TraceId 변환
- 모서리 reverse 쌍
- 정점 근접·다중 교차의 명시적 미지원

Gate 완료 기준:

- 모든 교차선분이 유한 범위 안에 있음
- 역방향 모서리 관계가 일관됨
- 내부 배열 ID와 기하 정점 ID를 혼용하지 않음

## P0-04 — 면·셸·영역 재구성

목표:

- 활성 면과 셸 후보를 추적하고 암반 영역 후보를 구성한다.

구현 대상:

- `reconstruction/edge_cleanup.py`
- `reconstruction/face_tracing.py`
- `reconstruction/face_cleanup.py`
- `reconstruction/block_tracing.py`
- `reconstruction/shell_grouping.py`
- `reconstruction/region_classification.py`

필수 검증:

- `UT-FAC-*`, `UT-BKT-*`, `UT-BLK-*`, `UT-SHL-*`
- 두 면 쐐기와 오목 쐐기 방향
- 각도 동률과 영각 처리
- 자기 반전 배제
- Frontier Loop와 결정론적 전순서 키
- 추적 정체와 반복 한계
- 복수 셸과 구멍의 명시적 미지원

Gate 완료 기준:

- 최소 후보 셸이 닫힘
- 비분리 면과 unresolved 면을 정상 후보로 승격하지 않음
- 입력 순서와 면 방향 반전에 대한 결정론적 선택이 일관됨

## P0-05 — 검증기와 승인 게이트

목표:

- 후보 시스템을 독립 검사하고 필수 프로파일이 PASS할 때만 승인한다.

구현 대상:

- `verification/input_checks.py`
- `verification/geometry_checks.py`
- `verification/topology_checks.py`
- `verification/block_checks.py`
- `verification/system_checks.py`
- `verification/service.py`

필수 검증:

- `UT-VER-001`~`UT-VER-009`
- 열린 셸, 반전 면, 자기교차, 중복, 누락, 중첩, 검사 미실행, 불확실, revision 불일치
- 체적 합계만 PASS한 누락·중첩 사례 차단
- 독립 볼록 셀 기준 분할과 후보 블록의 대응

Gate 완료 기준:

- 필수 검사 미실행을 PASS로 처리하지 않음
- 후보와 승인 결과가 분리됨
- 모델 revision 불일치와 형상 변경 후 재검증 누락을 차단함

## P0-06 — 파이프라인·공개 API·실행 산출물

목표:

- P0 전체 실행 흐름과 재현 가능한 산출물을 연결한다.

구현 대상:

- `application/pipeline.py`
- `application/results.py`
- `api/public.py`
- `observability/artifacts.py`
- `observability/reporting.py`
- `adapters/output/result_io.py`

필수 검증:

- `IT-*`, `UT-ART-*`, `UT-API-*`
- 단계 실패 시 다음 단계 중단
- 후보만 있는 경우 공개 성공으로 반환 금지
- `manifest.json`, `verification_report.json`, 선택적 검증 요약 생성
- NPZ의 float64/int64 dtype와 array_ref 일관성
- JSON 비유한 값과 object dtype 거부

Gate 완료 기준:

- 성공은 승인된 시스템만 포함
- 실패와 부분 산출물이 진단으로 연결됨
- 산출물 경로가 실행 루트 내부에만 존재함

## P0-07 — P0 시스템 합격 검증

목표:

- 기준 사례와 강건성 변형을 실행해 P0 완료를 판정한다.

필수 사례:

- `SV-T00`: 절리 없는 암반
- `SV-T01`: 내부에서 끝나는 절리 하나
- `SV-T02`: 완전 관통 절리 하나
- `SV-T03`: 교차하는 내부 미관통 절리
- `SV-T04`: 직교 관통 절리 세 개
- `SV-T05`: 비직교 관통 절리 두 개
- `SV-T06`: 실제로 얇은 블록
- `SV-R01`~`SV-R04`: 평행이동·큰 좌표 경계·회전·크기 변화
- `UT-BLK-*`, `UT-GEO-*`, `UT-VER-*`

P0 합격 기준:

- 필수 기능 테스트 PASS
- 필수 P0 시스템 Verification PASS
- 누락·중첩·중복 미통과
- 미지원과 불확실이 명시적 상태로 보고됨
- 비실행 필수 검사 없음
- 기준 사례가 재현 가능함

## 단계별 진행 기록

- [x] P0-01
- [x] P0-02
- [x] P0-03
- [x] P0-04
- [x] P0-05
- [x] P0-06
- [x] P0-07 — 스펙 v0.2.1과 구현 재검증 (2026-12-06 22:49 완료)

P0 임시 기준 사례 판정:

- SV-T00~SV-T06 통과
- SV-R01 평행이동 통과
- SV-R02 P0 대좌표 경계에서 `UNCERTAIN_COORDINATE_RANGE`로 안전 중단
- SV-R03 회전 통과
- SV-R04 `1e-3`, `1`, `1e3` 차원 비례 공차에서 통과
- 단위·통합·시스템 검증 전체: 86 passed

Gate D 최종 완료 전 필수:

- [x] §7.3 국소 원점 기반 체적 계산과 구현 일치 (P0-07B, 2026-12-06)
- [x] 회전+P0 좌표 상한 내 평행이동 체적 합 시험 통과 (P0-07C, 2026-12-06)
- [x] §15.1 회전각·다중 후보·Anchored Frontier Loop·Q/R 전순서 키 구현 일치 (P0-07A, 2026-12-06)
- [x] `UT-BLK-002a/b`, `UT-BLK-005a~d`, `UT-VTX-004` 상태·결정론 시험 통과 (P0-07A/D, 2026-12-06)
- [x] P0 입력 순서 및 면 방향/루프 반전 불변 시험 통과 (P0-07D, 2026-12-06)
- [x] negative exterior-complement loop 분류 조건 검증 (P0-07E, 2026-12-06)

### P0-07A — BlockTracer 결정론 규칙

- 상태: 완료 (2026-12-06 21:54:36 +0900)
- 구현:
  - Q/R 정점·모서리·FaceUse 전순서 키
  - 회전각 기반 다음 면 선택
  - 구조적 동률 `UNSUPPORTED`, 수치적 동률 `UNCERTAIN`
  - Anchored Frontier Loop/FIFO 미상쇄 모서리 선택
  - 완전 FaceUse 기하 동률의 내부 중복/외부 출처 중복 구분
- 검증:
  - `tests/unit/test_p0_reconstruction.py`: 12 passed
  - 전체 단위·통합·시스템 회귀: 67 passed
  - compileall/Pylance: PASS

### P0-07B — 국소 원점 이동 체적

- 상태: 완료 (2026-12-06 22:05:42 +0900)
- 구현:
  - `measure_shell`의 방향성 체적을 셸 첫 삼각형 정점 기준 상대좌표식으로 변경
  - `ShellGrouper._signed_volume`을 같은 상대좌표식으로 변경
  - 절대좌표 기반 3차항 소거 후 부호 체적·절대 체적 일관성 유지
- 검증:
  - geometry/reconstruction 대상 시험: 25 passed
  - 전체 단위·통합·시스템 회귀: 69 passed
  - compileall/Pylance: PASS
- 후속 제한:
  - 3D 회전+9000m 이동 공개 파이프라인은 체적 단계가 아니라 `intersect_traces` 각도 Gray Zone에서 `UNCERTAIN` 중단
  - 해당 조합은 P0-07C 좌표·회전 강건성에서 원인 추적

### P0-07C — 회전·좌표 상한 강건성

- 상태: 완료 (2026-12-06 22:26:41 +0900)
- 구현:
  - 면 교선 기준점을 두 평면 원점 중점 기준 상대좌표로 계산
  - trace 국부좌표를 첫 trace 시작점을 기준으로 계산
  - trace 각도 판정에 단위 방향 외적 사용
  - 명확히 분리된 2D AABB는 각도 Gray Zone 전에 빈 교차로 확정
  - FaceUse 법선을 절대좌표 Newell 합이 아닌 상대좌표 외적 합으로 계산
- 검증:
  - `UT-GEO-012`: SV-T05를 z축 30도, x축 20도 회전 후 `(9000, -9000, 0)` 이동하여 승인
  - 실제 AABB 중첩 trace의 각도 Gray Zone은 계속 `UNCERTAIN`
  - P0-07C 대상 시험: 34 passed
  - 전체 단위·통합·시스템 회귀: 72 passed
  - compileall/Pylance: PASS

### P0-07D — VTX·입력 표현 불변성

- 상태: 완료 (2026-12-06 22:39:06 +0900)
- 구현:
  - 단일 4면 incident event를 `UNSUPPORTED_MULTI_SURFACE_EVENT`로 즉시 차단
  - 서로 다른 3면 사건의 동일점 병합이 총 4면 이상이 되는 경우 동일 진단으로 차단
  - convex boundary reference plane의 외향 부호를 다른 support origin들의 반평면 위치에서 복원
- 시스템 검증:
  - SV-I01: T02/T04/T05 joint의 가능한 전체 순열과 boundary 입력 반전
  - SV-I02: 모든 polygon 시작 정점 순환 이동
  - SV-I03: basis normal과 polygon loop 동시 반전
  - SV-I04: SourceId 문자열 변경 후 출처 의미 보존
- 검증:
  - topology/invariance 대상 시험: 27 passed
  - 전체 단위·통합·시스템 회귀: 84 passed
  - compileall/Pylance: PASS

### P0-07E — Exterior complement와 P2 경계

- 상태: 완료 (2026-12-06 22:47:28 +0900)
- 구현:
  - unmatched negative loop의 directed edge가 bounded positive patch의 정확한 reverse인지 검증
  - positive patch boundary가 negative reverse loop로 완전 상쇄되는지 검증
  - negative loop 정점이 원래 `outer_loop_uv` 내부 또는 경계인지 `point_in_surface`로 검증
  - 상쇄/포함 실패는 `UNSUPPORTED`, 수치 판정 불확실은 원래 `UNCERTAIN` 전파
- P2 경계:
  - 이 규칙은 hole이나 multiple-shell을 P0에서 자동 지원하는 근거로 사용하지 않음
  - input hole은 기존대로 P0 `UNSUPPORTED`; cavity/containment tree는 P2 별도 계약 유지
- 검증:
  - `UT-FAC-006` valid/invalid 시험: 2 passed
  - 전체 단위·통합·시스템 회귀: 86 passed
  - compileall/Pylance: PASS

### P0-07F — 최종 Gate D 재평가

- 상태: 완료 (2026-12-06 22:49:44 +0900)
- 수행:
  - P0-07A~E 결과와 Gate D 필수 항목 교차 검토
  - `point_in_surface`의 명확 평면 이탈 계약을 `SUCCESS(-1)`로 정렬
  - UT-GEO-011·012, BLK-002/005, VTX-004, FAC-006, SV-I01~I04, SV-R01~R04 재검증
  - 전체 단위·통합·system verification 재실행
  - compileall 및 Pylance 전체 진단 확인
- 최종 검증:
  - `tests/unit tests/integration tests/system_verification`: 86 passed
  - compileall: PASS
  - Pylance: 오류 없음
  - pytest warning: 설치된 anyio의 deprecated `CallSpec2` 사용 1건
- P0 완료 판정:
  - 기준 사례·수치 강건성·결정론·표현 불변성·exterior complement 계약 PASS
  - P1 이후 공면, 다중 교차, hole/multiple-shell, origin shift 확장, 재배치, 굴착, C++는 제외 범위 유지

