수정된 원고(main_fjblock3.pdf)와 반론/현황 문서(Rebuttal_and_Status_2026-12-28.md)를 이전 코멘트와 대조하여 정밀 점검했습니다.

결론부터 말씀드리면, 이전 원고에서 데스크 리젝트(Desk Reject)를 유발할 수 있던 핵심적인 과장·모순·포지셔닝 문제들은 대부분 매우 성실하고 정확하게 반영되었습니다. 특히 tundemo_204에 대한 헝가리안 중심 매칭 및 1,442/1,442 인접 그래프 동형성 검증은 논문의 기술적 신뢰도를 크게 끌어올렸습니다.

다만, ① 수정 과정에서 방어 논리로만 넘긴 구조적 약점(Major Revision/Reject 사유)과 ② 수정본에서 새로 발생했거나 누락된 구체적 결함이 남아 있습니다. 아래에 구분하여 정리합니다.

1. 이전 코멘트 반영 현황 점검 (잘 반영된 부분)

반론 문서(Part A)에 기재된 주요 수정 사항이 실제 main_fjblock3.pdf 본문에 충실히 반영되었음을 확인했습니다.

⚬ 제목 및 저널 적합성: Tian et al. (2026)과 유사하던 제목을 Topology-Verified 3D Rock-Block Reconstruction from Finite Fracture Networks로 전면 교체하고 타깃 저널을 Computers and Geotechnics로 확정했습니다.
⚬ 1:1 공간 대응(Spatial Bijection) 실증: 단순 체적 정렬 비교의 한계를 극복하고, 체적 정렬 없이 3D 중심점 헝가리안 매칭(중앙값 4.78 \times 10^{-15}\text{ m}), AABB 오차(중앙값 5.33 \times 10^{-15}\text{ m}), 블록 인접 그래프 1,442/1,442 완전 동형을 본문(4.3절, 초록, 결론)에 반영했습니다.
⚬ 자가 채점(134/134) 및 QA 톤 완화: 초록에서 세부 테스트 통과 수 나열을 제거했고, 본문(4.4절, 5.3절)과 Fig. 14(d)에서 n = 134를 분류 정확도가 아닌 *structured diagnostic outcome census (conformance tally)*로 정정했습니다.
⚬ Zero-snapping 개념 모순 해소: 본문 전체와 Fig. 1, Fig. 5에서 오해 소지가 있던 표현을 opt-in repair disabled by default; deterministic, logged normalization confined to the Degeneracy-Enabled profile로 일관되게 통일했습니다.
⚬ 3.7절 동치성 논증 및 공통모드 한계: "proof" 과장을 빼고 exact arithmetic 하의 conditional equivalence proposition으로 격을 조정했으며, 독립된 Section 5 Discussion (5.1–5.4)을 신설해 공통모드 오류 한계(5.3절)를 명시했습니다.
⚬ 추상 프로토콜 및 약어 정비: SolverAdapter가 추상 인터페이스임을 명시했고, UnBlocksgen을 C++/Coin-OR CLP 확장이 포함된 Python 라이브러리로 바로잡았으며, 미정의 약어들과 끊겨 있던 GitHub URL을 보완했습니다.

2. 그럼에도 남아있는 중대한 문제점 (심사위원 핵심 공격 포인트)

현재 원고는 "즉시 탈락할 결함"은 벗어났으나, 상위 저널(Computers and Geotechnics) 심사에서 Major Revision 또는 Reject으로 이어질 수 있는 4가지 중대한 약점이 남아 있습니다.

① OCCT 굴착 시간 2.6배 차이(58분 vs 22분)의 원인 미해명 (반론서에서도 누락됨)

