import json

import pytest

from niche import build_site as bs
from niche.crypto_box import SealError, derive_key, seal
from niche.site_crypto import decrypt_from_browser

SECRET = "transport-secret-for-tests"
PASSWORD = "correct horse battery staple"


def make_report(**overrides):
    report = {
        "meta": {"generated": "2026-12-17"},
        "spheres": [{"id": "04", "label": "Ремонт техники"}],
        "niches": [{
            "id": "n1", "name": "Ремонт кофемашин", "sphere": "04", "cls": "diamond",
            "demand": {"total": 13885}, "competition": {"index": 40},
        }],
    }
    report.update(overrides)
    return report


@pytest.fixture
def layout(tmp_path):
    static = tmp_path / "site"
    static.mkdir()
    (static / "index.html").write_text("<!doctype html><title>t</title>", encoding="utf-8")
    sealed = tmp_path / "report.bin"
    sealed.write_bytes(seal(derive_key(SECRET), json.dumps(make_report()).encode()))
    return static, sealed, tmp_path / "_site"


def test_build_writes_encrypted_data_and_static_files(layout):
    static, sealed, out = layout
    summary = bs.build(sealed, static, out, SECRET, PASSWORD)
    assert summary["niches"] == 1
    assert (out / "index.html").exists()
    assert (out / ".nojekyll").exists()
    assert "Disallow: /" in (out / "robots.txt").read_text()
    envelope = json.loads((out / bs.DATA_FILE).read_text())
    assert "Ремонт" not in (out / bs.DATA_FILE).read_text()
    assert json.loads(decrypt_from_browser(PASSWORD, envelope)) == make_report()


def test_build_replaces_stale_output(layout):
    static, sealed, out = layout
    out.mkdir()
    (out / "old.txt").write_text("stale")
    bs.build(sealed, static, out, SECRET, PASSWORD)
    assert not (out / "old.txt").exists()


def test_build_rejects_wrong_transport_secret(layout):
    static, sealed, out = layout
    with pytest.raises(SealError):
        bs.build(sealed, static, out, "another-secret", PASSWORD)
    assert not out.exists()


def test_build_rejects_short_password(layout):
    static, sealed, out = layout
    with pytest.raises(ValueError):
        bs.build(sealed, static, out, SECRET, "short")
    assert not out.exists()


@pytest.mark.parametrize("report,message", [
    ({"meta": {}, "spheres": []}, "niches"),
    (make_report(niches=[]), "non-empty"),
    (make_report(niches=[{"id": "x"}]), "misses"),
    (make_report(niches=[make_report()["niches"][0]] * 2), "duplicate"),
    (make_report(niches=[{**make_report()["niches"][0], "sphere": "99"}]), "unknown sphere"),
])
def test_validate_report_errors(report, message):
    with pytest.raises(bs.ReportError, match=message):
        bs.validate_report(report)


def test_main_requires_env(layout, monkeypatch, capsys):
    static, sealed, out = layout
    monkeypatch.delenv("XMLRIVER_KEY", raising=False)
    monkeypatch.delenv("SITE_PASSWORD", raising=False)
    assert bs.main(["--sealed", str(sealed), "--static", str(static), "--out", str(out)]) == 2
    assert not out.exists()


def test_main_prints_only_counts(layout, monkeypatch, capsys):
    static, sealed, out = layout
    monkeypatch.setenv("XMLRIVER_KEY", SECRET)
    monkeypatch.setenv("SITE_PASSWORD", PASSWORD)
    assert bs.main(["--sealed", str(sealed), "--static", str(static), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert json.loads(printed)["niches"] == 1
    assert "кофемашин" not in printed
