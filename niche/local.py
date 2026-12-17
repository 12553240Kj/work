"""Инструменты аналитика (запускаются локально, не в Actions).

    python -m niche.local key            # расшифровать транспортный ключ из ветки data
    python -m niche.local seal IN OUT    # зашифровать файл ключом S (например, задание)
    python -m niche.local unseal IN OUT  # расшифровать файл ключом S
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from niche.crypto_box import open_sealed, seal

CONFIG_DIR = Path.home() / ".config" / "niche"
IDENTITY = CONFIG_DIR / "analyst.agekey"
TRANSPORT_KEY = CONFIG_DIR / "transport.key"


def load_transport_key(path: Path = TRANSPORT_KEY) -> bytes:
    key = bytes.fromhex(path.read_text().strip())
    if len(key) != 32:
        raise ValueError("transport key must be 32 bytes")
    return key


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("key")
    k.add_argument("--age-file", type=Path, required=True)
    for name in ("seal", "unseal"):
        p = sub.add_parser(name)
        p.add_argument("src", type=Path)
        p.add_argument("dst", type=Path)
    args = parser.parse_args(argv)

    if args.cmd == "key":
        hex_key = subprocess.run(["age", "-d", "-i", str(IDENTITY), str(args.age_file)],
                                 check=True, capture_output=True).stdout.decode().strip()
        bytes.fromhex(hex_key)
        TRANSPORT_KEY.write_text(hex_key + "\n")
        TRANSPORT_KEY.chmod(0o600)
        print(f"transport key saved to {TRANSPORT_KEY}")
    elif args.cmd == "seal":
        args.dst.write_bytes(seal(load_transport_key(), args.src.read_bytes()))
    else:
        args.dst.write_bytes(open_sealed(load_transport_key(), args.src.read_bytes()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
