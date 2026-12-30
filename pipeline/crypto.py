"""결과를 비밀번호로 잠근다. 브라우저(site/app.js)가 같은 방식으로 푼다.

비밀번호 → PBKDF2-SHA256 → AES-256-GCM 키. 내용은 JSON을 gzip으로 줄인 것이다.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import unicodedata
from base64 import b64decode, b64encode

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ITERATIONS = 600_000


class WrongPassword(Exception):
    pass


def _key(password: str, salt: bytes, iterations: int) -> bytes:
    text = unicodedata.normalize("NFKC", password).strip()
    return hashlib.pbkdf2_hmac("sha256", text.encode(), salt, iterations)


def lock(data: dict, password: str, salt: bytes | None = None) -> dict:
    """salt를 이어 쓰면 폰에 저장된 열쇠가 다음 갱신에도 그대로 통한다. iv는 매번 새로 만든다."""
    salt = salt or os.urandom(16)
    iv = os.urandom(12)
    body = gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())
    sealed = AESGCM(_key(password, salt, ITERATIONS)).encrypt(iv, body, None)
    return {"v": 1, "iterations": ITERATIONS, "salt": b64encode(salt).decode(),
            "iv": b64encode(iv).decode(), "data": b64encode(sealed).decode()}


def unlock(box: dict, password: str) -> dict:
    key = _key(password, b64decode(box["salt"]), box["iterations"])
    try:
        body = AESGCM(key).decrypt(b64decode(box["iv"]), b64decode(box["data"]), None)
    except InvalidTag:
        raise WrongPassword from None
    return json.loads(gzip.decompress(body))
