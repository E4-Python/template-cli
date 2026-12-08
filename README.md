# template-cli

e4cli(`E4-Python/cli-base`) 기반 배포용 CLI 프로그램 저장소를 만드는 [copier](https://copier.readthedocs.io/) 템플릿.

생성되는 저장소는 다음을 갖춘다.

- CLI 공통 틀: `-v` 판 출력, 종료 코드(0·1·2·130), 로그 옵션, 질문에 따라 설정 찾기·`init`·service/background·`--health-check`
- 배포: Cython wheel(Windows·manylinux) 개발판 자동·정식판 수동 릴리스, 공개 배포 저장소(`<이름>-dist`) 복사, 설치 스크립트
  (`install.sh`·`install.ps1`, SHA256SUMS 대조), 선택으로 컨테이너 이미지(GHCR)
- 저장소 규칙: main 직접 push 차단 hook, PR 제목 검사, 개발판 정리, AGENTS.md

## 사용

```bash
uvx copier copy gh:E4-Python/template-cli my-app      # 질문에 답해 생성
cd my-app && uvx copier update                         # 템플릿 새 태그 받기
```

생성 뒤 할 일은 생성된 `docs/setup.md` 에 있다(git init·`uv lock`·secret·배포 저장소).
기능을 나중에 켜거나 끄려면 `uvx copier update -d has_config=true` 처럼 답을 바꿔 다시 만든다.

## 질문

| 질문 | 기본값 | 뜻 |
|---|---|---|
| `app_name` | | 명령·배포 이름(소문자·숫자·하이픈) |
| `package_name` | `app_name` 의 `-` → `_` | import 패키지 이름 |
| `description` | | 한 줄 설명 |
| `dist_repo` | `E4-Python/<app_name>-dist` | 공개 배포 저장소 |
| `has_config` | `true` | 설정 파일(`--config`·설정 찾기·`init`·`config.example.yaml`) |
| `has_service` | `false` | 계속 도는 프로그램(service·background·`--health-check`). `has_config` 필요 |
| `has_docker` | `false` | 컨테이너 이미지(`Dockerfile`·이미지 검증·GHCR 워크플로) |
| `dist_deps` | e4cli `v0.1.0` | 의존 dist wheel 목록(`name`·`repo`·`tag`), e4cli 필수 |

`dist_deps` 는 비공개 소스 저장소의 git 태그 의존이다. 정식판 wheel 은 공개 `<repo>-dist` 에 같은 태그로 있어야 한다.

## 앱 고유 구간과 앱 소유 파일

생성 파일은 세 가지다.

- **앱 소유 파일**(`_skip_if_exists`): 처음 한 번만 만들고 `copier update` 가 덮어쓰지 않는다. 앱이 마음대로 고친다.
  `README.md`, `src/<패키지>/cli.py`, `src/<패키지>/config.py`, `src/<패키지>/config.example.yaml`, `tests/test_cli.py`.
- **배선 파일**: `src/<패키지>/_wiring.py`(e4cli 의 make_parser·add_config·init·add_logging·add_service·instance_guard·
  add_health 와 하위 명령 목록)와 `tests/test_wiring.py`(답별로 `-v`·`--config`·`init`·service·헬스 옵션의 있고 없음).
  **답으로 관리하니 손대지 않는다.** 답을 바꿔 update 하면 다시 만들어져 앱 소유 `cli.py` 를 고치지 않아도 배선이 바뀐다.
  `cli.py` 는 `_wiring.build_parser()`·`_wiring.load_config()`·`_wiring.dry_run_plan()`·`_wiring.run()`
  (서비스는 `_wiring.run_periodic()`)을 불러 앱 옵션·본 동작만 더한다.
- **그 밖의 템플릿 파일**: `# --- 앱 고유: <설명> ---` … `# --- 앱 고유 끝 ---` 구간만 앱에서 고친다. 그 밖을 고치면
  `copier update` 가 충돌한다. 앱마다 달라야 하는 것이 구간 밖에 있으면 이 템플릿에 구간을 먼저 추가한다.

저장소 secret 목록처럼 답(`dist_deps`)에 따라 바뀌는 안내는 앱 소유 README 가 아니라 배선 쪽 문서 `docs/setup.md` 에 둔다.

## 검사

```bash
git config core.hooksPath .githooks
scripts/check_generated.sh                 # 조합 4개 전부(minimal·config·service·docker)
scripts/check_generated.sh docker          # 하나만
scripts/check_generated.sh update          # 답 바꿔 update(minimal → has_config → has_service)
```

조합마다 생성 → 셸 문법(`bash -n`·shellcheck)·워크플로 YAML·남은 템플릿 문법 검사 → 공개 `E4-Python/cli-base-dist` 의 e4cli
wheel(SHA256SUMS 대조, Python 3.15) 설치 → `ruff check`·`ruff format --check`·`pytest` 를 돌린다. 토큰을 쓰지 않는다.
`update` 는 minimal 로 생성·커밋한 뒤 `copier update -d has_config=true`, 이어서 `-d has_service=true` 를 하고 단계마다
`--help` 의 `--config`·`init`(·`service`), `init <폴더>` 의 파일 생성, 검사(ruff·pytest, test_wiring 포함)를 확인한다.
CI(`.github/workflows/ci.yml`)도 같은 스크립트를 조합별 job 으로 돌린다.

## 판

git 태그 `vX.Y.Z` 다. `copier update` 는 태그 기준으로 받으므로 병합 뒤 main 에 태그를 단다.