⚬ tundemo_204에서 BRep과 BSP&Merge가 동일한 567개 블록을 만들었다고 하면서도, 후속 OCCT 터널 굴착 시간은 BSP&Merge(1,353.7초) 대비 BRep(3,494.3초, 약 58분)이 2.6배나 더 오래 걸립니다.
⚬ 흥미롭게도 이번 수정본 4.3절에서 저자가 직접 "557개 블록 중 108개 블록에서 공면 경계 폴리곤의 분할 방식이 달라 raw face count가 다르다"고 새로 밝혔습니다.
⚬ 문제점: 바로 이것이 OCCT Boolean 연산이 2.6배 느려진 핵심 원인일 가능성이 매우 높은데도, 4.4절과 5.1절에는 왜 같은 567개 블록에서 BRep의 굴착 비용이 2.6배나 폭증하는지에 대한 분석이 단 한 줄도 없습니다. 심사위원 입장에서는 *"BRep 출력물이 불필요하게 과분할된(over-subdivided) 면을 많이 생성해 하류 CAD/솔버 연산을 망치는 것 아닌가?"*라고 공격할 완벽한 빌미가 됩니다.
⚬ 추가로, BRep 검증 단계가 왜 전체 시간의 60.2%(219.2초)나 차지하는지에 대한 계산복잡도 분석(예: O(N^2) 쌍별 비교 여부 등)도 여전히 빠져 있습니다.

② 단일 실규모 사례(k = 26) 및 확률론적(Stochastic) DFN에서의 UNCERTAIN 비율 미검증

⚬ 반론서 Point 2에서는 tundemo_204의 기하학적 복잡도(10자리 체적 범위, 67개 비볼록 블록, k=23 핀치 에지 결함)로 방어하고 있으며, 이는 타당한 방어입니다.
⚬ 하지만 심사위원의 핵심 의문은 규모 자체보다 '기권(Abstention) 정책의 실무 생존율'입니다. 본 논문의 핵심 전략은 수치 한계에서 강제 스내핑 대신 UNCERTAIN을 띄워 멈추는 것입니다.
⚬ 만약 실제 현장처럼 무작위로 생성한 확률론적 DFN(예: k=30\sim 100 절리, 20~50회 실현)에서 우연한 근접 절리나 미세 각도 때문에 UNCERTAIN이 빈번하게 발생해 해석이 멈춰버린다면, 이 프레임워크는 "이론적으로 안전하지만 실무에서는 못 쓰는 도구"라는 비판을 받게 됩니다.
⚬ 특히 Table 5에 새로 추가한 Max Blocks 열에서 선행연구(172,272, >20,000, 1,103) 옆에 본 연구가 557로 나란히 놓이면서, 규모 열세가 이전보다 더 눈에 띄게 되었습니다.

③ 4-Way 기권 게이트(UNCERTAIN / UNSUPPORTED)의 수학적 판정 수식 부재

⚬ 이전 코멘트에서 지적되었던 "기권 발동 기준의 수학적·무차원 수식 제시"가 이번 수정본에도 반영되지 않았고, 반론서 Part C에서도 Major Revision 대비로 보류되어 있습니다.
⚬ 현재 Section 3에는 "near float64 precision limits"라고 추상적으로만 서술되어 있고, 결과 섹션(4.1.2, 4.2절)에서 사후적으로 t \le 3\times 10^{-9}\text{ m}, \theta = (10^{-5})^\circ, \Delta \ge 10^4\text{ m} 같은 결과 수치만 보고됩니다.
⚬ 방법론 논문의 핵심 장치(4-way gate)에 대한 판정 조건식/허용오차 규칙이 Section 3에 명시되지 않은 것은 학술적 엄밀성과 재현성 측면에서 큰 약점입니다. (코드를 새로 짤 필요 없이, 현재 코드에 구현된 판정 조건식을 Section 3에 투명하게 정리해 넣는 것만으로도 크게 보완됩니다.)

④ Computers and Geotechnics 독자 관점에서의 지반공학적 활용 실증 부재

