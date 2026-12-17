import subprocess

import pytest

from niche.crypto_box import derive_key, is_sealed
from niche.store import ResultStore, git_publisher

KEY = derive_key("k")


def rec(key, ok=True, code=None):
    return {"key": key, "ok": ok, "code": code, "task": {}, "body": "тело" if ok else None}


def test_write_and_read_parts(tmp_path):
    store = ResultStore(tmp_path, "job1", KEY)
    assert store.write_part([]) is None
    p1 = store.write_part([rec("a"), rec("b", ok=False, code=110)])
    p2 = store.write_part([rec("c", ok=False, code=400)])
    assert p1 != p2 and is_sealed(p1.read_bytes())
    assert "тело".encode() not in p1.read_bytes()
    assert [r["key"] for r in store.iter_records()] == ["a", "b", "c"]
    # 110 — временная ошибка, её надо повторить; 400 — бессмысленно повторять.
    assert store.done_keys() == {"a", "c"}


def test_empty_store(tmp_path):
    assert ResultStore(tmp_path, "nothing", KEY).done_keys() == set()


@pytest.mark.parametrize("bad", ["", "../x", "a/b", ".hidden"])
def test_bad_job_ids(tmp_path, bad):
    with pytest.raises(ValueError):
        ResultStore(tmp_path, bad, KEY)


def test_publish_called_with_new_part(tmp_path):
    calls = []
    store = ResultStore(tmp_path, "j", KEY, publish=lambda paths, msg: calls.append((paths, msg)))
    path = store.write_part([rec("a")])
    assert calls == [([path], "results j: +1")]


def _git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def test_git_publisher_pushes_to_branch(tmp_path):
    remote = tmp_path / "remote.git"
    work = tmp_path / "work"
    _git(tmp_path, "init", "-q", "--bare", str(remote))
    _git(tmp_path, "init", "-q", "-b", "data", str(work))
    _git(work, "config", "user.email", "t@example.com")
    _git(work, "config", "user.name", "t")
    _git(work, "remote", "add", "origin", str(remote))
    (work / "README").write_text("x")
    _git(work, "add", "README")
    _git(work, "commit", "-q", "-m", "init")
    _git(work, "push", "-q", "origin", "data")

    store = ResultStore(work, "job", KEY, publish=git_publisher(work, sleep=lambda s: None))
    store.write_part([rec("a")])
    log = subprocess.run(["git", "-C", str(remote), "log", "--oneline", "data"], capture_output=True, text=True).stdout
    assert "results job: +1" in log


def test_git_publisher_raises_when_push_keeps_failing(tmp_path):
    def fake_run(cmd, **kw):
        rc = 1 if "push" in cmd else 0
        return subprocess.CompletedProcess(cmd, rc, "", "")

    publish = git_publisher(tmp_path, run=fake_run, sleep=lambda s: None, attempts=2)
    f = tmp_path / "x.bin"
    f.write_bytes(b"x")
    with pytest.raises(RuntimeError):
        publish([f], "m")
