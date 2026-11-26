# api-test-mcp

An MCP server that lets an AI assistant test an HTTP API. It sends real requests to the API's test environment as throwaway test users, checks each answer against the API's OpenAPI description, and ends every test with an HTML report. It works with Claude Code, Cursor, VS Code, Codex and any other MCP host.

It has two parts:
- **The engine** (this repo) works with any API.
- **A pack** (one folder, usually `.api-test/` in your project) describes one API: where it is, how test users sign in, and what is risky to call. Your assistant writes it for you.

> **AI assistants:** to set up an API, run `uvx --from git+https://github.com/yousef-shams-akqa/api-test-mcp@v3.0.1 api-test-mcp setup-guide` and follow what it prints.

## Set up a new API

1. Install uv: `brew install uv` (or `curl -LsSf https://astral.sh/uv/install.sh | sh`).
2. Send your AI assistant this message, with your API's test URL or docs page:
   > Set up API testing for https://api-staging.example.com using https://github.com/yousef-shams-akqa/api-test-mcp

   If you have testing docs (QA notes, test accounts, a Postman collection), attach them too.
3. Answer its few questions, then confirm what it shows you: the **allowed hosts** (never production) and the **risky calls** (emails, SMS, payments, deletes).
4. Restart your coding agent and ask for a test, for example "Test creating and cancelling an order as a new test user".

## Use a project that already has a pack

If the project has `.api-test/` and an MCP config (`.mcp.json`), install uv, open the project, and approve the server. That's all.

## When something goes wrong

- **The server doesn't connect:** run `uvx --from git+https://github.com/yousef-shams-akqa/api-test-mcp@v3.0.1 api-test-mcp check --pack .api-test`. It says what to fix.
- **`... is not in the pack's allowed_hosts`:** the guard against production is working. Add the host only if it's a test environment.
- **A change doesn't show up:** reconnect the MCP server or start a new session.

Every pack setting is described in [reference.md](src/api_test_mcp/skill/reference.md).

## For maintainers

**Commands**

```
api-test-mcp --pack <folder>            run the MCP server for a pack
api-test-mcp check --pack <folder>      check a pack and reach its API
api-test-mcp setup-guide                print the setup steps for an assistant
api-test-mcp install-skill --dir <dir>  install the setup steps as a skill
```

**How it works.** The server is built on the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) (Python 3.15; uv fetches everything). It offers two tools: `call_api` sends one request as a test user, using the pack's sign-in rules and refusing any host outside `allowed_hosts`, and `show_report` turns a test run into the HTML report. Each answer is checked against the API description. Test users and their tokens are saved in `~/.cache/api-test-mcp/<pack name>/<host>/`, never in a repo.

**Code map** (`src/api_test_mcp/`)

```
cli.py            the commands
server.py         builds the MCP server for a pack
pack.py           reads and checks api.toml
instructions/     the rules every assistant gets, and the report format
client/           sends requests, picks and renews tokens
contract.py       checks answers against the API description
report.py         builds the HTML report
skill/            the setup steps (SKILL.md) and the pack reference (reference.md)
tools/            the two MCP tools
```

**Work on the engine.** Point an MCP config at your checkout with `uv run --project <checkout> api-test-mcp --pack <pack>`; changes apply when the server restarts.

**Release.** Bump the version in `pyproject.toml` and `src/api_test_mcp/__init__.py` and update every `@vX.Y.Z` in this README, then commit, tag `vX.Y.Z` and push the tag. Projects move to it by changing the tag in their MCP config.
