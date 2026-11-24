"""Test users (profiles) and the values kept for them, on disk outside any repository.

A test user is one person: `principal`, `supporter`, `admin`... It holds the identifiers used to sign in and
whatever the pack's [capture] rules keep from answers (tokens, ids). One JSON file each, in the pack's state folder.
"""

import json
import os
import re

from mcp.server.mcpserver.exceptions import ToolError

from . import pack


def path_of(name):
    """The file that holds a test user, after checking the name is only lowercase letters, digits, _ and -. The name
    becomes a file name, and on a disk that ignores case Principal and principal would be the same file."""
    if not re.fullmatch(r"[a-z0-9_-]+", name or ""):
        raise ToolError("test user names are lowercase letters, digits, _ and -: %r" % name)
    return os.path.join(pack.active().state_dir, name + ".json")


def load(name):
    """The values kept for a test user, or {} if there are none."""
    try:
        with open(path_of(name)) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save(name, data):
    """Writes a test user's values to disk, readable only by you."""
    os.makedirs(pack.active().state_dir, mode=0o700, exist_ok=True)
    path = path_of(name)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2, sort_keys=True)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
