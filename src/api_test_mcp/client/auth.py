"""Sending a request as a test user, by the pack's rules: which token it carries ([auth]), what is kept from the
answer ([capture]) and from the request ([identity]), what is forgotten after it ([[clear]]), renewing an expiring
token first ([auth.refresh]), and the pack's hooks.py for anything those rules cannot say."""

import base64
import json
import time

from mcp.server.mcpserver.exceptions import ToolError

from .. import pack, profile_store, templating
from ..constants import TOKEN_NONE
from .transport import has_header, plain_route, request_headers, send, url_for

NO_TOKEN = "no token"


def jwt_claims(token):
    """The claims inside a token (read, not verified), or None if it is not a JWT."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
        return claims if isinstance(claims, dict) else None
    except Exception:
        return None


def dig(value, path):
    """The value at a dotted path such as data.user.id, or None. A number in the path picks a list item."""
    for part in path.split("."):
        if isinstance(value, dict):
            value = value.get(part)
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            return None
    return value


def token_for_request(profile, method, route, choice=None):
    """Which token a request carries, as (token or None, a label for the output). `choice` is a token name from the
    pack or `none`; without one the pack's [auth] rules decide."""
    auth = pack.active().auth
    named = "%s · %s token"  # how the output names a token that was sent: "principal · access token"
    if choice == TOKEN_NONE:
        return None, NO_TOKEN
    if choice and not auth:
        raise ToolError("this pack has no [auth] tokens, so `token` can only be %s" % TOKEN_NONE)
    st = profile_store.load(profile) if profile else {}
    if choice:
        if choice not in auth.tokens:
            raise ToolError("unknown token %r: the pack's tokens are %s" % (choice, ", ".join(auth.choices)))
        token = st.get(auth.tokens[choice])
        if not token:
            raise ToolError("test user %r has no %s token" % (profile, choice))
        return token, named % (profile, choice)
    if not profile or not auth:
        return None, ("%s · " % profile if profile else "") + NO_TOKEN
    order = auth.order_for(method, route)
    if not order:
        return None, "%s · %s" % (profile, NO_TOKEN)
    for name in order:
        if st.get(auth.tokens[name]):
            return st[auth.tokens[name]], named % (profile, name)
    return None, "%s · %s saved" % (profile, NO_TOKEN)


def keep_from_answer(profile, resp):
    """Keeps on the test user what the pack's [capture] rules find in a 2xx answer. Returns the keys that changed."""
    rules = pack.active().capture
    if not profile or not resp.ok or not rules or resp.json is None:
        return []
    st = profile_store.load(profile)
    kept = []
    for key, path in rules.items():
        value = dig(resp.json, path)
        if value in (None, "") or isinstance(value, (dict, list)) or st.get(key) == value:
            continue
        st[key] = value
        kept.append(key)
    if kept:
        profile_store.save(profile, st)
    return kept


def keep_identity(profile, method, route, body, resp):
    """Keeps the identifiers ([identity] fields) a 2xx request to an [identity] route sent, so the test user can send
    them again as {{name.email}}. A test user is one person, so a value that differs from the one it has is not
    kept. Returns the keys kept."""
    identity = pack.active().identity
    if not (identity and profile and resp.ok and isinstance(body, dict)
            and pack.matches_any(identity.routes, method, route)):
        return []
    st = profile_store.load(profile)
    kept = []
    for key in identity.fields:
        value = body.get(key)
        if not value or st.get(key) == value:
            continue
        if st.get(key):
            print("not kept: %s already has %s %s" % (profile, key, st[key]))
            continue
        st[key] = value
        kept.append(key)
    if kept:
        profile_store.save(profile, st)
    return kept


def apply_clear_rules(profile, method, route, body, resp):
    """Forgets what the pack's [[clear]] rules say is spent after a 2xx answer, for example the tokens a logout revoked."""
    if not profile or not resp.ok:
        return
    for rule in pack.active().clear:
        if not pack.matches_any(rule.routes, method, route):
            continue
        st = profile_store.load(profile)
        if rule.only_if_sent and not (isinstance(body, dict) and
                                      all(body.get(k) and body.get(k) == st.get(k) for k in rule.only_if_sent)):
            continue
        gone = [key for key in rule.keys if st.pop(key, None) is not None]
        if gone:
            profile_store.save(profile, st)
            print("cleared on %s: %s" % (profile, ", ".join(gone)))


def run_hook(name, profile, *args):
    """Calls hooks.<name>(*args, user) when the pack has it. `user` is the test user's kept values (None without
    one); whatever the hook changes in it is saved. Returns what the hook returned."""
    hooks = pack.active().hooks
    fn = getattr(hooks, name, None) if hooks else None
    if fn is None:
        return None
    user = profile_store.load(profile) if profile else None
    before = json.dumps(user, sort_keys=True, default=str)
    try:
        result = fn(*args, user)
    except ToolError:
        raise
    except Exception as e:
        raise ToolError("hooks.py %s failed: %s: %s" % (name, type(e).__name__, e))
    if profile and json.dumps(user, sort_keys=True, default=str) != before:
        profile_store.save(profile, user)
    return result


def refresh_if_expiring(profile):
    """Renews the test user's token when it is a JWT about to expire, with the pack's [auth.refresh] request, and keeps
    what the answer hands back. Does nothing if the token is still good or there is nothing to renew it with. A
    failed refresh is only noted, so the call that triggered it can still go out."""
    auth = pack.active().auth
    r = auth.refresh if auth else None
    if not r:
        return
    token = profile_store.load(profile).get(auth.tokens[r.token])
    claims = jwt_claims(token) if token else None
    if not (claims and isinstance(claims.get("exp"), (int, float)) and claims["exp"] - time.time() < r.margin_seconds):
        return
    try:
        body = templating.render(r.body, me=profile)
    except ToolError:
        return  # nothing kept to renew it with, for example no refresh token
    print("%s %s token expired, refreshing first" % (profile, r.token))
    resp, _, _, _ = send_as(r.method, r.path, body, as_=profile, refresh=False)
    if not resp.ok:
        print("refresh answered %d; sign %s in again" % (resp.status, profile))


def send_as(method, path, body=None, headers=None, as_=None, token=None, refresh=True):
    """Sends one request, the only way one goes out. As a test user (as_), it renews an expiring token, picks the
    token for the route, runs the pack's hooks, sends, keeps what the answer and the request hand over, and forgets
    what a [[clear]] rule says is spent. With no test user it sends no token and keeps nothing, but the hooks still
    run, so a pack that signs every request also signs the spec and build fetches. Returns (response, token label,
    keys kept on the test user, headers sent)."""
    p = pack.active()
    method = method.upper()
    route = plain_route(path)
    if refresh and as_ and p.auth and p.auth.refresh and token in (None, p.auth.refresh.token):
        refresh_if_expiring(as_)
    bearer, label = token_for_request(as_, method, route, token)
    headers = dict(headers or {})
    if bearer and not has_header(headers, p.auth.header):
        headers[p.auth.header] = p.auth.prefix + bearer
    request = {"method": method, "url": url_for(path), "route": route, "headers": request_headers(headers, body),
               "body": body}
    run_hook("before_request", as_, request)
    resp = send(request["method"], request["url"], request["headers"], request["body"])
    kept = []
    if as_:
        kept = keep_from_answer(as_, resp) + keep_identity(as_, method, route, body, resp)
        apply_clear_rules(as_, method, route, body, resp)
    kept += run_hook("after_response", as_, request, resp) or []
    return resp, label, kept, request["headers"]
