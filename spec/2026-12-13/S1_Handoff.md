---
작성 시각: 2026-12-13 12:25 +09:00
단계: S1 - 입력 어댑터 및 굴착 시나리오 로더
역할: Copilot은 프로덕션 코드 구현과 핸드오프 작성까지 담당했다.

# S1 구현 핸드오프

## 구현 변경

- `src/rockblocks/adapters/input/model_io.py`
  - JSON, DLO 원본 형식 호환, CSV 절리 목록을 읽는 구체 구현체를 추가했다.
  - `ModelReader` Protocol 구현은 `FileModelReader`를 통해 형식별로 디스패치한다.
  - JSON 구조 시나리오에서 `SourceModel`과 선택적 `ExcavationRequest` 시퀀스를 생성한다.
  - 암반 외피로 축평행 `domain`, `box`, `box3d`, `boundary_faces`, `exterior_faces`를 지원한다.
  - 절리 형상으로 `polygon`, `rectangle`, `circle`/`disc`, `ellipse`를 지원한다.
  - 절리 방향은 `dip/dip_direction`, `normal_xyz`, `nx/ny/nz`, `orientation` 형식을 지원한다.
  - 순차 굴착은 `excavation_sequence`, `excavation_stages`, `excavations`, `stages`, 단일 `tunnel` 또는 기존 DLO `geometry.tunnel`을 읽는다.
  - 단위는 명시된 `length_unit`/`unit`/`units.length` 또는 식별 가능한 DLO 형식만 허용한다.
  - 누락 단위, 미지원 단위, 충돌하는 단위, 누락 경계면, 누락 중심, 중복 source ID, 비유효 형상은 `OperationResult.FAILED`로 거부한다.
- `src/rockblocks/adapters/input/__init__.py`
  - JSON, DLO, CSV, 파일 디스패치 구현체와 `ModelInputBundle`을 패키지 공개 항목으로 내보냈다.
- `src/rockblocks/__init__.py`
  - 루트 패키지에서 S1 입력 어댑터와 입력 번들 자료형을 공개했다.
- `spec/2026-12-10/Subproject_Paper_IO_Viz_Plan.md`
  - S1 구현 완료 상태를 현재 계획에 기록했다.

## 주요 자료형

- `ModelInputBundle`
  - `source_model`: 변환된 `SourceModel`
  - `excavation_requests`: 변환된 `ExcavationRequest` 순서
  - `source`, `excavations` 속성을 호환용 단축 속성으로 제공한다.
- `JsonModelReader`
  - `read(path)`: `SourceModel`
  - `read_bundle(path)`: `SourceModel`과 굴착 시퀀스를 함께 읽는다.
  - `read_scenario(path)`: `read_bundle()` 별칭
  - `read_excavation_sequence(path)`: 굴착 시퀀스만 읽는다.
- `CsvJointReader`
  - 기존 `base_source_model`, 명시적 `exterior`, 또는 CSV 도메인 열을 기반으로 절리 목록을 읽는다.
  - DLO 호환 평면 CSV는 `joint_id/source_id/id`, `center_x/center_y/center_z`, `dip_deg/dip_direction_deg`, `radius`를 지원한다.
- `FileModelReader`
  - 확장자 기반으로 `.json`과 `.csv`를 디스패치한다.

## 실제 호환 확인

- 기존 `example_hdcloudjnt_tundemo_204.json`
  - 단위 해석: `m`
  - 암반 경계면: 6개
  - 절리 변환: 26개
  - 굴착 시퀀스: 1단계
  - JSON 단독 읽기와 입력 번들 읽기 모두 성공했다.
- 기준 `SourceModel`을 사용한 CSV 절리 목록 한 건 읽기 성공했다.
- 누락 단위와 `ft` 단위 거부를 직접 확인했다.
- 명시된 `m` 단위와 `box3d.min_xyz/max_xyz` JSON 읽기 성공했다.

## 검증 상태

- 테스트 파일을 추가하거나 수정하지 않았다.
- 독립 테스트 스위트 또는 `pytest`를 실행하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: PASS
- 예시 DLO JSON 직접 읽기 스모크: PASS
- 기준 소스 모델 기반 CSV 읽기 스모크: PASS
- 누락·미지원 단위 거부 스모크: PASS
- 도메인 JSON과 상자 경계면 생성 스모크: PASS

## 다음 작업

- 독립 검증자가 JSON/CSV 라운드트립 및 오류 입력 거부 단위 테스트를 작성·실행한다.
- S2 정량 평가 지표 추출기는 아직 구현하지 않았다.
- 테스트 실행이나 실제 굴착·재구성·시뮬레이션은 이번 S1 범위에 포함되지 않았다.
