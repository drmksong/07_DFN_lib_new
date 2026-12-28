
## 검토 범위 및 원칙

- `main_fjblock3.typ`은 수정하지 않았습니다.
- 연결된 구현, 테스트 기록, 실험 산출물, 문헌·저장소 메타데이터만 읽기 전용으로 검토했습니다.
- 테스트, DFN 생성, 시뮬레이션, DB·파일 변경은 수행하지 않았습니다.
- 현재 PDF의 자동 배치 문제는 Typst 소스 기준의 위험 사항이며, 이번 단계에서 재컴파일·시각 확인은 하지 않았습니다.

# 1. 코드·원고 대조 결과 요약

| 주제 | 대조 결과 | 판정 |
|---|---|---|
| `tundemo_204` 26절리, 567→557블록 | 저장된 manifest·metrics와 일치 | **근거 있음** |
| BRep/BSP 체적 오차 | 저장된 체적 배열과 일치 | **근거 있음** |
| BRep를 production primary로 우선 | k=26에서 BRep 357.1초, BSP&Merge 83.4초이며 검증 제외 순수 BRep 기하 추출도 145.1초 | **현재 근거로 미정당화** |
| `60.2%` verification overhead | Fig. 14 생성 코드에 219.17초가 하드코딩되어 있고 별도 364.3초 run을 사용 | **수치 기록은 있으나 재현성 부족** |
| k>50·확률론적 DFN 확장성 | paper evidence 없음 | **미검증** |
| Zero-snapping default | P4 기본 설정은 `allow_vertex_snapping=True`, `allow_coplanar_consolidation=True`이며 공면 처리에 좌표 반올림이 존재 | **표현과 구현 충돌** |
| `UNCERTAIN`/`UNSUPPORTED`가 정밀도 기반 | 실제로는 고정 공차 `1e-9 m/rad`와 `[ε,10ε]` 경험적 band가 주체 | **수치 정당성 설명 부족** |
| BRep/BSP 1:1 equivalence | 기존 스크립트는 각 블록을 공간적으로 매칭하지 않고 체적을 정렬한 뒤 비교 | **1:1 공간 대응 증명 아님** |
| `134/134` diagnostic accuracy | 입력 유형별 카운트를 수동 산식으로 계산하고 혼동행렬 대각선과 off-diagonal 0을 직접 채움 | **자가 채점형 conformance tally** |
| DEM/DDA downstream compatibility | 구체적인 solver adapter는 없고 `SolverAdapter` protocol만 존재 | **과장 위험** |
| Open-source 선언 | GitHub 저장소는 현재 public이나 license·tag·release·archive version 없음 | **텍스트와 실제 상태 불일치** |

주요 수치는 `main_fjblock3.typ`의 성능 결론보다 판단적으로도 불리합니다. BRep의 독립 검증을 모두 제외해도 순수 기하 재구성 145.1초가 BSP&Merge의 검증 포함 전체 83.4초보다 느립니다. 따라서 “검증 오버헤드 때문일 뿐 BRep 확장성이 우월하다”는 설명은 충분하지 않습니다.

---

# 2. 항목별 찬반/타당성 검토 및 선택지

## 2.1 엔진 역할, 성능, 확장성

### 현재 역할 서술

- **BRep → production primary**
- **BSP&Merge → optional oracle**

이 서술은 현재 알고리즘 설계 의도와는 맞지만, 실증 자료에는 맞지 않습니다.

### 권장 선택지

1. **역할은 유지하고 반드시 추가 실험 수행**
   - BRep production 역할을 유지할 때
   - k=50, 100, 200 이상 또는 등가 density·intersection-complexity 수준
   - stochastic seeds, orientation/size distributions, peak memory, intermediate cell count 비교 필요

2. **현재 범위에 맞게 역할을 조정 — 권장**
   - “두 개의 서로 다른 reconstruction engines”
   - “BRep: fidelity/tracing path”
   - “BSP&Merge: moderate-density, fast reference path”
   - production superiority나 universal oracle 표현 제거

3. **BSP&Merge를 현재 evidence 범위의 고속 기준엔진으로 정의**
   - 가장 솔직하지만 연구 기여를 BRep 중심으로 구성하려는 의도와 충돌 가능

