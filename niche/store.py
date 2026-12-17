"""Хранение результатов сбора: зашифрованные JSONL-части в ветке data.

Каждая порция пишется отдельным файлом results/<job_id>/part-*.bin, поэтому
прерванный сбор ничего не теряет: повторный запуск пропускает готовые задачи.
"""
from __future__ import annotations

import json
import subprocess
import time
import uuid
from pathlib import Path
from typing import Callable, Iterator

from niche.crypto_box import open_sealed, seal

Publish = Callable[[list[Path], str], None]

# Коды, при которых повтор той же задачи бессмысленен: пустой запрос и неверный параметр.
TERMINAL_TASK_CODES = {2, 400}


class ResultStore:
    def __init__(self, data_dir: Path, job_id: str, key: bytes, publish: Publish | None = None):
        if not job_id or "/" in job_id or job_id.startswith("."):
            raise ValueError(f"bad job id: {job_id!r}")
        self.dir = Path(data_dir) / "results" / job_id
        self.job_id = job_id
        self.key = key
        self.publish = publish

    def iter_records(self) -> Iterator[dict]:
        if not self.dir.exists():
            return
        for path in sorted(self.dir.glob("part-*.bin")):
            for line in open_sealed(self.key, path.read_bytes()).decode("utf-8").splitlines():
                if line.strip():
                    yield json.loads(line)

    def done_keys(self) -> set[str]:
        return {r["key"] for r in self.iter_records() if r.get("ok") or r.get("code") in TERMINAL_TASK_CODES}

    def write_part(self, records: list[dict]) -> Path | None:
        if not records:
            return None
        self.dir.mkdir(parents=True, exist_ok=True)
        name = f"part-{time.time_ns():020d}-{uuid.uuid4().hex[:6]}.bin"
        path = self.dir / name
        payload = "\n".join(json.dumps(r, ensure_ascii=False) for r in records).encode("utf-8")
        path.write_bytes(seal(self.key, payload))
        if self.publish:
            self.publish([path], f"results {self.job_id}: +{len(records)}")
        return path


def git_publisher(repo_dir: Path, branch: str = "data", attempts: int = 5,
                  run: Callable = subprocess.run, sleep: Callable[[float], None] = time.sleep) -> Publish:
    repo_dir = Path(repo_dir)

    def git(*args: str) -> subprocess.CompletedProcess:
        return run(["git", "-C", str(repo_dir), *args], check=False, capture_output=True, text=True)

    def publish(paths: list[Path], message: str) -> None:
        rel = [str(Path(p).resolve().relative_to(repo_dir.resolve())) for p in paths]
        if git("add", "--", *rel).returncode != 0:
            raise RuntimeError("git add failed")
        if git("commit", "-q", "-m", message).returncode != 0:
            raise RuntimeError("git commit failed")
        for attempt in range(attempts):
            if git("push", "-q", "origin", f"HEAD:{branch}").returncode == 0:
                return
            git("pull", "-q", "--rebase", "origin", branch)
            sleep(2 * (attempt + 1))
        raise RuntimeError("git push failed")

    return publish
