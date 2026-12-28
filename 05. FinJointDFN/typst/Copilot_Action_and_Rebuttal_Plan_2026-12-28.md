# `diagnose report2.md` 검증·반론 및 코파일럿 실행 지시문 (2026-12-28)

- **기준 원고**: [main_fjblock3.typ](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/05.%20FinJointDFN/typst/main_fjblock3.typ) / [main_fjblock3.pdf](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/05.%20FinJointDFN/typst/main_fjblock3.pdf) (`27`쪽)
- **검토 대상**: [diagnose report2.md](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/05.%20FinJointDFN/typst/diagnose%20report2.md)

---

## 1. 사실 검증 결과: 실제 유효 지적 vs. PDF 추출 오탐(반박 가능)

직접 소스(`main_fjblock3.typ`), 렌더링 이미지(23–24쪽), 실측 번들(`tundemo_204_brep` vs. `tundemo_204_m1`)을 대조한 결과입니다.

### A. `diagnose report2.md`의 사실 오인 / PDF 텍스트 추출 오탐 (수정 불필요)
| 보고서 지적 | 실제 확인 결과 | 판정 |
|---|---|---|
| *"BRep이 과분할된 면을 많이 생성해 OCCT가 2.6배 느려진 것 아닌가?"* | 실측 번들 비교: **BRep `2,294`면 (`3,738` face-uses, `1,247`정점)** vs. **BSP&Merge `2,633`면 (`4,329` face-uses, `1,456`정점)**. **오히려 BRep의 면 수가 14.8% 적고 더 간결함.** | **반박 가능** (단, 실제 2.6배 차이 원인은 로그/프로파일링으로 1회 확인해 5.1절에 해명 필요) |
| Table 4 `6.539.201` 마침표 오타 | `main_fjblock3.typ:L493` 실제 텍스트는 `6,539.201` (쉼표 정상, 23쪽 렌더링 확인) | **PDF 추출 오탐** |
| Table 4 `S2` `0.001 /` 뒤 빈칸 | `main_fjblock3.typ:L483` `[0.001 / —]`로 줄바꿈된 em-dash 존재 (단, 한 줄 정리 권장) | **줄바꿈 오인** |
| Table 5 각주 `j` 누락 | `L520`(`1,103#super[j]`), `L523`(`557#super[j]`) 정상 존재 (24쪽 렌더링 확인) | **PDF 추출 오탐** |
| `then n = 134`, `\Omega` 누락, `x` 누락, 그리스 문자 `Εxcavation` | 모두 `main_fjblock3.typ` 원문(`L555`, `L145`, `L297/373`, `L183`)에서 정상 ASCII/Typst 수식 확인 | **PDF 추출 오탐** |

### B. 실제로 확인된 유효 지적 (반드시 수정/보강 필요)
1. **Table 5 실제 레이아웃 겹침 및 각주 오배치 (24쪽 실물 확인)**:
   - 마지막 행 `This study (BRep+BSP&Merge)`에 공백이 없어 줄바꿈이 안 되며 `Non-Convex` 열의 `Yes`와 **실제로 겹침**.
   - `Rock Bridge` 열에 붙은 각주 `h`(*Opt-in repair disabled...*)가 잘못된 열에 남아 있고, `Zheng et al. (2016)`의 `Curved / UED` 열에 `Exact^c`가 들어가 있음(`Poly.^c`가 정확).
2. **OCCT 굴착 2.6배 시간 차이(`3,494.3 s` vs. `1,353.7 s`) 및 검증 60.2% 병목 원인 미기재**:
   - BRep이 면 수가 더 적은데도 OCCT 굴착 단계가 2.6배 오래 걸린 실제 원인(사후 재검증 포함 여부, OCCT fallback 호출 횟수, 블록 순회 순서 등)과 검증 `60.2%` 병목의 코드 원인이 `5.1`절에 빠져 있음.
3. **Section 3에 4-Way 기권 게이트(`UNCERTAIN`/`UNSUPPORTED`) 판정 기준식 부재**:
   - 현재 코드에 구현된 허용오차·회색 구간(`1e-9 m`, `1e-9 rad`, `[ε, 10ε]`, `1e4 m` 등)을 Section 3에 명시하지 않아 결과 섹션의 수치가 사후적으로 보임.
