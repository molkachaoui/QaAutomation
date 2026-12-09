"""Publication automatique : seuls les fichiers approuvés sont commités et poussés sur main (dépôt temporaire)."""
import subprocess

import pytest

from pipeline import publish


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    work = tmp_path / "work"
    git(tmp_path, "clone", str(remote), str(work))
    for k, v in (("user.name", "t"), ("user.email", "t@t")):
        git(work, "config", k, v)
    git(work, "checkout", "-B", "main")
    (work / "tests" / "generated").mkdir(parents=True)
    (work / "cases").mkdir()
    (work / "README.md").write_text("x")
    git(work, "add", "."); git(work, "commit", "-m", "init"); git(work, "push", "-u", "origin", "main")
    monkeypatch.setattr(publish, "ROOT", work)
    return work, remote


def test_pushes_only_approved_files(repo):
    work, remote = repo
    (work / "tests" / "generated" / "test_req_01.py").write_text("def test_a(): pass\n")
    (work / "cases" / "REQ-01.json").write_text("{}")
    (work / "README.md").write_text("modifié mais non approuvé")
    r = publish.push_approved(["REQ-01"])
    assert r["ok"], r
    files = git(remote, "show", "--name-only", "--format=", "main").split()
    assert sorted(files) == ["cases/REQ-01.json", "tests/generated/test_req_01.py"]
    assert git(work, "status", "--short") == "M README.md"  # le reste n'est pas touché


def test_refuses_other_branch(repo):
    work, _ = repo
    git(work, "checkout", "-b", "autre")
    (work / "cases" / "REQ-01.json").write_text("{}")
    r = publish.push_approved(["REQ-01"])
    assert not r["ok"] and "autre" in r["message"]


def test_nothing_to_publish(repo):
    assert not publish.push_approved(["REQ-09"])["ok"]


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("QA_AUTO_PUSH", raising=False)
    monkeypatch.setattr(publish, "load_dotenv", lambda: None)
    assert publish.enabled() is False
