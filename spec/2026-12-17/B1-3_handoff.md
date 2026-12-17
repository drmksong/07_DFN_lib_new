# Handoff — Stage B1-3: 내부 슬릿 반대면 fallback 후보 허용 (2026-12-17 10:22 KST)

- **지시 범위**: 사용자 지시문 "B1-3". [block_tracing.py](../../src/rockblocks/reconstruction/block_tracing.py)의 `trace_shells` 내 `candidates` 생성 부분만 수정.
- **선행 작업**: Stage B1 본체(다중 쌍 핀치·슬릿 모서리 일반화)는 WorkLog.md §3 참조 (제미나이 작성 기록).

## 변경 내용
1. 기존 `candidates` 필터(직전 면 즉시 역방향 `(current.face_id, -current.orientation)` 제외 포함)는 그대로 유지.
2. `allow_multi_pair=True`이고 1차 필터 결과가 비어 있으면(`not candidates`), fallback을 한 번 더 시도 — `(candidate.face_id, candidate.orientation) == (current.face_id, -current.orientation)`인 후보(내부 슬릿 반대면)만 허용. 단, `(face_id, orientation) in remaining` 및 `not in used` 조건은 유지.
3. fallback 후에도 `not candidates`이면 기존처럼 `BLOCK_TRACE_STALLED` (FAILED) 반환.

## 동작 호환성
- `allow_multi_pair=False`(기본 P0 경로)에서는 fallback이 실행되지 않아 기존 동작과 동일.

## 검증 (실제 수행)
- `conda run -n dlo-cq python -m py_compile src/rockblocks/reconstruction/block_tracing.py` → **통과**.
- 지시 범위상 단위/통합 테스트는 실행하지 않음.

## 미해결 / 다음 단계
- B1 소형 반례 테스트(핀치 블록, 반관통 슬릿 블록) 미작성.
- `tests/system_verification` 재실행 미완주.
- Stage B2 / B3 착수 전 — 사용자 지시 대기.