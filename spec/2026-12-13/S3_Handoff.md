---
작성 시각: 2026-12-13 12:49 +09:00
단계: S3 - 3D 가시화 어댑터 및 내장 Qt 뷰어
역할: Copilot은 프로덕션 코드 구현과 핸드오프 작성까지 담당했다.

# S3 구현 핸드오프

## 구현 변경

- `src/rockblocks/adapters/visualization/export.py`
  - 기존 `VisualizationExporter` Protocol을 구체 VTK 구현체와 호환되도록 유지하고 선택적 절리 재배치·굴착 계보 인자를 추가했다.
  - `VtkVisualizationExporter`가 순수 Python으로 `.vtp`와 `.vtm` 멀티블록 데이터를 생성한다.
  - `build_visualization_mesh_bundle()`이 블록 셸, 경계/공유면, 절리 패치 메쉬를 공통 NumPy 삼각 메쉬 자료형으로 구성한다.
  - 블록 셸 메쉬는 `block_id`, `block_volume_m3`, `lineage_change`, `lineage_change_code`, `shell_kind`, `shell_kind_name` 셀 스칼라를 포함한다.
  - 경계/공유면 메쉬는 `face_id`, `boundary_role_code`, `boundary_role` 셀 스칼라를 포함한다.
  - 절리 패치 메쉬는 `patch_index`, `block_id`, `fracture_patch_role_code`, `fracture_patch_role`, `source_joint_id`, `source_joint_id_hash32` 셀 스칼라를 포함한다.
  - 오목 면과 구멍 있는 면은 `_triangulate_polygon_3d()`와 `triangulate_polygon_with_holes_2d()`를 재사용한다.
  - 공동 셸은 외부 셸과 cavity 셸을 블록 메쉬와 체적 계산에 모두 포함한다.
  - 출력은 `blocks.vtp`, `boundary_interfaces.vtp`, `fracture_patches.vtp`, `visualization.vtm`으로 분리한다.
- `src/rockblocks/adapters/visualization/qt_viewer.py`
  - `PyQt6`, `pyvistaqt`, `pyvista`를 모듈 상단이 아니라 `launch_qt_viewer()` 실행 시점에 지연 임포트한다.
  - 블록·경계면·절리 패치 레이어 체크박스와 컬러맵 콤보를 제공한다.
  - 선택적 의존성 누락 시 `QT_DEPENDENCY_MISSING`, `PYVISTAQT_DEPENDENCY_MISSING`, `PYVISTA_DEPENDENCY_MISSING` 진단과 함께 `FAILED`를 반환한다.
  - 의존성이 있을 때만 `QtInteractor`와 PyVista 3D 뷰포트를 생성한다.
- `src/rockblocks/adapters/visualization/__init__.py`
  - VTK 내보내기와 Qt 뷰어 공개 API를 내보낸다.
- `src/rockblocks/__init__.py`
  - 루트 패키지에서 S3 메쉬, VTK 내보내기, Qt 뷰어 API를 공개했다.
- `spec/2026-12-10/Subproject_Paper_IO_Viz_Plan.md`
  - S3 구현 완료 상태를 계획에 기록했다.

## 공개 API

- `VisualizationExporter`
- `VtkVisualizationExporter`
- `VisualizationMeshLayer`
- `VisualizationMeshBundle`
- `build_visualization_mesh_bundle(...)`
- `export_vtk_visualization(...)`
- `QtViewerHandle`
- `build_qt_viewer_bundle(...)`
- `launch_qt_viewer(...)`

## VTK 출력

- `visualization.vtm`
- `blocks.vtp`
- `boundary_interfaces.vtp`
- `fracture_patches.vtp`

모든 출력은 외부 패키지 없이 표준 라이브러리와 NumPy만으로 생성된다.

## Qt 뷰어 동작

- 레이어 토글: 블록 셸 / 경계 역할면 / 절리 패치
- 컬러맵 전환: `viridis`, `turbo`, `jet`, `coolwarm`, `gray`
- 기본 스칼라:
  - 블록: `block_volume_m3`
  - 경계면: `boundary_role_code`
  - 절리 패치: `fracture_patch_role_code`

`run_app=True`가 기본이며 창을 표시한 뒤 Qt 이벤트 루프를 실행한다. 지연 로딩과 미설치 의존성 검사는 핵심 라이브러리 임포트에 영향을 주지 않는다.

## 검증 상태

- 테스트 파일을 추가하거나 수정하지 않았다.
- 독립 테스트 스위트 또는 `pytest`를 실행하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: 실행 예정
- `git diff --check`: 실행 예정
- Qt 런타임 창 검증은 선택적 의존성 환경 및 테스트 범위 밖이므로 이번 세션에서 수행하지 않았다.

## 다음 작업

- 독립 검증자가 `.vtp`/`.vtm` XML 구조, 정점·삼각형 수, 면적 합, 공동 블록 메쉬를 확인한다.
- 독립 검증자가 Qt/PyVista 오프스크린 데이터 어댑터와 미설치 의존성 동작을 확인한다.
- S4 논문 실험 일괄 실행과 종단 검증은 이번 범위에 포함되지 않았다.
