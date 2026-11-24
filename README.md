# api-test-mcp

An MCP server that lets an AI assistant test an HTTP API. It sends real requests to the API's test environment as throwaway test users, checks each answer against the API's OpenAPI description, and ends every test with an HTML report. It works in any MCP host: Claude Code, Cursor, VS Code, Codex, Windsurf, and others.

It has two parts:

- **The engine** (`src/api_test_mcp/`) knows nothing about a particular API.
- **A pack** (one folder) describes one API: where it is, how test users sign in, what to keep from answers, and what the assistant must know about it. The assistant writes the pack for you.

## Set up an API

**You need:** an AI assistant that can run commands, [uv](https://docs.astral.sh/uv/) (`curl -LsSf https://astral.sh/uv/install.sh | sh`), and an API with a test environment. You don't need the API's code: a project that uses the API works, and so does just its URL or docs page.

`ENGINE` below is the released engine, `git+https://github.com/yousef-shams-akqa/api-test-mcp@v3.0.0`. To try local changes, use the path of a checkout instead.

### 1. Ask your assistant to set it up

In any project, or none, ask:

> Run `uvx --from git+https://github.com/yousef-shams-akqa/api-test-mcp@v3.0.0 api-test-mcp setup-guide` and follow it to set up API testing for https://api-staging.example.com

The URL can be the API itself or its docs page, such as `https://docs.example.com/api`.

If your assistant supports skills, you can install the steps once instead. After that, "Set up API testing for <URL>" is enough:

```bash
uvx --from git+https://github.com/yousef-shams-akqa/api-test-mcp@v3.0.0 api-test-mcp install-skill --dir ~/.claude/skills
```

`--dir` is your assistant's skills folder. A project's skills folder shares the skill with everyone who opens the project.

### 2. What the assistant does

- **Asks for your testing docs** (recommended): QA guides, test accounts, a Postman collection. They hold what code can't: safe test data and flows.
- **Finds the OpenAPI description:** in the code, at the URL, or behind the docs page.
- **Works out how test users sign in.**
- **Finds the side effects:** from the API's code if it has it, otherwise from the docs, from the code of an app that uses the API, or by asking you.
- **Writes the pack:** `.api-test/` in your project, or `~/.api-test/<name>/` without one:
  ```
  api.toml               where the API is and how test users sign in
  instructions/main.md   what the tester must know: side effects, test users, what not to test
  ```
- **Registers the server** in your host's MCP config.
- **Checks it all** with `api-test-mcp check`.

### 3. Confirm what it shows you

- **Allowed hosts:** requests to any other host are refused, so production must not be on this list.
- **Side effects:** the calls that send emails, SMS or push, charge money, or can't be undone. Anything missing here, the assistant may later do without asking.
- **Secrets:** they never go into shared files. Set the environment variables it names.

### 4. Use it

Restart or reconnect your MCP servers, approve the new server if your host asks, and ask in plain words:

> Test creating and cancelling an order as a new test user.

To change something later, ask your assistant to update the pack, or edit it by hand. Every key is listed in [reference.md](src/api_test_mcp/skill/reference.md), along with how each host's MCP config looks. `uvx --from "$ENGINE" api-test-mcp check --pack <pack folder>` tells you whether a change is right.

### When something goes wrong

- **The server doesn't connect.** Run `uvx --from "$ENGINE" api-test-mcp check --pack <pack folder>`. It says what to fix.
- **`needs the environment variable X`.** Set `X` where your host starts the server. A desktop app may not see your shell profile: use the `env` of the server's entry in your user config.
- **`... is not in the pack's allowed_hosts`.** The guard is working. Add the host only if it is a test environment.
- **The host can't find `uvx`.** Desktop apps may not have `~/.local/bin` on their PATH. Use the full path in the config.
- **A change doesn't show up.** A running host keeps the server it started. Reconnect it or restart the host.

## How it works

The engine is built on the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) and needs Python 3.15. Requests go out through `httpx2`, the HTTP client the SDK depends on. uv fetches the Python and the packages on its own (`pyproject.toml`), so uv is the only thing to install.

### Commands

```
api-test-mcp --pack <folder>            the MCP server for a pack (what an MCP host runs); the pack can also come from API_TEST_PACK
api-test-mcp check --pack <folder>      load a pack, show what the server will use, and reach the API and its description
api-test-mcp setup-guide                print the setup steps and the reference for an assistant to follow
api-test-mcp install-skill --dir <dir>  install the same steps as the api-test-setup skill into a skills folder
                                        (both write this engine's source into the steps)
```

Run them from a checkout with `uv run --project <checkout> api-test-mcp …`, or from anywhere with `uvx --from <checkout or git URL> api-test-mcp …`.

### Layout

