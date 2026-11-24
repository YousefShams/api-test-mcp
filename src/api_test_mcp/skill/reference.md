# Pack reference

A pack is a folder: `api.toml`, `instructions/main.md` (and more `.md` files it points to), and an optional `hooks.py`. Run `api-test-mcp check --pack <folder>` after any change: it names the first thing to fix.

## api.toml

Strings can use `${NAME}` (an environment variable; an error if it is not set) and `${NAME:-default}`. An unknown key is an error, so a typo is never silently ignored.

| Key | Required | What it is |
|---|---|---|
| `name` | yes | The MCP server's name: lowercase letters, digits and `-`, for example `orders-api-test`. |
| `description` | | What the API is, in a few words. The assistant reads it. |
| `label` | | The environment (`staging`, `dev`), shown in reports. |
| `base_url` | yes | The API's address. Routes in `call_api` and in the description hang off it. |
| `allowed_hosts` | yes | Host patterns (`*` allowed) requests may go to. `base_url`'s host must match one. Every other host is refused, so this is the guard that keeps a test off production. |
| `state_dir` | | Where test users are kept. Default `~/.cache/api-test-mcp/{name}/{host}`. |
| `user_agent` | | Default `api-test-mcp/3`. |
| `redact_keys` | | Answer keys removed from the report, on top of tokens, secrets, passwords and authorization. |
| `[headers]` | | Sent on every request, for example `"X-API-Key" = "${ORDERS_API_KEY}"`. Values from `${ENV}` never appear in output. |
| `[contract] spec` | | The OpenAPI description (JSON or YAML, OpenAPI 3.x or Swagger 2.0). A route under `base_url` (`/openapi.json`) is fetched like any request. A full URL on another host, such as a docs site, is fetched with no credentials. A file in the pack (`openapi.yaml`, no leading `/`) is read from disk; refresh it when the API changes. Without `[contract]` there is no shape check. |
| `[contract] version` | | `{ path = "/health", field = "version" }`: a GET that reports the build. The description is then cached per build, and reports name it. |
| `[contract] error_envelope` | | A JSON Schema for error answers the description does not document: a `#/components/schemas/Error` pointer, or a `.json` file in the pack. |
| `[auth] tokens` | for sign-in | `name = "key"`: the tokens a test user holds and the key each is kept under. The names are `call_api`'s `token` choices. |
| `[auth] use` | | Token names tried in order when no rule matches. Default: the first token. |
| `[auth] header`, `prefix` | | Default `Authorization` and `"Bearer "`. |
| `[[auth.rule]]` | | `routes` and `use`. The first rule that matches a request decides; `use = []` sends no token. |
| `[auth.refresh]` | | `token` (default: the first in `use`), `margin_seconds` (default 30), `request = { method, path, body }`. Runs before a call when that token is a JWT about to expire. `{{self.key}}` in the body is the test user's value. |
| `[capture]` | | `key = "dotted.path"`: kept on the test user from any 2xx answer sent as them. A number picks a list item: `data.items.0.id`. |
| `[identity]` | | `routes` and `fields`: body fields kept from a 2xx request, such as the email a user signed in with. Never replaced once kept. |
| `[[clear]]` | | `routes`, `keys`, and optional `only_if_sent`: keys forgotten after a 2xx answer, such as the tokens after a logout. |

Routes are `METHOD /path` or `/path` (any method). `*` and `{name}` stand for one segment, `/**` for any number of segments, none included: `/auth/signup/**` covers `/auth/signup` and everything under it.

### Example: one API key for everyone

```toml
name = "weather-api-test"
description = "the Weather API"
label = "staging"
base_url = "https://weather-staging.example.com"
allowed_hosts = ["weather-staging.example.com"]

[headers]
"X-API-Key" = "${WEATHER_API_KEY}"

[contract]
spec = "/openapi.json"
```

### Example: each test user signs in