4. **지반공학적 저널(*Computers and Geotechnics*) Scope 보강 & `Fig. 1` 문구 긴장**:
   - `Fig. 1` 하단의 `"ready for discontinuum solvers"`가 본문 `5.2`절(슬리버는 Layer 2 후처리 필요)과 미묘하게 충돌.
   - 기존 `tundemo_204` 데이터만으로 계산 가능한 **자유면 노출 블록(잠재 낙반/경계 블록)의 유한절리 vs. 무한평면 정량 비교** 1문단을 추가하면 DEM/DDA 없이도 지반공학적 기여가 크게 강화됨.
5. **저장소 메타(`LICENSE`, `README.md`) & `Fig. 14(b)` 하드코딩 상수**:
   - 투고 전 공개 저장소에 `LICENSE`·`README.md`를 추가하고, `generate_fig14_scientific.py`의 `219.17 s` 상수를 실측 JSON 로드 방식으로 정리 필요.

---

## 2. 해야 할 부분 (DO) vs. 하지 말아야 할 부분 (DO NOT)

### ✅ 해야 할 부분 (DO — 투고 전 고효율 필수 작업)
1. **Table 5 겹침·각주 수정 & Table 4 줄바꿈 정리** (5분)
   - `This study (BRep + BSP&Merge)` 줄바꿈 가능하게 수정, 각주 `h`를 방법명 열로 이동, `Zheng2016` `Curved/UED` 열을 `Poly.#super[c]`로 정정, `Table 4` `S2` 시간 열 한 줄 정리.
2. **OCCT 2.6배 시간 차이 & 검증 `60.2%` 병목 원인 코드 확인 후 `5.1`절 보강** (30분)
   - BRep(`2,294`면)이 BSP&Merge(`2,633`면)보다 오히려 면 수가 14.8% 적다는 실측 사실을 바탕으로, `occt_carving` 단계 로그/코드를 점검해 2.6배 차이의 실제 원인을 규명하고 `5.1`절에 1문단 추가.
   - 검증 `60.2%` 병목이 선형 `BoundingBoxIndex` 및 쌍별(pairwise) 겹침/자기교차 검사에 기인함을 2문장으로 명시.
3. **Section 3(`3.4` 또는 `3.6`)에 현재 구현된 4-Way 기권 판정 기준표/수식 추가** (20분)
   - 코드 변경 없이 실제 `config.py` / `verification/`에 구현된 임계값과 `SUCCESS / FAIL / UNCERTAIN / UNSUPPORTED` 분기 규칙을 작은 표(또는 수식)로 투명하게 명시.
4. **지반공학적 응용 1문단 추가 + `Fig. 1` 하단 문구 조정** (30분)
   - 기존 `tundemo_204` 산출물(`UnBlocks_gen` 1,103블록 vs. 본 연구 557블록, `EXCAVATION_FREE_FACE` 417면)을 이용해 **"터널 자유면 노출 블록 수·총 체적 및 가상 절단으로 인한 허위 노출 블록 증가량"**을 계산해 `4.5`절 또는 `5.4`절에 1문단 추가(역학 솔버 실행 불필요).
   - `Fig. 1` 하단 박스의 `"ready for discontinuum solvers"` → `"verified geometric ground truth for Layer-2 solver conditioning"`으로 완화.
5. **재현성 정비** (20분)
   - `generate_fig14_scientific.py`의 `219.17 s` 등 6개 단계 시간 상수를 `out/paper_verification/`의 실측 JSON 파일에서 읽도록 변경.
   - 루트에 `LICENSE`(MIT 또는 BSD-3 택1) 및 `README.md` 초안 작성.
6. *(선택 — 시간 여유 시)* **소규모 확률론적 DFN 생존율 테스트 (`k = 30`, 10–20회 실현)**
   - 기존 코드 그대로 간단한 스크립트로 `SUCCESS / UNCERTAIN / UNSUPPORTED` 비율만 집계해 `5.3`절에 2–3문장 보강(단, 대규모 `k > 50` 성능 벤치마크는 하지 않음).

### ❌ 하지 말아야 할 부분 (DO NOT — 이번 투고 범위에서 배제·반박)
1. **DEM/DDA/FEM 동적 해석 또는 구체적 `SolverAdapter` 신규 구현 금지**
   - Layer 1/2 책임 분리 철학을 훼손하며, 접촉강성·타임스텝·볼록분할 변수가 개입해 논문 초점이 흐려짐. (Cover Letter + 위 4번 자유면 노출 블록 비교로 Scope 방어)
2. **`UNCERTAIN` 공차 정책의 코드 변경·무차원 수식 재캘리브레이션 금지**
   - `src/` 공차를 바꾸면 기존 `283/283`, `59/59`, `n = 134`, `Fig. 8–14` 전체 재검증이 필요함. 현재 구현된 기준식을 Section 3에 정확히 문서화하는 것으로 충분.
