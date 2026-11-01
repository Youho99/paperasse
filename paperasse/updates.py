"""New version check: is the local copy behind the published repository (git remote "origin")?

Paperasse.bat already runs `git pull` at each launch; this only warns when the app stays open for days.
Disabled with the environment variable PAPERASSE_NO_UPDATE_CHECK=1. Never raises: any problem means "unknown".
"""
import os
import subprocess
import threading
import time

from . import config

CHECK_EVERY = 24 * 3600  # seconds
_lock = threading.Lock()
_last_check: float | None = None
_behind: int | None = None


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


def _refresh() -> None:
    global _behind
    _behind = commits_behind()


def cached_commits_behind() -> int | None:
    """Last known commits_behind(), refreshed in a background thread at most once a day.

    The page never waits for the network: the first call returns None and starts the check.
    """
    global _last_check
    with _lock:
        if _last_check is None or time.monotonic() - _last_check > CHECK_EVERY:
            _last_check = time.monotonic()
            threading.Thread(target=_refresh, daemon=True).start()
    return _behind
