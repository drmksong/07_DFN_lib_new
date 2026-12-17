# Stage B3-1 Handoff

- 수정 일시: 2026-12-17 (Asia/Seoul)
- `block_tracing.py`: `_split_pinched_shell_uses`의 핀치 모서리 쌍 매칭에서 `pos.face_id == neg.face_id`인 앞/뒷면 쌍을 건너뜀. 각도 후보는 `angle <= angle_tolerance` 또는 `2π-angle <= angle_tolerance`인 0°/2π 역접힘 후보도 제외해 오매칭을 차단함.
- `shell_grouping.py`: `ShellGrouper.group`에서 normalized shell별 3D AABB를 한 번만 계산하고, inner 셸 내부점이 outer 셸 AABB 밖(여유 `max(epsilon_position, 1e-9)`)이면 `point_in_block` 호출을 건너뜀. 기존 포함 판정과 허용 오차는 변경하지 않음.
- 검증: 코파일럿은 `python -m compileall -q src` 문법 확인만 수행함. 테스트 작성 및 실행은 Gemini가 담당하며, `tests/`, 기존 계획서, `WorkLog.md`는 수정하지 않았음.
