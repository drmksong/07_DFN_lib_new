# 서브 프로젝트 작업 계획: 논문용 입출력·정량 평가·3D 가시화

- 작성일: 2026-12-10
- 성격: **서브 프로젝트** (P0~P4 핵심 DFN 블록 검출 엔진 완료 후, 논문 원고 작성을 위한 입출력·정량 평가·3D 가시화 연동)
- 상태: **계획 수립 완료 (구현 대기 — 다음 작업일 착수 예정)**
- 기준 코드:
  - 입력 Protocol: [model_io.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/adapters/input/model_io.py) (`ModelReader`)
  - 가시화 Protocol: [export.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/adapters/visualization/export.py) (`VisualizationExporter`)
  - 결과 번들 I/O: [result_io.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/adapters/output/result_io.py) (`BundleResultReader` / `BundleResultWriter`)

---

## 1. 목적 및 범위

P5(C++ 가속) 및 P6(해석기 연동)는 추후 진행하고, 현재 완료된 P0~P4 기능을 기반으로 **논문 실험 재현, 정량 결과 집계, 3차원 모델 가시화**를 일관되게 수행할 수 있는 입출력 및 평가 파이프라인을 구축한다.

- **핵심 원칙**:
  - 기존 P0~P4 도메인 계약과 승인/검증 불변식을 수정하지 않고 어댑터·평가 레이어로 연결한다.
  - 논문 실험 입력 1세트로부터 `재구성/굴착/절리 재배치 → 정량 지표 집계 → 3D 가시화 파일 출력`까지 재현 가능해야 한다.

---

## 2. 착수 전 확인 사항 (다음 작업일 첫 결정 항목)

1. **주력 3D 가시화 도구**: ParaView(`.vtp` / `.vtm`), PyVista, Blender/CAD(`.obj` / `.stl`) 중 우선 대상 확정
2. **입력 파일 형식**: JSON / CSV / 기존 DFN 생성기 출력 형식 지원 범위 확정
3. **논문 대표 시나리오 목록**: 단층/절리 교차, 원형·타원형 절리, 다단계 터널 굴착 등 논문 Figure/Table 대상 케이스 정의

---

## 3. 단계별 작업 계획

### S1 — 입력 어댑터 (`ModelReader` & 굴착 시나리오 로더)
- **대상**: `src/rockblocks/adapters/input/model_io.py` (및 필요 시 시나리오 로더 모듈)
- **내용**:
  - JSON / CSV 등으로부터 암반 외피(`Box3D` 또는 다면체 면 목록), 절리 집합(중심, `dip/dip_direction` 또는 법선, 크기, 형상 `polygon`/`rectangle`/`circle`/`ellipse`), 순차 굴착 단계(`ExcavationRequest` / `tunnel_profile_to_solid` 파라미터)를 파싱해 `SourceModel` + 굴착 시퀀스로 변환.
  - 잘못된 단위, 누락 필드, 비유효 형상 입력 시 명확한 `OperationResult.FAILED` 진단 반환.
- **검증**:
  - 다양한 입력 형식 라운드트립 및 오류 입력 거부 단위 테스트.

### S2 — 정량 평가 지표 추출기 (Paper Benchmark Metrics)
- **대상**: `src/rockblocks/adapters/output/` (또는 전용 평가 모듈)
- **내용**:
  - `ValidatedBlockSystem`, `FractureEmbeddingResult`, `BlockLineageEntry`, `verification_report.json` 및 단계별 실행 시간(`perf_counter`)을 입력받아 논문 표·그래프용 요약 지표 생성 (`metrics.json` / `metrics.csv`).
  - 주요 지표:
    - 블록 수, 블록 체적 통계(최소·최대·평균·총합), 암반 체적 보존 오차($\Delta V$), 오목/공동 포함 블록 수
    - 경계 역할별(`ORIGINAL_EXTERIOR`, `JOINT_INTERFACE`, `EXCAVATION_FREE_FACE`) 면 개수 및 면적
    - 절리 재배치 면적 수지(입력 면적 대비 `INTERNAL` / `SHARED` / `BOUNDARY` 합계 및 보존율)
    - 굴착 계보(`unchanged`, `modified`, `split`, `removed`) 분포 및 검증 게이트 `PASS` 여부
- **검증**:
  - 기준 시나리오(`T01`, `SV-X05`, 순차 터널 굴착 등)의 수치 일치성 검증 테스트.

### S3 — 3D 가시화 어댑터 (`VisualizationExporter` 구현)
- **대상**: `src/rockblocks/adapters/visualization/export.py` (및 포맷별 writer)
- **내용**:
  - 내부 `triangulate_polygon_with_holes_2d`를 이용해 볼록·오목·구멍 있는 면을 삼각 메쉬로 변환.
  - **VTK XML (`.vtp` / `.vtm` 멀티블록)** 내보내기(외부 의존성 없는 순수 Python 구현 우선 검토):
    - 블록 셸(블록 ID, 체적, 계보 상태 스칼라 포함)
    - 경계면/공유면(경계 역할 스칼라 포함)
    - 재배치된 절리 패치(`INTERNAL`, `SHARED`, `BOUNDARY` 스칼라 및 원본 절리 ID 포함)
  - 필요 시 보조 포맷(`.obj` / `.stl`) 추가.
- **검증**:
  - 생성된 `.vtp` / `.vtm` 파일 구조 유효성, 정점/삼각형 수 및 면적 합 일치성, 구멍 있는 면/공동 블록 정상 출력 검증 테스트.

### S4 — 논문 실험 일괄 실행 및 종단 검증
- **내용**:
  - 입력 파일 → 실행(`reconstruct` / `excavate_sequence` / `embed_fractures`) → 정량 지표(`metrics.csv`/`json`) → 3D 가시화 번들(`ExportManifest`)을 한 번에 생성하는 실행 스크립트/CLI/API 연결.
  - 대표 논문 시나리오 2~3종 종단 간 통합 테스트 작성 및 전체 `pytest -q` 회귀 확인.

---

## 4. 완료 기준

1. `ModelReader` 구현체로 JSON/CSV 기반 암반·절리·굴착 입력을 로드하여 실행할 수 있다.
2. 정량 평가 지표가 JSON/CSV로 자동 추출되며 체적·면적 수지가 기존 검증 결과와 일치한다.
3. `VisualizationExporter`가 블록·경계면·절리 패치 속성을 포함한 3D 가시화 파일을 생성하고 단위/통합 테스트를 통과한다.
4. 기존 P0~P4 테스트(245개)에 회귀가 없다.
