"""Renders a test run as an HTML report and as the two-line chat summary.

Nothing is recorded between calls: the model passes the run from its own context (the flows, each call's row, the
failure blocks and the closing sections), and this file numbers the calls and the failures, counts them, fills
templates/report.html and writes the two-line chat summary. Tokens, JWTs and the pack's redact_keys are removed from
whatever the model passes.
"""

import datetime as dt
import json
import os
import re
from urllib.parse import parse_qsl, urlsplit
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from . import pack

TEMPLATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "report.html")
# The same page as an MCP App: hosts that support MCP Apps show it under the show_report call and hand it the
# tool's structuredContent (the report data) over postMessage. The ui:// id only has to match on the tool and the
# resource, so it carries the pack's name; APP_MIME_TYPE is the MCP Apps profile.
APP_MIME_TYPE = "text/html;profile=mcp-app"
DATA_PLACEHOLDER = "/*__REPORT_DATA__*/null"
SHAPE_MISMATCH = ", but the answer doesn't match the API description"
REDACTED = "‹removed›"
MAX_LOG_CHARS = 20000  # a longer payload or answer is cut in the Logs section, so one big list cannot bloat the report

# Keys whose values never reach the report, at any depth: tokens and credentials, plus the pack's redact_keys.
SECRET_WORDS = ("token", "secret", "password", "authorization", "cookie", "apikey", "api_key", "api-key")
ONE_TIME_CODE = re.compile(r"^\d{4,8}$")  # a `code` that is a one-time code, not an error code such as ALERT_NOT_FOUND
JWT = re.compile(r"eyJ[\w-]+\.eyJ[\w-]+\.[\w-]+")


def app_uri():
    return "ui://%s/report.html" % pack.active().name


def _secret_key():
    words = list(SECRET_WORDS) + [k.lower() for k in pack.active().redact_keys]
    return re.compile("|".join(re.escape(w) for w in words), re.I)


class Result:
    PASS = "pass"
    FAIL = "fail"
    UNCHECKED = "unchecked"


# --- What the model passes ----------------------------------------------------------------------------------------------

class Failure(BaseModel):
    """The block under the tables for a ✗ call."""
    title: str = Field(description="what went wrong in a few words, for example \"extending an active journey returns 500\"")
    answer: Any = Field(default=None, description="only the JSON that matters, with any trace id, for example "
                                                  "{\"error\": {\"code\": \"INTERNAL_ERROR\", \"traceId\": \"…\"}}")
    note: str = Field(description="2 to 5 plain sentences: what was asked, what the backend answered and why, whether "
                                  "that was expected, what it means for the app, who should act")


class Log(BaseModel):
    """What was sent and what came back, for the Logs section. Tokens are removed by the server."""
    endpoint: str = Field(description="the method and the full path as sent, with its query, for example "
                                      "GET /v1/items?limit=5; the server lists the query parameters from it")
    auth: Optional[str] = Field(default=None, description="the label in brackets on call_api's request line: who it "
                                                          "was sent as, with which token")
    request_headers: Optional[dict[str, str]] = Field(default=None, description="the `sent headers:` line, as a map")
    payload: Any = Field(default=None, description="the JSON body sent, or the text sent to test a 400; leave it out "
                                                   "when there was none")
    status: int = Field(description="the status that came back")
    response_headers: Optional[dict[str, str]] = Field(default=None, description="the `received headers:` line, as a "
                                                                                 "map")
    response: Any = Field(default=None, description="the answer as it came back: the JSON, or the text; leave it out "
                                                    "when it was empty")
    shape: Optional[str] = Field(default=None, description="the `shape:` line, and the mismatch lines under it")


class Call(BaseModel):
    """One row of a flow's table. Calls are numbered in the order given, across all flows."""
    call: str = Field(description="the call, short: `GET /items/c516e60a` (no version prefix, ids cut to 8, a made-up "
                                  "id as 0000…), or plain words when the route alone does not say what was tested")
    result: Literal["pass", "fail", "unchecked"] = Field(
        description="pass when it answered what it should, fail when not, unchecked when nothing was expected")
    as_profile: str = Field(description="the test user it was sent as, for example principal")
    expected: Optional[str] = Field(default=None, description="what it should answer: 202, 409 `ITEM_NOT_ACTIVE`, "
                                                              "400 `itemId`, 200, newest first")
    got: Optional[str] = Field(default=None, description="what it answered, when that differs: 500 `INTERNAL_ERROR`. "
                                                         "Leave it out on a pass; it shows as \"same\"")
    shape_ok: bool = Field(default=True, description="false when its shape: line reported a mismatch; the call "
                                                     "is then ✗ whatever its status")
    failure: Optional[Failure] = Field(default=None, description="for a ✗ call: its failure block")
    log: Optional[Log] = Field(default=None, description="what was sent and what came back, for the Logs section: "
                                                         "give it on every call")


class Flow(BaseModel):
    """A part of the test: Alerts, Journeys. In a small run, the parts of one flow (Read, Refusals, Wrong role)."""
    name: str
    calls: list[Call]


# --- Building the report ------------------------------------------------------------------------------------------------

