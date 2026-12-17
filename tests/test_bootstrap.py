import json
import shutil
import subprocess

import pytest

from niche import bootstrap
from niche.crypto_box import derive_key
from niche.xmlriver import Client, Task


class Api:
    def __init__(self):
        self.balance = 10.0

    def fetch(self, url):
        if "/api/get_balance/" in url:
            return 200, f"{self.balance:.3f}".encode()
        self.balance -= 0.025
        if "bad" in url:
            return 200, b'{"error": "bad", "code": 400}'
        return 200, b'{"popular": []}'


def test_probe_records_balance_after_each_task():
    client = Client("u", "k", fetch=Api().fetch, sleep=lambda s: None)
    report = bootstrap.run_probe(client, [Task("wordstat_words", "a"), Task("wordstat_words", "bad")],
                                 settle_seconds=0)
    assert report["balance_start"] == 10.0
    assert [r["ok"] for r in report["results"]] == [True, False]
    assert report["results"][0]["balance_after"] == pytest.approx(9.975)
    assert report["results"][1]["code"] == 400


@pytest.mark.skipif(shutil.which("age") is None, reason="age is not installed")
def test_transport_key_is_readable_only_with_identity(tmp_path):
    identity = tmp_path / "id.key"
    subprocess.run(["age-keygen", "-o", str(identity)], check=True, capture_output=True)
    recipient = subprocess.run(["age-keygen", "-y", str(identity)], check=True, capture_output=True,
                               text=True).stdout.strip()
    out = tmp_path / "t.age"
    bootstrap.write_transport_key("api-key", recipient, out)
    assert derive_key("api-key").hex().encode() not in out.read_bytes()
    decrypted = subprocess.run(["age", "-d", "-i", str(identity), str(out)], check=True,
                               capture_output=True).stdout.decode().strip()
    assert decrypted == derive_key("api-key").hex()


def test_probe_tasks_are_valid():
    assert len({t.key for t in bootstrap.PROBE_TASKS}) == len(bootstrap.PROBE_TASKS)