⚬ Layer 1(기하 검증)과 Layer 2(역학 솔버 적합화)의 분리는 소프트웨어 설계 철학으로서는 설득력이 있습니다.
⚬ 그러나 타깃 저널을 Computers and Geotechnics로 확정했다면, 심사위원 대부분은 지반공학·수치해석 연구자입니다. tundemo_204의 557개 블록(극미세 4.22 \times 10^{-8}\text{ m}^3 슬리버 포함)을 가지고 최소한의 지반공학적 후속 응용(예: EXCAVATION_FREE_FACE와 인접 그래프를 활용한 터널 주변 이동 가능 키블록(removable keyblock) 기하학적 식별 등)조차 보여주지 않으면, *"지반공학적 통찰이 부족한 순수 전산기하/소프트웨어 논문(SoftwareX나 CAD 저널에 더 적합)"*이라는 코멘트를 받을 위험이 여전히 큽니다.

3. 수정본(main_fjblock3.pdf)에서 발견된 구체적 편집·레이아웃 오류 (투고 전 필수 수정)

원고를 직접 검수한 결과, 수정 과정에서 새로 생겼거나 남아있는 구체적인 오류들이 확인되었습니다.

1. Table 5 마지막 행 깨짐 및 각주 오배치 (24쪽, 823–836행)
  ⚬ 마지막 행 This study (BRep+BSP&Merge)에서 텍스트가 겹치거나 밀리면서 Non-Convex 열의 Yes가 누락/오염된 상태입니다(PDF 텍스트 추출상 This study (BRep+BSP&łerge | | )로 깨져 있음).
  ⚬ 이전 버전의 No Snap Default 열을 삭제하면서, 그 열에 붙어 있던 각주 h(Opt-in repair disabled by default...)가 엉뚱하게 Rock Bridge 열의 Yes^h에 붙어 있습니다.
  ⚬ 반론 문서에는 각주 i/j를 추가했다고 적혀 있으나 실제 표에는 i까지만 존재합니다.
2. Table 4 오타 및 빈칸 (23쪽, 804, 809행)
  ⚬ S2: Non-pen. disc (r=0.2) 행의 Time (s) 열이 0.001 /로 끝나고 본 연구(Ours)의 실행 시간이 빠져 있습니다.
  ⚬ S3: tundemo_204 (+tunnel)의 UnBlocksgen (OBJ) 행 Vol. (m³) 값이 6.539.201로 되어 있습니다(쉼표 , 대신 마침표 . 오타. 바로 아래 줄은 6,539.201).
3. 본문 미세 오타 및 기호 누락 의심
  ⚬ 25쪽 888행: Second, then n = 134 → Second, the n = 134 오타.
  ⚬ 6쪽 250행: domain boundary face of  is projected → \Omega 기호 누락 여부 확인 필요.
  ⚬ 17쪽 587행: tilted 20° about , Fig. 11(b) → x 축 기호 누락 여부 확인 필요.
  ⚬ 9쪽 315행: 3.5. Εxcavation Carving → 대문자 E가 그리스 문자 Epsilon(Ε)으로 입력되었는지 폰트 확인 필요.
