"""생성물(sub 조합)을 template-cli 기본과 다른 앱처럼 고쳐 test_wiring 이 앱 다양성을 받는지 확인.

단계:
- app: 앱 쪽만 고침. batch 필수 위치 인자, live 가 run_periodic 대신 자체 루프·자체 상태 형식
  (원본이 없으면 실패, 3인자 health_status 로 판정), config 의 서비스용 엄격 검사(name 필수),
  설정 파일이 없으면 환경변수 VARIANT_NAME 필요.
  conftest 를 안 고쳤으니 test_wiring 이 실패해야 한다.
- conftest: conftest.py 앱 고유 구간의 wiring_* fixture 를 그 앱에 맞게 고침. 이제 통과해야 한다.

사용: python scripts/app_variant.py <생성 폴더> <패키지> app|conftest
"""

from __future__ import annotations

import sys
from pathlib import Path


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise SystemExit(f"{path}: 바꿀 문구가 정확히 한 번 있어야 함: {old!r}")
    path.write_text(text.replace(old, new), encoding="utf-8")


def apply_app(root: Path, package: str) -> None:
    cli = root / "src" / package / "cli.py"
    _replace(cli, "import sys\n", "import os\nimport sys\nimport time\n")
    _replace(
        cli,
        "    return parser\n",
        '    _wiring.command_parser(parser, "batch").add_argument("inputs", nargs="+")\n'
        "    return parser\n",
    )
    _replace(
        cli,
        "    return _wiring.run_periodic(args, lambda: _tick(config), config.interval_seconds)\n",
        """    if not os.environ.get("VARIANT_SOURCE"):  # 실제 앱이면 카메라·모델 같은 외부 원본
        raise SystemExit("원본 없음")
    target = _wiring.health_file(args)
    target.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + (args.duration or 1.0)
    while time.monotonic() < deadline:
        target.write_text(json.dumps({"processed_epoch": time.time()}), encoding="utf-8")
        time.sleep(0.1)
    return 0


def health_status(target, max_age, args):
    try:
        processed = json.loads(target.read_text(encoding="utf-8"))["processed_epoch"]
    except (OSError, ValueError, KeyError) as exc:
        return False, {"reason": str(exc)}
    return time.time() - processed <= max_age, {"config": str(args.config)}
""",
    )
    config = root / "src" / package / "config.py"
    _replace(
        config,
        "    del for_service  # 이 예시 설정은 환경변수를 읽지 않아 서비스용 검사가 같음\n",
        "",
    )
    _replace(config, "import e4cli\n", "import os\n\nimport e4cli\n")
    _replace(
        config,
        "    if path is None:\n        return AppConfig()\n",
        "    if path is None:\n"
        '        if not os.environ.get("VARIANT_NAME"):\n'
        '            raise e4cli.ConfigError("설정 파일이 없으면 VARIANT_NAME 필요")\n'
        "        return AppConfig()\n",
    )
    _replace(
        config,
        "    try:\n        return _parse(data)\n",
        '    if for_service and "name" not in data:\n'
        '        raise e4cli.ConfigError(f"설정 오류: {where}: 서비스 설정에는 name 필요")\n'
        "    try:\n        return _parse(data)\n",
    )


def apply_conftest(root: Path) -> None:
    conftest = root / "tests" / "conftest.py"
    _replace(
        conftest,
        "    모든 시험에 넣을 값은 _TEST_ENV, 배선 시험(본 동작 없이 설정 읽기·dry-run)에만 필요한 값은 여기.\n"
        '    """\n    return {}\n',
        "    모든 시험에 넣을 값은 _TEST_ENV, 배선 시험(본 동작 없이 설정 읽기·dry-run)에만 필요한 값은 여기.\n"
        '    """\n    return {"VARIANT_NAME": "x"}\n',
    )
    _replace(conftest, "    return {}\n", '    return {"batch": ["x.mp4"]}\n')
    _replace(conftest, '    return ""\n', '    return "name: svc\\n"\n')
    _replace(
        conftest,
        "def wiring_service_setup() -> bool:\n",
        "def wiring_service_setup(monkeypatch: pytest.MonkeyPatch) -> bool:\n",
    )
    _replace(
        conftest,
        '(그 파일을 판정에 썼는지만 봄).\n    """\n',
        '(그 파일을 판정에 썼는지만 봄).\n    """\n'
        '    monkeypatch.setenv("VARIANT_SOURCE", "mock")\n',
    )


def main(argv: list[str]) -> int:
    root, package, stage = Path(argv[0]), argv[1], argv[2]
    if stage == "app":
        apply_app(root, package)
    elif stage == "conftest":
        apply_conftest(root)
    else:
        raise SystemExit(f"단계는 app·conftest 중 하나: {stage}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
