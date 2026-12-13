# Workspace Output & Temp Directory Rule

- 시스템 루트(`/tmp`, `/private/tmp`, `/var`, `~/` 등)에 작업 파일, 테스트 출력, 데모 산출물, 임시 디렉터리를 생성하지 않는다.
- 모든 CLI 실행, 시연, 임시 출력, 검증 결과는 반드시 현재 프로젝트 폴더(`07_DFN_lib_new/`) 내부의 `runs/` 또는 `out/` 경로에서 수행한다.
- 사용자에게 실행 명령어를 안내할 때도 `--output /tmp/...` 대신 `--output runs/...` 또는 `--output out/...` 등 현재 작업 폴더 기준 상대 경로만 사용한다.
