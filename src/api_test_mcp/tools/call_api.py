"""The `call_api` tool: sends one request to the pack's API as a test user, with the {{...}} values in the request
filled in. server.py registers what make_call_api() returns: the tool's `token` choices come from the pack."""

from contextlib import redirect_stderr, redirect_stdout
import io
import threading
from typing import Annotated, Any, Literal, Optional

import anyio
from pydantic import Field

from .. import client, contract, pack, templating
from ..constants import MAX_REPLY_CHARS, TOKEN_NONE, Header

LOCK = threading.Lock()  # handlers print through a process-wide redirect, so only one runs at a time


async def perform(handler, *args, **kwargs):
    """Runs one handler, for example perform(handle_call, "GET", "/health"), in a worker thread so the server keeps
    answering the host meanwhile, and returns what it printed, cut to MAX_REPLY_CHARS. A handler stops a call by
    raising ToolError, which the host shows as an error."""
    def capture():
        buffer = io.StringIO()
        with LOCK, redirect_stdout(buffer), redirect_stderr(buffer):
            handler(*args, **kwargs)
        return buffer.getvalue().rstrip()

    output = await anyio.to_thread.run_sync(capture)
    if len(output) > MAX_REPLY_CHARS:
        output = output[:MAX_REPLY_CHARS] + "\n… cut (%d more characters). Ask for less." % (len(output) - MAX_REPLY_CHARS)
    return output or "done"


def sent_headers(headers):
    """The headers a request went out with, credentials left out (the token's label is on the request line)."""
    p = pack.active()
    out = {"User-Agent": p.user_agent}
    for name, value in headers.items():
        if p.auth and name.lower() == p.auth.header.lower() and p.auth.prefix and value.startswith(p.auth.prefix):
            out[name] = p.auth.prefix + "‹token›"
        elif client.is_secret_header(name):
            out[name] = "‹removed›"
        else:
            out[name] = value
    return out


def format_headers(headers):
    """Headers on one line: `name: value; name: value`."""
    return "; ".join("%s: %s" % (name, value) for name, value in headers.items()) or "none"


def handle_call(method, path, body=None, as_=None, token=None, headers=None):
    """Sends one request as a test user and prints the request line, the headers sent (credentials left out), the
    status (with Retry-After and Location when present), the headers received, the answer, and whether the answer
    matches the shape the API description documents."""
    path = templating.render(path, me=as_)
    if not path.startswith("/") and not client.is_url(path):
        path = "/" + path
    body = templating.read_body(body, me=as_)
    headers = {name.strip(): templating.render(str(value).strip(), me=as_) for name, value in (headers or {}).items()}
    resp, label, kept, sent = client.send_as(method, path, body, headers, as_=as_, token=token)
    print("→ %s %s   [%s]" % (resp.method, resp.url, label))
    print("sent headers: %s" % format_headers(sent_headers(sent)))
    shown = ["%s=%s" % (h.lower(), resp.headers[h.lower()]) for h in (Header.RETRY_AFTER, Header.LOCATION)
             if h.lower() in resp.headers]
    print("← %d%s" % (resp.status, "   " + "  ".join(shown) if shown else ""))
    print("received headers: %s" % format_headers({k: ("‹removed›" if k == "set-cookie" else v)
                                                   for k, v in resp.headers.items()}))
    if resp.text.strip():
        print(resp.text)
    contract.check(resp.method, path, resp)
    if kept:
        print("kept on %s: %s" % (as_, ", ".join(kept)))


DOC = """Sends one request to %(what)s as a test user and returns the request line and the answer: the headers sent
(credentials left out), the status, the headers received and the body%(shape)s. %(auth)s In the path, body and
headers, {{name.key}} is a value kept on a test user, {{self.key}} one kept on the test user it is sent as, and
{{now}} or {{now+1h}} a time. When the test is done, stopped or blocked, always end it with show_report."""


def make_call_api():
    """The call_api tool for the active pack."""
    p = pack.active()
    TokenChoice = Literal[p.auth.choices if p.auth else (TOKEN_NONE,)]

    async def call_api(
        method: Annotated[str, Field(description="HTTP method")],
        path: Annotated[str, Field(description="a route under the API's base URL, such as /v1/users/me, with ?query "
                                               "if needed; or a full URL on one of the pack's allowed hosts")],
        body: Annotated[Any, Field(description="the JSON body; a string that is not JSON is sent as is, to test a "
                                               "400")] = None,
        as_profile: Annotated[Optional[str], Field(description="the test user to call as")] = None,
        headers: Annotated[Optional[dict[str, str]], Field(
            description="extra headers, for example Idempotency-Key")] = None,
        token: Annotated[Optional[TokenChoice], Field(
            description="override the token the pack's rules would pick; none sends no token")] = None,
    ) -> str:
        return await perform(handle_call, method, path, body=body, as_=as_profile or None, token=token,
                             headers=headers)

    call_api.__doc__ = DOC % {
        "what": "%s (%s)" % (p.description, ": ".join(x for x in (p.label, p.host) if x)),
        "shape": ", then a shape: line saying whether the answer matches the API description" if p.contract else "",
        "auth": ("The token is picked by the pack's rules in the server instructions; `token` overrides them. What "
                 "the pack captures from an answer is kept on the test user." if p.auth else
                 "Every request carries the pack's headers; this API has no per-user tokens."),
    }
    return call_api
