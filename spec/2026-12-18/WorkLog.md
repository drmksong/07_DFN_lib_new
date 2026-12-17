# WorkLog — 2026-12-18

## 1. `tundemo_204` + OCCT 터널 굴착 방법 1 vs 방법 2 최종 교차 검증 완료
- **`out/tundemo_204_brep` (방법 2, B-Rep)** vs **`out/tundemo_204_m1` (방법 1, `infinite-merge`)**:
  - `brep`: `reconstruct` `357.09s`, `excavate_sequence` `3,494.26s`, `paper_metrics` `3.18s`, `vtk` `4.63s`
  - `m1`: `reconstruct` `83.42s`, `excavate_sequence` `1,353.72s`, `paper_metrics` `3.74s`, `vtk` `5.92s`
- **정량 지표 (`paper_metrics/metrics.json`) 100% 일치 확인**:
  - 블록 수(`block_count`): **`557`** == **`557`**
  - 총 체적(`total_m3`): `6,539.200551000006` vs `6,539.200550999999`
  - 최소/최대/평균 체적: `4.21501083866e-08` / `325.65361997158` / `11.74003689587` 일치
  - 터널 자유면(`EXCAVATION_FREE_FACE`): `663.448777 m²` (`417`면) 일치
  - 절리 경계면(`JOINT_INTERFACE`): `6,409.863226 m²` / 외곽 경계면(`ORIGINAL_EXTERIOR`): `2,253.920055 m²` 일치
  - 굴착 계보(`lineage_distribution`): `removed=13, modified=93, split=3, unchanged=458` 일치
- PyVista 좌우 4색 비교 뷰어(`scripts/compare_m1_m2_pyvista.py`)로 시각적 형상 동일성 확인.

## 2. Phase 5 / Phase 6 로드맵 개편
- [00_roadmap.md](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/spec/00_roadmap.md) 갱신:
  - **P5 (방식 A)**: C++20/OpenMP 코어 백엔드 포팅 + Python 어댑터 유지 + PyInstaller/Nuitka 단일 실행파일 배포.
  - **P6 (방식 B, 후속)**: 충분한 여건·공수 확보 후 100% 순수 C++ 전체 포팅 및 DEM/DDA 해석기 연동.
- 세부 계획서 및 연동 스펙 작성:
  - [05_Solver_Integration_Spec.md](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/spec/05_Solver_Integration_Spec.md) (`rockblocks-json-npz`, `p4.v1` 번들 기반 외부 솔버 연동 표준 규격)
  - [Phase5_CPP_Core_Plan.md](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/spec/2026-12-18/Phase5_CPP_Core_Plan.md) (`P5-0` ~ `P5-5`, 방식 A)
  - [Phase6_Pure_CPP_Solver_Plan.md](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/spec/2026-12-18/Phase6_Pure_CPP_Solver_Plan.md) (`P6-0` ~ `P6-5`, 방식 B + DEM/DDA 연동)
