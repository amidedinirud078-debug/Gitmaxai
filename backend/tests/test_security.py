from app.security import hash_password, verify_password, create_access_token, decode_access_token
def test_password_hash_is_not_plaintext():
    hashed = hash_password("a-strong-password-123")
    assert hashed != "a-strong-password-123"
    assert verify_password("a-strong-password-123", hashed)
    assert not verify_password("wrong-password", hashed)
def test_signed_token_roundtrip():
    claims = decode_access_token(create_access_token(42, "user"))
    assert claims["sub"] == "42"
    assert claims["role"] == "user"
