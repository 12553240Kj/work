import pytest

from niche import crypto_box as cb


def test_derive_key_is_deterministic_and_label_bound():
    a = cb.derive_key("secret")
    assert a == cb.derive_key("secret")
    assert len(a) == 32
    assert a != cb.derive_key("secret", label="other")
    assert a != cb.derive_key("secret2")


def test_derive_key_rejects_empty_secret():
    with pytest.raises(ValueError):
        cb.derive_key("")


def test_round_trip_and_header():
    key = cb.derive_key("k")
    blob = cb.seal(key, "данные".encode())
    assert cb.is_sealed(blob)
    assert "данные".encode() not in blob
    assert cb.open_sealed(key, blob) == "данные".encode()


def test_empty_payload_round_trip():
    key = cb.derive_key("k")
    assert cb.open_sealed(key, cb.seal(key, b"")) == b""


def test_nonce_is_random():
    key = cb.derive_key("k")
    assert cb.seal(key, b"x") != cb.seal(key, b"x")


def test_wrong_key_is_rejected():
    blob = cb.seal(cb.derive_key("a"), b"x")
    with pytest.raises(cb.SealError):
        cb.open_sealed(cb.derive_key("b"), blob)


def test_tampering_is_rejected():
    key = cb.derive_key("a")
    blob = bytearray(cb.seal(key, b"hello world"))
    blob[-1] ^= 1
    with pytest.raises(cb.SealError):
        cb.open_sealed(key, bytes(blob))


@pytest.mark.parametrize("blob", [b"", b"plain text", cb.MAGIC, cb.MAGIC + b"short"])
def test_garbage_is_rejected(blob):
    with pytest.raises(cb.SealError):
        cb.open_sealed(cb.derive_key("a"), blob)


def test_bad_key_length():
    with pytest.raises(ValueError):
        cb.seal(b"short", b"x")
