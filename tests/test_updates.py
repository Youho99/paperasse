import subprocess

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


def test_no_remote_or_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "REPO_DIR", tmp_path)
    assert updates.commits_behind() is None
    monkeypatch.setenv("PAPERASSE_NO_UPDATE_CHECK", "1")
    assert updates.commits_behind() is None
