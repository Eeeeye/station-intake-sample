"""Isolated local task 5 surrogate. Server-side roles are never read from the JWT."""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .catalog import SLOTS

AUTH = HTTPBearer(auto_error=False)
KEY = secrets.token_bytes(32)
TTL = 3600


class Failure(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


def check(condition, status=403, code="denied", message="当前身份无此操作权限"):
    if not condition:
        raise Failure(status, code, message)


def enc(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def packed(obj):
    return enc(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode())


HEADER = packed({"alg": "HS256", "typ": "JWT"})


def issue(subject):
    check(subject in SLOTS)
    now = int(time.time())
    payload = packed(
        {
            "iss": "mock-task5",
            "aud": "station-intake",
            "sub": subject,
            "iat": now,
            "exp": now + TTL,
            "jti": secrets.token_hex(12),
        }
    )
    core = HEADER + "." + payload
    return core + "." + enc(hmac.new(KEY, core.encode(), hashlib.sha256).digest())


def actor(credentials: HTTPAuthorizationCredentials | None = Depends(AUTH)):
    error = (401, "auth", "请切换演示身份重新登录")
    check(credentials and credentials.scheme.lower() == "bearer", *error)
    token = credentials.credentials
    check(token.isascii() and len(token) < 2048 and token.count(".") == 2, *error)
    head, body, signature = token.split(".")
    correct = enc(hmac.new(KEY, (head + "." + body).encode(), hashlib.sha256).digest())
    check(head == HEADER and hmac.compare_digest(signature, correct), *error)
    try:
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        ok = (
            claims["iss"] == "mock-task5"
            and claims["aud"] == "station-intake"
            and claims["sub"] in SLOTS
            and claims["iat"] <= time.time() < claims["exp"]
        )
    except (ValueError, KeyError, TypeError, binascii.Error):
        ok = False
    check(ok, *error)
    return claims["sub"]
