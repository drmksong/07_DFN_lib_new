# B2-1 Handoff

- 지시문 번호: B2-1 (닫힌 셸에서 내부 슬릿 face_id의 (+1/-1) 쌍 제거)
- 수정 파일: `src/rockblocks/reconstruction/block_tracing.py`
  - `trace_shells` 내부, `shell_face_uses` 완성 후 `shells.append(...)` 직전 로직 수정.
  - `allow_multi_pair=True`인 경우: `orientations_by_face`로 각 face의 orientation 집합을 수집하고, +1과 -1이 모두 존재하는 face_id(`slit_face_ids`)를 `shell_face_uses`에서 제거한 `cleaned_uses`로 Shell을 생성.
  - `cleaned_uses`가 비어 있으면(순수 0-체적 슬릿 셸) Shell을 추가하지 않고 `continue` (이미 `remaining`에서 제거되어 재시드되지 않음).
  - `cleaned_uses`가 남아 있으면 `FaceUseId(idx)`로 재번호 매겨 Shell 추가.
  - `allow_multi_pair=False` 경로는 기존 동작 유지.
- `py_compile` 실행 결과: `conda run -n dlo-cq python -m py_compile src/rockblocks/reconstruction/block_tracing.py` → 통과 (COMPILE_OK).