**현 시점 권고:** BRep의 production superiority 주장은 철회하고, 선택지 2로 전환하는 것이 심사 대응에 가장 안전합니다. k>50 이상의 실험이 생산엔진 주장의 필수 조건입니다. 반대로 production/scalability claim을 삭제하면, 26절리 현장 사례도 기하 검증 논문의 사례연구로 방어 가능합니다.

### 병목 점검

코드상 이미 AABB broad phase와 spatial index가 일부 존재합니다.

- `spatial_index.py`의 `BoundingBoxIndex`는 후보 쌍 생성과 block query에서 사실상 선형·전쌍 순회입니다.
- `system_checks.py`에는 MLX 미사용 시 블록 전쌍 순회가 남아 있습니다.
- `geometry_checks.py`는 face-pair/triangle intersection 검사를 수행합니다.
- OCCT carving은 검증된 각 블록을 순차적으로 shape 변환·cut·validation·residual extraction합니다.

따라서 “공간 인덱스가 없어 느리다”는 설명은 부정확합니다. 실제 문제는 **선형 인덱스, CPU fallback 전쌍 검색, 반복적인 geometry dictionary 재구성, point-in-block 반복, 삼각형/면 판정 비용, OCCT serial work**입니다.

우선순위는 다음이 타당합니다.

1. 각 verification check별 시간·호출 수·후보 쌍 수를 측정
2. geometry topology 자료구조와 triangle/AABB 캐시 공유
3. true BVH/sweep-and-prune 구현
4. coverage/reference-cell 비용을 별도 profile
5. OCCT cut 병렬화는 커널 thread safety 검증 후 적용
6. 함수별 profile이 나온 뒤 C++/Rust 이관

즉, 원고에는 “prototype explanation”을 즉시 보강하되, production claim을 유지하려면 알고리즘 최적화보다 먼저 **검증 가능한 프로파일**이 선행되어야 합니다.

### 확률론적 DFN 및 `UNCERTAIN`

현재 input reader는 stochastic jointsets를 생성하지 않고 `known_joints`·명시적 explicit list만 읽습니다. `jointsets`는 단위 판별에 사용될 뿐입니다.

- `model_io.py`
- 타원 입력도 analytic surface가 아니라 polygon으로 변환됩니다. `model_io.py`

따라서 stochastic DFN 적용성은 현재 주장할 수 없습니다.

`UNCERTAIN` abstention 자체는 실무적으로 유효하지만, 다음이 필요합니다.

- 성공/실패/기권/unsupported/resource-limit 비율
- density·seed·domain-size별 rate
- 기권 원인 분류와 사용자 복구 조치
- false approval과 false abstention 평가
- abstention률이 높아 workflow가 사실상 unusable인지 여부

`n=134` 가운데 8건 UNCERTAIN이라는 수치는 대표성이 없으며, 선택된 stress case tally에 가깝습니다.

---

## 2.2 Layer 1 / Layer 2 및 downstream scope

### 선택지 비교

| 선택지 | 장점 | 단점 | 권고 |
|---|---|---|---|
| **Layer 1 geometric preprocessor로 범위 축소** | 논문의 주장이 실제 구현과 일치, 위상·정밀도 주제에 집중 | 공학적/solver 연계성이 약해 보일 수 있음 | **현재 단계 권장** |
| p4.v1를 open-source DEM/solver에 로딩하는 demo 추가 | engineering utility 강화 | nonconvex, sliver, timestep, convex decomposition 등 Layer 2 문제를 끌어옴 | optional major revision |
| keyblock/static removal demo 추가 | 동적 DEM보다 통제 가능 | 별도 역학 가정과 validation 필요 | 판단 보강용으로 가능 |
| full DEM/DDA simulation | 직접적 downstream 증거 | 논문 범위·실험 비용·재현성 크게 증가 | 현재 단계 비권장 |

현재 `SolverAdapter protocol`만 있고 concrete solver adapter는 없습니다. 따라서 원고는 다음처럼 제한해야 합니다.

> “verified solver-neutral geometric foundation”  
> ≠ “validated DEM/DDA-ready model”

Layer 1에서 g≥1·nonconvex block을 보존하고 Layer 2 solver-specific treatment를 분리하는 방향은 합리적입니다. 다만 초록과 서론에서 DEM/DDA 직접 적용성을 암시하는 문구는 축소해야 합니다.

