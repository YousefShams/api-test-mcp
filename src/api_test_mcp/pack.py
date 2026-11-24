"""The API pack: one folder that describes the API to test. Everything the engine knows about a particular API comes
from here, so testing another API means pointing the server at another pack.

    <pack>/api.toml               where the API is, its headers, how test users sign in, what to keep from answers
    <pack>/instructions/main.md   what the model must know about this API: side effects, safety, test users
    <pack>/instructions/*.md      longer files main.md points to, read only when needed (recipes, identifiers...)
    <pack>/hooks.py               optional: Python for an auth flow api.toml cannot describe

Every key is described in skill/reference.md.

The server loads one pack at start-up with `activate`, and every module reads it through `active()`.
"""

from dataclasses import dataclass, field
import fnmatch
import importlib.util
import json
import os
import re
import tomllib
from urllib.parse import urlparse

from .constants import DEFAULT_TOKEN_PREFIX, DEFAULT_USER_AGENT, TOKEN_NONE, Header

CONFIG_FILE = "api.toml"
HOOKS_FILE = "hooks.py"
INSTRUCTIONS_DIR = "instructions"
MAIN_INSTRUCTIONS = "main.md"
PACK_ENV = "API_TEST_PACK"  # the pack folder, when --pack is not given


class PackError(Exception):
    """A pack that cannot be used. The message says what to fix, and where."""


# --- ${ENV} values --------------------------------------------------------------------------------------------------

ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def expand_env(text, where):
    """Fills ${NAME} and ${NAME:-default} from the environment. A ${NAME} with no default that is not set is an
    error naming the variable, so a secret is never sent as the literal text ${NAME}."""
    def one(m):
        value = os.environ.get(m.group(1))
        if value:
            return value
        if m.group(2) is not None:
            return m.group(2)
        raise PackError("%s needs the environment variable %s: set it where the MCP server is started" % (
            where, m.group(1)))
    return ENV_REF.sub(one, text)


# --- Routes ---------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class RoutePattern:
    """`POST /v1/auth/login`, `/v1/auth/signup/**` or `GET /pets/{petId}`. No method means any method. `*` and
    `{name}` stand for one path segment, `/**` for any number of them, none included."""
    text: str
    method: str | None
    regex: re.Pattern

    def matches(self, method, route):
        return (self.method is None or self.method == method.upper()) and self.regex.fullmatch(route) is not None


def parse_route(text, where):
    parts = str(text).split()
    if len(parts) == 1:
        method, path = None, parts[0]
    elif len(parts) == 2:
        method, path = parts[0].upper(), parts[1]
    else:
        raise PackError("%s: %r is not a route; write `METHOD /path` or `/path`" % (where, text))
    if not path.startswith("/"):
        raise PackError("%s: %r must start with /" % (where, text))
    rx = re.escape(path.rstrip("/") or "/")
    rx = rx.replace("/\\*\\*", "(?:/.*)?").replace("\\*", "[^/]+")
    rx = re.sub(r"\\\{[^/]+?\\\}", "[^/]+", rx)
    return RoutePattern(str(text), None if method in (None, "*") else method, re.compile(rx))


def parse_routes(value, where):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not value:
        raise PackError("%s must be a list of routes" % where)
    return [parse_route(v, where) for v in value]


def matches_any(patterns, method, route):
    return any(p.matches(method, route) for p in patterns)


# --- What a pack holds ----------------------------------------------------------------------------------------------

@dataclass
class Contract:
    """Where the API description is, and how to tell one build from the next."""
    spec: str  # a route under base_url, a full URL (a docs site too), or a file in the pack; JSON or YAML
    version_path: str | None = None  # GET this for the build, so the description is fetched once per build
    version_field: str | None = None  # where the build is in that answer, a dotted path
    error_envelope: object = None  # a JSON Schema for error answers the description does not document
    envelope_source: str | None = None  # where it came from, for `check` and the instructions


@dataclass
class Refresh:
    """How a test user's expiring token is renewed before a call."""
    token: str  # the token name whose JWT `exp` is watched
    margin_seconds: int
    method: str
    path: str
    body: object


