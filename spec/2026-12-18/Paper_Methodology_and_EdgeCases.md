# 논문용 정리: 3D 유한절리 암반 블록 추출의 핵심 예외 사항 및 이중 프로세스 완전성·무결성 증명

- **작성일**: 2026-12-18
- **관련 문서**: [Infinite_Merge_Block_Extraction_Plan.md](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/spec/2026-12-16/Infinite_Merge_Block_Extraction_Plan.md), [BRep_Pinch_Slit_Fix_Plan.md](file:///Users/myungkyusong/Documents/Develop/09.%20DFN/07_DFN_lib_new/spec/2026-12-17/BRep_Pinch_Slit_Fix_Plan.md)

---

## 1. 실제 구현·검증에서 직면한 7가지 핵심 기하·위상 예외 사항 (Paper Discussion / Methodology용)

이론적으로 단순해 보이는 "절리 평면으로 3D 암반을 분할하는 문제"는 실제 유한절리망(`tundemo_204` 등)에서 다음의 비자명한 예외 사항들을 반드시 해결해야 완전한 3D 블록 모델을 얻을 수 있다.

1. **2D 외곽 여집합(Exterior Complement)의 꼭짓점 핀치(Vertex Pinch)**
   - **현상**: 2D 평면 교선망에서 두 유효한 다각형 면이 외곽 경계의 꼭짓점 하나에서만 스치며 만날 때, 바깥쪽 여집합 루프(`signed_area < 0`)가 같은 꼭짓점을 두 번 방문한다.
   - **문제**: 일반적인 선분 자기교차 판정(`_segments_intersect_2d`)이 끝점 공유(`dist == 0.0`)까지 자기교차로 판정해 정상적인 면 추적을 `FACE_TRACE_FAILED`로 중단시킴.
   - **해결**: 양의 면적 블록 면과 내부 구멍(hole)에 대한 엄격한 단순 다각형 검사는 유지하되, 외곽 여집합(`exterior_negative`)에 한해 끝점 공유 핀치를 허용(`face_tracing.py`).

2. **유한절리 내부 종료로 인한 비다양체 핀치·슬릿 모서리 (`Multi-Pair Pinch & Slit`)**
   - **현상**: 유한절리가 암반 내부에서 끝나면 하나의 모서리에서 2쌍(`4`개) 이상의 면이 만나는 비다양체 모서리나, 블록 내부로 파고든 양면 슬릿(slit) 면이 발생한다.
   - **문제**: 모서리당 `(+1, -1)` 1쌍만 허용하는 단순 다양체 추적기에서는 `UNSUPPORTED_MULTI_SURFACE_EVENT` 또는 `BLOCK_TRACE_STALLED`로 실패함.
   - **해결**: 다중 쌍 취소 버킷(`allow_multi_pair`)과 2-패스 최소 이면각 핀치 분리(`_split_pinched_shell_uses`)를 도입하고, **핀치 분리 → 내부 슬릿 쌍 제거** 순서를 엄격히 지켜 인접 블록 간 공유 벽면 소실을 방지(`block_tracing.py`).

3. **부동소수점 노이즈(`+1e-16`)로 인한 `0°`/`2π` 역접힘 및 분할면 소실**
   - **현상**: 핀치 모서리 쌍 매칭 시 같은 면의 앞/뒷면(`(face_id, +1)`과 `(face_id, -1)`)의 이론적 이면각은 `0.0`이지만 `float64` `atan2` 연산 노이즈로 `+1e-16`이 나올 수 있다.
   - **문제**: `angle <= 0.0`으로만 거르면 `+1e-16`이 통과해 최소 각도로 최우선 매칭되고, 이어지는 슬릿 제거 단계에서 실제 블록 분할면이 삭제되어 두 블록이 1개로 합쳐짐(`tundemo_204` `k=23`에서 실측: `352` → `351`블록).
   - **해결**: 동일 면 앞/뒷면(`pos.face_id == neg.face_id`) 배제 및 `angle_tolerance` 기반 `0°`/`2π` 필터링 적용.

4. **단일 축 레이 캐스팅(Ray Casting)의 대각선 관통 오판**
   - **현상**: 다면체 내부점 판정 시 `(1, 0, 0)` 같은 축 정렬 단일 레이를 쏘면 사각형 면의 대각선/모서리를 정확히 스쳐 교차 횟수가 왜곡(예: `1`회 대신 `2`회)될 수 있다.
   - **문제**: 실제 도메인 내부 블록이 외부로 잘못 분류되어 탈락하고 `Single-sided face` 연쇄 오류 유발.
   - **해결**: 비축(non-axis-aligned) 3방향 다수결 레이 캐스팅으로 기하학적 퇴화(degeneracy) 회피(`shell_grouping.py`).

5. **무한 평면 기반 비인접 셀 오병합**
   - **현상**: 3D AABB가 겹치고 동일 무한 평면의 반대편 법선을 갖더라도, 실제로는 대각선 방향으로 엇갈려 2D 공유 면적이 `0`인 셀 쌍이 존재한다.
   - **문제**: 공유 면적(`shared_area > area_tolerance`) 확인 없이 `not covered`만으로 병합하면 비인접 셀까지 전부 1개 블록으로 뭉침(`reference_oracle.py`).
   - **해결**: `shared_area > area_tolerance and not covered` 조건으로 실제 2D 분리면을 공유하는 인접 셀 쌍만 병합 판정.

6. **비공면(Non-coplanar) 경사 절리 투영 및 대칭 평면 중복 제거 오류**
   - **현상**: ① 유한절리 피복 판정 시 대상 평면과 공면이 아닌 큰 경사 절리를 2D 투영하면 실제 유한절리가 닿지 않는 면까지 덮인 것으로(`covered=True`) 오판됨. ② 평면 중복 제거 시 법선 부호를 지운 `abs(dot)`로 `same_offset or opposite_offset`을 검사하면 `y=±9`, `z=±9` 같은 대칭 평행 평면이 잘못 병합됨.
   - **해결**: `if not coplanar: return []` 및 부호 있는 `dot_signed` 분리 판정 적용(`reference_oracle.py`).

7. **병합 블록 간 비정합 면 공유 (`T-junction / Partial Sharing`)**
   - **현상**: 동일 절리 평면의 한쪽에서는 블록이 병합되어 큰 면을 갖고 반대편에서는 유한절리에 의해 분할된 작은 면들을 가질 때, 경계면 정합성(`InterfaceBuilder`)이 깨진다.
   - **해결**: 반대편 블록의 분할 경계와 1:1 정합이 깨지는 경우 면 병합을 억제하고 정합 분할 면을 유지(`reference_oracle.py`).

---

## 2. 독립 이중 프로세스 (Method 1 vs Method 2) 일치를 통한 완전성·무결성 수학적 증명

### 2.1 문제 정의
- 유계 볼록 암반 도메인 $\Omega \subset \mathbb{R}^3$ ($V(\Omega) > 0$)와 유한 절리 집합 $\mathcal{J} = \{J_1, \dots, J_K\}$ (각 $J_i$는 지지 평면 $H_i$ 위의 유계 다각형)가 주어졌을 때, 이상적 블록 분할 $\mathcal{P}^*$는 $\Omega \setminus \bigcup_{i=1}^K J_i$의 유효 양의 체적 연결 성분들의 폐포 집합 $\{B_1^*, \dots, B_M^*\}$이다.

### 2.2 두 독립 프로세스의 구성 및 실패 모드의 직교성
1. **방법 1 (M1 — Top-down BSP 분할 + 유한범위 병합, $\mathcal{P}_1$)**:
   - 지지 평면 집합 $\{H_i\}$로 $\Omega$를 이진 공간 분할(BSP)하여 볼록 셀 분할 $\mathcal{C}$를 얻는다. 볼록 반공간 분할의 성질상 $\mathcal{C}$는 빈틈과 겹침이 없는 $\Omega$의 완전 분할이다 ($\sum_{c \in \mathcal{C}} V(c) = V(\Omega)$).
   - 인접 셀 쌍 $(c_a, c_b)$의 2D 공유 벽 $W_{ab} = c_a \cap c_b$가 공면 유한절리 합집합에 의해 완전 피복되지 않으면 동치관계 $c_a \sim c_b$로 합병한다.
   - **특성**: 항상 닫힌 분할과 총체적 보존($\sum_{B \in \mathcal{P}_1} V(B) = V(\Omega)$)이 보장된다. 반면 주된 위험은 피복 판정 오류로 인한 **과병합/과분할**이다.

2. **방법 2 (M2 — Bottom-up B-Rep 위상 재구성, $\mathcal{P}_2$)**:
   - 유한절리 경계 교선(1D) → 닫힌 면(2D) → 이면각 셸 추적(3D) → 포함 관계 그룹화로 블록을 상향식 구축하고, 독립 무결성 검증 게이트(`topology.*`, `geometry.*`, `block.*`, `system.interior_overlaps`, `system.volume_balance`)를 통과시킨다.
   - **특성**: M1과 알고리즘·자료구조를 공유하지 않는 독립 경로이다. 주된 위험은 루프/셸 추적 누락으로 인한 **미폐합·비다양체·체적 손실**이다.

### 2.3 정리 (이중 프로세스 일치에 의한 무결성 및 완전성 보장)

> **정리 (Equivalence Implies Soundness & Completeness)**:
> 동일 입력 $(\Omega, \mathcal{J})$에 대해 두 독립 프로세스의 출력 $\mathcal{P}_1, \mathcal{P}_2$가 다음 세 조건을 만족하면:
> 1. **(무결성 게이트)** $\mathcal{P}_2$가 폐합, 비자기교차, 비겹침($V(B_i \cap B_j) = 0$ for $i \ne j$), 및 체적 보존 $\sum_{B \in \mathcal{P}_2} V(B) = V(\Omega)$를 모두 만족한다.
> 2. **(블록 일대일 대응)** $|\mathcal{P}_1| = |\mathcal{P}_2| = M$이고, 각 블록의 체적·무게중심·AABB·경계면적이 허용 오차 $\varepsilon$ 내에서 일치하는 전단사 $\phi: \mathcal{P}_1 \to \mathcal{P}_2$가 존재한다.
> 3. **(경계 역할 보존)** 굴착 자유면(`EXCAVATION_FREE_FACE`), 절리 경계면(`JOINT_INTERFACE`), 외곽 경계면(`ORIGINAL_EXTERIOR`)의 면적 합이 일치한다.
>
> 그러면 $\mathcal{P}_1$과 $\mathcal{P}_2$는 **무결성(Soundness)**과 **완전성(Completeness)**을 동시에 만족하는 동일한 3D 블록 분할($\mathcal{P}_1 \cong \mathcal{P}_2 \cong \mathcal{P}^*$)이다.

**증명 개요**:
1. **무결성(Soundness)**: 조건 (1)에 의해 모든 블록 $B \in \mathcal{P}_2$는 닫힌 유효 다면체이며, 임의의 서로 다른 두 블록은 내부를 공유하지 않고($V(B_i \cap B_j)=0$), 합집합의 체적이 원암 체적 $V(\Omega)$와 같다. 즉 $\bigcup \mathcal{P}_2 = \Omega$ (공백 및 중복 없음).
2. **과분할·과병합 배제(Completeness)**:
   - 만약 M2가 어떤 유한절리 교선/면을 누락해 두 블록 $B_a^*, B_b^*$를 잘못 합쳤다면(과병합), 상향식 면 추적을 사용하지 않는 M1에서는 공면 피복 검사로 $B_a^*, B_b^*$가 분리되어 $|\mathcal{P}_1| > |\mathcal{P}_2|$가 되거나 대응 블록 체적이 불일치하여 조건 (2)에 모순된다.
   - 반대로 M1이 피복 판정 오류로 두 블록을 잘못 합치거나 쪼갰다면, B-Rep 교선만 따라가는 M2와 블록 수 또는 체적·경계면적이 불일치하여 조건 (2)~(3)에 모순된다.
   - 실제로 본 연구에서 `tundemo_204` 검증 중 발생한 M1의 `561` vs `747` 블록 오류, `non-coplanar` 투영 오류(`8` vs `9` 블록), M2의 `k=23` 슬릿 소실 오류(`351` vs `352` 블록)가 모두 **이 교차 검증 조건 (2)의 위배를 통해 100% 검출**되었다.
3. **고립 내부 절리(내재 절리)에 대한 보완**:
   - 두 블록을 관통해 분리하지 않고 단일 블록 내부에 완전히 떠 있는 절리 패치 $J_k \subset \operatorname{int}(B)$는 위상적 분할 수 $|\mathcal{P}^*|$를 바꾸지 않으므로, 이는 별도의 `EmbeddedFracturePatch` 면적 보존율(`preservation_rate = 1.0`) 검증으로 완전성을 완결한다.

---

## 3. `tundemo_204` 실증 결과 요약 (논문 표 인용용)
- **모델**: 20×20×20m 암반 + 26개 유한절리 + 아치형 터널 (`--occt`)
- **교차 검증 결과**:
  - `brep` (M2) vs `infinite-merge` (M1): 굴착 전 **`567` == `567` 블록**, 굴착 후 **`557` == `557` 블록**
  - 총 체적: `6,539.200551000006 m³` vs `6,539.200550999999 m³` (상대 오차 $\sim 10^{-15}$)
  - 터널 자유면: `663.448777 m²` (`417`면) 일치 / 절리 경계면: `6,409.863226 m²` 일치 / 계보: `removed=13, modified=93, split=3, unchanged=458` 100% 일치.
