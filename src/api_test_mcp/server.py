"""Builds the MCP server for one pack: the instructions the model reads, the tools, and the report's MCP App."""

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from . import instructions, pack, report
from .constants import ToolName
from .tools.call_api import make_call_api
from .tools.show_report import show_report


def build(p):
    """The server for a pack that has been loaded with pack.load."""
    pack.activate(p)
    mcp = MCPServer(p.name, instructions=instructions.build(p))
    # Every tool answers with text, so structured output is off: without that the SDK sends the text a second time
    # as structured data and adds an output schema to the tool list, which only costs the model context. call_api
    # reaches outside the machine and can change data there, hence the hints.
    mcp.tool(name=str(ToolName.CALL_API), title="Call an API endpoint", structured_output=False,
             annotations=ToolAnnotations(readOnlyHint=False, openWorldHint=True))(make_call_api())
    # show_report only writes an HTML file on this machine. Its _meta.ui.resourceUri makes it an MCP App: hosts that
    # support MCP Apps load the ui:// resource below and show the report under the call.
    mcp.tool(name=str(ToolName.SHOW_REPORT), title="Show the test report", structured_output=False,
             annotations=ToolAnnotations(readOnlyHint=False, openWorldHint=False),
             meta={"ui": {"resourceUri": report.app_uri()}})(show_report)
    mcp.resource(report.app_uri(), name="test-report", title="API test report",
                 mime_type=report.APP_MIME_TYPE)(report.app_html)
    return mcp


def serve(pack_path):
    build(pack.load(pack_path)).run()
