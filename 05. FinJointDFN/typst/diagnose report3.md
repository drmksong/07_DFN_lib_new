수정된 원고(main_fjblock4.pdf)와 실행 보고서(Copilot_Action_and_Rebuttal_Plan_2026-12-28.md)를 대조하여 최종 점검했습니다.

결론부터 말씀드리면, 이번 main_fjblock4 수정은 매우 성공적이며 이제 투고 가능한(Submission-ready) 완성도에 도달했습니다. 특히 이전 코멘트에서 지적했던 OCCT 굴착 시간 2.6배 역전 문제를 코드/로그 수준에서 재규명하면서, 오히려 논문의 가장 큰 약점이 BRep의 장점(더 간결한 위상 표현과 1.13배 빠른 후속 검증)으로 완전히 뒤집혔습니다.

아래에 ① 잘 반영된 핵심 사항, ② 수정 과정에서 새로 생긴 미세 오류(투고 전 5분 수정 필수), ③ 의도적으로 보류해 둔 잔여 심사 리스크를 정리했습니다.

1. 이전 코멘트 반영 현황 점검 (매우 잘 반영됨)

1. OCCT 굴착 시간 2.6배 역전 문제의 완전한 해소 및 반전 (4.4절, Fig. 14(c), Table 5, 5.1절, 6절)
   ⚬ 실측 번들 대조 결과 BRep(2,294면 / 3,738 face-uses)이 BSP&Merge(2,633면 / 4,329 face-uses)보다 면 수가 14.8% 더 적고 간결함이 확인되었습니다.
   ⚬ 순수 OCCT Boolean 굴착(19.8초 vs 22.0초)과 사후 14-check 재검증(764.3초 vs 867.7초, 전체의 97.5%)을 분리 보고함으로써, 실제 굴착+검증 전체 단계에서 BRep이 784.1초 vs 889.8초로 1.13배 더 빠름을 명확히 입증했습니다.
   ⚬ 검증 병목(60.2% / 97.5%)이 순수 Python 기반의 AABB 후보 생성 및 쌍별(pairwise) 면-삼각형·블록 겹침 검사에 기인함도 5.1절에 정확히 명시되었습니다.
1. 4-Way 기권 게이트 판정 기준표 신설 (Table 1, Section 3)
   ⚬ 코드 변경 없이 현재 구현된 실제 허용오차와 분기 규칙((ε, 10ε], \varepsilon = 10^{-9}\text{ m}, \varepsilon\_\theta = 10^{-9}\text{ rad}, 좌표 범위 > 10^4\text{ m}, 퇴화 면적/체적 10^{-12}, 비활성 옵트인 스냅 한도 10^{-6}\text{ m})을 Table 1로 투명하게 정리했습니다.
1. 지반공학적 해석 보강 및 Fig. 1 문구 긴장 해소 (4.5절, Fig. 1)
   ⚬ Fig. 1 하단 박스를 "Output: Verified geometric ground truth for Layer-2 solver conditioning."으로 완화해 5.2절과의 논리적 긴장을 없앴습니다.
   ⚬ 4.5절에 tundemo_204 터널 자유면(EXCAVATION_FREE_FACE)에 노출된 블록 통계(99/557블록, 17.77%, 잔여 암반 체적의 46.38%인 3,032.830\text{ m}^3, 417면)를 추가하여 역학 솔버 없이도 지반공학적 활용성을 보강했습니다.
1. Table 6(구 Table 5) 레이아웃·각주 오류 완전 해결 & Table 5(구 Table 4) 정리
   ⚬ This study (BRep + BSP&Merge)^h 줄바꿈 겹침이 해소되었고, 각주 h 위치 이동, Zheng et al. (2016)의 Poly.^c 정정, 각주 i/j 구분, Table 5의 0.001 / — 표기가 모두 깔끔하게 정리되었습니다.
1. 재현성 정비
   ⚬ Fig. 14(b) 단계별 시간이 외부 JSON(brep_k26_stage_profile.json)에서 로드되도록 수정되었고, 루트에 README.md와 MIT LICENSE 초안이 생성되었습니다.

(참고: 이전 리뷰에서 PDF 텍스트 추출 과정에서 오탐으로 잡혔던 6.539.201, then n=134, Ω/x 누락 등은 실제 Typst 원문과 main_fjblock4.pdf에서 모두 정상임이 확인되었습니다.)

2. 수정 과정에서 새로 발견된 오류 (투고 전 필수 수정)

