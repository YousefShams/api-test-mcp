# Output format

How to report a test run. Read this before your first report, and follow it every time, so reports look the same from one run to the next.

Every test ends with `show_report`, without being asked, also when it was stopped or blocked. The report holds the details: the verdict, a table per flow, a block per failure, the logs (every call's payload and response, folded), and the closing sections. Hosts that support MCP Apps show it inline under the call, and it is also written to `out_path`. Send that file to the user to render only if the report did not show inline.

## The chat reply

Your reply to the user is only the two lines `show_report` returns, as they are:

**Alerts · staging `6dd816a` · 9 calls: 8 ✓ · 1 ✗ · 1 blocked**
✗ 1 Refusals #6: resolving an alert twice is accepted; needs you: raising an alert was skipped, +4555228243 may not be your phone.

No tables, failure blocks, sections or recap of the steps in chat: they are in the report. When the user asks about one failure, answer as in "Explaining one answer" below.

## What `show_report` takes

Nothing is recorded between calls, so pass every call you made for the test, in the order you sent them:
- `title` (Alerts) and `build` (the build the `shape:` lines name, when the API reports one).
- `out_path`: an absolute path ending in `.html`, in your scratchpad or the session's folder: a copy of the report to open or share.
- `flows`: each with a `name` and its `calls`. In a small run, the parts of one flow (Read, Refusals, Wrong role) can be the flows. A call is one table row:
  - `call`: the short cell (see "Writing the cells").
  - `result`: `pass`, `fail`, or `unchecked` when nothing was expected.
  - `as_profile` (principal) and `expected`, written as the cell shows it, with codes and fields in backticks: 409 `ALERT_NOT_ACTIVE`, 400 `alertId`, 200, newest first.
  - `got`: only when it differs from `expected`. A pass shows "same".
  - `shape_ok: false` when its `shape:` line reported a mismatch. The server then marks it ✗ and adds the mismatch to `got`: a wrong shape must never look like a pass.
  - `failure` on every ✗: a `title` (what went wrong in a few words), the `answer` (only the JSON that matters, with the `traceId`) and the `note`: 2 to 5 plain sentences on what was asked, what the backend answered and why, whether that was expected, what it means for the app, and who should act.
  - `log` on every call, copied from its call_api output: the `endpoint` as sent with its query (GET /v1/alerts?limit=5), the `auth` label in brackets on the request line, the `request_headers` (the `sent headers:` line), the `payload`, the `status`, the `response_headers` (the `received headers:` line), the `response` as it came back, and the `shape` line with any mismatch lines under it. It fills the Logs section, folded at the end of the report; the server lists the query parameters from the endpoint, removes tokens and cuts very long answers.
- `needs_you`: what is blocked on the user, and why (an SMS code, an enrollment, a supporter phone the user may not control).
- `app_vs_api`: each place the app and the API disagree, as a link to the file and line, then one sentence on what goes wrong for the user. Only when the app was checked.
- `test_users`: the profiles reused, and the ones created, with their email and phone, so the user can reuse them or clean them up.

Judge `result` from the status and the error code against what the recipe or the API description says the call should answer, not from whether it looked fine. A call not in this list is not in the report, so do not leave out the ones that went wrong.

The server numbers the calls across the run (#1, #2…) and the failures (✗ 1, ✗ 2), counts them, writes the verdict and the API description line, and removes tokens.

## Writing the cells

Short, so rows do not wrap:
- Drop the `/v1` prefix: `GET /alerts/c516e60a`.
- Cut ids to their first 8 characters, and write a made-up id as `0000…`.
- A plain-words call is fine when the route alone does not say what was tested: `PATCH` an alert that's already resolved.
- Write a result as the status and the error code: 409 `ALERT_NOT_ACTIVE`, or 400 `alertId` for a validation error (the `details` path).
- Never put tokens in any field, and keep full response bodies to `log`.

## Explaining one answer

When the user asks about a single answer or error, outside a test run or about one failure in it: show only the JSON that matters, then say in 2 to 5 plain sentences what was asked, what the backend answered and why, whether that was expected, and what to do next. No table.
