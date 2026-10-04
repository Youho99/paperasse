"""New version check: is the local copy behind the published repository (git remote "origin")?

Paperasse.bat already runs `git pull` at each launch; this only warns when the app stays open for days.
Disabled with the environment variable PAPERASSE_NO_UPDATE_CHECK=1. Never raises: any problem means "unknown".
"""
import os
import subprocess

from . import config


def _git(*args: str, timeout: float = 15) -> str:
    result = subprocess.run(["git", *args], cwd=config.REPO_DIR, capture_output=True, text=True, timeout=timeout,
                            check=True)
    return result.stdout.strip()


def commits_behind() -> int | None:
    """Number of published commits not yet installed, or None if unknown (no git, no remote, offline...)."""
    if os.environ.get("PAPERASSE_NO_UPDATE_CHECK") == "1":
        return None
    try:
        _git("remote", "get-url", "origin", timeout=5)
        _git("fetch", "--quiet", "origin")
        upstream = _git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", timeout=5)
        return int(_git("rev-list", "--count", f"HEAD..{upstream}", timeout=5))
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