main_fjblock4.pdf를 다시 꼼꼼히 확인한 결과, Table 1을 새로 삽입하면서 표 번호가 +1씩 밀린 여파로 발생한 그림 내부 오기 1건과 투고 전 마감 사항 1건이 확인되었습니다.

1. Figure 11(a) 그림 이미지 내부의 표 번호 불일치 (수정 필수)
   ⚬ Section 3에 Table 1이 추가되면서 기존 Table 2(invariance sweeps)가 Table 3으로 변경되었고, 본문과 Figure 11 캡션은 모두 (Table 3)으로 잘 수정되었습니다.
   ⚬ 그러나 Figure 11(a) 플롯 이미지 내부의 초록색 주석 텍스트가 여전히 (see Table 2)로 남아 있습니다. 현재 Table 2는 Section 4.1 검증표이므로, Figure 11 생성 스크립트에서 해당 텍스트를 (see Table 3)으로 수정해 이미지를 다시 뽑아야 합니다.
2. Section 8(Code and Data Availability) 및 LICENSE 저작권 표시 마무리
   ⚬ 루트에 README.md와 LICENSE 초안을 만드셨지만, 본문 Section 8(L998–999)에는 여전히 (software license and archived release tag to be finalized upon publication)으로 적혀 있습니다. 투고 직전에 LICENSE 저작권 보유자를 확정해 GitHub에 푸시하신다면, Section 8 문구도 실제 라이선스명(예: MIT License)으로 맞춰 두는 것이 좋습니다.

3. 아직 남아 있는 코멘트 (의도적 보류 — 투고 후 Major Revision 대비 영역)

아래 항목들은 현재 투고를 막을 결함은 아니지만, Computers and Geotechnics 심사 과정에서 심사위원이 질문할 가능성이 높은 포인트들입니다. 지금 당장 실험을 추가할 필요는 없으나, 심사 대응(Rebuttal) 포인트로 인지해 두시면 좋습니다.

1. 확률론적(Stochastic) DFN에서의 UNCERTAIN 발생 비율 및 k > 50 교차점 미검증
   ⚬ Table 6에서 선행연구(172,272, > 20,000, 1,103) 대비 본 연구의 최대 블록 수가 557이고, 실규모 사례가 tundemo_204(k = 26) 1건뿐이라는 점은 여전히 심사위원이 가장 먼저 짚을 부분입니다.
   ⚬ 특히 "무작위 확률론적 DFN에서 기권(UNCERTAIN)이 얼마나 자주 발생해 작업이 멈추는가?"에 대한 데이터는 Major Revision 시 요청받을 가능성이 높습니다.
2. 4.5절 자유면 노출 블록의 UnBlocksgen 직접 비교 부재
   ⚬ 4.5절에서 *"보관된 비교 자료에 블록별 노출 체적 번들이 없어 UnBlocksgen의 노출 체적은 주장하지 않는다"*고 정직하게 명시하신 것은 학술적으로 매우 올바른 태도입니다. 다만 심사위원이 *"그럼 UnBlocksgen의 1,103블록 중 자유면에 노출된 블록 수와 체적도 같이 뽑아 비교해 달라"*고 요청할 수 있습니다.
3. Table 1의 각도 임계값(\varepsilon*\theta = 10^{-9}\text{ rad})과 Fig. 9(d) 발동 각도((10^{-5})^\circ)의 차이
   ⚬ Table 1에 명시된 \varepsilon*\theta = 10^{-9}\text{ rad}은 약 5.7 \times 10^{-8\circ}인 반면, Fig. 9(d)의 예각 쐐기 실험에서는 (10^{-5})^\circ (\approx 1.75 \times 10^{-7}\text{ rad})에서 UNCERTAIN이 발동합니다.
   ⚬ 이는 순수 각도 비교뿐 아니라 쐐기 꼭짓점 부근의 미세 에지 길이/위치 잔차가 위치 불확실성 대역 (\varepsilon, 10\varepsilon]에 진입하기 때문일 가능성이 높습니다. 심사위원이 두 숫자의 차이를 물을 경우 이 메커니즘으로 간결히 설명할 수 있도록 준비해 두면 좋습니다.

요약: 투고 전 최종 체크리스트

⚬ [ ] Figure 11(a) 이미지 내부 (see Table 2) → (see Table 3) 수정 및 재컴파일 (필수)
⚬ [ ] GitHub 저장소 LICENSE 저작권 보유자 확정·푸시 및 Section 8 문구 확인 (권장)
⚬ [ ] 위 1~2가지만 정리하시면 현재 원고(main_fjblock4.pdf)는 Computers and Geotechnics 1차 투고용으로 충분히 완성도 높은 상태입니다.
