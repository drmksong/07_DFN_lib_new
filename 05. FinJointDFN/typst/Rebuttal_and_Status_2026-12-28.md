# Reviewer Audit Status & Point-by-Point Rebuttal Guide (`main_fjblock3`)

- **작성일**: 2026-12-28
- **대상 원고**: [main_fjblock3.typ](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/05.%20FinJointDFN/typst/main_fjblock3.typ) / [main_fjblock3.pdf](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/05.%20FinJointDFN/typst/main_fjblock3.pdf) (`27`쪽, `1.2 MB`, 오류·경고 0건)
- **기준 문서**: [diagnose report.md](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/05.%20FinJointDFN/typst/diagnose%20report.md), [update instruction.md](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/05.%20FinJointDFN/typst/update%20instruction.md)

---

## Part A. 진단 보고서 전 항목 반영 현황 요약

| # | 진단 보고서 지적 항목 | 현재 상태 | 처리 근거 (`main_fjblock3.typ` / 산출물) |
|---|---|---|---|
| 1 | 제목 유사성(Tian 2026) 및 저널명 오류 | **해소 완료** | 제목 교체 + `Computers and Geotechnics` 확정 |
| 2 | 1:1 parity가 정렬된 체적 비교에 불과 | **실증 해소** | `scripts/verify_spatial_parity_204.py` 실행 → 헝가리안 중심 매칭(`4.78e-15 m`), AABB(`5.33e-15 m`), 인접 그래프 **`1,442/1,442` 완전 동형** 본문 반영 |
| 3 | `134/134` 분류 정확도·`0 misclassifications` 과장 | **해소 완료** | 본문 및 `Fig. 14(d)` SVG 모두 `Diagnostic outcome census (n = 134)` / `structured conformance`로 정정 |
| 4 | `Zero-snapping default` vs. `Degeneracy` 충돌 | **해소 완료** | 본문·`Fig. 1`·`Fig. 5` 전체를 `opt-in repair disabled; deterministic, logged normalization confined to the Degeneracy-Enabled profile`로 통일 (`zero-snapping`·`Degeneracy/P4` **0건**) |
| 5 | `Section 3.7` 동치성 "proof" 과장 & 공통모드 한계 | **해소 완료** | `3.7`절 `conditional equivalence proposition` + exact arithmetic 전제 명시, `5.3`절 공통모드 한계 별도 논의 |
| 6 | `Results and Discussion` 혼재 | **해소 완료** | `Section 4 Results`와 독립 `Section 5 Discussion (5.1–5.4)` 분리 |
| 7 | `Table 5` Conclusion 끼어듦 및 불균형 지표 | **해소 완료** | `placement: none` 고정 + `Curved / UED`, `Max Blocks`, 직접 실행 구분 각주(`i`/`j`) 추가 |
| 8 | `SolverAdapter` 미구현 / `UnBlocks_gen` 언어 오기 | **해소 완료** | `3.5`·`5.2`절 추상 프로토콜 명시, `UnBlocks_gen`을 `Python library with a compiled C++/Coin-OR CLP extension`으로 통일 |
| 9 | 미정의 기호·약어(`P4`, `OCCT`, `AABB`, `UTM`, `VTK`, `minR`, `OBJ`, `DEM`, `DDA`, `LP`) | **해소 완료** | 전체 최초 등장 위치에 풀네임 명시, 일반 숫자 백틱 제거 |
| 10 | BRep(주력) vs. BSP&Merge(오라클) 역할 & `k=26` 속도 역전 | **논리 방어** | `primary finite-extent reconstruction engine`으로 톤 완화 + `5.1`절에서 `O(k³)` 점근 논리 및 Python 프로토타입 한계 명시 (**Part B #1 반박 참조**) |
| 11 | `k > 50` 고밀도 / 확률론적 DFN 확장성 미검증 | **범위 한정·방어** | `Future work`로 명시, 현재 논문 범위를 *유한절리 위상 검증 방법론*으로 명확히 한정 (**Part B #2 반박 참조**) |
| 12 | Layer 1 / Layer 2 분리(하류 DEM/DDA 미연동) | **설계 방어** | `1`, `2.3`, `5.2`절에서 의도적 책임 분리 강조 (**Part B #3 반박 참조**) |
| 13 | 저장소 `LICENSE` 파일·릴리스 태그 부재 | **투고 전 잔여** | 현재 저장소에 `LICENSE`/`README.md`/git tag 없음 (본문 L579에 *to be finalized upon publication* 명시됨) |
| 14 | `Fig. 14(b)` `219.2 s` (`60.2%`) 스크립트 하드코딩 | **코드 잔여** | `generate_fig14_scientific.py` L174에 `2026-12-17` 실측 로그 값이 상수로 기재됨 (재현성 강화 권장) |

---

## Part B. 심사위원/진단 코멘트별 반박 논리 및 답변 초안

아래 반박 논리는 실제 투고 후 심사위원(Reviewer)이 동일한 비판을 제기할 때 **Response to Reviewers**에 바로 활용할 수 있도록 구성했습니다.

### Point 1. BRep이 `k = 26`에서 BSP&Merge보다 느린데 왜 BRep을 주력 엔진으로 두는가?
- **핵심 반박 논리**:
  1. `k = 26`에서의 속도 차이(`145.1 s` 순수 재구성 vs. `83.4 s` 전체)는 **최적화되지 않은 순수 Python 프로토타입의 상수 계수(constant-factor) 차이**이지, 알고리즘적 점근 우열이 아니다.
  2. BSP&Merge는 모든 유한 절리를 도메인 전체로 무한 연장한 뒤 분할하므로, 최악의 경우 중간 볼록 셀 수 $|C|$가 $O(k^3)$으로 폭증한다. 소규모 절리($k \approx 26$)에서는 셀 수가 `747`개에 불과해 빠르지만, 절리 밀도가 커지고 크기가 작은 실제 DFN에서는 메모리·병합 비용이 급격히 비효율적이 된다.
  3. 반면 BRep은 실제 유한 절리가 교차하는 위치에서만 에지·면을 생성하므로 **국부 교차 복잡도에 비례하는 구조적 확장성**을 갖는다. 따라서 아키텍처상 BRep을 주력 유한절리 엔진으로, BSP&Merge를 중소규모 벤치마크·고위험 모델용 보완 오라클로 분리한 설계는 타당하다(원고에서도 `"primary production"` 과장을 제거하고 `5.1`절에서 소규모 속도 역전과 프로토타입 한계를 투명하게 공개했다).
- **영문 답변 초안 (Response to Reviewers)**:
  > We agree that at $k = 26$ (`tundemo_204`), the unoptimized Python BRep prototype is slower than BSP&Merge even when verification overhead is excluded (145.1 s vs. 83.4 s). We have removed all claims of runtime superiority or "production" speed in the revised manuscript (Section 5.1) and clarified that engine role separation is motivated by asymptotic structure rather than small-$k$ Python timing: BSP&Merge extends every finite fracture into an infinite supporting plane, creating intermediate convex cells that can grow combinatorially up to $O(k^3)$ as fracture density increases, whereas BRep constructs topological entities only along actual finite-extent intersections. We explicitly report the current timing inversion and identify empirical $k > 50$ crossover benchmarks and native-code acceleration as future work.

---

### Point 2. 실규모 사례가 `k = 26`(557블록) 1건뿐이며, 수만 블록 규모·확률론적 DFN 검증이 없다.
- **핵심 반박 논리**:
  1. 본 논문의 핵심 기여는 "고속 대용량 C++ 블록 생성기"가 아니라 **"유한절리 암반 블록 식별의 위상 건전성(soundness), 입력 보존, 이중 엔진 교차검증, 14-check 독립 감사 프레임워크"**다.
  2. `tundemo_204`는 단순 합성 정육면체가 아니라 **실제 현장 터널 단면(38꼭짓점 아치형) + 26개 비정규 유한 절리**로 구성된 모델이며, 체적이 **10자리 규모($4.22 \times 10^{-8}$ ~ $325.65\text{ m}^3$)**에 걸쳐 있고 **67개의 비볼록 블록**(예: 굴착면이 전혀 없는 순수 유한절리 오목 블록 `#343`, $V/V_{\text{hull}}=0.77$)을 포함한다.
  3. 실제로 바로 이 `k = 23` 구간에서 스칼라 체적 보존을 통과하고도 블록 1개를 누락시키는 `$10^{-16}$ rad` 핀치 에지 결함이 포착·수정되었다. 즉, 본 논문이 입증하려는 **수치·위상 검증 방법론의 유효성을 검증하기에 충분한 기하학적 복잡도**를 갖추고 있으며, 대규모 확률론적 DFN으로의 확장은 네이티브 코드 최적화와 결합된 후속 연구로 명확히 구분했다.
- **영문 답변 초안**:
  > The primary contribution of this study is a verification-oriented geometric and topological methodology for finite-fracture block reconstruction rather than a high-throughput C++ production mesher. Although `tundemo_204` contains 26 finite joints (567 pre-excavation / 557 post-excavation blocks), it is a real-scale underground tunnel dataset exhibiting ten orders of magnitude in block volume ($4.22 \times 10^{-8}$ to $325.65\text{ m}^3$), 67 non-convex blocks including pure finite-joint concave notches (e.g., Block \#343, $V/V_{\text{hull}} = 0.77$), and subtle float64 pinch-edge degeneracies—one of which ($+10^{-16}\text{ rad}$ at $k = 23$) exposed a real block-dropping defect missed by scalar volume conservation. We have tempered scalability claims throughout the manuscript, added a fair scale column (`Max Blocks`) to Table 5, and scoped large-scale stochastic DFN benchmarks to future native-code work.

---

### Point 3. 실제 DEM/DDA 동적 해석이나 구체적 솔버 어댑터가 없다 (Layer 1/2 분리).
- **핵심 반박 논리**:
  1. 기하 전처리(Layer 1)와 역학 솔버 적합화(Layer 2)를 강제로 결합하면, **슬리버 병합·볼록 분할·강제 스내핑이 입력 절리망을 암묵적으로 변형**해 기하학적 ground truth 감사가 불가능해진다.
  2. 또한 미세 슬리버나 비관통 절리 면적은 명시적 DEM 동해석에서는 타임스텝 때문에 제거 대상이지만, **수리-역학(HM) 유동 경로·암교 파괴 개시·정적 키블록 판정**에서는 반드시 보존해야 하는 물리 정보이다.
  3. 본 연구는 Layer 1의 출력 계약(`rockblocks-json-npz`, `p4.v1` + SHA-256 무결성 + $O(1)$ 접촉 인접성 + 경계 역할 태그 + 계보)을 완전하게 검증·고정함으로써, 다양한 하류 해석기가 각자의 물리 가정에 맞는 Layer 2 어댑터를 안전하게 연결할 수 있는 기반을 제공한다(원고 `1`, `3.5`, `5.2`절에서 `SolverAdapter`가 추상 프로토콜이며 직접 DEM/DDA 시뮬레이션은 범위 외임을 명시했다).
- **영문 답변 초안**:
  > Decoupling verified geometric ground truth (Layer 1) from solver-specific conditioning (Layer 2) is an intentional architectural contribution rather than an omission. Eager small-block merging, convex sub-meshing, or uniform snapping performed inside block identification alters the underlying fracture topology before auditing, making it impossible to distinguish true rock-bridge geometry from preprocessor artifacts—features that are critical in fracture-flow and rock-bridge stability analyses even when explicit DEM dynamics later requires sliver removal. We have clarified in Sections 1, 3.5, and 5.2 that `SolverAdapter` defines an abstract interface contract and that concrete DEM/DDA simulations lie outside the scope of this Layer 1 study.

---

### Point 4. 외부 비교가 무한평면 기반 *UnBlocks*^*gen*에 치중되어 있고, 유한절리 문헌과 직접 비교가 없다.
- **핵심 반박 논리**:
  1. 대표적 유한절리 선행연구(_GeneralBlock_, Jafari et al., Zheng et al., _GeoSMA-3D_, Tian et al.)는 **상용 또는 비공개 학술 코드**로서 실행 가능한 공개 저장소나 표준 입력 데이터가 제공되지 않아 동일 머신 직접 실행이 불가능하다.
  2. 따라서 공개 소스(*SoftwareX*)로 동일 환경에서 재현 실행이 가능한 *UnBlocks*^*gen*을 외부 기준선으로 채택하고, **(Stage 1) 무한평면 동일 조건 1:1 일치 검증(`747 == 747` 블록, `8,000.0 m³`)**으로 입력 변환과 수치 정합성을 먼저 검증한 뒤, **(Stage 2–3) 유한절리 복원(`-180` 가상 절단) 및 오목 터널 굴착(`557` vs `1,103` 블록)의 패러다임 트레이드오프**를 정량 분리했다.
  3. 아울러 `Table 5`에 본 연구가 불리한 항목(`Curved / UED`, `Max Blocks`, 직접 실행 여부)까지 균형 있게 병기해 편향 비교 소지를 제거했다.
- **영문 답변 초안**:
  > Direct runtime execution against published finite-fracture codes (e.g., _GeneralBlock_, _GeoSMA-3D_, and the implementations of Jafari et al., Zheng et al., and Tian et al.) is not possible because their source code and benchmark inputs are closed-source or unavailable. We therefore used the open-source _UnBlocks_^*gen* v1.0 as an executable external baseline: Stage 1 establishes exact apples-to-apples parity on five persistent-plane benchmarks (including `tundemo_204`, 747 == 747 blocks), while Stages 2–3 quantify the paradigm trade-off between high-throughput convex slicing and finite-boundary, non-convex, lineage-preserving reconstruction. Table 5 has been updated to include balanced metrics (`Curved / UED`, `Max Blocks`, and a clear distinction between reported capabilities and directly executed benchmarks).

---

### Point 5. `Zero-snapping` 표현과 `Degeneracy` 프로필 정규화 사이의 긴장, 그리고 `UNCERTAIN` 기권 정책의 실무성
- **핵심 반박 논리**:
  1. 원고 전체와 `Fig. 1`·`Fig. 5`에서 오해 소지가 있던 `"zero-snapping default"` 표현을 제거하고, **"옵트인 보수 스내핑 기본 비활성화 + Degeneracy-Enabled 프로필에서만 결정론적·기록된 정규화(원점 이동, 공면 정렬, 다중면 정점 통합) 허용"**으로 구현과 100% 일치시켰다.
  2. `UNCERTAIN` 기권 정책은 float64 정밀도 한계($t \le 3 \times 10^{-9}\text{ m}$, $\theta = 10^{-5\circ}$, 미중심 대좌표 $\Delta \ge 10^4\text{ m}$)에서 **조용한 오판(silent corruption) 대신 명시적 경고**를 반환하는 안전장치(fail-safe)다. 현업 사용자가 원점 이동(`allow_origin_shift`) 등 명시적 복구 조치를 취할 수 있게 하며, `Fig. 11(c)`에서 원점 이동만으로 UTM 대좌표 허용 범위가 `+1,000×` 확장됨을 실증했다.
- **영문 답변 초안**:
  > We revised the manuscript and Figures 1 and 5 to state the exact implemented policy unambiguously: opt-in repair snapping is disabled by default, while deterministic, logged normalization (origin centering, coplanar alignment, and multi-surface vertex consolidation) is explicitly scoped to the Degeneracy-Enabled profile. Regarding abstention, returning `UNCERTAIN` near float64 precision boundaries ($t \le 3 \times 10^{-9}\text{ m}$, $\theta = 10^{-5\circ}$, uncentered $\Delta \ge 10^4\text{ m}$) is safer than silently collapsing slabs or sealing rock bridges; as shown in Fig. 11(c), explicit diagnostic reporting directly guides actionable remediation such as work-origin centering (+1,000× translation range recovery).

---

### Point 6. 이중 엔진 동치성(`Section 3.7`), 공통모드 오류, 그리고 공간적 1:1 대응
- **핵심 반박 논리**:
  1. `Section 3.7`을 *exact arithmetic 및 일반 위치 가정 하의 조건부 동치 명제(conditional equivalence proposition)*로 격을 정확히 조정했다.
  2. `Section 5.3`에서 두 엔진이 입력 파서·체적 적분·검증 서비스를 공유하므로 **공통모드 오류(common-mode error)를 완전히 배제할 수는 없음**을 솔직히 명시하고, 이를 보완하기 위해 해석해 벤치마크(`T00–T06`, `SV-D01`)를 독립 앵커로 사용했음을 밝혔다.
  3. 기존 체적 정렬 비교의 한계는 신규 검증 스크립트([verify_spatial_parity_204.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/scripts/verify_spatial_parity_204.py))로 완전히 해소했다: 체적 정렬 없이 **3D 체적가중 중심점 헝가리안 매칭**으로 557개 블록의 1:1 공간 대응(중심 거리 중앙값 `4.78e-15 m`, AABB 중앙값 `5.33e-15 m`)과 **`1,442 / 1,442` 블록 인접 그래프 완전 동형**을 입증했다.
- **영문 답변 초안**:
  > We reframed Section 3.7 as a conditional equivalence proposition under exact arithmetic and general-position assumptions, and explicitly acknowledged shared-component common-mode limitations in Section 5.3. To close the spatial-correspondence gap on `tundemo_204`, we added an independent Hungarian centroid-matching audit (`scripts/verify_spatial_parity_204.py`) without sorting by volume, confirming a true 1:1 spatial bijection across all 557 blocks (median centroid distance $4.78 \times 10^{-15}\text{ m}$, median AABB $L_\infty$ error $5.33 \times 10^{-15}\text{ m}$, and exact block-to-block adjacency-graph isomorphism across all 1,442 neighbor pairs).

---

### Point 7. `n = 134` 자가 채점 논란 및 소프트웨어 QA 보고서 톤
- **핵심 반박 논리**:
  1. `n = 134`는 미지 데이터에 대한 분류기 정확도(classifier accuracy)가 아니라, 설계된 4가지 진단 범주(`SUCCESS / FAIL / UNCERTAIN / UNSUPPORTED`)의 **구조화된 적합성 집계(structured diagnostic outcome census)**임을 본문(`4.4`, `5.3`)과 `Fig. 14(d)` 제목·축 라벨에 모두 명확히 정정했다.
  2. 초록에서 세부 테스트 카운트(`283/283`, `59/59`, `49`, `134`) 나열을 제거해 학술 논문 톤을 확보하고, 재현성 추적을 위한 세부 수치는 `Section 4`와 `Table 3`에만 정리했다.
- **영문 답변 초안**:
  > We agree that "classification accuracy" and "0 misclassifications" were overly strong for a designed test suite. Both the text (Sections 4.4 and 5.3) and Fig. 14(d) have been updated to present `n = 134` explicitly as a structured diagnostic outcome census (conformance tally across designed test classes), and detailed QA counts have been removed from the Abstract.

---

## Part C. 투고 전 실제로 남은 최소 작업 (4건)

원고 본문(`main_fjblock3.typ`) 자체의 치명적 결함·미정의 기호·내부 불일치는 **모두 해소**되었습니다. 실제 투고 직전에 남은 항목은 아래 4건뿐입니다.

1. **GitHub 저장소 메타 정비 (필수 — 투고/공개 전)**
   - 현재 루트에 `LICENSE` 파일, `README.md`, `git tag`가 없습니다.
   - 라이선스(예: MIT 또는 BSD-3-Clause) 선택 후 `LICENSE` 추가 및 릴리스 태그 부여 → `main_fjblock3.typ` L579의 `(software license and archived release tag to be finalized upon publication)`를 실제 값으로 교체(또는 심사 기간 중 그대로 유지 가능).
2. **`Fig. 14(b)` 프로파일링 재현성 보강 (권장)**
   - [generate_fig14_scientific.py](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/scripts/generate_fig14_scientific.py#L174-L183)에 `2026-12-17` 실행의 단계별 시간(`219.17 s` 등, 합 `364.3 s`)이 상수로 기재되어 있습니다. 심사위원이 스크립트 코드를 열어볼 경우를 대비해, 해당 실측 JSON 로그를 저장하고 스크립트가 이를 읽도록 바꾸면 완벽합니다.
3. **`main_fjblock3.pdf` (`27`쪽) 최종 페이지 레이아웃 눈검수 (권장)**
   - `Table 5` (`placement: none`), `Discussion`, `Conclusion`, `References` 사이의 페이지 나눔과 여백, `#set text(weight: "extralight")` 인쇄 진하기를 최종 확인.
4. **Major Revision 요청 시 대비 (현 단계 보류 — 합리적)**
   - 만약 심사위원이 실제로 요구할 경우에만 (a) `k = 50, 100` 확률론적 DFN 확장성 실험, (b) `UNCERTAIN` 스케일 인식 무차원 수식 보정을 수행.
