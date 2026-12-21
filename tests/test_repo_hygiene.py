"""Guards against committing secrets, raw provider data or build artifacts to a PUBLIC repo."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(shutil.which("git") is None or not (ROOT / ".git").exists(),
                                reason="not a git checkout")


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


@pytest.mark.parametrize("path", [".env", "data/raw/anything.json", "data/external/odds_history/x.csv",
                                  "src/office.egg-info/PKG-INFO", "__pycache__/x.pyc"])
def test_path_is_git_ignored(path):
    assert git("check-ignore", "-q", path).returncode == 0, f"{path} is NOT ignored by .gitignore"


def test_no_tracked_secrets_data_or_artifacts():
    tracked = git("ls-files").stdout.splitlines()
    bad = [f for f in tracked if f == ".env" or f.startswith("data/") or ".egg-info/" in f]
    assert bad == [], f"tracked files that must not be public: {bad}"


def test_gitignore_has_one_entry_per_line():
    lines = (ROOT / ".gitignore").read_text(encoding="ascii").splitlines()
    for needed in (".env", "data/", "*.egg-info/", "node_modules/", "__pycache__/"):
        assert needed in lines, f".gitignore is missing the line {needed!r}"