---

## 2.3 외부 비교 및 Table 5

### UnBlocksgen 비교의 한계

UnBlocksgen은 공개 저장소가 있습니다.

- 공식 저장소는 “Python library”이며, Python interface가 `unblocks.so` 같은 compiled native extension을 사용합니다.
- 따라서 “open-source C++ library”보다는 **“Python library with compiled C++/Coin-OR CLP backend”**가 정확합니다.
- [SOFTX_2020_237](https://github.com/ElsevierSoftwareX/SOFTX_2020_237)는 접근 가능하지만, 본 연구의 실행 스크립트·hardware manifest·external-run log는 저장소에서 확인되지 않았습니다.

Stage 1 persistent parity는 baseline으로 유효합니다. 그러나 Stage 2–3은 UnBlocksgen의 finite-fracture 지원이 없다는 것을 예측 가능한 형태로 비교하므로 “우위” 증명이라기보다 패러다임 차이를 설명합니다.

### 유한절리 문헌 비교 가능성

GitHub 공개 검색에서는 GeneralBlock, Jafari, Zheng, Tian 계열의 즉시 실행 가능한 benchmark repository/data를 확인하지 못했습니다. 따라서 현재 현실적인 선택지는:

- 논문에 공개된 canonical geometry를 정확히 재구성하여 block count·topological outcome을 historical regression으로 비교
- 직접 실행 benchmark는 UnBlocksgen에 한정
- “reported capability”와 “directly benchmarked”를 명확히 분리

후자의 구분 없이 Table 5를 단일 ordinal ranking처럼 보이게 하면 “본 연구에 유리한 항목만 선택했다”는 비판이 가능합니다.

### Table 5에 추가할 균형 지표

- Finite-polygon support
- Persistent/finite semantics
- Native curved/UED vs polygonalized UED
- Convexity/nonconvexity/genus
- Largest reported blocks
- Tested blocks in this paper
- Runtime and hardware
- Memory/cell count
- Independent verification
- Direct benchmark 여부
- Open source + license
- Solver adapter availability
- Reproducible artifact/version

정량 비교와 capability matrix는 별도 표로 나누는 것이 좋습니다.

---

## 2.4 QA 보고서 톤과 `n=134`

다음 항목은 본문보다 appendix/supplement로 이동하는 편이 적절합니다.

- `pytest 283/283`
- `SV-*`, `UT-*`, `REG-*`
- `VerificationService`, `BundleResultReader`
- 상세 `n=134` classification count
- internal suite/profile terminology

특히 `generate_fig14_scientific.py`에서:

- 성공/실패/불확실/unsupported 수를 수동식으로 집계하고
- `confusion matrix`에서 off-diagonal을 직접 0으로 기록합니다.

따라서 `134/134 accuracy` 또는 “0 misclassifications”라는 표현은 부적절합니다. 대체 표현은 다음이 적절합니다.

> “134 structured conformance cases were reconciled with their intended diagnostic categories.”

또는 supplement에 “Diagnostic outcome coverage”라는 이름으로만 제시해야 합니다.

본문에는 algorithmic verification architecture와 실제 결함 포착 사례만 남기고, QA count는 commit/tag 기반 supplementary reproducibility statement로 이동하는 것이 좋습니다.

---

## 2.5 개념적·수학적 엄밀성

### 1. Zero-snapping

구현의 paper configuration은 snapping과 coplanar consolidation을 허용합니다.

- `paper_pipeline.py`
- 실제 공면 처리에서는 `coplanar.py`가 좌## 읽기 전용 검토 완료

`main_fjblock3.typ`과 연결된 구현·실험 로그·검증 산출물을 대조했습니다. **파일은 전혀 수정하지 않았고**, 테스트·시뮬레이션·DFN 생성도 실행하지 않았습니다. 최종 PDF 재조판은 이번 단계에서 확인하지 못해 Table 5 페이지 배치에 대한 평가는 소스 수준으로 제한됩니다.

# 1. 코드·원고 대조 결과 요약

## 확실히 지지되는 내용

- `paper-p4`에는 실제로 14개 검증 검사가 정의되어 있습니다: [paper_pipeline.py](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/src/rockblocks/application/paper_pipeline.py:56).
- 26개 유한 절리, 사전 567개/굴착 후 557개 블록 및 BRep/BSP&Merge의 부피 근접성은 저장된 산출물과 일치합니다.
- BRep 재구성 357.1초, BSP&Merge 83.4초, 굴착 3494.3초/1353.7초, 검증 60.2%도 기존 로그와 대체로 일치합니다.
- `pytest` 283건, Section 4.1 59건은 작업 로그에 기록되어 있습니다: [WorkLog.md](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/spec/2026-12-20/WorkLog.md:5).
- OCCT, 계보 추적, `p4.v1`, SHA-256 검증 자체는 구현되어 있습니다.

## 원고보다 증거가 약하거나 과장된 내용

| 항목 | 대조 결과 | 평가 |
|---|---|---|
| BRep “primary production” | 현재 데이터에서 BRep가 BSP&Merge보다 4.3배 느림 | 유지 불가 |
| 고밀도 BRep 우위 | \(k>50\) 또는 확률론적 DFN 시험 없음 | 미증명 |
| “orthogonal oracle” | 입력 정규화·검증 서비스·기하 백엔드 일부 공유 | 표현 완화 필요 |
| 1:1 block parity | 실제 생성 스크립트는 **정렬된 부피 목록**만 비교 | 기하적 1:1 대응 증거 부족 |
| 134/134 정확도 | 기대 유형을 생성 스크립트가 대각선에 배치 | 분류기 정확도 표현 부적절 |
| zero-snapping default | P4 기본 설정은 snapping·coplanar consolidation 허용 | 원고와 구현 사이 긴장 |
| float64 기반 `UNCERTAIN` 수식 | 고정 공차 \(10^{-9}\) m/rad와 10배 회색 영역 사용 | dimensionless 수식 미구현 |
| downstream solver 지원 | 실제 DEM/DDA 어댑터 없이 프로토콜만 존재 | “solver-ready” 표현 금지 |
| open-source | 저장소는 공개이나 라이선스·태그·릴리스 없음 | 현재 서술과 불일치 |

## 가장 중요한 세 가지 발견

1. **BRep의 순수 기하 재구성 145.1초도 BSP&Merge의 전체 83.4초보다 느립니다.**  
   따라서 60.2% 검증 오버헤드만 제거하면 BRep이 우월해진다는 설명은 성립하지 않습니다.

2. **BRep/BSP 1:1 parity는 정렬된 block volume multiset 비교입니다.**  
   [generate_fig12_scientific.py](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/scripts/generate_fig12_scientific.py:316)에서 두 결과의 부피만 정렬합니다. centroid, AABB, adjacency graph 또는 공간적 overlap을 검증해 실제 블록 대응을 확립하지는 않습니다.

3. **134/134는 평가 정확도가 아닙니다.**  
   [generate_fig14_scientific.py](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/scripts/generate_fig14_scientific.py:207)의 집계값을 [동일 스크립트](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/scripts/generate_fig14_scientific.py:365)가 대각선에 기록하고 off-diagonal을 0으로 직접 채웁니다. “diagnostic taxonomy census” 또는 “expected-status conformance count”로 제한해야 합니다.

# 2. 항목별 찬반·타당성 검토 및 선택지

## 2.1 엔진 역할, 성능 및 확장성

### 현재 결론

현재 근거만으로는 **BRep을 주력 production engine으로 두기 어렵습니다.**

- \(k=26\): BRep 357.1초, BSP&Merge 83.4초
- 전체 OCCT 포함: BRep 3494.3초, BSP&Merge 1353.7초
- 순수 BRep 재구성 145.1초 > BSP 전체 83.4초
- 고밀도 \(k>50\), random seed, peak memory, intermediate cell 수 없음

[원고](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/05. FinJointDFN/typst/main_fjblock3.typ:413)의 \(O(k^3)\) 최악 BSP 복잡도 설명은 타당하지만, BRep의 실제 대규모 우위는 증명되지 않았습니다.

### 선택지

| 선택 | 장점 | 문제점 | 권고 |
|---|---|---|---|
| BRep production + BSP oracle 유지 | 기존 내러티브와 그림 최소 변경 | 현재 데이터와 직접 충돌 | 고밀도 실험 승인 없이는 반대 |
| 두 엔진을 peer mode로 표현 | 과장·반박 위험 최소화 | “primary” 차별성 약화 | **현재 원고에 가장 권장** |
| BSP를 moderate-density production, BRep를 high-risk audit로 전환 | 관측 데이터와 일치 | BRep 혁신성 포지셔닝 축소 | 기술적 논문에서는 가능 |

권장 표현은:

> “The framework provides two algorithmically distinct finite-fracture extraction modes. BRep preserves an explicit boundary topology; BSP&Merge supplies an alternative supporting-plane construction and cross-check. No universal performance superiority is claimed outside the evaluated domain.”

### 고밀도/확률론적 실험의 필요성

- BRep scalability 또는 production claim을 유지한다면 **필수**입니다.
- 현재 기하 정확성 논문으로 범위를 좁히면 **추가 실험 없이도 가능하지만**, 제목·abstract·future work에서 대규모 적합성을 삭제해야 합니다.
- 현재 입력에는 확률론적 DFN 생성기가 없습니다. `jointsets`는 단위 판정에 사용될 뿐 실제 절리를 생성하지 않습니다. 읽기 코드는 명시 절리 레코드만 읽고, ellipse는 다각형으로 변환합니다: [model_io.py](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/src/rockblocks/adapters/input/model_io.py:488).
- 저장소에 매우 큰 legacy fixture가 있으나, 검증 결과가 없어 근거로 사용할 수 없습니다.

권장 실험 설계는 \(k=50,100,200,400\), 여러 P32·size·orientation 조건, 최소 3–5개 seed이며, **SUCCESS/FAIL/UNCERTAIN/UNSUPPORTED/RESOURCE_LIMIT, runtime, peak memory, intermediate BSP cell 수**를 함께 보고하는 것입니다.

### 병목 원인

공간 인덱스는 이미 존재하지만 완전한 계층적 인덱스가 아닙니다.

- `BoundingBoxIndex`는 질의 시 모든 surface/block을 순회하고, candidate surface pair는 \(O(k^2)\)입니다: [spatial_index.py](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/src/rockblocks/geometry/spatial_index.py:157).
- MLX 미사용 시 AABB broad phase도 전수 쌍 순회입니다.
- coverage, overlap, self-intersection에는 여전히 pairwise/triangular 연산이 남습니다.
- OCCT carving은 AABB로 458개 unchanged block을 건너뛰지만, 나머지 블록을 순차적으로 변환·cut·검증·residual 추출합니다.

따라서 “공간 인덱싱이 없어 추가하자”가 아니라, **실측 profiling → 중복 계산 제거/캐시 → hierarchical BVH/sweep → 병렬화 검토** 순서가 맞습니다. Fig. 14의 219.2초 breakdown 자체가 스크립트에 고정값으로 기록되어 있어, check별 cProfile·반복 측정이 먼저 필요합니다.

## 2.2 `UNCERTAIN` 정책

기권 정책 자체는 방어 가능합니다. Silent healing보다 실패 가능성을 표시하는 것이 지반기하 전처리에서는 안전한 설계입니다.

그러나 실무적 효용성은 다음이 빠져 있습니다.

- 확률론적 DFN에서 abstention rate
- resource limit과의 구분
- `UNCERTAIN` 복구 경로: center, mesh resolution, degeneracy profile, domain subdivision
- false approval과 false abstention의 보정
- “8/134 = 6%”가 대표성 있는 비율이라는 근거

현재 \(n=134\)는 benchmark census이지 현장 데이터의 성공률이 아닙니다.

## 2.3 Layer 1 / Layer 2 및 하류 해석기

현재 전략은 합리적입니다. 다만 원고가 “DEM/DDA preprocessing”처럼 **solver-ready system**으로 보이게 한 부분은 과장입니다.

코드에는 실제 solver adapter 구현이 아니라 protocol만 있습니다: [protocol.py](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/src/rockblocks/adapters/solvers/protocol.py:22).

### 선택 비교

- **Layer 1 기하 전처리 논문으로 좁히기**  
  가장 안전하고 현재 증거와 정확히 일치합니다. 직접 DEM·DDA 물리 해석은 하지 않는다고 명시해야 합니다.
- **하류 keyblock/DEM 데모 추가**  
  공학적 relevance를 높이지만, sliver handling·convex decomposition·contact stiffness·critical timestep 문제가 논문의 핵심을 흐릴 수 있습니다.

권장안은 **지금은 Layer 1에 집중**하고, 별도 추가가 필요하면 동적 DEM보다 작은 static keyblock/removability 또는 `p4.v1` loader demo를 선택하는 것입니다.

## 2.4 외부 비교와 Table 5

### UnBlocksgen 비교의 한계

[UnBlocksgen 공식 저장소](https://github.com/ElsevierSoftwareX/SOFTX_2020_237)는 Python 인터페이스와 compiled native extension(`unblocks.so`)으로 설명됩니다. 원고의 “open-source C++ library”는 **“Python library with a compiled C++ extension”**으로 고쳐야 합니다.

또한 Stage 2–3은 UnBlocksgen과 본 연구가 서로 다른 처리 철학을 전제로 합니다. 이 비교는 “finite DFN paradigm trade-off”로는 유용하지만, 동일 finite-joint 알고리즘 성능 우위를 입증하지는 못합니다.

### 유한 절리 문헌 비교

현재 공개 GitHub 검색에서 Yu/Jafari/Zheng/Tian의 직접 실행 가능 benchmark package는 확인하지 못했습니다. 논문 그림에서 형상을 재구성해 자체 구현 결과와 비교하는 것은 가능하지만, 상대 코드의 실행 성능 비교는 아닙니다.

가장 현실적인 대응은:

- 공개된 논문 사례 중 입력이 정확히 재현 가능한 1–2건 선택
- 자체 expected count/volume과 대조
- “literature regression”이라고 표시
- 상대 코드 실행이라고 주장하지 않기

### Table 5 보완 항목

현재 표는 검증·no-snap·open-code처럼 본 연구에 유리한 이분 지표에 편중됩니다. 다음 항목을 추가하거나 2개 표로 분리하는 편이 좋습니다.

- 최대 테스트 블록 수와 절리 수
- runtime, hardware, language
- finite extent support
- non-convex block
- curved / ellipse / UED: native vs polygonalized
- spatial scalability 또는 intermediate cell count
- solver adapter availability
- open source/license/tag
- 직접 실행 benchmark 여부

Table 5는 “published capability matrix”, runtime Table은 “directly executed comparison”으로 구분해야 합니다.

## 2.5 QA 보고서 톤

현재 본문은 구현 보고서에 가깝습니다. 다음은 본문 밖으로 옮기는 것이 좋습니다.

- 283/283 `pytest`
- 내부 ID `SV-*`, `UT-*`, `REG-*`
- 클래스명 `VerificationService`, `BundleResultReader`
- 59/59 테스트별 상세
- 134-case diagnostic matrix

본문에는 알고리즘, 수식, benchmark 설계, 대표 수치만 남기고, 코드·재현성 세부는 Appendix/Supplementary로 이동하는 것이 적절합니다.

## 2.6 Zero-snapping 개념 충돌

현재 [P4 설정](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/src/rockblocks/application/paper_pipeline.py:120)은:

- `allow_vertex_snapping=True`
- `allow_coplanar_consolidation=True`
- `allow_origin_shift=True`
- repair 자체는 disabled

또한 coplanar 처리에는 실제 좌표 quantization이 있습니다: [coplanar.py](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/src/rockblocks/normalization/coplanar.py:91).

따라서 “never shifted” 또는 “zero-snapping default”는 현재 구현을 그대로 기술하지 않습니다.

### 선택지

- **텍스트 정합 선택:** “no opt-in repair snapping; deterministic, logged normalization may be applied in Degeneracy/P4 profile”
- **코드 의미 선택:** Core profile에서는 snapping·consolidation·origin shift를 모두 끄고, Degeneracy profile을 명시적으로 opt-in

후자가 “strict input preservation” 논리를 가장 강하게 방어합니다. 이는 저자 의사결정이 필요합니다.

## 2.7 `UNCERTAIN`/`UNSUPPORTED` 수치 수식

현재 구현은 fixed tolerance입니다.

- position/plane residual: \(10^{-9}\) m
- angle: \(10^{-9}\) rad
- area/volume degeneracy: \(10^{-12}\)
- uncertainty band: \((\epsilon,10\epsilon]\)
- coordinate range: \(10^4\) m

이는 코드상 경험적 공차이지, 명시적으로 float64 기계 정밀도에서 도출된 식은 아닙니다.

가능한 정식은 다음과 같은 형태입니다.

\[
\tau_L = \max(\tau_{\mathrm{input}}, C u L), \qquad
\eta_L = d/L,\qquad
\eta_V=|\Delta V|/L^3,\qquad
\kappa=\sigma_{\min}/\sigma_{\max}
\]

여기서 \(u=2^{-53}\), \(L\)은 centered domain scale입니다.

- \(\eta_L > \eta_{\mathrm{unc}}\), \(\kappa>\kappa_{\mathrm{unc}}\): SUCCESS
- 허용 해상도와 gray band 내부: UNCERTAIN
- 모델 capability 또는 domain 밖: UNSUPPORTED

단순히 식만 추가하는 것이 아니라 tolerance policy 변경이므로 별도 calibration이 필요한 Major Revision입니다.

## 2.8 동치성 논증

[Section 3.7](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/05. FinJointDFN/typst/main_fjblock3.typ:209)의 명제는 “proof”보다 **conditional proposition**으로 제한하는 것이 적절합니다.

필요한 명시 조건:

- convex bounded source solid
- general-position assumptions
- no unhandled coplanar or multi-surface event
- finite fracture union을 정확히 계산한다는 가정
- exact coverage/non-overlap oracle
- exact arithmetic

float64 구현에서는:

- parity는 correctness proof가 아님
- shared parser, normalization, backend, tolerance, verification service로 인한 common-mode error 가능
- sorted volume agreement만으로 block bijection을 증명하지 못함

실제 1:1 대안을 검증하려면 block centroid, AABB, overlap volume, adjacency graph, interface role을 함께 비교해야 합니다.

## 2.9 제목과 저널

현재 제목은 Tian et al. (2026)의 “Universal conversion framework for characterizing rock mass structures: From joint systems to block systems…”와 구조가 지나치게 유사합니다.

권장 대안:

1. **Topology-Verified 3D Rock-Block Reconstruction from Finite Fracture Networks**
2. **Dual-Engine Cross-Verification of Polyhedral Rock Blocks from Finite Discontinuity Networks**
3. **Input-Preserving 3D Block Identification with Independent Topological Auditing**
4. **Fail-Safe Geometric Reconstruction of Finite-Fracture Rock-Block Systems**
5. **B-Rep and BSP Cross-Auditing for Numerically Uncertain Finite-Fracture Block Systems**

첫 번째 또는 두 번째 제목이 현재 기여와 가장 잘 맞습니다.

### 저널명

[Crossref의 공식 저널 메타데이터](https://api.crossref.org/journals/0178-7675)는 Springer 저널명을 **Computational Mechanics**로 등록하고 있습니다. `Journal of Computational Mechanics`는 정확한 공식 명칭으로 확인되지 않았습니다.

- **Computers and Geotechnics**: 현재 암반공학·전산지반 방법에 가장 자연스럽고 Elsevier template과도 맞음
- **International Journal for Numerical and Analytical Methods in Geomechanics**: finite-joint block identification 계보와 가장 직접적
- **Computational Mechanics**: 알고리즘·computational geometry·robustness를 강화하고 “실무 production”보다 수치 방법론을 강조할 경우
- **SoftwareX**: 현재 논문의 일부가 아니라 별도 짧은 software paper로 적합
- Springer `Computational Mechanics`를 목표로 한다면 현재 Elsevier `elsearticle` 헤더와도 별도 정리가 필요합니다.

## 2.10 Discussion 및 문서 구조

현재는 “Results and Discussion” 하나에 수치와 해석이 섞여 있습니다. 다음 구성이 더 설득력 있습니다.

1. Introduction: motivation, RQ 2–3개
2. Method
3. Results: 측정 사실만
4. **Discussion**
   - BRep/BSP role
   - performance/scalability
   - abstention practical utility
   - Layer 1/2
   - external comparability
   - common-mode equivalence limit
5. Conclusion: 3개 finding, 3개 limitation

초록·서론·결론에서 283, 49, 134, 60.2% 반복은 줄이고, 세 부분의 서로 다른 역할을 명확히 해야 합니다.

## 2.11 공개 상태·편집 오류 목록

1. GitHub 저장소는 이미 [Public](https://github.com/drmksong/07_DFN_lib_new)입니다.
2. 그러나 코드 저장소에는 license가 없고 태그·release도 없습니다.
3. 원고는 “currently private / planned public release”라고 서술합니다: [availability statement](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/05. FinJointDFN/typst/main_fjblock3.typ:558).
4. Table 5의 `Open Code = Planned`도 현재 공개 상태와 불일치합니다: [Table 5](/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/05. FinJointDFN/typst/main_fjblock3.typ:530).
5. `<vX.Y.Z>`는 미해결 placeholder입니다.
6. Table 5의 `#figure(... placement: auto)`가 Conclusion 직전에 있어 Conclusion 문장 사이에 float되는 편집 위험이 큽니다. 명시적 page break 또는 non-floating 배치가 필요합니다.
7. “open-source”는 라이선스가 없으므로 현재는 “public repository”, “open code” 중 정확한 표현을 사용해야 합니다.
8. “surface areas agree identically”는 실제 차이가 \(1.1\times10^{-11}\text{ m}^2\)이므로 “agree within numerical tolerance”가 정확합니다.
9. “zero residual”은 출력 반올림에 가까우므로 실제 residual과 tolerance를 병기해야 합니다.
10. UnBlocksgen은 Python library with native extension으로 정정해야 합니다.

# 3. 우선순위별 수정 로드맵

## Quick Fix — 실험 없이 바로 수정 가능한 항목

1. 제목 변경 및 저널 공식 명칭 정정
2. BRep “primary production”, BSP “oracle” 표현을 완화
3. Abstract/Conclusion의 283·59·134·49 수치 제거 또는 축소
4. `134/134 classification accuracy`를 “outcome taxonomy count”로 정정하거나 Supplementary 이동
5. zero-snapping 표현을 실제 P4 profile에 맞게 정정
6. 1:1 parity를 “sorted-volume consistency”라고 한정하거나 수치·표현 축소
7. 동치성 “proof” → “conditional proposition”
8. public/private/open-source/license/URL/tag 불일치 수정
9. Table 5 float 배치 고정 및 균형 지표 추가
10. DEM/DDA 직접 연동 미구현 사실을 명시
11. `Results and Discussion` 분리
12. UnBlocksgen Python/native extension 표현 정정

## Major Revision — 저자 결정 또는 추가 실험 필요

### 최우선

1. **공간적 block correspondence 검증**
   - centroid, AABB, overlap, adjacency, boundary-role 비교
   - 현재 “1:1 parity”의 핵심 근거 보강

2. **BRep/BSP 역할 결정을 위한 \(k>50\) stochastic benchmark**
   - multiple seeds
   - runtime, peak memory, cells, blocks, outcome rates
   - BRep primary 주장을 유지하려면 필수

3. **`UNCERTAIN` scale-aware threshold 설계와 calibration**
   - 도메인 크기·condition number·float64 기반
   - false approval / abstention rate 보고

4. **정량 profiling**
   - check별 timing
   - 반복 측정
   - 60.2% 증거의 재현성 확보
   - 이후 indexing·caching·OCCT 병렬화 최적화

### 조건부

5. **문헌 benchmark 재현 1–2건**  
   공개 입력이 충분히 재구성 가능한 Yu/Jafari/Zheng 사례에 한정합니다.

6. **하류 keyblock 또는 solver-ingestion demo**  
   Computational Geotechnics 심사에서 필요하다고 판단될 때만 추가합니다.

7. **공개 archive 정비**
   - 라이선스 결정
   - commit SHA 또는 release tag
   - anonymous review artifact 또는 public reproducibility archive 선택

## 권장 우선순위

현재 논문에 가장 안전한 즉시 방향은:

1. 논문을 **finite-fracture topology/verification 방법론**으로 좁히기
2. BRep/BSP를 동등한 두 모드로 표현
3. 성능 우위 대신 verified geometric consistency 강조
4. 134/134 및 “1:1 bijection” 과장을 제거
5. Major Revision은 “실험 승인 후” 별도 진행

추가 파일 변경이나 실험은 시작하지 않았습니다. 다음 단계는 위 Quick Fix 중 승인할 항목의 범위를 결정하는 것입니다.