```
README.md                  this file
pyproject.toml             the package and its `api-test-mcp` command; uv.lock pins the versions
src/api_test_mcp/
  cli.py                   the command: serve, check, setup-guide, install-skill
  server.py                builds the MCP server for a pack: instructions, tools, the report's MCP App
  pack.py                  reads and checks a pack's api.toml (${ENV} values, route patterns, hooks.py); `pack.active()` is the pack in use
  instructions.py          what the model is told: instructions/engine.md, lines written from api.toml, then the pack's main.md
  instructions/
    engine.md              the engine's rules, the same for every API: testing, reporting, test users, safety
    output-format.md       how a test run is reported; the model reads it before its first report
  client/
    response.py            what the API answered (Response)
    transport.py           sends one finished request with httpx2; builds the URL (refusing hosts outside allowed_hosts) and headers
    auth.py                send_as, the one way a request goes out: the token a route carries, renewing it, [capture], [identity], [[clear]], hooks.py
  templating.py            the {{name.key}}, {{self.key}} and {{now+1h}} values in a request
  profile_store.py         test users on disk: one JSON file each in the pack's state folder
  contract.py              checks each answer against the API description and prints the `shape:` line
  report.py                numbers and counts the run the model passes, removes secrets, writes the HTML and the chat summary
  skill/                   the setup steps, printed by setup-guide or installed as the api-test-setup skill
    SKILL.md               the steps: from code, a client project or a URL, find the description, sign-in and side effects, write, register, check, confirm
    reference.md           every api.toml key, examples, main.md, hooks.py and each host's MCP config: the one reference, for assistants and people
  constants.py             tool names, headers and limits
  tools/                   one file per tool: its description, its arguments and the handler
    call_api.py
    show_report.py
  templates/report.html    the HTML report, also served as an MCP App
```

### How a call goes out

`call_api` sends one request as a test user, in this order. Each step comes from the pack:

1. The `{{…}}` values in the path, body and headers are filled in (`templating.py`).
2. If the test user's token is a JWT about to expire, `[auth.refresh]` renews it first.
3. The first `[[auth.rule]]` matching the route picks the token; `token` overrides it. The host must be in `allowed_hosts`, and the pack's `[headers]` are added.
4. `hooks.py` `before_request`, if the pack has one.
5. The request goes out.
6. On a 2xx answer: `[capture]` keeps values from the answer, `[identity]` keeps the identifiers the body sent, and `[[clear]]` forgets what the call spent.
7. `hooks.py` `after_response`.
8. `contract.py` checks the answer against the description: a success against its documented schema, and an undocumented error against the pack's `error_envelope`.

It prints the request line with the test user and token label, the headers sent (credentials left out), the status (with `retry-after` and `location`), the headers received, the answer as sent, the `shape:` line, and what was kept. The tools report what the API answered and leave the judging to the model.

| Tool | What it does |
|---|---|
| `call_api` | One request, as above. Its `token` choices are the pack's token names and `none`. |
| `show_report` | Draws a test run as an HTML report and returns a two-line chat summary. The report shows inline in hosts that support MCP Apps and is also written to `out_path`. The model passes every call (result, expected, got, shape) with its log. The server numbers the calls and failures, counts them, marks a shape mismatch ✗, and removes tokens, JWTs and the pack's `redact_keys`. It keeps nothing between calls. |

`show_report` is an MCP App: its `_meta.ui.resourceUri` points at `ui://<pack name>/report.html` (MIME type `text/html;profile=mcp-app`), which serves `templates/report.html` with no data in it. A host that supports MCP Apps loads that page in a sandboxed frame. The page speaks the protocol over `postMessage` by hand: `ui/initialize`, the host's theme, the `structuredContent` of `ui/notifications/tool-result`, and `ui/notifications/size-changed`. Hosts without MCP Apps ignore it, and the model sends the user the file instead.

### What the model is told

When the server connects, the model gets `instructions/engine.md` with lines written from the pack's `api.toml`: which token each route carries, what is kept, the description and the error envelope. The pack's `instructions/main.md` follows under "About this API". In both, `{engine_dir}`, `{instructions_dir}` and `{state_dir}` become the real folders. Some hosts cut long instructions short, so a full copy is written to `<state_dir>/server-instructions.md` and the first line points at it.

Keep `engine.md` to rules that hold for every API. Anything about one API belongs in its pack.

### State on disk

Nothing personal or generated is kept in this repository.

- `<state_dir>/<name>.json`: one test user each, readable only by you, with full tokens. A name is lowercase letters, digits, `_` and `-`. To forget a test user, delete its file. The default `state_dir` is `~/.cache/api-test-mcp/<name>/<host>`.
- `<state_dir>/contract/openapi-<build>.json`: the description, per build, when the pack has a version probe. It is safe to delete.
- `<state_dir>/server-instructions.md`: the full instructions, rewritten at every start.
- The HTML reports go wherever the model's `out_path` says (its scratchpad or the session's folder).

### Releasing

The engine lives at https://github.com/yousef-shams-akqa/api-test-mcp, and every release is a tag. To release, bump `version` in `pyproject.toml` and `__version__` in `src/api_test_mcp/__init__.py`, commit, then tag `vX.Y.Z` and push the tag. Users change the tag in their MCP configs and run `install-skill` again. Packs live in the projects that use them, not here.

### Adding a tool

Add `src/api_test_mcp/tools/<name>.py`, copying the shape of `call_api.py`. The tool function's arguments are the input schema (describe each with `Annotated[..., Field(description=...)]`) and its docstring is what the model reads. A `handle_` function does the work: it prints its result, raises `ToolError` on a problem, and the tool returns `await perform(handle_x, ...)`. If the arguments depend on the pack, write a `make_<name>()` factory as `call_api.py` does. Add the name to `ToolName` in `constants.py`, register it in `server.py` in the order the tools should be listed, and reconnect the server.

### Working on the engine

Point a host at a checkout with `uv run --project <checkout> api-test-mcp --pack <pack folder>` instead of `uvx`. It runs the code as it is, so a change takes effect when the server restarts: reconnect it or start a new session. (`uvx --from <checkout>` also rebuilds when a file under `src/` changes, through `[tool.uv] cache-keys` in `pyproject.toml`.)
