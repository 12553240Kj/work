"""Публичный репозиторий не должен содержать открытых данных исследования и ключей."""
import re
import subprocess
from pathlib import Path

import pytest

from niche.crypto_box import MAGIC

ROOT = Path(__file__).resolve().parents[1]
SEALED_DIRS = ("jobs/", "site-data/", "results/", "bootstrap/")
FORBIDDEN_SUFFIXES = (".jsonl", ".csv", ".sqlite", ".sqlite3", ".db", ".xlsx", ".agekey", ".key")
# Закрытый ключ age: префикс и 58 символов bech32.
AGE_PRIVATE_KEY = re.compile(rb"AGE-SECRET-KEY-1[0-9A-Z]{58}")


def tracked_files() -> list[str]:
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files"], check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [line for line in out.stdout.splitlines() if line]


def test_no_plaintext_data_files():
    bad = [f for f in tracked_files() if f.endswith(FORBIDDEN_SUFFIXES)]
    assert not bad, f"plaintext data files are tracked: {bad}"


def test_data_dirs_contain_only_sealed_files():
    bad = []
    for f in tracked_files():
        if f.startswith(SEALED_DIRS) and not f.endswith((".md", ".age")):
            if not (ROOT / f).read_bytes().startswith(MAGIC):
                bad.append(f)
    assert not bad, f"unsealed files in data directories: {bad}"


def test_no_private_keys_committed():
    bad = []
    for f in tracked_files():
        path = ROOT / f
        if path.is_file() and path.stat().st_size < 5_000_000 and AGE_PRIVATE_KEY.search(path.read_bytes()):
            bad.append(f)
    assert not bad, f"private key material found in: {bad}"
