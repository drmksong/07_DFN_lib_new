# Phase 6 Implementation Plan — 방식 B (100% 순수 C++ 전체 포팅 + 해석기 연동)

- **작성일**: 2026-12-18
- **착수 조건**: Phase 5(방식 A: C++ 코어 + 단일 실행파일) 완료 및 학술/실모델 검증 안정화 이후, 충분한 개발 여건·공수 확보 시 착수.
- **목표**: Python 런타임 의존성을 완전히 제거한 **순수 네이티브 C++20 엔진·CLI·GUI·SDK(`librockblocks`)** 를 구축하고, 외부 DEM/DDA 해석기 어댑터까지 직접 연동한다.

---

## 단계별 세부 계획

### P6-0 — 순수 C++ 아키텍처 및 CMake/의존성 체계 확정
- `CMake` + `vcpkg`/`conan` 기반 크로스플랫폼 빌드 파이프라인(macOS Apple Silicon / Windows / Linux) 구성.
- 외부 라이브러리 확정:
  - JSON/설정: `nlohmann/json`
  - DXF 입력: `libdxfrw` (또는 자체 경량 DXF 파서)
  - 솔리드/불리언: 네이티브 OpenCASCADE C++ (`TKBRep`, `TKBO`, `TKBool`, `TKTopAlgo`, `TKPrim`)
  - 가시화: VTK C++ (`vtkXMLPolyDataWriter`, `vtkXMLMultiBlockDataWriter`) + Qt6 C++
  - 병렬화/테스트: OpenMP + `Catch2` / `GoogleTest`

### P6-1 — 입출력·정규화·정량 지표 어댑터 순수 C++ 이식
- `model_io.py` (JSON/DXF 입력 파서 및 스키마 검증), `normalization`, `metrics.py` (`metrics.json`, `metrics.csv`, `result_bundle`)를 순수 C++로 이식.
- Phase 5의 C++ 코어 엔진(`intersections`, `reconstruction`, `verification`, `reference_oracle`)과 Python FFI 없이 네이티브 C++ API로 직접 연결.

### P6-2 — 네이티브 OpenCASCADE C++ 터널 굴착 완전 전환
- Phase 5까지 `cadquery`/`OCP`를 거치던 부분을 순수 OCCT C++ API(`BRepBuilderAPI_MakeFace`, `BRepAlgoAPI_Cut`, `BRepCheck_Analyzer`) + OpenMP 병렬 워커로 완전 전환.
- `CandidateBlockSystem` ↔ `TopoDS_Shape` 변환 메모리 수명·예외 안전성 검증.

### P6-3 — VTK C++ / Qt6 C++ 뷰어 및 네이티브 바이너리·SDK 패키징
- `export.py` (`.vtp`, `.vtm`)와 `qt_viewer.py` (4색 블록·투명도·자유면/절리 토글)를 VTK C++ + Qt6 C++로 이식.
- Python 의존성 제로의 초경량 네이티브 실행파일(`rockblocks-cli`, `rockblocks-gui`) 및 외부 솔버 링크용 정적/동적 라이브러리(`librockblocks`) 패키징.

### P6-4 — C++ 테스트 스위트 이식 및 전수 동등성 검증
- 기존 `pytest` (`T00`–`T05`, `P0`–`P4`, `M1`–`M3`, `tundemo_204`, `368`) 회귀 테스트를 `Catch2`/`GTest`로 이식.
- Phase 5(Python+C++ 하이브리드) 출력과 Phase 6(순수 C++) 출력 간 블록 수·체적·경계면 면적·계보·진단 코드 100% 일치 검증.

### P6-5 — 외부 해석기(DEM/DDA) 어댑터 연동
- 외부 DEM/DDA 해석기 입력 사양 확정 후 어댑터 구현.
- 초기 인접성(`JOINT_INTERFACE`)과 동적 접촉 분리, 굴착 자유면(`EXCAVATION_FREE_FACE`), 내재 절리 패치(`EmbeddedFracturePatch`), 굴착 단계 계보(`lineage`) 매핑 및 검증.
