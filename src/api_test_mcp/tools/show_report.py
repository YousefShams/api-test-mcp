"""The `show_report` tool: draws a test run the model passes in as an HTML report and a two-line chat summary.
server.py registers it. Nothing is recorded between calls; the run comes from the model's own context."""

import os
from typing import Annotated, Optional

import anyio

from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import CallToolResult, TextContent
from pydantic import Field

from .. import report


async def show_report(
    title: Annotated[str, Field(description="what was tested, for example \"Alerts\" or \"Full API regression\"")],
    flows: Annotated[list[report.Flow], Field(
        description="the calls, grouped by flow, in the order they were sent; they are numbered #1, #2… across flows")],
    out_path: Annotated[str, Field(
        description="where to also write the report as a file: an absolute path ending in .html inside your "
                    "session's folders, your scratchpad if you have one, so the user can open or share it, for "
                    "example <scratchpad>/alerts-report.html")],
    build: Annotated[Optional[str], Field(description="the backend build the shape: lines name, when the API reports "
                                                       "one")] = None,
    needs_you: Annotated[Optional[list[str]], Field(
        description="what is blocked on the user, one item each, with why (a one-time code, an invitation, a phone)")] = None,
    app_vs_api: Annotated[Optional[list[str]], Field(
        description="where the app and the API disagree: [File.swift:30](path:30) or any source file and line, "
                    "then one sentence on what goes wrong for the user")] = None,
    test_users: Annotated[Optional[str], Field(
        description="the test users reused and created, with the email and phone of the created ones")] = None,
) -> CallToolResult:
    """Draws a test run as an HTML report, shown inline in hosts that support MCP Apps and written to out_path, and
    returns a two-line chat summary. Pass the run from what you sent and saw: every call as a row, each ✗ with its
    failure block. The server numbers the calls and the failures, counts them, marks a shape mismatch ✗, and
    removes tokens. Call it at the end of every test, without being asked, also when the test was stopped or
    blocked. Your reply to the user is only the two summary lines: the report holds the details. Send them the HTML
    file to render only when the report did not show inline (a host without MCP Apps)."""
    def work():
        try:
            data = report.build(title, flows, build=build, needs_you=needs_you, app_vs_api=app_vs_api,
                                test_users=test_users)
        except ValueError as e:
            raise ToolError(str(e))
        if not data["counts"]["calls"]:
            raise ToolError("no calls: pass at least one flow with calls")
        path = os.path.expanduser(out_path.strip())
        if not os.path.isabs(path) or not path.endswith(".html"):
            raise ToolError("out_path must be an absolute path ending in .html, in your scratchpad or the "
                            "session's folder: %r" % out_path)
        report.write_html(data, path)
        return data, path

    data, path = await anyio.to_thread.run_sync(work)
    lines = ["report: %s" % path,
             "The report shows inline in hosts that support MCP Apps; if yours does not, send this file to the user "
             "to render. Reply with only the two summary lines below: no tables, failure blocks or sections."]
    missing = [str(f["n"]) for f in data["failures"] if not f["note"]]
    if missing:
        lines.append("not explained yet: #%s. Call show_report again with a `failure` on those calls." %
                     ", #".join(missing))
    text = "\n".join(lines) + "\n\n" + report.summary(data)
    return CallToolResult(content=[TextContent(type="text", text=text)], structured_content=data)
