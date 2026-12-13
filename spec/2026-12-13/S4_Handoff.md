---
작성 시각: 2026-12-13 12:59 +09:00
단계: S4 - 논문 실험 일괄 실행 파이프라인 및 CLI/API 연결
역할: Copilot은 프로덕션 코드 구현과 핸드오프 작성까지 담당했다.

# S4 구현 핸드오프

## 구현 변경

- `src/rockblocks/application/paper_pipeline.py`
  - JSON/CSV 입력을 읽고 `SourceModel`과 선택적 굴착 시퀀스를 생성한다.
  - `reconstruct`를 먼저 실행하고 성공한 승인 시스템과 작업 모델을 후속 단계에 전달한다.
  - 입력 굴착 시퀀스가 있으면 `excavate_sequence`를 실행하고 단계 계보를 누적한다.
  - 절리와 임베딩 설정이 있으면 `embed_fractures`를 실행한다.
  - S2 `export_paper_metrics`로 `metrics.json`과 `metrics.csv`를 생성한다.
  - S3 `export_vtk_visualization`으로 `.vtm`과 `.vtp`를 생성한다.
  - `export_result_bundle` 옵션을 활성화하면 P4 JSON+NPZ 결과 번들을 선택적으로 생성한다.
  - `launch_qt_viewer` 옵션을 활성화하면 공통 메쉬 번들을 선택적 Qt 뷰어에 전달한다.
  - `perf_counter`로 입력, 재구성, 굴착, 임베딩, 지표, VTK, 결과 번들 및 Qt 단계를 측정한다.
  - 단계별 실패 상태와 진단을 `OperationResult.FAILED` 계열로 보존한다.
- `src/rockblocks/cli.py`
  - `rockblocks-paper` 콘솔 CLI와 `python -m rockblocks.cli` 진입점을 추가했다.
  - JSON/CSV 입력, 출력 디렉터리, 선택적 RunConfig JSON, 결과 번들, Qt 뷰어 옵션을 제공한다.
- `pyproject.toml`
  - `[project.scripts]`에 `rockblocks-paper = "rockblocks.cli:main"`을 등록했다.
- `src/rockblocks/__init__.py`
  - S4 파이프라인 API와 자료형을 루트 패키지에 공개했다.
- `spec/2026-12-10/Subproject_Paper_IO_Viz_Plan.md`
  - S4 구현 완료 상태를 계획에 기록했다.

## 공개 API

- `create_paper_run_config()`
- `load_paper_run_config(path)`
- `run_paper_experiment(input_path, config, *, output_directory, export_result_bundle, launch_qt_viewer, qt_run_app, embed_fractures_after)`
- `PaperPipelineResult`
- `PaperPipelineManifest`
- `PAPER_VERIFICATION_CHECK_IDS`
- `rockblocks.cli.main(...)`

## 기본 실행 산출물

- `paper_pipeline_manifest.json`
- `reconstruct/`
- `paper_metrics/metrics.json`
- `paper_metrics/metrics.csv`
- `vtk/visualization.vtm`
- `vtk/blocks.vtp`
- `vtk/boundary_interfaces.vtp`
- `vtk/fracture_patches.vtp`

선택 산출물:

- `excavation/` 단계 격리 디렉터리
- `embedding/`
- `result_bundle/`
- Qt 뷰어 창

## CLI 예시

```sh
conda run --no-capture-output -n dlo-cq rockblocks-paper \
  /Users/myungkyusong/Documents/Develop/09. DFN/05. DLO ori/src_dlo/cases/example_hdcloudjnt_tundemo_204.json \
  --output /tmp/rockblocks-paper-output
```

옵션:

- `--config RunConfig.json`
- `--export-result-bundle`
- `--qt-viewer`
- `--qt-run-app`
- `--embed-fractures`
- `--no-embed-fractures`

## 검증 상태

- 테스트 파일을 추가하거나 수정하지 않았다.
- 독립 테스트 스위트 또는 `pytest`를 실행하지 않았다.
- 실제 재구성, 굴착 시퀀스, 절리 임베딩 또는 시뮬레이션은 실행하지 않았다.
- `conda run -n dlo-cq python -m compileall -q src`: PASS
- 루트 공개 API import 스모크: PASS
- `python -m rockblocks.cli --help`: PASS
- `git diff --check`: 실행 예정

## 다음 작업

- 독립 검증자가 종단 파이프라인과 CLI를 작은 기준 시나리오에 실행한다.
- 독립 검증자가 단계 시간, 계보 누적, 절리 임베딩, metrics/VTK/결과 번들 산출물을 확인한다.
- Qt 뷰어는 선택적 의존성과 별도 UI 환경에서 검증한다.
