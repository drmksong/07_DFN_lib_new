---
작성 시각: 2026-12-13 12:39 +09:00
단계: S2 - 정량 평가 지표 추출기
역할: Copilot은 프로덕션 코드 구현과 핸드오프 작성까지 담당했다.

# S2 구현 핸드오프

## 구현 변경

- `src/rockblocks/adapters/output/metrics.py`
  - `ValidatedBlockSystem`으로부터 블록 수와 블록 체적 최소·최대·평균·총합을 산출한다.
  - 기존 signed shell 측정 방식에 맞춰 각 블록의 외부 셸 체적과 공동 셸 체적을 누적한다.
  - 선택 `GeometryBackend`를 사용할 수 있으며 미제공 시 토폴로지 셸 삼각 메쉬 signed volume으로 계산한다.
  - `original_volume_m3` 또는 `SourceModel`을 이용해 암반 체적 보존 지표를 산출한다.
  - 공동 셸 또는 내부 구멍·오목 면을 가진 블록 수를 별도 지표로 집계한다.
  - `ValidatedBlockSystem.interfaces`의 `BoundaryRole`별 고유 면 개수와 면적을 집계한다.
  - `FractureEmbeddingResult`의 `INTERNAL`, `SHARED_INTERFACE`, `EXPOSED` 패치를 논문 지표 키 `INTERNAL`, `SHARED`, `BOUNDARY`로 변환해 면적을 합산한다.
  - 원본 절리 면적은 `source_model`, `source_fracture_area_m2`, 또는 체적 별도 인자로 보충할 수 있으며 미제공 시 보존율은 `null`로 유지한다.
  - `BlockLineageEntry` 또는 계보 매핑을 받아 `unchanged`, `modified`, `split`, `removed` 분포를 집계한다.
  - `VerificationReport`, 검증 JSON 매핑/파일/`PASS` 문자열 중 하나를 받아 검증 게이트를 판정한다.
  - 단계별 실행 시간을 `{stage: seconds}` 또는 매핑 형태로 수집한다.
  - `metrics.json`과 평면형 `metrics.csv`를 생성한다.
- `src/rockblocks/adapters/output/__init__.py`
  - S2 공개 자료형과 함수(`generate_paper_metrics`, `write_paper_metrics`, `export_paper_metrics`, `PaperMetricsExporter`)를 내보냈다.
- `src/rockblocks/__init__.py`
  - 루트 패키지에서 S2 자료형과 API를 공개했다.
- `spec/2026-12-10/Subproject_Paper_IO_Viz_Plan.md`
  - S2 구현 완료 상태를 계획에 기록했다.

## 공개 API

- `PaperBenchmarkMetrics`
- `PaperVolumeStatistics`
- `PaperBoundaryRoleMetrics`
- `PaperFractureBalanceMetrics`
- `PaperMetricsExportManifest`
- `PaperMetricsExporter`
- `generate_paper_metrics(...)`
- `write_paper_metrics(...)`
- `export_paper_metrics(...)`

## 필수 지표

- 블록 수
- 블록 체적 최소·최대·평균·총합
- 암반 체적 보존 오차(`delta_m3`, `delta_v_m3`)와 상대 오차
- 오목 또는 공동 포함 블록 수
- 경계 역할별 면 개수와 면적
- 절리 재배치 역할별 면적과 원본 대비 보존율
- 굴착 계보 분포
- 검증 게이트 `PASS` 또는 `NOT_APPROVED`
- 단계별 실행 시간

JSON에는 중첩 구조와 `metric_limitations`를 포함하고, CSV에는 논문 표용 평면 행(`metric`, `value`, `unit`)을 기록한다.

## 검증 상태

- 테스트 파일을 추가하거나 수정하지 않았다.
- 독립 테스트 스위트 또는 `pytest`를 실행하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: PASS
- S2 공개 API 루트 패키지 import 스모크: PASS
- `git diff --check`: 별도 실행 예정

## 미제공 입력 처리

- 원본 암반 체적이 제공되지 않으면 보존 오차와 상대 오차는 `null`이다.
- 검증 리포트가 제공되지 않으면 검증 게이트는 `NOT_APPROVED`이다.
- 절리 재배치 결과가 제공되지 않으면 패치 면적은 모두 0이고 원본 면적이 있더라도 재배치 수지는 비어 있을 수 있다.
- 원본 절리 면적이 제공되지 않으면 절리 보존율은 `null`이다.
- 이 조건들은 `metric_limitations`에도 명시한다.

## 다음 작업

- 독립 검증자가 기준 시나리오와 다중 공동 블록의 수치 일치성을 테스트한다.
- S3 3D 가시화 어댑터는 이번 범위에 포함되지 않았다.
- 실제 굴착 실행, DFN 생성, 시뮬레이션은 수행하지 않았다.
