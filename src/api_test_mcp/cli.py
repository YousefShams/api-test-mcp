"""The api-test-mcp command.

  api-test-mcp --pack <folder>         start the MCP server for a pack (what an MCP host runs); also `serve`
  api-test-mcp check --pack <folder>   load the pack, show what the server will use, and reach the API
  api-test-mcp setup-guide             print the setup steps for an AI assistant: it follows them to write a pack
  api-test-mcp install-skill --dir <skills folder>
                                       install the same steps as the api-test-setup skill, for assistants with skills

The pack can also come from the API_TEST_PACK environment variable.
"""

import argparse
from importlib.metadata import PackageNotFoundError, distribution
import json
import os
import shutil
import sys
from urllib.parse import unquote, urlparse

from . import __version__, pack

COMMANDS = ("serve", "check", "setup-guide", "install-skill")
SKILL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "skill")
SKILL_NAME = "api-test-setup"
ENGINE_MARK = "<<ENGINE>>"  # in the skill's files: where the engine comes from, filled in when it is installed


def _pack_args(parser):
    parser.add_argument("--pack", default=os.environ.get(pack.PACK_ENV),
                        help="the pack folder (default: $%s)" % pack.PACK_ENV)


def check(pack_path):
    """Prints what the server will use for a pack, and whether the API and its description answer."""
    from mcp.server.mcpserver.exceptions import ToolError

    from . import contract, instructions

    p = pack.activate(pack.load(pack_path))
    rows = [
        ("pack", "%s (%s)" % (p.dir, p.name)),
        ("api", "%s%s" % (p.base_url, " [%s]" % p.label if p.label else "")),
        ("allowed", ", ".join(p.allowed_hosts)),
        ("state", p.state_dir),
        ("headers", ", ".join(p.headers) or "none"),
        ("spec", "none: answers get no shape: line" if not p.contract else "%s (%s)" % (p.contract.spec, {
            "file": "a file in the pack", "docs": "outside allowed_hosts: fetched with no credentials",
            "api": "fetched like any request"}[contract.spec_source(p)])),
        ("auth", "tokens %s" % ", ".join(p.auth.tokens) if p.auth else "none (no per-user tokens)"),
        ("capture", ", ".join(p.capture) or "none"),
        ("hooks", "hooks.py" if p.hooks else "none"),
    ]
    files = sorted(f for f in os.listdir(p.instructions_dir) if f.endswith(".md"))
    rows.append(("model", "%s" % ", ".join(files)))
    for label, value in rows:
        print("%-9s %s" % (label, value))
    try:
        p.header_values()
    except pack.PackError as e:
        print("✗ %s" % e)
        return 1
    if p.contract:
        try:
            build = contract.fetch_build()
            doc = contract.fetch_spec()
            print("%-9s %s %s, %d paths%s" % (
                "fetched", "OpenAPI" if "openapi" in doc else "Swagger", doc.get("openapi") or doc.get("swagger"),
                len(doc.get("paths") or {}), ", build %s" % build if build else ""))
        except (LookupError, ToolError) as e:
            print("✗ spec: %s" % e)
            return 1
    text = instructions.build(p)
    print("%-9s %d characters, full copy in %s" % ("prompt", len(text), os.path.join(p.state_dir, instructions.FULL_COPY)))
    print("ok")
    return 0


def engine_source():
    """Where this engine was installed from, as `uvx --from` takes it: a Git URL with its revision, or a folder.
    None when the installer did not record it (PEP 610 direct_url.json)."""
    try:
        info = json.loads(distribution("api-test-mcp").read_text("direct_url.json") or "{}")
    except (PackageNotFoundError, ValueError):
        return None
    url, vcs = info.get("url", ""), info.get("vcs_info")
    if vcs:
        revision = vcs.get("requested_revision")
        return "%s+%s%s" % (vcs.get("vcs", "git"), url, "@" + revision if revision else "")
    if url.startswith("file://"):
        return unquote(urlparse(url).path)
    return url or None


def setup_files():
    """The setup steps and the reference, as {file name: text}, with this engine's source written in."""
    engine = engine_source() or "UNKNOWN"
    files = {}
    for name in sorted(os.listdir(SKILL_DIR)):
        if name.endswith(".md"):
            with open(os.path.join(SKILL_DIR, name), encoding="utf-8") as f:
                files[name] = f.read().replace(ENGINE_MARK, engine)
    return engine, files


def setup_guide():
    """Prints the setup steps and the reference for an assistant that has no skills: it runs this and follows it."""
    _, files = setup_files()
    steps = files.pop("SKILL.md")
    if steps.startswith("---"):
        steps = steps.split("---", 2)[2].lstrip()  # the skill's front matter means nothing here
    print(steps.rstrip() + "\n")
    for name, text in files.items():
        print("\n<!-- %s -->\n\n%s" % (name, text.rstrip()))


def install_skill(folder):
    """Copies the steps and the reference into <folder>/api-test-setup, as a skill the assistant can load."""
    engine, files = setup_files()
    target = os.path.join(os.path.abspath(os.path.expanduser(folder)), SKILL_NAME)
    replaced = os.path.isdir(target)
    if replaced:
        shutil.rmtree(target)
    os.makedirs(target)
    for name, text in files.items():
        with open(os.path.join(target, name), "w", encoding="utf-8") as f:
            f.write(text)
    print("%s the %s skill in %s" % ("Replaced" if replaced else "Installed", SKILL_NAME, target))
    print("It runs the engine from %s." % engine)
    if engine == "UNKNOWN" or os.path.isabs(engine):
        print("That is %s, so the skill only works on this machine. Push the engine to a Git host and install the "
              "skill from there before sharing it." % ("not known" if engine == "UNKNOWN" else "a local folder"))
    print("Then ask your assistant, in any project or none: \"Set up API testing for <API or docs URL>.\"")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv.pop(0) if argv and argv[0] in COMMANDS else "serve"
    parser = argparse.ArgumentParser(prog="api-test-mcp" + ("" if command == "serve" else " " + command),
                                     description=__doc__.split("\n")[0])
    parser.add_argument("--version", action="version", version=__version__)
    if command == "setup-guide":
        parser.parse_args(argv)
        setup_guide()
        return
    if command == "install-skill":
        parser.add_argument("--dir", required=True,
                            help="the assistant's skills folder, for example ~/.claude/skills (Claude Code) or a "
                                 "project's skills folder, to commit with it")
        install_skill(parser.parse_args(argv).dir)
        return
    _pack_args(parser)
    args = parser.parse_args(argv)
    try:
        if command == "check":
            sys.exit(check(args.pack))
        from . import server
        server.serve(args.pack)
    except pack.PackError as e:
        sys.exit("api-test-mcp: %s" % e)


if __name__ == "__main__":
    main()
