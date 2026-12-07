"""Authenticate operator bearer tokens and short-lived browser sessions."""

import hashlib
import hmac
import json
import re
import secrets
import time
from http.cookies import SimpleCookie, CookieError

COOKIE = "refyn_session"
SESSION_SECONDS = 8 * 60 * 60
SESSION_PATTERN = re.compile(r"([0-9]{1,12}\.[a-f0-9]{32})\.([a-f0-9]{64})")


def session_signature(digest, payload):
    return hmac.digest(
        bytes.fromhex(digest),
        b"refyn-browser-session-v1:" + payload.encode("ascii"),
        "sha256",
    ).hex()


def issue_session(digest):
    payload = f"{int(time.time()) + SESSION_SECONDS}.{secrets.token_hex(16)}"
    return f"{payload}.{session_signature(digest, payload)}"


class OwnerAuthentication:
    def __init__(self, app, accounts):
        self.app = app
        self.accounts = dict(accounts)
        if not self.accounts or any(
            not re.fullmatch(r"[a-f0-9]{64}", digest)
            or not isinstance(owner, str)
            or not owner.strip()
            for digest, owner in self.accounts.items()
        ):
            raise ValueError("Configure token digests mapped to owner identifiers")

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        method = scope["method"]
        if method == "GET" and scope["path"] in {
            "/api/v1/health/live",
            "/api/v1/health/ready",
        }:
            return await self.app(scope, receive, send)
        headers = [v for k, v in scope["headers"] if k.lower() == b"authorization"]
        bearer = (
            re.fullmatch(rb"(?i:Bearer) ([A-Za-z0-9_-]{32,128})", headers[0])
            if len(headers) == 1
            else None
        )
        digest = hashlib.sha256(bearer[1]).hexdigest() if bearer else None
        session = None
        if not headers:
            browser = dict(scope["headers"])
            if browser.get(b"sec-fetch-site", b"same-origin") in {
                b"same-origin",
                b"none",
            } and (
                method in {"GET", "HEAD"} or browser.get(b"x-refyn-session") == b"1"
            ):
                try:
                    cookies = SimpleCookie(browser.get(b"cookie", b"").decode("latin1"))
                    session = (
                        SESSION_PATTERN.fullmatch(cookies[COOKIE].value)
                        if COOKIE in cookies
                        else None
                    )
                except CookieError:
                    pass
        for expected, owner in self.accounts.items():
            valid_bearer = digest is not None and hmac.compare_digest(digest, expected)
            if valid_bearer or (
                session
                and int(session[1].split(".")[0]) > time.time()
                and hmac.compare_digest(
                    session[2], session_signature(expected, session[1])
                )
            ):
                scope = dict(
                    scope,
                    state={
                        **scope.get("state", {}),
                        "owner": owner,
                        "bearer_digest": digest if valid_bearer else None,
                    },
                )
                return await self.app(scope, receive, send)
        body = json.dumps(
            dict(
                code="unauthorized",
                message="Valid access token or browser session required",
                request_id=scope["state"]["request_id"],
                details={},
            )
        ).encode()
        await send(
            dict(
                type="http.response.start",
                status=401,
                headers=[
                    (b"content-type", b"application/json"),
                    (b"www-authenticate", b"Bearer"),
                    (b"cache-control", b"no-store"),
                ],
            )
        )
        await send(dict(type="http.response.body", body=body))
