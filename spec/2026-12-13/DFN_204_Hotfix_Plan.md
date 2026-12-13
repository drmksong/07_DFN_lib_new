# 실전 다중 원판 DFN(`example_hdcloudjnt_tundemo_204`) 엔진 결함 수정 계획

- 작성일: 2026-12-13
- 기준 회귀 테스트: [test_dfn_204_regression.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/tests/system_verification/test_dfn_204_regression.py) (`2 failed` — 빨간 기준선 확보 완료)
- 역할 분담: **코파일럿**(원인 분석 기반 프로덕션 코드 수정 + `Hotfix_Handoff.md` 작성) / **안티그래비티**(독립 회귀 검증 + 전체 262건 통과 확인)

---

## 1. 발견된 2가지 결함 및 수정 대상

### 결함 1 — 직선 모서리 위 2-면 공유 꼭짓점(`degree-2`)의 `NONMANIFOLD_BOUNDARY` 오판정
- **재현 테스트**: `test_regression_dead_end_joint_degree2_edge_vertex` (`known_joints[:6] + [known_joints[7]]`)
- **현재 증상**: `Vertex 17 does not form a 2-regular face cycle` (`stage: verification.topology_checks`)
- **원인**:
  - 미관통 절리(`J0008`)가 암반 모서리(`y=10, z=10`)를 스치고 내부에서 끝나면, 블록은 1개로 유지되지만 해당 모서리가 꼭짓점(`Vertex 17`)에서 2개 선분으로 나뉩니다.
  - [topology_checks.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/verification/topology_checks.py#L301)의 `if len(link) < 3` 검사가 `2개 면만 공유하는 직선 모서리 위 분할 꼭짓점(len(link) == 2)`을 비다양체로 거부하고 있습니다.
- **수정 계획**:
  - `src/rockblocks/verification/topology_checks.py`: 꼭짓점에 연결된 면 링크(`link`)가 2개 면 사이를 2개 모서리로 잇는 **직선 모서리 분할 꼭짓점(`len(link) == 2`, 두 반모서리가 공선/반대 방향)** 인 경우 정상 2-다양체 경계로 허용하고, 실제 비다양체(예: 1개 면, 3개 이상 면이 비정규로 얽힘, 분리된 2개 이상의 사이클)는 기존처럼 `NONMANIFOLD_BOUNDARY`로 차단.
  - *(선택 검토)* `EdgeNetwork` / `face_arrangement`에서 미관통 절리로 인해 불필요하게 남은 직선 모서리 분할 꼭짓점 정리 여부도 검토.

### 결함 2 — 다중 교차·미관통 원판 DFN에서 `face_tracing` 블록 분할 누락 및 `INTERFACE_INCONSISTENCY`
- **재현 테스트**: `test_regression_example_tundemo_204_full_26_joints_and_tunnel` (`examples/example_hdcloudjnt_tundemo_204.json` 전체 26개 절리 + 38각형 터널)
- **현재 증상**: `Single-sided face 1 lacks ORIGINAL_EXTERIOR or EXCAVATION_FREE_FACE boundary role` (`stage: topology.interfaces`)
- **원인**:
  - `reconstruct`에서 `block 0`, `block 1`, `block 2` 3개 블록이 추적되었으나, `J0007`이 `J0010`에 의해 `face 0`과 `face 1`로 분할된 상태에서 `block 0`과 `block 1`은 `face 0`을 공유하고 `block 2`만 `face 1`을 사용하여 `face 1`이 단면(single-sided)으로 남았습니다(`block 1`과 `block 2`가 `box_Z_MAX`의 `face 14`도 중복 사용).
  - 복잡한 다중 교차·미관통 원판 절리망에서 [face_tracing.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/src/rockblocks/reconstruction/face_tracing.py) / `face_arrangement`가 인접 셸·블록을 모두 닫지 못하거나 면 분할/방향 추적이 누락되고 있습니다.
- **수정 계획**:
  - `src/rockblocks/reconstruction/face_tracing.py` (및 필요 시 `face_arrangement` / `shell_builder` / `interfaces.py`):
    1. 다중 원판 절리가 공면·교차·미관통으로 얽힐 때 분할된 면(`face 0`, `face 1` 등)의 양쪽 반공간 셸이 누락 없이 생성되고, 동일 외곽 면(`face 14`)이 겹치는 비유효 블록이 생기지 않도록 추적 로직 보완.
    2. `example_hdcloudjnt_tundemo_204.json` 전체 26개 절리 재구성 → 38각형 터널 굴착 → 검증 게이트 `PASS`까지 완료되도록 수정.

---

## 2. 검증 및 합격 기준

1. `pytest -v tests/system_verification/test_dfn_204_regression.py` → **2 passed**
2. `python -m compileall -q src tests` → **PASS**
3. `pytest -q tests` → **262 passed** (기존 260건 회귀 0건, `SKIPPED` 0건)
4. 실제 CLI 실행 확인:
   ```sh
   PYTHONPATH=src /Users/myungkyusong/.conda/envs/dlo-cq/bin/python -m rockblocks.cli \
     examples/example_hdcloudjnt_tundemo_204.json \
     --output out/rockblocks_examples_204 \
     --export-result-bundle
   ```
   정상 종료(`status: success`) 및 `out/rockblocks_examples_204/vtk/visualization.vtm` 생성 확인.
