"""What the model is told when the server connects: the engine's rules (instructions/engine.md), with the lines that
depend on the pack written from its api.toml, then the pack's own instructions/main.md under "About this API".

A full copy is written to <state>/server-instructions.md, since some hosts cut long server instructions short.
"""

import os

ENGINE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "instructions")
FULL_COPY = "server-instructions.md"


def _routes(patterns):
    return ", ".join(p.text for p in patterns)


def _tokens(names):
    return ", else ".join(names) if names else "no token"


def contract_text(p):
    c = p.contract
    if c is None:
        return ("This pack has no API description, so answers have no shape: line: judge them from the pack's rules "
                "and recipes.")
    text = ("Each answer ends in a shape: line: the answer checked against the API's own description (%s). Report a "
            "mismatch as a finding, since the API or its description can be the one that is wrong." % c.spec)
    if c.error_envelope is not None:
        text += (" An error answer the description does not document is checked against the pack's shared error "
                 "envelope (%s), and its shape: line says \"against the shared error envelope\": that is not a "
                 "check against the docs." % c.envelope_source)
    if c.version_path:
        text += " The shape: line names the backend build (from GET %s); pass it to show_report as build." % c.version_path
    return text


def request_lines(p):
    lines = []
    if p.headers:
        lines.append("- Every request carries the pack's headers: %s." % ", ".join(p.headers))
    a = p.auth
    if a is None:
        lines.append("- There are no per-user tokens: as_profile only names the test user whose values are kept.")
        return "\n".join(lines)
    lines.append("- call_api sends the token of the test user it is called as (as_profile) in the %s header, picked "
                 "by these rules, the first that matches:" % a.header)
    for rule in a.rules:
        lines.append("  - %s: %s" % (_routes(rule.routes), _tokens(rule.use)))
    lines.append("  - anything else: %s" % _tokens(a.use))
    lines.append("- `token` overrides the rules: %s." % ", ".join(a.choices))
    if a.refresh:
        r = a.refresh
        lines.append("- Before a call, the %s token is renewed first when it is a JWT expiring within %d s, with %s %s, "
                     "and what that answers is kept." % (r.token, r.margin_seconds, r.method, r.path))
    return "\n".join(lines)


def keeping_lines(p):
    lines = []
    if p.capture:
        lines.append("- call_api keeps on the test user, from any 2xx answer sent as it: %s." % ", ".join(
            "%s (%s)" % (key, path) for key, path in p.capture.items()))
    if p.identity:
        lines.append("- From the body of a 2xx %s: %s, kept once and never replaced, since a test user is one person."
                     % (_routes(p.identity.routes), ", ".join(p.identity.fields)))
    for rule in p.clear:
        lines.append("- After a 2xx %s: %s %s forgotten%s." % (
            _routes(rule.routes), ", ".join(rule.keys), "is" if len(rule.keys) == 1 else "are",
            ", when the body sent the test user's own %s" % ", ".join(rule.only_if_sent) if rule.only_if_sent else ""))
    if p.hooks is not None:
        lines.append("- The pack's hooks.py also runs on each request; what it keeps shows in the `kept on` line.")
    if not lines:
        lines.append("- call_api keeps nothing on its own: add values to a test user's file by hand.")
    return "\n".join(lines)


def fill(text, values):
    """Replaces {key} for the known keys only: the text has other braces (JSON, {{templates}}, {alertId})."""
    for key, value in values.items():
        text = text.replace("{%s}" % key, value)
    return text


def build(p):
    """The full instructions for a pack, and writes their copy to the state folder."""
    full_copy = os.path.join(p.state_dir, FULL_COPY)
    folders = {"engine_dir": ENGINE_DIR, "instructions_dir": p.instructions_dir, "state_dir": p.state_dir}
    with open(os.path.join(ENGINE_DIR, "engine.md"), encoding="utf-8") as f:
        engine = f.read().strip()
    with open(p.main_instructions, encoding="utf-8") as f:
        about = f.read().strip()
    engine = fill(engine, dict(folders, full_copy=full_copy, name=p.name, base_url=p.base_url,
                               allowed_hosts=", ".join(p.allowed_hosts),
                               what="%s (%s)" % (p.description, ": ".join(x for x in (p.label, p.host) if x)),
                               contract=contract_text(p), requests=request_lines(p), keeping=keeping_lines(p)))
    text = engine + "\n\n# About this API\n\n" + fill(about, folders) + "\n"
    os.makedirs(p.state_dir, mode=0o700, exist_ok=True)
    with open(full_copy, "w", encoding="utf-8") as f:
        f.write(text)
    return text