def redact(value):
    """A copy of a JSON value with every secret removed: values under a secret key, a one-time `code`, and any JWT."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            secret = _secret_key().search(str(k)) or (str(k).lower() == "code" and ONE_TIME_CODE.match(str(v)))
            out[k] = REDACTED if secret and v not in (None, "") else redact(v)
        return out
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return JWT.sub(REDACTED, value)
    return value


def _capped(value):
    """A payload or answer for the Logs section, cut to MAX_LOG_CHARS when it is longer."""
    if value is None:
        return None
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return value if len(text) <= MAX_LOG_CHARS else text[:MAX_LOG_CHARS] + " … cut"


def _query(endpoint):
    """The query parameters of `GET /items?limit=5&cursor=…`, as [name, value] pairs in the order sent."""
    target = endpoint.split(" ", 1)[-1].strip()
    return [[k, v] for k, v in parse_qsl(urlsplit(target).query, keep_blank_values=True)]


def build(title, flows, build=None, needs_you=None, app_vs_api=None, test_users=None):
    """The report data: what the template draws and the chat summary is written from. Raises ValueError for a ✗
    call with nothing in `got`."""
    flow_list, failures, logs, n = [], [], [], 0
    for flow in flows:
        rows = []
        for c in flow.calls:
            n += 1
            result = Result.FAIL if not c.shape_ok else c.result
            got = (c.got or "").strip()
            if not c.shape_ok:
                # It answered what was expected, but in the wrong shape: "200, but the answer doesn't match …".
                got = got or (c.expected or "").split(",")[0].split(" ")[0]
                if SHAPE_MISMATCH.strip(", ") not in got:
                    got = (got + SHAPE_MISMATCH) if got else SHAPE_MISMATCH.strip(", ").capitalize()
            elif not got:
                if result == Result.FAIL:
                    raise ValueError("call #%d (%s) is ✗ but has no `got`" % (n, c.call))
                got = "same" if c.expected else "—"
            row = {"n": n, "call": c.call, "result": result, "as": c.as_profile, "expected": c.expected,
                   "got": got, "shapeOk": c.shape_ok}
            if result == Result.FAIL:
                row["failure"] = len(failures) + 1
                f = c.failure
                failures.append({
                    "no": row["failure"], "n": n, "flow": flow.name, "call": c.call,
                    "title": f.title if f else c.call,
                    "answer": redact(f.answer) if f else None,
                    "note": f.note if f else None,
                })
            rows.append(row)
            if c.log:
                logs.append({"n": n, "flow": flow.name, "result": result, "as": c.as_profile,
                             "endpoint": c.log.endpoint, "query": _query(c.log.endpoint), "auth": c.log.auth,
                             "requestHeaders": redact(c.log.request_headers or {}),
                             "payload": _capped(redact(c.log.payload)),
                             "status": c.log.status,
                             "responseHeaders": redact(c.log.response_headers or {}),
                             "response": _capped(redact(c.log.response)),
                             "shape": c.log.shape})
        flow_list.append({
            "name": flow.name,
            "total": len(rows),
            "passed": sum(r["result"] == Result.PASS for r in rows),
            "failed": sum(r["result"] == Result.FAIL for r in rows),
            "unchecked": sum(r["result"] == Result.UNCHECKED for r in rows),
            "calls": rows,
        })

    all_rows = [r for f in flow_list for r in f["calls"]]
    mismatched = [r for r in all_rows if not r["shapeOk"]]
    if mismatched:
        shape_line = "%d %s didn't match the API description (%s)." % (
            len(mismatched), "answer" if len(mismatched) == 1 else "answers",
            ", ".join("✗ %d" % r["failure"] for r in mismatched))
    else:
        shape_line = "Every answer matched the API description."

    data = {
        "run": {"title": title, "label": pack.active().label, "host": pack.active().host, "build": build or None,
                "writtenAt": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()},
        "counts": {
            "calls": len(all_rows),
            "pass": sum(r["result"] == Result.PASS for r in all_rows),
            "fail": len(failures),
            "unchecked": sum(r["result"] == Result.UNCHECKED for r in all_rows),
            "blocked": len(needs_you or []),
        },
        "shapeLine": shape_line,
        "flows": flow_list,
        "failures": failures,
        "logs": logs,
        "needsYou": list(needs_you or []),
        "appVsApi": list(app_vs_api or []),
        "testUsers": test_users or None,
    }
    return redact(data)


def app_html():
    """The template with no data in it: as an MCP App, the page waits for the host to send the tool result."""
    with open(TEMPLATE_FILE, encoding="utf-8") as f:
        return f.read()


def write_html(data, out_path):
    """Fills the template with the data and writes it. Returns the path written."""
    with open(TEMPLATE_FILE, encoding="utf-8") as f:
        template = f.read()
    if DATA_PLACEHOLDER not in template:
        raise ValueError("%s has no %s placeholder" % (TEMPLATE_FILE, DATA_PLACEHOLDER))
    # Inside <script>, "</" could close the tag early; "<\/" is the same JSON string.
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(template.replace(DATA_PLACEHOLDER, payload))
    return out_path


# --- Chat summary -------------------------------------------------------------------------------------------------------
#
# The report itself carries the tables, the failure blocks and the closing sections, so the chat gets only two lines:
# the verdict, then what went wrong and what is blocked, in a few words each.

def summary(data):
    """The two-line chat summary: the verdict, then the failures and what needs the user."""
    run, counts = data["run"], data["counts"]
    where = " ".join(x for x in (run.get("label"), "`%s`" % run["build"][:7] if run["build"] else "") if x)
    verdict = "**%s · %s · %d calls: %d ✓ · %d ✗ · %d blocked%s**" % (
        run["title"], where or run["host"], counts["calls"], counts["pass"], counts["fail"],
        counts["blocked"], " · %d unchecked" % counts["unchecked"] if counts["unchecked"] else "")
    parts = ["✗ %d %s #%d: %s" % (f["no"], f["flow"], f["n"], f["title"].rstrip(". ")) for f in data["failures"]]
    if data["needsYou"]:
        parts.append("needs you: %s" % "; ".join(item.rstrip(". ") for item in data["needsYou"]))
    return verdict + "\n" + ("; ".join(parts) + "." if parts else "Everything passed.")
