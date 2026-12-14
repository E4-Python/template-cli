#!/usr/bin/env bash
# 템플릿을 조합별로 생성해 생성물 검사(ruff check·ruff format --check·pytest·셸 문법·워크플로 YAML·actionlint·공용 설정 검사)를 돌린다.
# 사용: scripts/check_generated.sh [조합...]   조합: minimal config service docker sub update update-sub(기본 전부)
#   sub: 설정+서비스+도커+앱 하위 명령(live,batch)
#   update(-sub): minimal(하위 명령 live,batch) 생성·커밋 → copier update -d has_config=true → -d has_service=true,
#   단계마다 배선·검사 확인(서비스를 켠 뒤 앱 소유 cli.py 를 안 고치면 서비스 반복 시험이 실패하는지도 확인)
# 환경 변수: CHECK_OUT(생성 폴더 루트, 기본 임시 폴더), PYTHON(기본 3.15), COPIER(기본 copier==9.19.1),
#   APP_CONFIG(공용 app_config.py 경로. 기본은 공개 저장소 E4-Actions/workflows 의 v1 에서 받음)
# 토큰을 쓰지 않는다: e4cli 는 공개 배포 저장소(E4-Python/cli-base-dist) Release wheel 을
# 생성물의 scripts/fetch_dist_wheels.py 가 SHA256SUMS 대조 뒤 받는다(비공개 git 의존을 받지 않음).
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
python=${PYTHON:-3.15}
copier=${COPIER:-copier==9.19.1}
out=${CHECK_OUT:-$(mktemp -d)}
combos=("$@")
[ "${1:-}" != --one ] || combos=()
[ ${#combos[@]} -gt 0 ] || combos=(minimal config service docker sub update update-sub)

answers() {
  case "$1" in
    minimal) echo "has_config=false has_service=false has_docker=false" ;;
    # config 는 package_name 을 배포 이름과 다르게 둬 wheel 이름(배포 이름 기준)·import 경로(package_name)가 섞이지 않는지 봄
    config) echo "has_config=true has_service=false has_docker=false package_name=democfg" ;;
    service) echo "has_config=true has_service=true has_docker=false" ;;
    docker) echo "has_config=true has_service=true has_docker=true" ;;
    sub) echo "has_config=true has_service=true has_docker=true subcommands=live,batch" ;;
    update | update-sub) echo "" ;;
    *) echo "알 수 없는 조합: $1 (minimal·config·service·docker·sub·update·update-sub)" >&2; return 2 ;;
  esac
}

# 생성된 .github/config/*.toml 을 공용 워크플로와 같은 검사기로 읽고, 답대로 값이 나오는지 확인
# 사용: check_config <생성 폴더> <wheel 이름> <docker 답(true·false)>
check_config() {
  local json
  json=$(uv run --quiet --no-project --python "$python" python -I "$APP_CONFIG" --repo "$1")
  python3 - "$json" "$2" "$3" <<'PY'
import json
import sys

config, dist, docker = json.loads(sys.argv[1]), sys.argv[2], sys.argv[3] == "true"
image = "ghcr.io/e4-python/" + dist.replace("_", "-") if docker else ""
tags = ("win_amd64", "manylinux*_x86_64", "manylinux*_aarch64")
expected = {
    "dist_name": dist,
    "linux_arm64": True,
    "image": image,
    "image_check": "bash scripts/ci_verify_image.sh" if docker else "",
    "prepare": "bash scripts/ci_prepare.sh",
    "smoke": "bash scripts/ci_smoke.sh",
    "install_check": "bash scripts/ci_post_install.sh",
    "assets": "bash scripts/ci_assets.sh",
    "public_repo": "E4-Python/" + dist.replace("_", "-") + "-dist",
}
wrong = {k: (config[k], v) for k, v in expected.items() if config[k] != v}
missing = {f"{dist}-*-{tag}.whl" for tag in tags} - set(config["public_expect"].splitlines())
if wrong or missing or not config["public_check"]:
    sys.exit(f"설정 값 불일치(실제, 기대): {wrong}, 없는 wheel 패턴: {sorted(missing)}")
PY
}

git_ci() { git -c user.name=ci -c user.email=ci@example.com "$@"; }