```toml
name = "orders-api-test"
description = "the Orders API"
label = "staging"
base_url = "https://orders-staging.example.com"
allowed_hosts = ["orders-staging.example.com"]

[contract]
spec = "/openapi.json"
version = { path = "/health", field = "version" }
error_envelope = "#/components/schemas/Error"

[auth]
tokens = { access = "accessToken", refresh = "refreshToken" }
use = ["access"]

[[auth.rule]]                         # sign-in routes: the body is the credential
routes = ["POST /auth/login", "POST /auth/register", "POST /auth/refresh"]
use = []

[auth.refresh]                        # renew the access token when it is about to expire
request = { method = "POST", path = "/auth/refresh", body = { refreshToken = "{{self.refreshToken}}" } }

[capture]                             # kept on the test user from a 2xx answer
accessToken = "data.accessToken"
refreshToken = "data.refreshToken"
userId = "data.user.id"

[identity]                            # who the test user is
routes = ["POST /auth/login", "POST /auth/register"]
fields = ["email"]

[[clear]]                             # a logout spends the tokens
routes = ["POST /auth/logout"]
keys = ["accessToken", "refreshToken"]
only_if_sent = ["refreshToken"]
```

## instructions/main.md

The assistant reads it every session, after the engine's own rules and the lines written from api.toml. Where the two disagree, the pack wins. `{instructions_dir}`, `{state_dir}` and `{engine_dir}` are replaced with the real folders.

```markdown
The Orders API on staging.

Side effects. Ask the user before any of these when you are unsure:
- POST /orders: emails a confirmation to the customer. Use example.com emails only.
- POST /orders/{orderId}/pay: charges through Stripe test mode. Use card 4242 4242 4242 4242.
- DELETE /orders/{orderId}: cannot be undone.

Test users:
- Names: customer, customer2 for a second one, admin for admin-only calls.
- Create one with POST /auth/register {email, password}, email qa-<mmdd>@example.com.
- Sign in with POST /auth/login {email, password}.

Do not test, unless the user asks:
- /admin/** and /webhooks/**

Verified multi-step scenarios: {instructions_dir}/recipes.md.
```

## hooks.py

Only for what api.toml cannot say. The engine loads it from the pack folder. Both functions are optional:

```python
def before_request(request, user):
    """Just before a request goes out, for every request, including the description and build fetches.
    Change `request` in place: request["method"], ["url"], ["route"], ["headers"] (a dict), ["body"].
    `user` is the test user's kept values (a dict, or None without one); changes to it are saved."""
    request["headers"]["X-Signature"] = sign(request)


def after_response(request, response, user):
    """After the answer and the [capture] rules. response.status, .headers (lowercase names), .text, .json.
    Return the names of what you kept on `user`, for the `kept on` line."""
    if user is not None and response.headers.get("set-cookie"):
        user["session"] = response.headers["set-cookie"]
        return ["session"]
```

Raising an exception stops the call, and the assistant sees the message.

## Connecting the server

Any MCP host that can start a stdio server works. The server's command is `uvx` and its arguments are `--from <engine> api-test-mcp --pack <pack folder>`, where `<engine>` is the released engine, `git+https://github.com/yousef-shams-akqa/api-test-mcp@v3.0.0`, or a local checkout.

| Host | Where | Shape |
|---|---|---|
| Claude Code | `.mcp.json` at the project root (team), or `claude mcp add --scope user` | `{"mcpServers": {"<name>": {"command": "uvx", "args": [...]}}}` |
| Claude Desktop | `claude_desktop_config.json` (Settings, Developer) | same as Claude Code |
| Cursor | `.cursor/mcp.json` in the project, or `~/.cursor/mcp.json` | same as Claude Code |
| Windsurf | `~/.codeium/windsurf/mcp_config.json` | same as Claude Code |
| VS Code | `.vscode/mcp.json` in the project, or the user settings | `{"servers": {"<name>": {"type": "stdio", "command": "uvx", "args": [...]}}}` |
| Codex | `~/.codex/config.toml` | `[mcp_servers.<name>]` with `command = "uvx"` and `args = [...]` |

For example, in `.mcp.json`:

```json
{
  "mcpServers": {
    "orders-api-test": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/yousef-shams-akqa/api-test-mcp@v3.0.0", "api-test-mcp", "--pack", ".api-test"]
    }
  }
}
```

- **Paths.** A relative `--pack` is resolved from the folder the host starts the server in. Use one only in a project config of a host that starts servers in the project. Elsewhere use absolute paths, uvx's too: desktop apps may not have `~/.local/bin` on their PATH.
- **Secrets.** Set them in the environment the host starts the server with. A desktop app may not see your shell profile's variables: put them in the server's `env` in a user config, never in a committed file.
- **Changes.** A running host keeps the server it started. Reconnect it or restart the host after changing the pack.
