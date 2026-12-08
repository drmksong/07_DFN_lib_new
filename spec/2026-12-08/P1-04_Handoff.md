# P1-04 Gemini 변경 핸드오프

- 작성 시각: 2026-12-08
- 단계: P1-04 다중 교차 및 정점 통합
- 역할: Copilot은 구현만 완료했다. Gemini가 독립적으로 테스트를 작성하고 실행하며 결함 리포트를 제출한다.

## 변경 파일

- `src/rockblocks/topology/vertices.py`
  - `len(surface_ints) >= 4` P0 즉시 차단을 capability 조건으로 분기
  - 4면 이상 동점 후보를 공면 축약 후 최선 3면 조합으로 해석
  - 각 후보의 나머지 면 잔차를 $\epsilon_p$, $10\epsilon_p$ 구간으로 검산
  - 동률 3면 조합을 기하식과 잔차 기준으로 결정론적으로 선택
  - 다중 후보 정점에 하나의 대표 점과 incident surface/trace 집합을 부여
- `src/rockblocks/topology/edges.py`
  - P1 `multi_surface_edges=True`에서 공선 `IntersectionTrace`를 1D 구간으로 통합
  - 여러 trace가 합쳐질 때 원본 trace ID를 통합 trace ID로 remap
  - 동일 정점 쌍에 여러 trace가 공유될 때 P1 capability가 켜진 경우 모서리의 출처 면을 합집합
  - P0에서는 기존 vertex-pair 중복 차단 유지
- `src/rockblocks/reconstruction/block_tracing.py`
  - `multi_surface_edges=True`일 때 다중 비공면 후보의 구조적 tie를 P1 후보로만 허용
  - `(FaceId, orientation)` 후보 키가 서로 다르면 다중 쐐기 경로 검토
- `src/rockblocks/geometry/backend/python_backend.py`
  - `PythonGeometryBackend` 생성자에 `multi_surface_vertices`, `multi_surface_edges` capability 전달 지원
- `src/rockblocks/geometry/backend/registry.py`
  - 요청 capability를 Python 백엔드 생성자에 전달

## 유지해야 할 계약

1. P0에서는 4면 이상 동점과 다중 공유 모서리를 명시적 미지원으로 유지한다.
2. P1에서는 4면 이상 동점의 유일 대표점은 지지 평면 해석해에서 결정한다.
3. 모든 잔여 지지 평면 잔차가 $\epsilon_p$ 이내여야 확정한다.
4. 잔차가 $(\epsilon_p,10\epsilon_p]$이면 `UNCERTAIN`으로 처리한다.
5. 잔차가 $10\epsilon_p$를 초과하면 분리 또는 미지원으로 처리한다.
6. 동일 직선 위 공선 trace는 단일 구간과 합집합 surface ID로 통합한다.
7. 공선 trace는 종료점 사이에만 도달 가능한 내부 교점을 포함해야 한다.
8. 셸 내부 모서리는 정확히 두 번(+1,-1) 상쇄해야 한다.
9. 서로 다른 블록 셸 간 공유 모서리 재사용은 P1에서만 허용한다.
10. 입력 순서와 면 방향 반전에 대해 정점 증식과 결과 분할이 불변해야 한다.

## Gemini 검증 우선순위

1. `SV-D01`
   - 단위 정육면체 내부 4면 동점 구성
   - 정점 하나만 생성되는지 확인
   - 관련 면 ID 4개 이상 보존
   - 순서 반전 시 정점 증식 없음
   - 고정 기준 블록 수, 체적, 인접성, 면 출처 일치
2. `SV-D02`
   - 세 개 이상 절리의 공선 공유
   - 공선 trace 중복 제거
   - 공선 구간의 surface ID 합집합
   - 유령 쐐기 블록 없음
   - 입력 순서 불변성
3. P0 회귀
   - P0 capability가 false일 때 기존 미지원 상태 유지
   - 4면 동점과 동일 모서리 다중 trace가 P0에서 성공으로 은닉되지 않는지 확인
4. 다중 교차 3구간 가드
   - 좋은 조건의 3면 조합은 성공
   - ill-conditioned 조합은 `UNCERTAIN`
   - 잔여 평면 불일치는 분리 또는 미지원
5. Stage B
   - `requested_capabilities`와 backend capabilities 일치
   - P1 capability가 실제로 backend에 전달되는지 확인

## 검증 시 보고 형식

- 재현 입력
- 관측 상태와 진단 코드
- 기대 상태와 스펙 근거
- 동점 면 수와 독립 평면 수
- trace 합집합 및 모서리 출처
- 정점 수, 블록 수, 체적, 인접성
- 실행된 테스트 명령과 결과
- 수정 제안은 재현 가능한 근거 기준으로 제출
