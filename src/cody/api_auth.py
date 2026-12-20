"""Bearer-token authentication for Codey's HTTP API.

Every route except /health and /login needs the token, sent either as
`Authorization: Bearer <token>` (programs, e.g. Orty) or in the `codey_token`
cookie (set by the /login page, for the browser dashboard).

The token comes from CODEY_API_KEY, or from the file named by
CODEY_API_KEY_FILE (default ~/.config/codey/api.token). With no usable token
the API refuses everything (503) instead of running open; set
CODEY_AUTH_DISABLED=true to opt out explicitly, e.g. in tests.
"""
import hmac
import os
from pathlib import Path
from urllib.parse import parse_qs

MIN_TOKEN_LENGTH = 24
PUBLIC_PATHS = {"/health", "/login"}
COOKIE = "codey_token"


def auth_disabled() -> bool:
    return os.environ.get("CODEY_AUTH_DISABLED", "").strip().lower() in {"1", "true", "yes"}


def configured_token() -> str | None:
    token = os.environ.get("CODEY_API_KEY", "").strip()
    if not token:
        path = Path(os.environ.get("CODEY_API_KEY_FILE") or Path.home() / ".config" / "codey" / "api.token")
        try:
            token = path.read_text().strip()
        except OSError:
            token = ""
    return token if len(token) >= MIN_TOKEN_LENGTH else None


def _presented(headers: dict[str, str], cookies: dict[str, str]) -> str:
    value = headers.get("authorization", "")
    if value[:7].lower() == "bearer ":
        return value[7:].strip()
    return cookies.get(COOKIE, "")


def token_matches(presented: str, expected: str) -> bool:
    return bool(presented) and hmac.compare_digest(presented.encode(), expected.encode())


def login_page(error: bool = False) -> str:
    note = "<p>That token was not accepted.</p>" if error else ""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Codey sign in</title></head>'
        f'<body><h1>Codey</h1>{note}<form method="post" action="/login">'
        '<label>API token <input type="password" name="token" autofocus></label>'
        "<button>Sign in</button></form></body></html>"
    )


def parse_login_body(body: bytes) -> str:
    return (parse_qs(body.decode("utf-8", "replace")).get("token") or [""])[0].strip()


def install(app) -> None:
    from fastapi import Request
    from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

    @app.get("/login", response_class=HTMLResponse)
    def login_form() -> str:
        return login_page()

    @app.post("/login")
    async def login_submit(request: Request):
        expected = configured_token()
        presented = parse_login_body(await request.body())
        if expected is None or not token_matches(presented, expected):
            return HTMLResponse(login_page(error=True), status_code=401)
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(COOKIE, presented, httponly=True, samesite="strict", secure=request.url.scheme == "https")
        return response

    @app.middleware("http")
    async def require_token(request: Request, call_next):
        if auth_disabled() or request.url.path in PUBLIC_PATHS:
            return await call_next(request)
        expected = configured_token()
        if expected is None:
            return JSONResponse({"error": "auth_not_configured",
                                 "message": "Set CODEY_API_KEY (or CODEY_API_KEY_FILE) to a token of at least "
                                            f"{MIN_TOKEN_LENGTH} characters."}, status_code=503)
        if token_matches(_presented(dict(request.headers), request.cookies), expected):
            return await call_next(request)
        if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
            return RedirectResponse("/login", status_code=303)
        return JSONResponse({"error": "unauthorized"}, status_code=401,
                            headers={"WWW-Authenticate": "Bearer"})
