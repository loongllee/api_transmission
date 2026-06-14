from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import secrets
import time
from typing import Any


PASSWORD_ITERATIONS = 260_000


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64d(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS,
    )
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${_b64e(salt)}${_b64e(digest)}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations, salt, expected = stored_hash.split("$", 3)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        _b64d(salt),
        int(iterations),
    )
    return hmac.compare_digest(_b64e(digest), expected)


def make_api_token() -> str:
    return "sk-lab-" + secrets.token_urlsafe(36)


def hash_api_token(token: str, app_secret: str) -> str:
    return hmac.new(
        app_secret.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def token_prefix(token: str) -> str:
    if len(token) <= 16:
        return token
    return token[:10] + "..." + token[-6:]


def make_session(user_id: int, app_secret: str, ttl_seconds: int = 7 * 24 * 3600) -> str:
    payload = {
        "uid": user_id,
        "exp": int(time.time()) + ttl_seconds,
        "nonce": secrets.token_urlsafe(12),
    }
    body = _b64e(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(app_secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).hexdigest()
    return body + "." + sig


def read_session(session_token: str, app_secret: str) -> dict[str, Any] | None:
    try:
        body, sig = session_token.split(".", 1)
    except ValueError:
        return None
    expected = hmac.new(app_secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        payload = json.loads(_b64d(body).decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    return payload


def _key_stream(app_secret: str, nonce: bytes, length: int) -> bytes:
    seed = hashlib.sha256(app_secret.encode("utf-8") + nonce).digest()
    blocks: list[bytes] = []
    counter = 0
    while sum(len(block) for block in blocks) < length:
        blocks.append(hashlib.sha256(seed + counter.to_bytes(8, "big")).digest())
        counter += 1
    return b"".join(blocks)[:length]


def encrypt_secret(plaintext: str, app_secret: str) -> str:
    data = plaintext.encode("utf-8")
    nonce = secrets.token_bytes(16)
    key_stream = _key_stream(app_secret, nonce, len(data))
    cipher = bytes(a ^ b for a, b in zip(data, key_stream))
    tag = hmac.new(app_secret.encode("utf-8"), nonce + cipher, hashlib.sha256).digest()
    return "v1." + _b64e(nonce) + "." + _b64e(cipher) + "." + _b64e(tag)


def decrypt_secret(ciphertext: str, app_secret: str) -> str:
    try:
        version, nonce_b64, cipher_b64, tag_b64 = ciphertext.split(".", 3)
    except ValueError as exc:
        raise ValueError("Invalid encrypted secret format") from exc
    if version != "v1":
        raise ValueError("Unsupported encrypted secret version")
    nonce = _b64d(nonce_b64)
    cipher = _b64d(cipher_b64)
    tag = _b64d(tag_b64)
    expected = hmac.new(app_secret.encode("utf-8"), nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("Encrypted secret authentication failed")
    key_stream = _key_stream(app_secret, nonce, len(cipher))
    return bytes(a ^ b for a, b in zip(cipher, key_stream)).decode("utf-8")


def estimate_tokens(text: str) -> int:
    ascii_chars = 0
    cjk_chars = 0
    other_chars = 0
    for char in text:
        code = ord(char)
        if code <= 0x7F:
            ascii_chars += 1
        elif 0x4E00 <= code <= 0x9FFF:
            cjk_chars += 1
        else:
            other_chars += 1
    return max(1, math.ceil(ascii_chars / 4 + cjk_chars * 1.2 + other_chars / 2))


def estimate_messages_tokens(messages: list[dict[str, Any]]) -> int:
    total = 0
    for message in messages:
        content = message.get("content", "")
        if isinstance(content, list):
            content = " ".join(str(item.get("text", item)) for item in content)
        total += estimate_tokens(str(content)) + 4
    return max(1, total)