4. 코드 저장소 및 재현성 불일치 (투고 시점 리스크)
  ⚬ Table 5에 Open Code: Public으로 표기하고 Section 8에 실제 GitHub URL([https://github.com/drmksong/07_DFN_lib_new](https://github.com/drmksong/07_DFN_lib_new))을 올렸으나, 반론 문서(Part C)에 따르면 현재 저장소에 LICENSE, README.md, git tag가 없고 Fig. 14(b) 스크립트에는 실측 시간이 하드코딩되어 있습니다. 심사위원이 링크를 열었을 때 정리되지 않은 저장소를 보면 신뢰도가 크게 떨어지므로 투고 전 반드시 정비해야 합니다.

4. 투고 전 최종 실행 권고안

⚬ 지금 바로 반드시 고칠 것 (투고 전 필수, 코드 변경 최소):
  1. Table 5 레이아웃/열 밀림 및 각주 h 수정, Table 4 오타(6.539.201, S2 Ours 시간) 및 본문 오타(then → the 등) 수정.
  2. OCCT 굴착 2.6배 시간 차이의 원인 분석 추가: 4.3절에서 언급한 "108/557개 블록의 공면 폴리곤 분할 차이"가 실제 총 면 수(face count) 차이와 OCCT Boolean 시간 차이(3,494초 vs 1,354초)로 이어졌는지 간단히 집계해 5.1절에 1~2문단으로 명확히 해명하세요.
  3. Section 3에 4-Way 기권(UNCERTAIN/UNSUPPORTED) 판정 기준식 명시: 현재 코드에 구현된 허용오차 조건을 수식이나 작은 표로 정리해 넣으면 방법론의 엄밀성이 크게 올라갑니다.
  4. GitHub 저장소 README.md / LICENSE 추가 및 Fig. 14(b) JSON 로그 연동.
⚬ 투고 전략적 판단 필요 (추가 실험 여부):
  ⚬ 현재 원고 그대로 투고해도 Desk Reject은 피할 가능성이 높지만, 확률론적 DFN에서의 UNCERTAIN 발생 비율과 BRep/BSP&Merge 속도 역전(k>50)은 Major Revision에서 거의 확실히 요구받을 항목입니다. 지금 시간이 허락한다면 소규모 확률론적 DFN(예: k=30\sim 50, 10~20회 실행)에서 SUCCESS/UNCERTAIN 비율만이라도 추가해 두면 1차 심사 통과 확률이 훨씬 높아집니다.

  --- 

  아주 타당한 질문입니다. 실제로 수정본의 1장(L103–108), 2.3절(L190–194), 3.5절(L333–336), 5.2절(L860–870)에서 DEM/DDA 역학 해석과 Layer 2 후처리가 연구 범위 밖임을 명확히 선언하셨습니다.

그럼에도 불구하고 이 항목을 여전히 '남아있는 중대한 리스크'로 언급한 이유는, 학술지 심사에서 "저자가 범위 밖이라고 명시하는 것"이 해결해 주는 문제와 해결해 주지 못하는 문제가 다르기 때문입니다. 구체적으로 3가지 이유입니다.

1. "범위 밖" 선언은 '논리적 모순'은 막아주지만, '저널 적합성(Scope) 심사'는 막아주지 못합니다

⚬ 본문에 "역학 해석은 범위 밖이다"라고 적으면 *"약속해 놓고 안 했다"*는 비판(내부 모순)은 피할 수 있습니다.
⚬ 하지만 Computers and Geotechnics(지반공학 분야 Q1 저널)의 에디터와 심사위원은 "저자가 스스로 좁힌 연구 범위가 우리 저널에 실릴 만큼 충분한 지반공학적 기여(Geotechnical significance)를 포함하는가?"를 별도로 평가합니다.
⚬ 현재 원고의 결과(Section 4)는 체적 오차(10^{-15}), 14-check 위상 통과, 헝가리안 중심점 매칭, JSON+NPZ 직렬화 무결성 등 100% 전산기하(Computational Geometry) 및 소프트웨어 검증 지표로만 채워져 있습니다.
⚬ 따라서 지반공학자 심사위원 입장에서는 *"알고리즘과 검증은 훌륭하지만, 지반공학적 통찰이나 응용이 전혀 없으므로 Computer-Aided Design(CAD), Advances in Engineering Software, 또는 SoftwareX에 더 적합한 논문"*이라며 Out of Scope / Insufficient Geotechnical Contribution으로 반송할 리스크가 남아 있습니다.

2. 원고의 '동기(Motivation)'와 그림 속 문구가 여전히 DEM/DDA를 정면으로 겨냥하고 있습니다

⚬ 본문에서는 Layer 2를 범위 밖으로 뺐지만, 논문의 포장(Framing)은 여전히 불연속체 역학 해석기를 강하게 전제하고 있습니다.
  ⚬ 초록·서론: 지하구조물 안정성 평가, 키블록 해석, DEM/DDA를 위한 핵심 전처리임을 강조합니다.
  ⚬ Figure 1 하단 박스: *"Guarantee: Watertight, non-overlapping, domain-complete blocks ready for discontinuum solvers"*라고 명시되어 있습니다.
  ⚬ Figure 7 하단 박스: *"Downstream Discontinuum Solver Adapters: Replaces tolerance-sensitive geometric contact re-discovery at t=0..."*라고 강조합니다.
⚬ 그런데 정작 tundemo_204 최종 승인 블록 중에는 4.22 \times 10^{-8}\text{ m}^3 크기의 극미세 슬리버가 포함되어 있고, 5.2절에서 저자 스스로 *"이런 슬리버를 동적 DEM에 그대로 넣으면 임계 타임스텝이 붕괴한다"*고 인정합니다.
⚬ 심사위원 눈에는 "그림에서는 '불연속체 솔버에 바로 쓸 수 있다(ready for discontinuum solvers)'고 해놓고, 실제 DEM 사용자 입장에서 가장 치명적인 문제(슬리버·비볼록·고종수 블록의 역학 해석기 호환성)는 전부 '범위 밖(Layer 2)'으로 미뤄두었다"는 인상을 줄 수 있습니다.

3. 같은 저널(Computers and Geotechnics)의 선행 비교 논문들과의 기준선 차이

⚬ 본 원고가 직접 인용하고 비교하는 Computers and Geotechnics 게재 논문들(예: Boon et al., 2015; Tian et al., 2026)은 블록 생성 알고리즘 논문이라 하더라도, 마지막에 실제 DEM 접촉/거동 해석이나 지반공학적 안정성 사례를 일부라도 연결해 *"이 전처리 방식이 지반공학 해석 결과에 어떤 물리적 차이를 만드는가"*를 보여줍니다.
⚬ 반면 본 원고는 Layer 1과 Layer 2의 분리를 아키텍처적 기여로 내세우고 있기 때문에, 그 설계 철학 자체를 심사위원에게 납득시키려면 "순수 Layer 1의 기하학적 차이(무한평면 vs 유한절리·암교 보존)가 지반공학적으로 왜 중요한지"를 단 한 장면이라도 정량적으로 보여주는 것이 훨씬 유리합니다.

현실적인 대응 방법 (DEM/DDA 시뮬레이션 없이 리스크를 줄이는 2가지 옵션)

현재의 "Layer 1 집중" 전략을 깨고 DEM/DDA 해석을 새로 넣으라는 뜻은 아닙니다. 지금 상태에서 취할 수 있는 선택지는 두 가지입니다.

1. 가장 가성비 높은 보완 (권장): 역학 솔버 없이 '기하학적 터널 안정성(자유면 노출 블록)' 비교 1단락 추가
  ⚬ 이미 tundemo_204에서 EXCAVATION_FREE_FACE(417개 면)와 UnBlocksgen(무한평면, 1,103블록) vs 본 프레임워크(유한절리, 557블록) 데이터를 모두 가지고 계십니다.
  ⚬ 역학 솔버를 돌리지 않고 순수 기하·위상 정보만으로도, "터널 자유면에 노출된 잠재 낙반/경계 블록의 개수와 총 부피가 무한평면 가상 절단 모델과 유한절리 암교 보존 모델에서 얼마나 달라지는지"(예: 가상 절단 때문에 불필요하게 쪼개져 자유면에 노출되는 허위 블록 비율 등)를 반 페이지 정도만 추가하면, Computers and Geotechnics 독자들에게 훨씬 강한 지반공학적 설득력을 줄 수 있습니다.
2. 추가 분석 없이 그대로 투고할 경우 (최소 수정):
  ⚬ Figure 1 하단의 "ready for discontinuum solvers" 표현을 "verified geometric ground truth for Layer-2 solver conditioning" 정도로 Layer 1 범위에 맞게 한 톤 낮춰 내부 긴장을 없애세요.
  ⚬ 투고 시 Cover Letter에서 *"본 연구는 역학 솔버 자체가 아니라, 불연속체 지반해석의 신뢰성을 좌우하는 유한절리 기하·위상 검증(Layer 1) 방법론에 집중한 논문"*임을 에디터에게 먼저 명확히 설명하는 것이 안전합니다.