3. **`k = 50, 100, 200+` 고밀도 확장성 벤치마크 및 C++/Rust 최적화 금지**
   - 1차 투고 일정을 과도하게 지연시킴. `Future work`로 명확히 선언했으므로 심사위원이 Major Revision에서 공식 요구할 때만 수행.
4. **`diagnose report2.md`의 PDF 텍스트 추출 오탐 6건 수정 금지**
   - `6,539.201`, `the n = 134`, `∂Ω`, `about x`, `Excavation`, 각주 `j`는 이미 원문이 정상.
5. **`src/` 핵심 재구성·검증 로직 임의 변경 금지** (오직 읽기·프로파일링·스크립트/원고/문서 정비만 수행).

---

## 3. 코파일럿 전달용 실행 지시문 (복사해서 그대로 사용)

> **[코파일럿 실행 지시문 — `main_fjblock3` 2차 리뷰 반영 및 투고 마감 정비]**
>
> `05. FinJointDFN/typst/main_fjblock3.typ`에 대한 2차 리뷰(`diagnose report2.md`) 결과를 바탕으로, 아래 **허용 범위(DO)**의 작업만 정확하고 최소한의 변경으로 수행해 주세요. **금지 사항(DO NOT)**은 절대 수행하지 마세요.
>
> ### 금지 사항 (DO NOT)
> 1. `src/rockblocks/`의 핵심 기하·위상·공차 정책 알고리즘을 변경하지 마세요(읽기·프로파일링만 허용).
> 2. DEM/DDA/FEM 시뮬레이션이나 구체적 `SolverAdapter`를 새로 구현하지 마세요.
> 3. `k > 50` 대규모 확장성 실험이나 `UNCERTAIN` 공차 재캘리브레이션은 수행하지 마세요.
> 4. `diagnose report2.md`의 PDF 텍스트 추출 오탐(`6.539.201`, `then n = 134`, `∂Ω`, `about x`, `Εxcavation`, 각주 `j` 누락)은 원문이 정상이므로 건드리지 마세요.
> 5. 기존 원본 PNG 파일은 덮어쓰지 말고, Git commit도 실행하지 마세요.
>
> ### 수행 작업 (DO)
> 1. **Table 5 레이아웃·각주 수정 및 Table 4 정리 (`main_fjblock3.typ`)**:
>    - Table 5 마지막 행 `This study (BRep+BSP&Merge)`가 `Non-Convex` 열의 `Yes`와 겹치는 문제를 줄바꿈(`This study (BRep + BSP&Merge)` 또는 2줄 표기)으로 해소하세요.
>    - 각주 `h`(*Opt-in repair disabled...*)를 `Rock Bridge` 열에서 `This study` 셀로 옮기고, `Zheng et al. (2016)`의 `Curved / UED` 열을 `Exact#super[c]` → `Poly.#super[c]`로 정정하세요.
>    - Table 4 `S2: Non-pen. disc` 행의 `Time (s)` 열(`0.001 / —`)이 보기 좋게 표시되도록 정리하세요.
> 2. **OCCT 2.6배 시간 차이(`3,494.3 s` vs. `1,353.7 s`) 및 검증 `60.2%` 병목 해명 (`5.1`절)**:
>    - 이미 실측된 `out/tundemo_204_brep/result_bundle/model.json` (`2,294`면, `3,738` face-uses)과 `out/tundemo_204_m1/result_bundle/model.json` (`2,633`면, `4,329` face-uses)을 비교하면 **BRep이 오히려 면 수가 14.8% 적습니다**.
>    - `occt_carving` 파이프라인 코드와 저장된 실행 로그(`out/tundemo_204_brep/`, `out/tundemo_204_m1/`)를 읽기 전용으로 점검해, BRep 쪽 OCCT 굴착 시간이 2.6배 길어진 실제 원인(예: 사후 검증 포함 시간, OCCT fallback/재시도 횟수, 블록 분할 형상/순서 등)을 사실대로 규명하고 `5.1`절에 1문단으로 명시하세요.
>    - 같은 절에 BRep 검증 단계 `60.2% (219.2 s)` 병목이 선형 `BoundingBoxIndex` 탐색 및 쌍별 겹침/자기교차 판정에 기인함을 1–2문장으로 보강하세요.
> 3. **Section 3에 4-Way 기권 게이트(`UNCERTAIN` / `UNSUPPORTED`) 실제 구현 기준표 추가**:
>    - `src/rockblocks/application/config.py` 및 `src/rockblocks/verification/`에서 현재 구현된 실제 허용오차·임계값(`position_residual_m`, `angle_tolerance`, `degenerate_area_m2`, uncertainty band, coordinate range limit, Core profile 미지원 조건)을 정확히 읽어, 코드 변경 없이 `Section 3.4` 또는 `3.6`에 간결한 표(또는 수식)로 정리하세요.
> 4. **지반공학적 기여 보강(기존 데이터만 사용) & `Fig. 1` 문구 조정**:
>    - 기존 `tundemo_204` 산출물(`out/tundemo_204_brep/result_bundle/model.json`의 `EXCAVATION_FREE_FACE` 및 `UnBlocks_gen` Stage 3 결과)에서 **터널 자유면에 노출된 경계 블록의 개수와 총 체적**을 집계해, 무한평면 가상 절단(`1,103`블록) 대비 유한절리 암교 보존(`557`블록)이 터널 주변 노출 블록 평가에 미치는 정량적 차이를 `4.5`절 또는 `5.4`절에 1문단으로 추가하세요.
>    - `scripts/generate_fig1_v2_svg.py` 하단 박스의 `"ready for discontinuum solvers"`를 `"verified geometric ground truth for Layer-2 solver conditioning"`으로 완화하고 `fig1_system_architecture_v2.svg`/`.png`를 재생성하세요.
> 5. **재현성 정비**:
>    - `scripts/generate_fig14_scientific.py`에 하드코딩된 `k = 26` 단계별 프로파일링 수치(`219.17 s` 등, 합 `364.3 s`)를 `out/paper_verification/` 내 실측 JSON 파일로 분리 저장하고 스크립트가 이를 읽도록 수정하세요(수치 불변 확인).
>    - 저장소 루트에 간결한 `README.md`(실행법·번들 포맷·재현 스크립트 안내)와 `LICENSE` 초안(MIT 기준, 사용자 확인용 표시)을 작성하세요.
> 6. **최종 검증**:
>    - `typst compile main_fjblock3.typ main_fjblock3.pdf`가 오류·경고 0건으로 컴파일되는지 확인하고, Table 5가 포함된 페이지와 `Fig. 1`을 이미지로 렌더링해 겹침이 완전히 해소되었는지 확인한 뒤 변경 내역을 보고해 주세요.

