"""Sending one request over HTTP (httpx2, which the MCP SDK already uses). Knows nothing about test users or what an
endpoint means; it adds the pack's base URL and headers, and refuses any host the pack does not allow."""

import json
import logging
import re
from urllib.parse import urlparse

import httpx2
from mcp.server.mcpserver.exceptions import ToolError

from .. import pack
from ..constants import JSON_TYPE, REQUEST_TIMEOUT_SECONDS, SECRET_HEADER_WORDS, Header
from .response import Response


def is_url(text):
    """True for a full address (http:// or https://), as opposed to a route."""
    return re.match(r"https?://", text) is not None


def has_header(headers, name):
    """True if the headers hold one with this name, in any capitalisation."""
    return any(key.lower() == name.lower() for key in headers)


def is_secret_header(name):
    """True for a header whose value is a credential: it is left out of what call_api prints. That is any name with a
    credential word in it, and any of the pack's [headers] whose value comes from ${ENV}."""
    lower = name.lower()
    from_env = any(k.lower() == lower and "${" in v for k, v in pack.active().headers.items())
    return from_env or any(word in lower for word in SECRET_HEADER_WORDS)


def plain_route(path):
    """The plain route of a path: without the query string, a trailing slash or the base URL."""
    path = path.split("?")[0].rstrip("/")
    base = pack.active().base_url
    if path.startswith(base):
        path = path[len(base):]
    return path


def url_for(path):
    """The full address for a route or URL, after checking its host is one the pack allows."""
    p = pack.active()
    url = path if is_url(path) else p.base_url + (path if path.startswith("/") else "/" + path)
    host = urlparse(url).hostname
    if not p.host_allowed(host):
        raise ToolError("%s is not in the pack's allowed_hosts (%s): nothing was sent" % (host, ", ".join(p.allowed_hosts)))
    return url


def request_headers(headers=None, body=None):
    """The headers a request goes out with: the pack's, then Accept and Content-Type, then the ones given."""
    try:
        out = pack.active().header_values()
    except pack.PackError as e:
        raise ToolError(str(e))
    for name, value in (headers or {}).items():
        for existing in [k for k in out if k.lower() == name.lower()]:
            del out[existing]
        out[name] = value
    if not has_header(out, Header.ACCEPT):
        out[str(Header.ACCEPT)] = JSON_TYPE
    if body is not None and not has_header(out, Header.CONTENT_TYPE):
        out[str(Header.CONTENT_TYPE)] = JSON_TYPE
    return out


logging.getLogger("httpx2").setLevel(logging.WARNING)  # call_api prints each exchange itself
_http = None


def _client():
    global _http
    if _http is None:
        _http = httpx2.Client(timeout=REQUEST_TIMEOUT_SECONDS, follow_redirects=False,
                              headers={"User-Agent": pack.active().user_agent})
    return _http


def send(method, url, headers, body=None, timeout=REQUEST_TIMEOUT_SECONDS):
    """Sends exactly this request (a full URL and the final headers) and returns the Response. Only auth.send_as
    calls it, after the pack's hooks have had their say: every request goes out through send_as."""
    content = None if body is None else (body if isinstance(body, str) else json.dumps(body)).encode()
    try:
        resp = _client().request(method, url, content=content, headers=headers, timeout=timeout)
    except httpx2.HTTPError as e:
        raise ToolError("%s %s failed: %s: %s" % (method, url, type(e).__name__, e))
    return Response(method, url, resp.status_code, {k.lower(): v for k, v in resp.headers.items()}, resp.text)


def fetch_public(url):
    """GETs a public document, such as an API description on a docs site, with no credentials: none of the pack's
    headers, no token and no hooks, since they belong to the API, not to the docs. Only contract.py calls it, for the
    spec URL written in api.toml; the model cannot reach it."""
    return send("GET", url, {str(Header.ACCEPT): "application/json, application/yaml;q=0.9, */*;q=0.1"})
