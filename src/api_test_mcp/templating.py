"""The {{...}} values in a request: {{name.key}} is a value kept on a test user, {{self.key}} one kept on the test
user the call is sent as, and {{now}}, {{now+1h}}, {{now-5m}} are times (the model has no clock)."""

import datetime as dt
import json
import re

from mcp.server.mcpserver.exceptions import ToolError

from . import profile_store
from .constants import SECONDS_PER_UNIT, SELF

TEMPLATE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


def now_plus(spec=""):
    """The current time as an RFC 3339 instant, moved by a spec such as +1h or -5m."""
    moment = dt.datetime.now(dt.timezone.utc)
    m = re.fullmatch(r"([+-])(\d+)([smhd])", spec) if spec else None
    if m:
        seconds = int(m.group(2)) * SECONDS_PER_UNIT[m.group(3)]
        moment += dt.timedelta(seconds=seconds if m.group(1) == "+" else -seconds)
    return moment.replace(microsecond=0).isoformat()


def resolve(name, me=None):
    """The value of one {{...}} name: a time, or a value kept on a test user."""
    m = re.fullmatch(r"now([+-]\d+[smhd])?", name)
    if m:
        return now_plus(m.group(1) or "")
    user, _, key = name.partition(".")  # principal.email: the test user, then the key
    if user == SELF:
        if not me:
            raise ToolError("{{%s}} needs as_profile: it is a value of the test user the call is sent as" % name)
        user = me
    value = profile_store.load(user).get(key) if key else None
    if value is None:
        raise ToolError("no value for {{%s}}" % name)
    return str(value)


def render(value, me=None):
    """Fills the {{...}} templates in a string, or in every string of a list or dict."""
    if isinstance(value, str):
        return TEMPLATE.sub(lambda m: resolve(m.group(1), me), value)
    if isinstance(value, list):
        return [render(v, me) for v in value]
    if isinstance(value, dict):
        return {k: render(v, me) for k, v in value.items()}
    return value


def read_body(raw, me=None):
    """A body as given: text that is JSON is parsed, other text is sent as is (to test a 400). {{...}} are filled in."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            pass
    return render(raw, me)
