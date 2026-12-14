# AGENTS.md

e4cli 기반 배포용 CLI 프로그램 저장소를 만드는 copier 템플릿 저장소(공개).

- 배포 방식: `none` (템플릿 저장소. 쓰는 쪽은 `uvx copier copy gh:E4-Python/template-cli <폴더>`)
- 생성물 골격은 `template/` 아래 `.jinja` 파일이다(`copier.yml` 의 `_templates_suffix: .jinja`, `_subdirectory: template`).
  `${{ … }}` 가 든 워크플로는 그 구간을 `{% raw %}…{% endraw %}` 로 감싼다.
- 생성물의 CI·릴리스 순서는 공용 `E4-Actions/workflows` 에 두고, 여기서는 호출 파일·`.github/config/*.toml`·훅 `scripts/ci_*.sh` 만 만든다.
- **공개 저장소라 어떤 토큰·secret 도 걸지 않는다.** CI 는 e4cli 를 공개 `E4-Python/cli-base-dist` Release wheel 로
  (SHA256SUMS 대조 뒤) 받는다. 비공개 git 의존을 받는 토큰은 생성된 프로그램 저장소에만 건다.
- 브랜치는 main 하나와 짧은 작업 브랜치다. 검사(질문 조합 7개 생성 시험: `scripts/check_generated.sh`) 통과 시 작업 브랜치를 push 해
  PR 을 만들고, 비공개 저장소의 공개 저장소 CI 로 돌려 성공을 확인한 뒤 squash 병합한다(main 직접 push 금지).
  이 저장소에는 워크플로를 두지 않는다. PR 제목은 Conventional Commits 다.
- main 직접 push 는 `.githooks/pre-push` 가 막는다. clone 마다 한 번 `git config core.hooksPath .githooks` 를 설정한다.
  hook 을 `--no-verify` 로 건너뛰지 않는다.
- 판은 git 태그 `vX.Y.Z` 다(`copier update` 가 태그 기준). 태그는 병합 뒤 main 에 단다.
