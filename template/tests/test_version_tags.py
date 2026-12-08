"""개발판 태그가 있어도 hatch-vcs 가 정식 태그(vX.Y.Z)만 기준으로 판을 계산하는지 확인한다."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or shutil.which("uvx") is None,
    reason="git·uvx 필요",
)


def run(cwd: Path, *cmd: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "SETUPTOOLS_SCM"))}
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, check=False)


def git(cwd: Path, *args: str) -> None:
    done = run(cwd, "git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args)
    assert done.returncode == 0, done.stderr


def test_dev_tag_is_ignored(tmp_path: Path) -> None:
    shutil.copy(ROOT / "pyproject.toml", tmp_path / "pyproject.toml")
    git(tmp_path, "init", "-b", "main")
    git(tmp_path, "add", "pyproject.toml")
    git(tmp_path, "commit", "-m", "a")
    git(tmp_path, "tag", "v0.1.0")
    git(tmp_path, "commit", "--allow-empty", "-m", "b")
    git(tmp_path, "tag", "0.1.1.dev1-gabc1234")
    done = run(tmp_path, "uvx", "--from", "hatch", "hatch", "version")
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip().startswith("0.1.1.dev1+g"), done.stdout
