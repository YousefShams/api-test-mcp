"""The fixed names and limits the engine shares. Nothing here is about a particular API: that is the pack's job."""

from enum import StrEnum


class ToolName(StrEnum):
    """The tools, by the name the model calls them."""
    CALL_API = "call_api"
    SHOW_REPORT = "show_report"


class Header(StrEnum):
    """The headers the engine sets or reads."""
    ACCEPT = "Accept"
    AUTHORIZATION = "Authorization"
    CONTENT_TYPE = "Content-Type"
    LOCATION = "Location"
    RETRY_AFTER = "Retry-After"


JSON_TYPE = "application/json"
DEFAULT_USER_AGENT = "api-test-mcp/3"
DEFAULT_TOKEN_PREFIX = "Bearer "
TOKEN_NONE = "none"  # call_api's `token` argument can say: send no token at all
SELF = "self"  # {{self.key}}: a value kept on the test user the call is sent as

MAX_REPLY_CHARS = 40000  # a longer reply is cut, so one call cannot flood the model's context
REQUEST_TIMEOUT_SECONDS = 30
SPEC_RECHECK_SECONDS = 300  # how often the API description (or the build that names it) is asked for again
SECONDS_PER_UNIT = {"s": 1, "m": 60, "h": 3600, "d": 86400}

# Header names whose values never appear in call_api's output: credentials. The pack's own headers that take a
# value from ${ENV} are left out too, whatever their name.
SECRET_HEADER_WORDS = ("authorization", "cookie", "api-key", "apikey", "api_key", "subscription-key", "token",
                       "secret", "signature", "password")
