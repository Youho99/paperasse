import subprocess
import threading
import time

from paperasse import config, updates


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def test_commits_behind_with_real_repos(tmp_path, monkeypatch):
    remote, mine, other = tmp_path / "remote.git", tmp_path / "mine", tmp_path / "other"
    _git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    _git(tmp_path, "clone", str(remote), str(other))
    for repo in (other,):
        _git(repo, "config", "user.email", "t@t"), _git(repo, "config", "user.name", "t")
    (other / "a.txt").write_text("1")
    _git(other, "add", "."), _git(other, "commit", "-m", "1"), _git(other, "push", "origin", "HEAD:main")
    _git(tmp_path, "clone", str(remote), str(mine))
    monkeypatch.setattr(config, "REPO_DIR", mine)
    assert updates.commits_behind() == 0
    (other / "b.txt").write_text("2")
    _git(other, "add", "."), _git(other, "commit", "-m", "2"), _git(other, "push", "origin", "HEAD:main")
    assert updates.commits_behind() == 1


def test_cached_check_never_blocks(monkeypatch):
    calls, network = [], threading.Event()
    monkeypatch.setattr(updates, "_last_check", None)
    monkeypatch.setattr(updates, "_behind", None)
    monkeypatch.setattr(updates, "commits_behind", lambda: calls.append(1) or network.wait(5) and 3)
    assert updates.cached_commits_behind() is None  # first call only starts the background check
    network.set()
    for _ in range(100):
        if updates._behind is not None:
            break
        time.sleep(0.01)
    assert updates.cached_commits_behind() == 3
    assert calls == [1]  # not re-run within the day


def test_no_remote_or_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "REPO_DIR", tmp_path)
    assert updates.commits_behind() is None
    monkeypatch.setenv("PAPERASSE_NO_UPDATE_CHECK", "1")
    assert updates.commits_behind() is None
