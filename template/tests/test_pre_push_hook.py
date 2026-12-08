"""`.githooks/pre-push` 가 main push 만 막는지 임시 bare 원격으로 확인한다."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".githooks" / "pre-push"

# release 의 wheel 시험은 .git 없이 복사한 tests 로 돌아 실행 비트·hook 설정이 없다
pytestmark = pytest.mark.skipif(
    shutil.which("git") is None
    or shutil.which("sh") is None
    or not (HOOK.parents[1] / ".git").exists(),
    reason="git·sh 와 저장소 checkout 필요",
)


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    assert git(tmp_path, "init", "--bare", "-b", "main", str(remote)).returncode == 0
    work = tmp_path / "work"
    assert git(tmp_path, "clone", str(remote), str(work)).returncode == 0
    assert git(work, "checkout", "-b", "main").returncode == 0
    assert git(work, "commit", "--allow-empty", "-m", "init").returncode == 0
    # 원격에 main 을 미리 둔다(hook 설정 전이라 막히지 않는다)
    assert git(work, "push", "origin", "main").returncode == 0
    assert git(work, "config", "core.hooksPath", str(HOOK.parent)).returncode == 0
    return work


def test_hook_is_executable() -> None:
    assert os.access(HOOK, os.X_OK) or os.name == "nt"


def test_main_push_rejected(clone: Path) -> None:
    assert git(clone, "commit", "--allow-empty", "-m", "next").returncode == 0
    result = git(clone, "push", "origin", "HEAD:main")
    assert result.returncode != 0
    assert "main 직접 push" in result.stderr


def test_main_delete_rejected(clone: Path) -> None:
    result = git(clone, "push", "origin", ":main")
    assert result.returncode != 0
    assert "main 직접 push" in result.stderr


def test_work_branch_allowed(clone: Path) -> None:
    result = git(clone, "push", "origin", "HEAD:refs/heads/chore/x")
    assert result.returncode == 0, result.stderr


def test_work_branch_delete_allowed(clone: Path) -> None:
    assert git(clone, "push", "origin", "HEAD:refs/heads/chore/x").returncode == 0
    result = git(clone, "push", "origin", ":chore/x")
    assert result.returncode == 0, result.stderr


def test_tag_allowed(clone: Path) -> None:
    assert git(clone, "tag", "v0.0.1").returncode == 0
    result = git(clone, "push", "origin", "v0.0.1")
    assert result.returncode == 0, result.stderr
