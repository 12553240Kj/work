import pytest

from niche import site_crypto as sc

PASSWORD = "correct horse battery"


def test_round_trip_with_low_iterations():
    env = sc.encrypt_for_browser(PASSWORD, "ниша".encode(), iterations=1000)
    assert env["v"] == 1 and env["kdf"] == "PBKDF2-SHA256" and env["iter"] == 1000
    assert sc.decrypt_from_browser(PASSWORD, env) == "ниша".encode()


def test_default_iterations_are_strong():
    assert sc.PBKDF2_ITERATIONS >= 600_000


def test_wrong_password():
    env = sc.encrypt_for_browser(PASSWORD, b"x", iterations=1000)
    with pytest.raises(sc.WrongPassword):
        sc.decrypt_from_browser(PASSWORD + "!", env)


def test_short_password_refused():
    with pytest.raises(ValueError):
        sc.encrypt_for_browser("short", b"x", iterations=1000)


def test_salt_and_iv_are_random():
    a = sc.encrypt_for_browser(PASSWORD, b"x", iterations=1000)
    b = sc.encrypt_for_browser(PASSWORD, b"x", iterations=1000)
    assert a["salt"] != b["salt"] and a["iv"] != b["iv"]


def test_unsupported_envelope():
    env = sc.encrypt_for_browser(PASSWORD, b"x", iterations=1000)
    env["v"] = 2
    with pytest.raises(ValueError):
        sc.decrypt_from_browser(PASSWORD, env)
