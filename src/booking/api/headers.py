"""Security headers on every response and cross-origin rules (overview.md, «Защищённость»)."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from booking.config import Settings

SECURITY_HEADERS = {
    # The browser does not guess the content type of a response.
    "X-Content-Type-Options": "nosniff",
    # No page of the service can be framed by another site (clickjacking).
    "X-Frame-Options": "DENY",
    # A link out of the service does not leak the address with identifiers in it.
    "Referrer-Policy": "no-referrer",
    # Responses carry personal data: proxies and the browser keep no copy.
    "Cache-Control": "no-store",
    # JSON only: if a response is ever opened as a page, nothing runs in it.
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}

# Only the methods and headers the contract uses; extend together with openapi.yaml.
CORS_METHODS = ["GET", "POST"]
CORS_HEADERS = ["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"]
CORS_EXPOSED_HEADERS = ["X-Request-ID", "Location", "Retry-After"]

# /docs needs scripts and styles from a CDN; it is open in development only.
_DOCS_PATHS = ("/docs", "/redoc")


class SecurityHeadersMiddleware:
    """Pure ASGI: adds the headers to every response, errors included.

    A header already set by a handler wins (`setdefault`): for example a
    handler that serves a file may allow caching for it.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        is_docs = scope["path"].startswith(_DOCS_PATHS)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    if is_docs and name == "Content-Security-Policy":
                        continue
                    headers.setdefault(name, value)
            await send(message)

        await self.app(scope, receive, send_with_headers)


def register_security(app: FastAPI, settings: Settings) -> None:
    """CORS for the browser client of LR 8, then security headers outermost.

    Origins are a list from the settings, never "*": a wildcard does not work
    with credentials and would let any site call the API from a user's browser.
    """
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=CORS_METHODS,
        allow_headers=CORS_HEADERS,
        expose_headers=CORS_EXPOSED_HEADERS,
        max_age=600,
    )
    # Added last, so it is the outermost layer: CORS preflight answers and the
    # 500 produced by RequestIdMiddleware get the headers as well.
    app.add_middleware(SecurityHeadersMiddleware)
