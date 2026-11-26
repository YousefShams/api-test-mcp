---
name: api-test-setup
description: Sets up an AI assistant to test an HTTP API through the api-test-mcp MCP server, from the API's testing docs, its code, a project that uses it, or only its URL or docs page. Writes the API's pack (api.toml and instructions/main.md) and registers the server with the assistant's MCP host. Use when the user wants to set up, add or change API testing, gives an API or API docs URL to test, wants to write or fix an api.toml or a pack's main.md, or wants an existing pack's test server to start.
---

# Set up API testing

The api-test-mcp engine is an MCP server that lets an AI assistant test an HTTP API: it sends real requests as throwaway test users, keeps their tokens, checks every answer against the API's OpenAPI description, and ends each test with an HTML report. It works in any MCP host (Claude Code, Cursor, VS Code, Codex, Windsurf, Claude Desktop and others). It knows nothing about a particular API. You write that into a **pack**, then register the server with the host:

```
<pack folder>/
  api.toml               where the API is, its headers, how test users sign in, what to keep from answers
  instructions/main.md   a briefing for the tester: side effects, test users, what not to test
```

**Engine:** `<<ENGINE>>`. Every command below runs it as `uvx --from "<<ENGINE>>" api-test-mcp …`. If the engine says UNKNOWN, ask the user for the Git URL or folder of the api-test-mcp engine.

**First, make sure uv is installed:** `uv --version`, or `~/.local/bin/uv --version`. If it is missing, tell the user and install it: `brew install uv` where Homebrew is available, since desktop apps then find `uvx` on their PATH; otherwise `curl -LsSf https://astral.sh/uv/install.sh | sh`. The server cannot start without it.

Read the reference before writing api.toml: reference.md next to this file, or below if `setup-guide` printed this.

## Rules

- While setting up, send the API only GET requests (to find the description and a build route). Never a write call.
- Never write a secret (API key, password, token) into any file that may be shared. A secret is `${NAME}` in api.toml, set in the user's environment.
- Never put a production host in `allowed_hosts`. If you cannot tell whether a host is production, ask.
- What main.md says is safe, the tester will later do without asking. When unsure whether a call is safe, list it as a side effect.

## Steps

1. **Gather your sources.** Use every one you have:
   - **Testing docs** (recommended): QA guides, test accounts, a Postman or Insomnia collection, wiki pages. They hold what code cannot: test data, safe flows, what not to touch. If a link needs a login you do not have, ask the user to paste or export it.
   - The API's own code: the best source for sign-in and side effects.
   - A project that uses the API, such as an app: when you are in one, always examine how it calls the API (base URLs, sign-in, which endpoints, in what order).
   - Only a URL: the API's address, or its docs page.

   Ask, in one message, only what you cannot find out: the test environment's base URL or a docs URL; confirmation that it is not production; whether they have testing docs (recommended); whether the pack is for the user alone or for a team. Where docs and code disagree, tell the user instead of picking one.

2. **Choose where the pack lives.** In a project (the API's or a client's): `.api-test/` at its root, committed with it if it is for a team. In no project: `~/.api-test/<name>/`. If a pack is already there, you are changing it: read it first and keep what works.

3. **Find the OpenAPI description** (JSON or YAML, OpenAPI 3.x or Swagger 2.0), with whatever web tools you have:
   - In the code you have: a spec file, a generated spec, the framework's spec route.
   - From a URL the user gave. If it answers JSON or YAML with an `openapi` or `swagger` key, that is it. If it is a docs page, read it for the spec it is built from: Swagger UI names it in the page or its `swagger-initializer.js` (`url:` or `urls:`), Redoc in `spec-url`, Scalar in `data-url`, and many pages have a "Download OpenAPI" link.
   - The usual places under the API's base URL and the docs site: `/openapi.json`, `/openapi.yaml`, `/swagger.json`, `/api-docs/json`, `/api-docs`, `/v3/api-docs`, `/swagger/v1/swagger.json`, `/docs/openapi.json`.

   Then set `[contract] spec` (reference): a route under base_url; a full URL when it lives on a docs site (the engine fetches it with no credentials); or, when it is only a download or needs a login, a copy saved in the pack (`spec = "openapi.yaml"`; tell the user to refresh it when the API changes). The description's `servers` often list production next to sandbox or staging: take the test one and confirm it.

   With no machine-readable description, read the human docs pages for the endpoints, sign-in and error shape, and leave out `[contract]`: answers then get no shape check.