@dataclass
class AuthRule:
    routes: list[RoutePattern]
    use: list[str]  # token names, tried in order; empty sends none


@dataclass
class Auth:
    """Per-test-user tokens: where they are kept, and which one a request carries."""
    tokens: dict[str, str]  # token name (call_api's `token`) -> the key it is kept under on a test user
    use: list[str]  # the order tried when no rule matches
    rules: list[AuthRule]
    header: str = str(Header.AUTHORIZATION)
    prefix: str = DEFAULT_TOKEN_PREFIX
    refresh: Refresh | None = None

    def order_for(self, method, route):
        """The token names a request tries, in order: the first rule that matches, else the default."""
        for rule in self.rules:
            if matches_any(rule.routes, method, route):
                return rule.use
        return self.use

    @property
    def choices(self):
        return (*self.tokens, TOKEN_NONE)


@dataclass
class Identity:
    """Who a test user is: kept from the body of a 2xx request to these routes, and never replaced."""
    routes: list[RoutePattern]
    fields: list[str]


@dataclass
class ClearRule:
    """After a 2xx answer to these routes, forget these keys on the test user."""
    routes: list[RoutePattern]
    keys: list[str]
    only_if_sent: list[str] = field(default_factory=list)  # ...only when the body sent the test user's own value


@dataclass
class Pack:
    dir: str
    name: str
    description: str
    label: str
    base_url: str
    host: str
    allowed_hosts: list[str]
    user_agent: str
    state_dir: str
    headers: dict[str, str]  # sent on every request; values keep their ${ENV} until a request goes out
    redact_keys: list[str]
    contract: Contract | None = None
    auth: Auth | None = None
    capture: dict[str, str] = field(default_factory=dict)  # test-user key -> dotted path in a 2xx answer
    identity: Identity | None = None
    clear: list[ClearRule] = field(default_factory=list)
    hooks: object = None  # the pack's hooks.py, loaded

    @property
    def instructions_dir(self):
        return os.path.join(self.dir, INSTRUCTIONS_DIR)

    @property
    def main_instructions(self):
        return os.path.join(self.instructions_dir, MAIN_INSTRUCTIONS)

    def host_allowed(self, host):
        host = (host or "").lower()
        return any(fnmatch.fnmatchcase(host, pattern.lower()) for pattern in self.allowed_hosts)

    def header_values(self):
        """The pack's headers with their ${ENV} filled in. Raises PackError for a variable that is not set."""
        return {name: expand_env(value, "[headers] %s" % name) for name, value in self.headers.items()}


# --- Loading --------------------------------------------------------------------------------------------------------

def _take(table, allowed, where):
    """The table, after checking it has only known keys: a typo is an error, not a setting that silently does nothing."""
    if not isinstance(table, dict):
        raise PackError("%s must be a table" % where)
    unknown = sorted(set(table) - set(allowed))
    if unknown:
        raise PackError("%s: unknown key%s %s (known: %s)" % (
            where, "s" if len(unknown) > 1 else "", ", ".join(unknown), ", ".join(sorted(allowed))))
    return table


def _str_list(value, where):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise PackError("%s must be a list of strings" % where)
    return value


def resolve_dir(path):
    """The pack folder for --pack or API_TEST_PACK: as given (relative to the folder the host started the server
    in), else under the project folder a host reports in CLAUDE_PROJECT_DIR. Hosts differ, so configs use absolute
    paths unless the host is known to start servers in the project."""
    if not path:
        raise PackError("no pack: pass --pack <folder> or set %s" % PACK_ENV)
    path = os.path.expanduser(path)
    tried = [os.path.abspath(path)]
    if not os.path.isabs(path) and os.environ.get("CLAUDE_PROJECT_DIR"):
        tried.append(os.path.join(os.environ["CLAUDE_PROJECT_DIR"], path))
    for candidate in tried:
        if os.path.isfile(os.path.join(candidate, CONFIG_FILE)):
            return candidate
    raise PackError("no %s in %s" % (CONFIG_FILE, " or ".join(tried)))


