# P4-04 구현 핸드오프

- 작성 시각: 2026-12-10 +0900
- 단계: **P4-04** 정식 모델 교환 형식 및 무결성 검증
- 역할: Copilot은 프로덕션 코드 구현과 핸드오프 작성까지 담당했다. 독립 테스트 작성·실행과 감사 판정은 별도 검증 주체가 수행한다.
- 기준: [P4 구현 계획](../2026-12-09/P4_ImplementationPlan.md), [P4 스펙 결정사항](../2026-12-09/P4_Spec_Decisions.md)

## 구현 변경

- `src/rockblocks/adapters/output/result_io.py`
  - `BundleResultWriter`를 구현해 `ValidatedBlockSystem`을 `model.json`과 `geometry.npz` 번들로 저장한다.
  - `FractureEmbeddingResult`와 `BlockLineageEntry`를 선택 `embedding.json`과 `lineage.json` 섹션으로 저장한다.
  - `manifest.json`에 `format_name`, `format_version`, model revision, verification metadata, 파일 목록 및 SHA-256 체크섬을 기록한다.
  - `BundleResultReader`가 스키마 버전, 필수 파일, 체크섬을 검증하고 승인 모델, 선택 절리 재배치, 계보를 복원한다.
  - 변조·누락·버전 불일치·누락 배열은 `FAILED`로 거부한다.
- `src/rockblocks/api/public.py`
  - `export_result_bundle(...)`와 `import_result_bundle(...)` 공개 API를 추가했다.
- `src/rockblocks/__init__.py`
  - P4-04 공개 클래스와 API를 패키지 기본 공개 항목에 추가했다.

## 검증 상태

- 테스트 파일을 추가하거나 수정하지 않았다.
- 독립 테스트 스위트는 실행하지 않았다.
- 소스 구문 컴파일: PASS
- Pylance 진단: 변경 대상에 오류 없음
- `git diff --check`: PASS
- 집중 검증:
  - 승인 모델 JSON+NPZ 왕복 PASS
  - 외부 변조된 `model.json`의 SHA-256 불일치 거부 PASS
  - 선택 계보 `lineage.json` 왕복 PASS
  - 선택 절리 재배치 `embedding.json` 왕복 PASS
