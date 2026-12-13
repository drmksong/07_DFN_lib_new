---
name: workspace-output-policy
description: >-
  Enforce keeping all temporary files, CLI outputs, and demo runs inside the
  current project workspace (runs/ or out/) instead of system root (/tmp).
---

# Workspace Output Policy

1. **시스템 루트 생성 금지**: `/tmp`, `/private/tmp`, `/var` 등 시스템 루트 경로에 출력 폴더나 임시 파일을 생성하지 않는다.
2. **현재 폴더 작업 원칙**: 모든 실행·시연·임시 결과물은 현재 프로젝트 디렉터리(`07_DFN_lib_new/`) 하위의 `runs/` 또는 `out/` 폴더에 저장한다.
3. **명령어 안내 기준**: 사용자에게 CLI 실행 명령을 제시할 때도 항상 현재 프로젝트 폴더 기준 상대 경로(`--output runs/...` 또는 `--output out/...`)를 사용한다.
