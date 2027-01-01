"""Unit tests for the auth primitives: password hashing and cookie signing.

Covers PBKDF2 round-trips (and rejection of wrong/tampered inputs), the
env-var session secret, and HMAC cookie signing (tamper + secret rotation).
"""

import backend.auth as auth


# --- password hashing ----------------------------------------------------------


def test_hash_roundtrip_and_wrong_password():
    stored = auth.hash_password("correct horse battery staple")
    assert auth.verify_password("correct horse battery staple", stored)
    assert not auth.verify_password("wrong", stored)


def test_hash_is_salted_and_never_plaintext():
    a = auth.hash_password("same-password")
    b = auth.hash_password("same-password")
    assert a != b  # random salt per hash
    assert "same-password" not in a
    assert a.startswith(f"pbkdf2_sha256${auth.PBKDF2_ROUNDS}$")


def test_tampered_digest_is_rejected():
    stored = auth.hash_password("pw")
    head, rounds, salt, _ = stored.split("$")
    tampered = f"{head}${rounds}${salt}$" + "0" * 64
    assert not auth.verify_password("pw", tampered)


def test_verify_against_garbage_returns_false():
    for garbage in ("", "plaintext", "bcrypt$1$2", "pbkdf2_sha256$notanint$s$h"):
        assert not auth.verify_password("pw", garbage)


# --- session secret -------------------------------------------------------------


def test_session_secret_reads_env_var(monkeypatch):
    monkeypatch.setenv("WELLSPRING_SESSION_SECRET", "configured-secret")
    assert auth.session_secret() == b"configured-secret"


def test_signed_cookie_roundtrip_and_tamper_rejection():
    value = auth.sign_cookie_value("token-abc")
    assert auth.unsign_cookie_value(value) == "token-abc"
    # Flipping one signature character breaks the HMAC.
    tampered = value[:-1] + ("0" if value[-1] != "0" else "1")
    assert auth.unsign_cookie_value(tampered) is None
    assert auth.unsign_cookie_value("no-dot-here") is None
    assert auth.unsign_cookie_value("") is None


def test_rotating_secret_invalidates_old_cookies(monkeypatch):
    monkeypatch.setenv("WELLSPRING_SESSION_SECRET", "secret-A")
    value = auth.sign_cookie_value("token-xyz")
    monkeypatch.setenv("WELLSPRING_SESSION_SECRET", "secret-B")
    assert auth.unsign_cookie_value(value) is None