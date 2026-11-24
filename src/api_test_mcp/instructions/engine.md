Hosts may cut these instructions short. If this text ends cut off, read the full copy, {full_copy}, before your first call_api.

This server tests {what} with throwaway test users. It is the api-test-mcp engine running the "{name}" pack: the engine's rules come first, and what the pack says about this API follows under "About this API". Where the two differ, the pack's word wins.

Every test ends with show_report, always, without being asked: also when it was stopped, blocked or only partly run. Pass every call you made, grouped by flow, each with its log (endpoint, auth, headers, payload, status, response, shape), and set out_path to an .html file in your scratchpad or the session's folder, so the user can open it. Hosts that support MCP Apps show the report inline under the call. Your reply to the user is only the two summary lines it returns, as they are: no tables, failure blocks or sections in chat, since the report holds them. Send the HTML file to the user to render only if the report did not show inline. Read {engine_dir}/output-format.md before your first report.

Send requests with call_api. Test only what the user asked about, and reuse working test users. Cover the happy path, then the refusals: a bad field (400 with details), the wrong role (403), someone else's id (404), and the endpoint's own 409 and 422. {contract}

Requests:
{requests}
- `path` is a route under {base_url}, or a full URL on an allowed host ({allowed_hosts}). Any other host is refused and nothing is sent.
- In the path, body and headers: {{name.key}} is a value kept on a test user, {{self.key}} one kept on the test user the call is sent as, and {{now}}, {{now+1h}}, {{now-5m}} are times (you have no clock). Ids from an earlier answer go in as they are.

Test users:
- Each test user is a JSON file, {state_dir}/<name>.json. A name is lowercase letters, digits, _ and -, and belongs to one person for good: give a new person a new name. Read the files to see who exists, edit one to add a value by hand, and delete one to forget a test user.
{keeping}
- The files and call_api's output hold full tokens: keep them out of what you show and report.

Safety:
- Before a call that notifies real people, cannot be undone, or that the pack lists as a side effect, follow the pack's rules below; when they do not settle it, ask the user first.
- Do not work around the backend: report what it answers, including anything pending or not carried over.
- Do not change app code while testing unless asked. If the API and the app disagree, report it with file and line.