---

## 4. 실행 완료 기록 (`main_fjblock4`, 2026-12-28 20:48:22 +0900)

- `main_fjblock3.typ`은 수정 기준으로 보존하고 현재 작업 트리 내용을 그대로 복사한 `main_fjblock4.typ`을 신규 생성했습니다.
- Table 4 정리, Table 5 줄바꿈·각주 `h` 이동, Section 3의 4-Way 판정표, OCCT/검증 병목 문단, 지반공학적 자유면 노출 통계 문단을 `main_fjblock4.typ`에만 반영했습니다.
- `Fig. 1`은 기존 v2 자산을 덮어쓰지 않고 `fig1_system_architecture_v4.svg/.png`와 `generate_fig1_v4_svg.py`로 분리 생성했습니다.
- `generate_fig14_scientific.py`의 6개 단계 시간은 `out/paper_verification/brep_k26_stage_profile.json`에서 읽도록 변경하고 합계 검증을 추가했습니다.
- 루트 `README.md`와 MIT `LICENSE` 초안을 생성했습니다. LICENSE의 저작권 보유자 표시는 투고 전 사용자 확인이 필요합니다.
- 근거 집계는 저장된 결과 번들에서 수행했으며, 시뮬레이션·DFN 재생성·대규모 실행은 수행하지 않았습니다. 자유면 노출은 99/557블록, 3,032.830 m³(46.38% of remaining volume), 417면으로 확인했습니다.
- 검증: `typst compile main_fjblock4.typ main_fjblock4.pdf` 통과(오류·경고 0건), Python 스크립트 `py_compile` 통과, Fig. 1/Table 4/Table 5/4-Way 표 PNG 렌더링 육안 검사 통과, `src/rockblocks/` diff 0줄.
- 제한: 보관된 비교 자료에 _UnBlocks_#super[_gen_] block-by-block 노출체적 번들이 없어 해당 모델의 자유면 노출 블록 체적은 주장하지 않았습니다.
- 다음 단계: 사용자 검토 후, 필요 시 LICENSE 저작권 보유자 확정 또는 추가 원시 비교 데이터 제공을 승인합니다. 이후 작업은 새 승인 또는 새 지시를 기다립니다.
