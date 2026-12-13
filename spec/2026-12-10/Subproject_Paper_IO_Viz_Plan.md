# 서브 프로젝트 작업 계획: 논문용 입출력·정량 평가·3D 가시화

- 작성일: 2026-12-10 (2026-12-13 착수 확정)
- 성격: **서브 프로젝트** (P0~P4 핵심 DFN 블록 검출 엔진 완료 후, 논문 원고 작성을 위한 입출력·정량 평가·3D 가시화 연동)
- 상태: **완료 (2026-12-13 S1~S4 전 단계 감사 PASS — 전체 260 passed)**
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

## 2. 확정 사항 (2026-12-13)

1. **주력 3D 가시화 전략 (이원화)**:
   - **외부 고품질 렌더링**: ParaView/PyVista 공용 **VTK XML (`.vtp` / `.vtm` 멀티블록)** 내보내기 (`VisualizationExporter`).
   - **내부 빠른 검수용 뷰어**: **Qt (`PyQt6` + `pyvistaqt`) 내장 3D 뷰어**를 선택적 UI 모듈로 내재화하여 블록·면 역할·절리 패치·굴착 단계를 즉시 확인. (핵심 엔진 기본 의존성은 `numpy`만 유지하고, Qt UI가 없는 헤드리스 환경에서도 기존 테스트가 영향을 받지 않도록 분리.)
2. **입력 파일 형식 (`ModelReader`)**: **JSON (구조화 시나리오, `dlo_ori` 형식 호환 포함) + CSV (대량 절리 목록)** 병행 지원.
3. **논문 대표 시나리오 목록**:
   - 시나리오 1: 직교·경사 절리 교차 블록 검출 + 사후 절리 재배치(`INTERNAL` / `SHARED_INTERFACE` / `EXPOSED`) 및 면적 수지
   - 시나리오 2: 원형·타원형 절리(Baecher 디스크형 DFN) 다각화 블록 검출 및 공동 호스트 블록(`SV-M01`)
   - 시나리오 3: `example_hdcloudjnt_tundemo_204.json` 스타일 다각형/원형 터널 단면의 다단계 순차 굴착 + 절리 재임베딩
4. **역할 분담**: **코파일럿**(프로덕션 코드 구현 + `S*-Handoff.md` 작성, 테스트 수정/실행 제외) / **안티그래비티**(코드 리뷰, 독립 테스트 작성·실행, `S*-Audit_Report.md` 작성)

---

## 3. 단계별 작업 계획

### S1 — 입력 어댑터 (`ModelReader` & 굴착 시나리오 로더)
- **대상**: `src/rockblocks/adapters/input/model_io.py` (및 필요 시 시나리오 로더 모듈)
- **내용**:
  - JSON / CSV 등으로부터 암반 외피(`Box3D` 또는 다면체 면 목록), 절리 집합(중심, `dip/dip_direction` 또는 법선, 크기, 형상 `polygon`/`rectangle`/`circle`/`ellipse`), 순차 굴착 단계(`ExcavationRequest` / `tunnel_profile_to_solid` 파라미터)를 파싱해 `SourceModel` + 굴착 시퀀스로 변환.
  - 잘못된 단위, 누락 필드, 비유효 형상 입력 시 명확한 `OperationResult.FAILED` 진단 반환.
- **검증**:
  - 다양한 입력 형식 라운드트립 및 오류 입력 거부 단위 테스트.
- **S1 상태 (2026-12-13)**: JSON/DLO 형식 호환, CSV 절리 목록, 순차 굴착 시나리오 로더 구현 완료. 테스트 파일 추가·실행은 코파일럿 범위 밖으로 분리했다.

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
- **S2 상태 (2026-12-13)**: 정량 지표 생성·JSON/CSV 저장 구현 완료. 테스트 파일 추가·수정 및 테스트 스위트 실행은 코파일럿 범위 밖으로 분리했다.

### S3 — 3D 가시화 어댑터 (`VisualizationExporter`) & 내장 Qt 뷰어
- **대상**: `src/rockblocks/adapters/visualization/export.py` (VTK writer) 및 선택적 Qt UI 모듈 (예: `src/rockblocks/adapters/visualization/qt_viewer.py` 또는 `rockblocks/ui/`)
- **내용**:
  - 내부 `triangulate_polygon_with_holes_2d`를 이용해 볼록·오목·구멍 있는 면을 삼각 메쉬로 변환.
  - **VTK XML (`.vtp` / `.vtm` 멀티블록)** 내보내기(외부 의존성 없는 순수 Python 구현, ParaView 고품질 Figure 렌더링용):
    - 블록 셸(블록 ID, 체적, 계보 상태 스칼라 포함)
    - 경계면/공유면(경계 역할 스칼라 포함)
    - 재배치된 절리 패치(`INTERNAL`, `SHARED`, `BOUNDARY` 스칼라 및 원본 절리 ID 포함)
  - **내장 Qt (`PyQt6` + `pyvistaqt`) 3D 뷰어**:
    - 동일한 3D 메쉬·스칼라 결과를 Qt 창 내 `pyvistaqt` 뷰포트에 바로 렌더링해 블록/면 역할/절리 패치/굴착 단계를 빠르게 검수(레이어 토글, 컬러맵 전환, 단면 확인).
  - 필요 시 보조 포맷(`.obj` / `.stl`) 추가.
- **검증**:
  - 생성된 `.vtp` / `.vtm` 파일 구조 유효성, 정점/삼각형 수 및 면적 합 일치성, 구멍 있는 면/공동 블록 정상 출력 검증 테스트.
  - Qt 뷰어 데이터 어댑터(메쉬/스칼라 변환) 오프스크린 단위 테스트(헤드리스 환경 안전).
- **S3 상태 (2026-12-13)**: 순수 Python VTK XML `.vtp`/`.vtm` 내보내기와 지연 임포트 Qt 뷰어 데이터 어댑터 구현 완료. 테스트 파일 추가·수정 및 테스트 스위트 실행은 코파일럿 범위 밖으로 분리했다.

### S4 — 논문 실험 일괄 실행 및 종단 검증
- **내용**:
  - 입력 파일 → 실행(`reconstruct` / `excavate_sequence` / `embed_fractures`) → 정량 지표(`metrics.csv`/`json`) → 3D 가시화 번들(`ExportManifest`)을 한 번에 생성하는 실행 스크립트/CLI/API 연결.
  - 대표 논문 시나리오 2~3종 종단 간 통합 테스트 작성 및 전체 `pytest -q` 회귀 확인.
- **S4 상태 (2026-12-13)**: JSON/CSV 입력을 읽어 재구성·굴착 시퀀스·절리 재배치·S2 지표·S3 VTK와 선택적 결과 번들/Qt 뷰어까지 실행하는 파이프라인 API와 `rockblocks-paper` CLI 진입점을 구현했다. 테스트 파일 추가·수정 및 테스트 스위트 실행은 코파일럿 범위 밖으로 분리했다.

---

## 4. 완료 기준

1. `ModelReader` 구현체로 JSON/CSV 기반 암반·절리·굴착 입력을 로드하여 실행할 수 있다.
2. 정량 평가 지표가 JSON/CSV로 자동 추출되며 체적·면적 수지가 기존 검증 결과와 일치한다.
3. `VisualizationExporter`가 블록·경계면·절리 패치 속성을 포함한 3D 가시화 파일을 생성하고 단위/통합 테스트를 통과한다.
4. 기존 P0~P4 테스트(245개)에 회귀가 없다.
