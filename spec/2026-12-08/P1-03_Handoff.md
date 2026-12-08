# P1-03 Gemini 변경 핸드오프

- 작성 시각: 2026-12-08
- 단계: P1-03 공면 2D 오버레이 및 볼록 셀 분해
- 역할: Copilot은 구현만 완료했다. Gemini가 독립적으로 테스트를 작성하고 실행하며 결함 리포트를 제출한다.

## 변경 파일

- `src/rockblocks/normalization/coplanar.py`
  - 공면 평면별 패치 그룹화
  - 공통 2D 프레임 투영
  - 볼록 다각형 교차
  - 외곽 분할선, 포리곤 순환 구성
  - ear clipping 기반 볼록 삼각 분해
  - 출처 ID와 `ORIGINAL_EXTERIOR` 역할 합집합
- `src/rockblocks/normalization/service.py`
  - `allow_coplanar_consolidation=True` 요청 시 overlay 실행
  - 요청되지 않은 기능의 조기 차단
  - `COPLANAR_OVERLAY` ChangeRecord 기록
- `src/rockblocks/geometry/backend/python_backend.py`
  - Python 백엔드 생성 시 `coplanar_overlaps` 능력 전달
  - 공면 면적 중첩을 `CoplanarOverlap`로 반환
- `src/rockblocks/geometry/backend/registry.py`
  - 요청된 capability를 Python 백엔드 생성자에 전달
- `src/rockblocks/intersections/surface_pairs.py`
  - 공면 중첩 영역의 경계를 동일 평면 `IntersectionTrace`로 방출
  - 중복 무방향 이음새의 단순 재사용 방지

## 유지해야 할 계약

1. 공면 이음새(seam)는 새로운 절리면이나 `SourceJoint`가 아니다.
2. 시계열 분할선은 동일 평면 내부 위상 분할선으로만 취급한다.
3. 이음새를 넘는 블록 추적은 $\pi$ 공면 연장 규약을 유지한다.
4. 중복 절리의 `source_ids`는 결정론적으로 합친다.
5. `ORIGINAL_EXTERIOR` 역할은 중첩 외피와의 병합에서 우선 보존한다.
6. 변 접촉($g=0$ 또는 $\le \epsilon_p$)은 폐쇄한다.
7. 점 접촉은 공유 정점만 병합한다.
8. $g \in (\epsilon_p, 10\epsilon_p]$는 `UNCERTAIN`이다.
9. $g > 10\epsilon_p$는 암교를 보존한다.
10. 테스트 pass만으로 P1-03 Gate를 선언하지 않는다.

## Gemini 검증 우선순위

1. `SV-C01`: 중복 공면 패치의 병합과 양쪽 출처 보존
2. `SV-C02`: 분할 패치의 동일 분할과 출처 보존
3. `SV-C03`: 미세 간극 계열 $g=10^{-3},10^{-5},10^{-6}$의 암교 보존
4. `SV-C04`: $g=0$ 변 접촉 폐쇄 및 블록 분할
5. 복잡한 공면 합집합의 2D 볼록 분해와 결정론
6. 반전 폴리곤, 입력 순서 반전, 법선 반전 불변성
7. CoplanarOverlap와 seam trace의 중복 방지
8. 기존 P0 회귀와 Stage B capability 차단 회귀

## 검증 시 보고 형식

- 재현 입력
- 관측 상태와 진단 코드
- 기대 상태와 스펙 근거
- 공면 패치의 실제 면적·출처·역할
- 변·점 접촉 판정
- 실행된 테스트 명령과 결과
- 수정 제안은 소스 추정이 아닌 재현 가능한 근거 기준으로 제출
