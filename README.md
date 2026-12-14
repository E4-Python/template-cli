# template-cli

e4cli(`E4-Python/cli-base`) 기반 배포용 CLI 프로그램 저장소를 만드는 [copier](https://copier.readthedocs.io/) 템플릿.

생성되는 저장소는 다음을 갖춘다.

- CLI 공통 틀: `-v` 판 출력, 종료 코드(0·1·2·130), 로그 옵션, 질문에 따라 설정 찾기·`init`·service/background·`--health-check`
- 배포: Cython wheel(Windows x86_64, Linux x86_64·aarch64 glibc 2.28 이상) 개발판 자동·정식판 수동 릴리스, 공개 배포 저장소(`<이름>-dist`) 복사,
  설치·업데이트 스크립트(`install.sh`·`install.ps1`, SHA256SUMS 대조, 다시 실행하면 바뀐 패키지만 갱신)와 제거 스크립트(`uninstall.sh`·`uninstall.ps1`,
  서비스·백그라운드 실행 정리), 인터넷 없는 PC 용 오프라인 묶음 zip(`download.sh`·`download.ps1` 이 플랫폼마다 만들고, 묶음 안 `setup.*`·`uninstall.*` 와 `files/`), 선택으로 컨테이너 이미지(GHCR)
- 생성되는 README 와 배포 저장소 README 는 소개 → 설치(온라인·오프라인) → 사용 → 업데이트 → 제거 → 문서 순서이고, 상세는 `docs/setup.md` 에 둔다
- CI/CD: 공용 `E4-Actions/workflows`(`@v1`)를 부르는 짧은 호출 파일과 설정 파일(`.github/config/{build,test,release}.toml`)·훅(`scripts/ci_*.sh`). `automerge` 라벨로 PR 자동 병합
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
| `subcommands` | 빈 값 | 앱 하위 명령(쉼표 구분, 예 `live, batch`). 명령마다 공통 옵션이 붙음. `init`·`service`·`background` 는 못 씀 |
| `service_command` | `subcommands` 첫 항목 | service·background·헬스·`--duration` 이 붙는 하위 명령(`has_service` 이고 하위 명령이 있을 때만) |
| `has_docker` | `false` | 컨테이너 이미지(`Dockerfile`·이미지 검증·GHCR 워크플로) |
| `dist_deps` | e4cli `v0.4.0` | 의존 dist wheel 목록(`name`·`repo`·`tag`), e4cli 필수 |

`dist_deps` 는 비공개 소스 저장소의 git 태그 의존이다. 정식판 wheel 은 공개 `<repo>-dist` 에 같은 태그로 있어야 한다.

## 하위 명령

`subcommands` 가 비면 `my-app --dry-run` 처럼 명령 하나다. `live, batch` 를 주면 `_wiring.build_parser()` 가 하위 명령마다
공통 옵션(설정·로그·`--dry-run`)을 붙이고, 서비스 답이면 `service_command` 에만 헬스·`--duration` 을 붙인다.
service 등록은 `AppHooks(command_prefix=(<service_command>,))` 로 그 하위 명령을 띄운다. e4cli 의 `init`·`service`·`background`
는 첫 토큰으로 먼저 갈라지므로 앱 하위 명령 이름으로 쓸 수 없다(질문 검사기가 막음).

```bash
my-app init                                  # e4cli 공통 명령
my-app live --dry-run                        # 앱 하위 명령 + 공통 옵션
my-app batch ./recordings --config c.yaml
my-app service install --config c.yaml       # 등록 명령은 my-app live --config … 로 띄움
my-app live --health-check                   # 헬스는 서비스가 돌리는 명령에
```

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

답을 바꿨을 때 앱 소유 파일에서 직접 할 일:

- `has_config` 를 켜면: `config.py`·`config.example.yaml` 이 새로 생긴다(없던 파일이라). 설정 항목을 채운다.
- `has_service` 를 켜면: `cli.py` 의 본 동작에서 `_wiring.run_periodic(args, tick, config.interval_seconds)` 를 부르고,
  `config.py`·`config.example.yaml` 에 반복 주기 항목(`interval_seconds`)을 더한다. 안 하면 본 동작이 한 번 돌고 끝나
  `tests/test_wiring.py` 의 서비스 반복 시험이 실패한다. 상태 판정·기본값을 바꾸려면 `cli.py` 나 `config.py` 에
  `health_status(상태 파일, 허용 초[, args]) -> (정상 여부, 출력 dict)`·`HEALTH_FILE_DEFAULT`·`HEALTH_MAX_AGE_DEFAULT` 를 두고,
  `tick` 이 dict 를 돌려주면 상태 파일에 함께 쓰인다.
- `subcommands` 를 update 로 바꾸면: 파서·하위 명령 등록은 `_wiring.py` 가 바뀌지만 앱 소유 `cli.py` 는 그대로라,
  새 명령의 동작 함수를 직접 만들어 `HANDLERS` 에 더하고 뺀 명령은 지운다(없으면 그 명령이 KeyError 로 끝남).
- 시험 환경: 본 동작이 설정 없이 돌려면 필요한 환경변수를 `tests/conftest.py` 앱 고유 구간의 `_TEST_ENV` 에 둔다
  (모든 시험 전에 설정됨, 예 `{"RTSP_BASE_URL": "rtsp://192.0.2.1/cam"}`). test_wiring 의 서비스 반복 시험도 이걸 쓴다.

`_wiring` 이 앱에서 찾는 이름(`HANDLERS`, `load_config(path, source=None, *, for_service=False)` 와 `e4cli.ConfigError`,
`launch_warnings`, 헬스 기본값·훅)과 test_wiring 이 앱에 맞추는 conftest fixture(`wiring_subcommand_args`·`wiring_config_text`·
`wiring_service_setup`·`wiring_test_env`, 앱 fixture 구간·`pytest_plugins`)는 생성물의 `docs/setup.md` "`_wiring` 과 앱의 약속"·"시험 fixture" 에 적는다.

저장소 secret 목록처럼 답(`dist_deps`)에 따라 바뀌는 안내는 앱 소유 README 가 아니라 배선 쪽 문서 `docs/setup.md` 에 둔다.

## 검사

```bash
git config core.hooksPath .githooks
scripts/check_generated.sh                 # 전부(minimal·config·service·docker·sub·update·update-sub)
scripts/check_generated.sh docker          # 하나만
scripts/check_generated.sh sub             # 설정+서비스+도커+앱 하위 명령(live,batch)
scripts/check_generated.sh update          # 답 바꿔 update(minimal → has_config → has_service)
scripts/check_generated.sh update-sub      # 같은 것을 하위 명령(live,batch) 구조로
```

조합마다 생성 → 셸 문법(`bash -n`·shellcheck)·워크플로 YAML·남은 템플릿 문법 검사,
공용 `app_config.py`(공개 `E4-Actions/workflows` 의 `v1`, `APP_CONFIG=<경로>` 로 바꿈)로 생성된 설정 파일 검사 → 공개 `E4-Python/cli-base-dist` 의 e4cli
wheel(SHA256SUMS 대조, Python 3.15) 설치 → `ruff check`·`ruff format --check`·`pytest` 를 돌린다. 토큰을 쓰지 않는다.
`update`·`update-sub` 는 minimal 로 생성·커밋한 뒤 `copier update -d has_config=true`, 이어서 `-d has_service=true` 를 하고 단계마다
`--help` 의 `--config`·`init`(·`service`), `init <폴더>` 의 파일 생성, 검사(ruff·pytest, test_wiring 포함)를 확인한다. has_service 를 켠 뒤에는 앱 소유 cli.py 를 안 고친 상태에서
서비스 반복 시험이 실패하는지 본 다음, 같은 답으로 새로 만든 앱 소유 파일로 바꿔(docs/setup.md 안내대로 고친 셈) 통과를 확인한다.
서비스 조합은 앱 소유 `cli.py` 에 늘 비정상이라 답하는 `health_status` 훅을 더한 상태로도 `tests/test_wiring.py` 가 통과하는지 본다
(서비스 반복 시험은 앱 훅으로 판정하는 게 맞아 뺀다).
`sub` 조합은 `scripts/app_variant.py` 로 앱을 다른 모양(batch 필수 위치 인자, live 가 자체 루프·자체 상태 형식·세 인자 훅,
서비스용 엄격 검사, 설정 파일 없을 때 환경변수 필요)으로 바꿔 conftest 를 안 고치면 해당 시험 네 개가 실패하고, `wiring_*` fixture 만 고치면 test_wiring 이 통과하는지 본다.

## 판

git 태그 `vX.Y.Z` 다. `copier update` 는 태그 기준으로 받으므로 병합 뒤 main 에 태그를 단다.

CI/CD 가 공용 워크플로 호출로 바뀌기 전 판(v0.2 이하)에서 만든 저장소를 갱신할 때 손으로 할 일:

- `release.yml`·`ci.yml` 의 앱 고유 구간에 적었던 값을 옮긴다: 시험 마커·추가 파일·설치 인자 → `.github/config/test.toml`,
  빌드 전 준비 → `scripts/ci_prepare.sh`, 설치본 스모크 → `scripts/ci_smoke.sh`. CI 제한 시간은 공용 쪽이 정한다.
- `automerge` 라벨을 만들고, GitHub App(`DIST_APP_ID`)의 설치 대상에 소스 저장소도 넣는다.
- `copier update` 는 `release.yml`·`ci.yml` 에 충돌을 남긴다. 앱 고유 값을 먼저 옮겨 적고, 두 파일은 같은 답으로 새로 만든 파일로 통째로 바꾼다.
- 워크플로를 바꾸는 PR 이라 자동 병합되지 않는다. `gh workflow run ci.yml --ref <작업 브랜치>` 로 그 브랜치를 검사하고(main 의 `ci.yml` 에
  `workflow_dispatch` 가 아직 없어도 된다) 통과하면 손으로 병합한다.