def _headers(table):
    if not isinstance(table, dict) or not all(isinstance(v, str) for v in table.values()):
        raise PackError("[headers] maps a header name to its value, for example \"X-API-Key\" = \"${MY_API_KEY}\"")
    return dict(table)


def _load_contract(table, pack_dir):
    t = _take(table, {"spec", "version", "error_envelope"}, "[contract]")
    if not isinstance(t.get("spec"), str) or not t["spec"]:
        raise PackError("[contract] needs spec: the OpenAPI description, as a route (/openapi.json), a URL, or a file in "
                        "the pack (openapi.yaml)")
    contract = Contract(spec=expand_env(t["spec"], "[contract] spec"))
    spec = contract.spec
    if not re.match(r"https?://", spec) and not spec.startswith("/") and not os.path.isfile(os.path.join(pack_dir, spec)):
        raise PackError("[contract] spec %r is neither a route (it would start with /), a URL, nor a file in %s" % (
            spec, pack_dir))
    if "version" in t:
        v = _take(t["version"], {"path", "field"}, "[contract] version")
        if not v.get("path") or not v.get("field"):
            raise PackError("[contract] version needs path and field, for example { path = \"/health\", field = \"version\" }")
        contract.version_path, contract.version_field = v["path"], v["field"]
    envelope = t.get("error_envelope")
    if envelope:
        if not isinstance(envelope, str):
            raise PackError("[contract] error_envelope is a #/ pointer into the description or a .json file in the pack")
        if envelope.startswith("#/"):
            contract.error_envelope, contract.envelope_source = {"$ref": envelope}, envelope
        else:
            path = os.path.join(pack_dir, envelope)
            try:
                with open(path, encoding="utf-8") as f:
                    contract.error_envelope = json.load(f)
            except (OSError, ValueError) as e:
                raise PackError("[contract] error_envelope: cannot read %s: %s" % (path, e))
            contract.envelope_source = envelope
    return contract


def _load_auth(table):
    t = _take(table, {"tokens", "use", "rule", "header", "prefix", "refresh"}, "[auth]")
    tokens = t.get("tokens")
    if not isinstance(tokens, dict) or not tokens:
        raise PackError("[auth] needs tokens, for example { access = \"accessToken\", refresh = \"refreshToken\" }")
    for name, key in tokens.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or name == TOKEN_NONE or not isinstance(key, str):
            raise PackError("[auth] tokens: %r = %r; names are lowercase words (not %r), keys are strings" % (
                name, key, TOKEN_NONE))

    def names(value, where):
        value = _str_list(value, where)
        unknown = [v for v in value if v not in tokens]
        if unknown:
            raise PackError("%s: %s not in [auth] tokens" % (where, ", ".join(unknown)))
        return value

    auth = Auth(tokens=dict(tokens), use=names(t.get("use", list(tokens)[:1]), "[auth] use"), rules=[],
                header=t.get("header", str(Header.AUTHORIZATION)), prefix=t.get("prefix", DEFAULT_TOKEN_PREFIX))
    for i, rule in enumerate(t.get("rule", [])):
        where = "[[auth.rule]] #%d" % (i + 1)
        r = _take(rule, {"routes", "use"}, where)
        if "use" not in r:
            raise PackError("%s needs use: the token names to try, or [] for none" % where)
        auth.rules.append(AuthRule(parse_routes(r.get("routes"), where + " routes"), names(r["use"], where + " use")))
    if "refresh" in t:
        r = _take(t["refresh"], {"token", "margin_seconds", "request"}, "[auth.refresh]")
        req = _take(r.get("request", {}), {"method", "path", "body"}, "[auth.refresh] request")
        if not req.get("method") or not req.get("path"):
            raise PackError("[auth.refresh] request needs method and path")
        token = r.get("token", auth.use[0] if auth.use else None)
        if token not in tokens:
            raise PackError("[auth.refresh] token: %r not in [auth] tokens" % token)
        auth.refresh = Refresh(token=token, margin_seconds=int(r.get("margin_seconds", 30)),
                               method=str(req["method"]).upper(), path=req["path"], body=req.get("body"))
    return auth


