"""api-test-mcp: an MCP server that lets an AI assistant test an HTTP API with throwaway test users.

The engine (this package) knows nothing about a particular API. A pack, one folder with api.toml and instructions/,
describes the API to test; see pack.py and README.md.
"""

__version__ = "3.0.0"
