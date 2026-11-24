"""Sending requests, in three layers. Import them from here: `from . import client`, then `client.send_as(...)`.

response    what the API answered (Response)
transport   sends one finished request with httpx2; builds the URL (refusing hosts the pack does not allow) and headers
auth        send_as, the one way a request goes out: as a test user or none, by the pack's rules and hooks
"""

from .response import Response
from .transport import fetch_public, has_header, is_secret_header, is_url, plain_route
from .auth import NO_TOKEN, dig, jwt_claims, send_as, token_for_request

__all__ = [
    "NO_TOKEN", "Response", "dig", "fetch_public", "has_header", "is_secret_header", "is_url", "jwt_claims", "plain_route", "send_as",
    "token_for_request",
]