def _load_hooks(pack_dir, name):
    path = os.path.join(pack_dir, HOOKS_FILE)
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location("api_test_pack_hooks_" + re.sub(r"\W", "_", name), path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as e:
        raise PackError("%s failed to load: %s: %s" % (path, type(e).__name__, e))
    return module


def load(path):
    """Reads and checks a pack. Raises PackError with what to fix."""
    pack_dir = resolve_dir(path)
    config_path = os.path.join(pack_dir, CONFIG_FILE)
    try:
        with open(config_path, "rb") as f:
            raw = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise PackError("%s: %s" % (config_path, e))
    t = _take(raw, {"name", "description", "label", "base_url", "allowed_hosts", "state_dir", "user_agent",
                    "redact_keys", "headers", "contract", "auth", "capture", "identity", "clear"}, CONFIG_FILE)

    name = t.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        raise PackError("%s needs name: lowercase letters, digits and -, for example petstore-api-test" % CONFIG_FILE)
    if not t.get("base_url"):
        raise PackError("%s needs base_url, for example https://api-staging.example.com" % CONFIG_FILE)
    base_url = expand_env(t["base_url"], "base_url").rstrip("/")
    host = urlparse(base_url).hostname
    if not host or urlparse(base_url).scheme not in ("http", "https"):
        raise PackError("base_url %r is not an http(s) address" % base_url)
    allowed = _str_list(t.get("allowed_hosts", []), "allowed_hosts")
    if not allowed:
        raise PackError("%s needs allowed_hosts: the hosts requests may go to, for example [\"%s\"]. It is the "
                        "guard that keeps a test off production." % (CONFIG_FILE, host))

    pack = Pack(
        dir=pack_dir, name=name, description=t.get("description", name), label=t.get("label", ""),
        base_url=base_url, host=host, allowed_hosts=allowed, user_agent=t.get("user_agent", DEFAULT_USER_AGENT),
        state_dir=os.path.expanduser(expand_env(t.get("state_dir", "~/.cache/api-test-mcp/{name}/{host}"),
                                                "state_dir").replace("{name}", name).replace("{host}", host)),
        headers=_headers(t.get("headers", {})),
        redact_keys=_str_list(t.get("redact_keys", []), "redact_keys"),
    )
    if not pack.host_allowed(host):
        raise PackError("base_url host %s is not in allowed_hosts %s. If %s is really a test environment, add it." % (
            host, allowed, host))
    if "contract" in t:
        pack.contract = _load_contract(t["contract"], pack_dir)
    if "auth" in t:
        pack.auth = _load_auth(t["auth"])
    capture = t.get("capture", {})
    if not isinstance(capture, dict) or not all(isinstance(v, str) for v in capture.values()):
        raise PackError("[capture] maps a test-user key to a dotted path in the answer, for example "
                        "accessToken = \"data.accessToken\"")
    pack.capture = dict(capture)
    if "identity" in t:
        i = _take(t["identity"], {"routes", "fields"}, "[identity]")
        pack.identity = Identity(parse_routes(i.get("routes"), "[identity] routes"),
                                 _str_list(i.get("fields", []), "[identity] fields"))
    for n, rule in enumerate(t.get("clear", [])):
        where = "[[clear]] #%d" % (n + 1)
        c = _take(rule, {"routes", "keys", "only_if_sent"}, where)
        pack.clear.append(ClearRule(parse_routes(c.get("routes"), where + " routes"),
                                    _str_list(c.get("keys", []), where + " keys"),
                                    _str_list(c.get("only_if_sent", []), where + " only_if_sent")))
    if not os.path.isfile(pack.main_instructions):
        raise PackError("the pack needs %s: what the model must know about this API" % pack.main_instructions)
    pack.hooks = _load_hooks(pack_dir, name)
    return pack


_active = None


def activate(pack):
    global _active
    _active = pack
    return pack


def active():
    """The pack the server runs with."""
    if _active is None:
        raise RuntimeError("no pack is active")
    return _active