4. **Work out how requests are authorised**, from the description's security schemes, the docs, and whatever code you have: the API's auth middleware and sign-in handlers, or the client's API client and interceptors.
   - None: nothing to write.
   - One key or token for everyone: `[headers]` with `${NAME}`.
   - Each user signs in for a token: `[auth]` tokens and rules (sign-in routes take no token), `[capture]` with the dotted paths where the sign-in answer puts the tokens, `[auth.refresh]` if there is a refresh route, `[[clear]]` for logout, `[identity]` for the email or phone a user signs in with. Take the answer's shape from the description, the docs or the code, not a guess.
   - Anything else (signed requests, cookies): a small `hooks.py` in the pack (reference).

5. **Find a build route and the error shape** (both optional). If GET `/health`, `/version` or `/info` answers with a `version`, `build` or `commit` field, add `[contract] version`. If error answers share one shape that the description does not document, add `error_envelope`: a `#/components/schemas/…` pointer, or a JSON Schema file in the pack.

6. **Find the side effects.** For every POST, PUT, PATCH and DELETE, find what it does beyond the API's own data: email, SMS, push, payments, webhooks and partner calls, scheduled jobs, deletes that cannot be undone, anything that reaches a real person. Sources, best first: the testing docs; the API's handlers; the API docs' description of each endpoint; a client app's code and wording (what it warns its users about); the user. Ask the user about every write call you could not settle, and treat it as a side effect until they answer. With no docs and no code, every write call is a side effect: the tester asks before each one. Find the safe test data too: seed users, reserved test phone numbers, test card numbers, example.com emails, sandbox modes. In a client project, note the endpoints the client never calls.

7. **Write the pack.**
   - `api.toml`, following the reference, with a few words of comment on each section.
   - `instructions/main.md`, in plain sentences, in this order: one line on what the API is; **Side effects**: each risky call, what it does, whether it can be undone, and what data makes it safe; **Test users**: the names to use, how one is created, how one signs in, the safe identifiers; **Do not test**: endpoints to skip unless asked. Leave out what the description or api.toml already say, since the tester gets those anyway. Longer material, such as verified multi-step scenarios, goes in more files in `instructions/`, each with one line in main.md saying when to read it, written as `{instructions_dir}/recipes.md`. Flows from testing docs, a Postman collection or the client's call order go in `recipes.md`.
   - Summarise the testing docs; do not copy them. List each one's link and date at the end of main.md, so the pack can be updated when they change.

8. **Register the server with the MCP host you are running in** (reference, "Connecting the server"). Its name is api.toml's `name`. Its command is uvx with the arguments `--from <<ENGINE>> api-test-mcp --pack <pack folder>`. Merge into the existing config.
   - For the user alone: the host's user or local config, with absolute paths for uvx (`command -v uvx`; desktop apps may not have it on their PATH) and for the pack.
   - For a team: the host's project config, committed with the pack, with `uvx` and a pack path relative to the project. Only for a host that starts servers in the project folder, and only with the engine on a Git host. Otherwise use absolute paths and tell the user the file holds their machine's paths and should not be committed as it is.
   - If you cannot tell which host you are in, ask.

9. **Check it:** `uvx --from "<<ENGINE>>" api-test-mcp check --pack <pack folder>`. Fix what it reports until it ends with `ok`. An unset environment variable is the user's to set: tell them its name and where to set it.

10. **Ask the user to confirm** before you call it done. Show them `allowed_hosts`, the side-effects list, and the environment variables they must set. Then tell them to restart or reconnect their MCP servers, approve the server if the host asks, and try a first prompt such as "test GET /orders as a new test user".