# 생성물 폴더를 git 으로 커밋하고 .venv 에 공개 배포 wheel·검사 도구·앱(-e) 설치
install_env() {
  (
    cd "$1"
    git init -q -b main
    git_ci add -A
    git_ci commit -q -m "chore: 생성"
    uv venv -q --python "$python" .venv
    python3 scripts/fetch_dist_wheels.py --platform linux-x86_64 --out wheels
    uv pip install -q --python .venv/bin/python wheels/*.whl "pytest>=8.0" "pytest-xdist>=3.5" "ruff>=0.8" "pyyaml>=6.0"
    SETUPTOOLS_SCM_PRETEND_VERSION=0.0.0.dev0 uv pip install -q --python .venv/bin/python --no-deps -e .
  )
}

run_checks() {
  (
    cd "$1"
    .venv/bin/ruff check .
    .venv/bin/ruff format --check .
    .venv/bin/python -m pytest -q -n auto
  )
}

# 답을 바꿔 update: 앱 소유 파일(cli.py 등)을 그대로 둬도 _wiring.py·test_wiring.py 가 다시 만들어져 배선이 바뀌는지
# 사용: check_update <이름> <하위 명령(쉼표, 빈 값이면 단일 명령)>
check_update() {
  local name=$1 subs=$2 dest="$out/$1" exe help run=()
  local app="demo-$name"
  [ -z "$subs" ] || run=("${subs%%,*}")  # 본 동작·서비스 명령 = 첫 하위 명령
  # update 는 생성 때의 _commit 을 다시 받아 비교하므로 커밋 안 한 변경(임시 커밋)으로는 못 돎
  if [ -n "$(git -C "$root" status --porcelain)" ]; then
    echo "[$name] 템플릿에 커밋 안 한 변경이 있음: 커밋한 뒤 다시 실행" >&2
    exit 1
  fi
  echo "::group::[$name] minimal(하위 명령: ${subs:-없음}) 생성·설치"
  rm -rf "$dest"
  uvx "$copier" copy --quiet --defaults --vcs-ref HEAD -d app_name="$app" -d subcommands="$subs" \
    -d has_config=false -d has_service=false -d has_docker=false "$root" "$dest"
  install_env "$dest"
  exe="$dest/.venv/bin/$app"
  help=$("$exe" "${run[@]}" --help)
  if grep -q -- '--config' <<<"$help"; then echo "[$name] minimal 인데 --config 가 있음" >&2; exit 1; fi
  echo "::endgroup::"

  local step
  for step in has_config has_service; do
    echo "::group::[$name] copier update -d $step=true"
    (cd "$dest" && uvx "$copier" update --quiet --defaults --vcs-ref HEAD -d "$step=true")
    if (cd "$dest" && git status --porcelain | grep -E '\.rej$') ||
      grep -rln '^<<<<<<< ' "$dest" --exclude-dir=.git --exclude-dir=.venv; then
      echo "[$name] $step: update 충돌" >&2
      exit 1
    fi
    (cd "$dest" && git_ci add -A && git_ci commit -q -m "chore: $step 켬")
    help=$("$exe" --help)
    grep -qE '^\s+init\s' <<<"$help"
    "$exe" init "$dest/init-check" >/dev/null
    test -s "$dest/init-check/config.yaml"
    rm -rf "$dest/init-check"
    help=$("$exe" "${run[@]}" --help)
    grep -q -- '--config' <<<"$help"
    if [ "$step" = has_service ]; then
      grep -qE '^\s+service\s' <<<"$("$exe" --help)"
      grep -q -- '--health-check' <<<"$help"
      # 앱 소유 cli.py 는 아직 한 번 돌고 끝나는 본 동작: 서비스 반복 시험이 그걸 잡아야 함
      # 종료 코드 1(시험 실패)만 인정: 5(선택된 시험 없음) 등은 잡은 게 아님
      local rc=0
      (cd "$dest" && .venv/bin/python -m pytest -q -k test_service_run_repeats >/dev/null) || rc=$?
      if [ "$rc" -ne 1 ]; then
        echo "[$name] cli.py 가 run_periodic 을 안 부르는데 서비스 반복 시험 종료 코드 $rc(1 이어야 함)" >&2
        exit 1
      fi
      # docs/setup.md 의 안내대로 앱 소유 파일을 고친 셈: 같은 답으로 새로 만든 앱 소유 파일로 바꿈
      local fresh="$out/$name-fresh" f
      rm -rf "$fresh"
      uvx "$copier" copy --quiet --defaults --vcs-ref HEAD -d app_name="$app" -d subcommands="$subs" \
        -d has_config=true -d has_service=true -d has_docker=false "$root" "$fresh"
      for f in src/demo_${name//-/_}/cli.py src/demo_${name//-/_}/config.py \
        src/demo_${name//-/_}/config.example.yaml tests/test_cli.py; do
        cp "$fresh/$f" "$dest/$f"
      done
      rm -rf "$fresh"
    fi
    run_checks "$dest"
    echo "::endgroup::"
  done
  echo "[$name] 통과"
}

check_one() {
  local combo=$1 dest="$out/$1" data=() kv
  for kv in $(answers "$combo"); do data+=(-d "$kv"); done
  echo "::group::[$combo] 생성"
  rm -rf "$dest"
  # 작업 트리(커밋 안 한 변경 포함)를 그대로 씀: --vcs-ref HEAD
  uvx "$copier" copy --quiet --defaults --vcs-ref HEAD -d app_name="demo-$combo" "${data[@]}" "$root" "$dest"
  echo "::endgroup::"

  echo "::group::[$combo] 파일 구성"
  (cd "$dest" && find . -path ./.git -prune -o -type f -print | sort)
  local expect_docker=false f
  case "$(answers "$combo")" in *has_docker=true*) expect_docker=true ;; esac
  for f in Dockerfile .dockerignore scripts/ci_verify_image.sh; do
    if $expect_docker; then test -f "$dest/$f"; else test ! -e "$dest/$f"; fi
  done
  # 배포 저장소 README 원본(생성물 .gitignore 의 /dist/* 예외. 템플릿 쪽에서도 ignore 에 걸려 빠지기 쉬움)
  test -f "$dest/dist/README.md"
  # 오프라인 묶음 만들기(download 셋)·설치·제거 스크립트·설치 확인(offline_check)과 공용 워크플로가 부르는 훅
  # (첨부와 공개 배포 목록의 일치는 생성물의 tests/test_workflows.py 가 훅을 돌려 확인)
  for f in download.py download.sh download.ps1 setup.sh setup.ps1 uninstall.sh uninstall.ps1 offline_check.py \
    ci_prepare.sh ci_smoke.sh ci_post_install.sh ci_assets.sh ci_dist_smoke.sh; do
    test -f "$dest/scripts/$f"
  done
  # 오프라인 설치 확인 워크플로(실제 실행은 앱 저장소 PR 이 함: 템플릿 저장소에는 Release 가 없음)
  test -f "$dest/.github/workflows/offline-check.yml"
  grep -q 'scripts/offline_check.py' "$dest/.github/workflows/offline-check.yml"
  # 호출 파일은 공용 워크플로 하나만 부름(순서·단계를 다시 적지 않음)
  for f in ci.yml:python-ci ci-wake.yml:ci-wake release.yml:python-release prune.yml:prune-dev pr-title.yml:pr-title; do
    grep -q "^    uses: E4-Actions/workflows/.github/workflows/${f#*:}.yml@v1$" "$dest/.github/workflows/${f%%:*}" ||
      { echo "[$combo] ${f%%:*} 가 공용 ${f#*:}.yml@v1 을 부르지 않음" >&2; exit 1; }
    if grep -qE '^ +(steps|run|runs-on):' "$dest/.github/workflows/${f%%:*}"; then
      echo "[$combo] 호출 파일 ${f%%:*} 에 단계가 있음" >&2
      exit 1
    fi
  done
  if [ "$combo" = minimal ]; then
    test ! -e "$dest/src/demo_minimal/config.py" && test ! -e "$dest/src/demo_minimal/config.example.yaml"
  fi
  echo "::endgroup::"

  echo "::group::[$combo] 설정 파일(공용 app_config.py)"
  check_config "$dest" "demo_$combo" "$expect_docker"
  echo "::endgroup::"

  echo "::group::[$combo] 정적 검사(셸 문법·워크플로 YAML)"
  for f in "$dest"/scripts/*.sh "$dest"/.githooks/pre-push; do
    bash -n "$f"
  done
  # pre-push 는 git 이 넘기는 네 값을 다 읽어야 해서 안 쓰는 변수 경고(SC2034)만 뺌
  uv run --quiet --no-project --with shellcheck-py shellcheck -S warning -e SC2034 \
    "$dest"/scripts/*.sh "$dest"/.githooks/pre-push
  for f in "$dest"/.github/workflows/*.yml; do
    uv run --quiet --no-project --with pyyaml python -c \
      'import sys, yaml; yaml.safe_load(open(sys.argv[1], encoding="utf-8"))' "$f"
  done
  # 워크플로 문법·식·권한과 안의 셸 스크립트(shellcheck): GitHub 호스트 러너 라벨이 어디에도 없어야 함
  (cd "$dest" && uv run --quiet --no-project --with actionlint-py --with shellcheck-py actionlint .github/workflows/*.yml)
  if grep -rnE 'ubuntu-|windows-latest|macos-' "$dest/.github"; then
    echo "[$combo] 워크플로에 GitHub 호스트 러너 라벨이 남음" >&2
    exit 1
  fi
  # Dockerfile 규칙 검사(빌드는 안 함: uv.lock 이 비공개 git 의존이라 생성 직후에는 못 만듦)
  if [ -f "$dest/Dockerfile" ] && command -v docker >/dev/null; then
    docker build --check "$dest"
  fi
  # 치환 안 된 jinja 문법(워크플로는 GitHub 식 ${{ }} 가 정상이라 {% {# 만), 원본 앱 이름이 남으면 실패
  if grep -rnE '\{\{|\{%|(^|[^$])\{#' "$dest" --exclude-dir=.git --exclude-dir=.github ||
    grep -rnE '\{%|\{#' "$dest/.github" ||
    grep -rniE 'occupancy|rtsp.recorder|recorder_tag' "$dest" --exclude-dir=.git; then
    echo "[$combo] 치환 안 된 템플릿 문법이나 원본 앱 이름이 남음" >&2
    exit 1
  fi
  echo "::endgroup::"

  echo "::group::[$combo] 설치(공개 배포 wheel)"
  install_env "$dest"
  echo "::endgroup::"

  echo "::group::[$combo] ruff·pytest"
  run_checks "$dest"
  echo "::endgroup::"

  if grep -q '^has_service: true' "$dest/.copier-answers.yml"; then
    echo "::group::[$combo] 앱 health_status 훅이 있어도 test_wiring 통과"
    (
      cd "$dest"
      cli="src/demo_$combo/cli.py"
      # 늘 비정상이라 답하는 훅: 기본 판정 시험이 훅을 끄지 않으면 실패함(서비스 반복 시험은
      # 앱 훅으로 판정하는 게 맞아 뺌)
      printf '\n\ndef health_status(target, max_age):\n    return False, {"detail": "hook"}\n' >>"$cli"
      .venv/bin/python -m pytest -q tests/test_wiring.py \
        --deselect tests/test_wiring.py::test_service_run_repeats_and_writes_health_file
      git checkout -q -- "$cli"
    )
    echo "::endgroup::"
  fi

  if [ "$combo" = sub ]; then
    echo "::group::[$combo] 다른 앱 모양(필수 위치 인자·자체 루프·서비스용 엄격 검사·시험용 환경변수)을 conftest fixture 로 맞춤"
    (
      cd "$dest"
      local variant="$root/scripts/app_variant.py" expected
      .venv/bin/python "$variant" . "demo_$combo" app
      # conftest 를 맞추기 전에는 그 시험들이 실패해야 fixture 가 실제로 쓰인다는 뜻
      expected=$'tests/test_wiring.py::test_subcommand_is_required_and_dispatched
tests/test_wiring.py::test_dry_run_plan_common_part
tests/test_wiring.py::test_service_install_dry_run_registers_bootstrap
tests/test_wiring.py::test_service_run_repeats_and_writes_health_file'
      if .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_wiring.py -rf >"$out/$combo-variant.log" 2>&1; then
        echo "conftest 를 안 고쳤는데 통과함" >&2
        exit 1
      fi
      diff <(grep -oE '^FAILED [^ ]+' "$out/$combo-variant.log" | cut -d' ' -f2 | sort) <(sort <<<"$expected")
      .venv/bin/python "$variant" . "demo_$combo" conftest
      .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_wiring.py
      git checkout -q -- src tests
    )
    echo "::endgroup::"
  fi

  echo "::group::[$combo] wheel 이름과 설치 스크립트 패턴"
  (
    cd "$dest"
    local dist="demo_$combo" built
    SETUPTOOLS_SCM_PRETEND_VERSION=0.0.0 uv build -q --wheel -o "$out/$combo-wheel"
    built=$(basename "$(ls "$out/$combo-wheel"/*.whl)")
    echo "빌드: $built"
    [[ $built == "$dist"-* ]]
    grep -q "^APP_GLOB='$dist-" scripts/install.sh
    grep -q "\$AppGlob = '$dist-" scripts/install.ps1
    rm -rf "${out:?}/$combo-wheel"
  )
  echo "::endgroup::"
  echo "[$combo] 통과"
}

if [ "${1:-}" = --one ]; then
  case "$2" in
    update) check_update update ""; exit 0 ;;
    update-sub) check_update update-sub "live,batch"; exit 0 ;;
  esac
  check_one "$2"  # 하위 프로세스: set -e 가 그대로 적용됨(if 조건 안의 함수 호출은 set -e 가 꺼짐)
  exit 0
fi

if [ -z "${APP_CONFIG:-}" ]; then
  APP_CONFIG=$(mktemp -d)/app_config.py
  curl -fsSL --retry 3 --max-time 60 -o "$APP_CONFIG" \
    https://raw.githubusercontent.com/E4-Actions/workflows/v1/scripts/app_config.py
fi
export APP_CONFIG

failed=()
for combo in "${combos[@]}"; do
  answers "$combo" >/dev/null
  if ! CHECK_OUT="$out" "$0" --one "$combo"; then
    failed+=("$combo")
    echo "[$combo] 실패" >&2
  fi
done
echo "생성 폴더: $out"
if [ ${#failed[@]} -gt 0 ]; then
  echo "실패 조합: ${failed[*]}" >&2
  exit 1
fi
echo "모든 조합 통과: ${combos[*]}"
