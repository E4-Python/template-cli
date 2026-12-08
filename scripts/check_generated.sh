#!/usr/bin/env bash
# 템플릿을 조합별로 생성해 생성물 검사(ruff check·ruff format --check·pytest·셸 문법·워크플로 YAML)를 돌린다.
# 사용: scripts/check_generated.sh [조합...]   조합: minimal config service docker update(기본 전부)
#   update: minimal 로 생성·커밋 → copier update -d has_config=true → -d has_service=true, 단계마다 배선·검사 확인
# 환경 변수: CHECK_OUT(생성 폴더 루트, 기본 임시 폴더), PYTHON(기본 3.15), COPIER(기본 copier==9.19.1)
# 토큰을 쓰지 않는다: e4cli 는 공개 배포 저장소(E4-Python/cli-base-dist) Release wheel 을
# 생성물의 scripts/fetch_dist_wheels.py 가 SHA256SUMS 대조 뒤 받는다(비공개 git 의존을 받지 않음).
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
python=${PYTHON:-3.15}
copier=${COPIER:-copier==9.19.1}
out=${CHECK_OUT:-$(mktemp -d)}
combos=("$@")
[ "${1:-}" != --one ] || combos=()
[ ${#combos[@]} -gt 0 ] || combos=(minimal config service docker update)

answers() {
  case "$1" in
    minimal) echo "has_config=false has_service=false has_docker=false" ;;
    # config 는 package_name 을 배포 이름과 다르게 둬 wheel 이름(배포 이름 기준)·import 경로(package_name)가 섞이지 않는지 봄
    config) echo "has_config=true has_service=false has_docker=false package_name=democfg" ;;
    service) echo "has_config=true has_service=true has_docker=false" ;;
    docker) echo "has_config=true has_service=true has_docker=true" ;;
    update) echo "has_config=false has_service=false has_docker=false" ;;
    *) echo "알 수 없는 조합: $1 (minimal·config·service·docker·update)" >&2; return 2 ;;
  esac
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
    python3 scripts/fetch_dist_wheels.py --platform linux --out wheels
    uv pip install -q --python .venv/bin/python wheels/*.whl "pytest>=8.0" "ruff>=0.8" "pyyaml>=6.0"
    SETUPTOOLS_SCM_PRETEND_VERSION=0.0.0.dev0 uv pip install -q --python .venv/bin/python --no-deps -e .
  )
}

run_checks() {
  (
    cd "$1"
    .venv/bin/ruff check .
    .venv/bin/ruff format --check .
    .venv/bin/python -m pytest -q
  )
}

# 답을 바꿔 update: 앱 소유 파일(cli.py 등)을 그대로 둬도 _wiring.py·test_wiring.py 가 다시 만들어져 배선이 바뀌는지
check_update() {
  local dest="$out/update" exe help
  # update 는 생성 때의 _commit 을 다시 받아 비교하므로 커밋 안 한 변경(임시 커밋)으로는 못 돎
  if [ -n "$(git -C "$root" status --porcelain)" ]; then
    echo "[update] 템플릿에 커밋 안 한 변경이 있음: 커밋한 뒤 다시 실행" >&2
    exit 1
  fi
  echo "::group::[update] minimal 생성·설치"
  rm -rf "$dest"
  uvx "$copier" copy --quiet --defaults --vcs-ref HEAD -d app_name=demo-update \
    -d has_config=false -d has_service=false -d has_docker=false "$root" "$dest"
  install_env "$dest"
  exe="$dest/.venv/bin/demo-update"
  help=$("$exe" --help)
  if grep -q -- '--config' <<<"$help"; then echo "[update] minimal 인데 --config 가 있음" >&2; exit 1; fi
  echo "::endgroup::"

  local step
  for step in has_config has_service; do
    echo "::group::[update] copier update -d $step=true"
    (cd "$dest" && uvx "$copier" update --quiet --defaults --vcs-ref HEAD -d "$step=true")
    if (cd "$dest" && git status --porcelain | grep -E '\.rej$') ||
      grep -rln '^<<<<<<< ' "$dest" --exclude-dir=.git --exclude-dir=.venv; then
      echo "[update] $step: update 충돌" >&2
      exit 1
    fi
    (cd "$dest" && git_ci add -A && git_ci commit -q -m "chore: $step 켬")
    help=$("$exe" --help)
    grep -q -- '--config' <<<"$help"
    grep -qE '^\s+init\s' <<<"$help"
    "$exe" init "$dest/init-check" >/dev/null
    test -s "$dest/init-check/config.yaml"
    rm -rf "$dest/init-check"
    if [ "$step" = has_service ]; then
      grep -qE '^\s+service\s' <<<"$help"
      grep -q -- '--health-check' <<<"$help"
    fi
    run_checks "$dest"
    echo "::endgroup::"
  done
  echo "[update] 통과"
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
  local expect_docker=false
  [ "$combo" = docker ] && expect_docker=true
  if $expect_docker; then
    test -f "$dest/Dockerfile" && test -f "$dest/.dockerignore" && test -f "$dest/scripts/ci_verify_image.sh"
  else
    test ! -e "$dest/Dockerfile" && test ! -e "$dest/scripts/ci_verify_image.sh"
  fi
  # 배포 저장소 README 원본(생성물 .gitignore 의 /dist/* 예외. 템플릿 쪽에서도 ignore 에 걸려 빠지기 쉬움)
  test -f "$dest/dist/README.md"
  if [ "$combo" = minimal ]; then
    test ! -e "$dest/src/demo_minimal/config.py" && test ! -e "$dest/src/demo_minimal/config.example.yaml"
  fi
  echo "::endgroup::"

  echo "::group::[$combo] 정적 검사(셸 문법·워크플로 YAML)"
  local f
  for f in "$dest"/scripts/*.sh "$dest"/.githooks/pre-push; do
    bash -n "$f"
    # pre-push 는 git 이 넘기는 네 값을 다 읽어야 해서 안 쓰는 변수 경고(SC2034)만 뺌
    if command -v shellcheck >/dev/null; then shellcheck -S warning -e SC2034 "$f"; fi
  done
  for f in "$dest"/.github/workflows/*.yml; do
    uv run --quiet --no-project --with pyyaml python -c \
      'import sys, yaml; yaml.safe_load(open(sys.argv[1], encoding="utf-8"))' "$f"
  done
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
    grep -q "^        $dist-\*-win_amd64.whl" .github/workflows/release.yml
    rm -rf "${out:?}/$combo-wheel"
  )
  echo "::endgroup::"
  echo "[$combo] 통과"
}

if [ "${1:-}" = --one ]; then
  if [ "$2" = update ]; then check_update; exit 0; fi
  check_one "$2"  # 하위 프로세스: set -e 가 그대로 적용됨(if 조건 안의 함수 호출은 set -e 가 꺼짐)
  exit 0
fi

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
