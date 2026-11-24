"""Checks an answer against the API's own description (the pack's [contract] spec: OpenAPI 3.x or Swagger 2.0, JSON or
YAML) and prints a `shape:` line.

The spec is one of three things. A route under base_url is fetched like any request, with the pack's headers and
hooks. A full URL on another host, such as a docs site, is fetched with no credentials at all, since the pack's
headers belong to the API, not to the docs. A file in the pack is read from disk.

With a [contract] version probe, the description is saved per build in <state>/contract/ and the build is asked for
again at most every SPEC_RECHECK_SECONDS, so a deploy is picked up without fetching the whole description on every
call. Without one, the description is fetched again at that interval. A finding means "does not match the documented
shape": the API or its description can be the one that is wrong.
"""

import json
import os
import re
import time

from urllib.parse import urlparse

import jsonschema
import yaml

from . import client, pack
from .constants import SPEC_RECHECK_SECONDS

MAX_ISSUES = 10

_cache = {"version": None, "doc": None, "checked_at": 0.0}


def parse_spec(text):
    """A description's text as a dict: JSON, else YAML. None if it is neither or not a description."""
    try:
        doc = json.loads(text)
    except ValueError:
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError:
            return None
    return doc if isinstance(doc, dict) and ("openapi" in doc or "swagger" in doc) else None


def fetch_build():
    """The build the API reports through the pack's version probe, or None without one."""
    c = pack.active().contract
    if not c.version_path:
        return None
    resp, _, _, _ = client.send_as("GET", c.version_path)
    version = client.dig(resp.json, c.version_field) if resp.json is not None else None
    if not version:
        raise LookupError("%s answered %d with no %s" % (c.version_path, resp.status, c.version_field))
    return str(version)


def spec_source(p=None):
    """Where the pack's description comes from: "file" (in the pack), "docs" (a URL outside allowed_hosts, fetched
    with no credentials) or "api" (a route or URL on an allowed host, fetched like any request)."""
    p = p or pack.active()
    spec = p.contract.spec
    if not client.is_url(spec) and not spec.startswith("/"):
        return "file"
    if client.is_url(spec) and not p.host_allowed(urlparse(spec).hostname):
        return "docs"
    return "api"


def fetch_spec():
    p = pack.active()
    spec, source = p.contract.spec, spec_source(p)
    if source == "file":
        path = os.path.join(p.dir, spec)
        try:
            with open(path, encoding="utf-8") as f:
                doc = parse_spec(f.read())
        except OSError as e:
            raise LookupError("cannot read %s: %s" % (path, e))
        if doc is None:
            raise LookupError("%s is not an OpenAPI description" % path)
        return doc
    if source == "docs":
        resp = client.fetch_public(spec)
    else:
        resp, _, _, _ = client.send_as("GET", spec)
    doc = parse_spec(resp.text) if resp.status == 200 else None
    if doc is None:
        raise LookupError("%s answered %d%s" % (spec, resp.status, "" if resp.status != 200 else
                                                 " with no OpenAPI description"))
    return doc


def description():
    """The API description of what runs now, as (build or None, document)."""
    if _cache["doc"] is not None and time.time() - _cache["checked_at"] < SPEC_RECHECK_SECONDS:
        return _cache["version"], _cache["doc"]
    version = fetch_build()
    if version is None:
        _cache.update(doc=fetch_spec())
    elif version != _cache["version"] or _cache["doc"] is None:
        folder = os.path.join(pack.active().state_dir, "contract")
        path = os.path.join(folder, "openapi-%s.json" % re.sub(r"[^\w.-]", "_", version))
        try:
            with open(path) as f:
                doc = json.load(f)
        except (OSError, ValueError):
            doc = fetch_spec()
            os.makedirs(folder, mode=0o700, exist_ok=True)
            with open(path, "w") as f:
                json.dump(doc, f)
        _cache.update(doc=doc)
    _cache.update(version=version, checked_at=time.time())
    return _cache["version"], _cache["doc"]


def _operation(doc, method, route):
    """(template, operation) for a call, or (None, None). A literal segment wins over a {parameter}."""
    prefix = doc.get("basePath", "").rstrip("/") if "swagger" in doc else ""
    candidates = []
    for template, item in doc.get("paths", {}).items():
        op = item.get(method.lower()) if isinstance(item, dict) else None
        if op and re.fullmatch(re.sub(r"\\\{[^/]+?\\\}", "[^/]+", re.escape(prefix + template.rstrip("/"))), route):
            candidates.append((template.count("{"), template, op))
    if not candidates:
        return None, None
    _, template, op = min(candidates)
    return template, op


def _follow(doc, entry):
    """A response entry with its $ref to a shared response followed."""
    ref = entry.get("$ref", "") if isinstance(entry, dict) else ""
    if ref.startswith("#/"):
        for part in ref[2:].split("/"):
            doc = doc.get(part, {}) if isinstance(doc, dict) else {}
        return doc
    return entry


def _response_entry(doc, documented, status):
    """The documented answer for a status: the exact code, else its class (4XX), else `default`. None when the status
    is not documented."""
    for key in (str(status), "%dXX" % (status // 100), "%dxx" % (status // 100), "default"):
        if documented.get(key) is not None:
            return _follow(doc, documented[key])
    return None


def _body_schema(entry):
    """The JSON schema of a documented answer: OpenAPI 3 keeps it under content, Swagger 2.0 on the entry."""
    if not isinstance(entry, dict):
        return None
    content = entry.get("content") or {}
    for media, value in content.items():
        if "json" in media and isinstance(value, dict) and value.get("schema") is not None:
            return value["schema"]
    return entry.get("schema")


def _documents_errors(documented):
    """True if the operation documents any error answer (4xx, 5xx or default)."""
    return any(str(code)[:1] in ("4", "5") or code == "default" for code in documented)


def _json_schema(schema):
    """An OpenAPI 3.0 schema as JSON Schema: `nullable: true` becomes null among the allowed types and values."""
    if isinstance(schema, list):
        return [_json_schema(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: _json_schema(v) for k, v in schema.items() if k != "nullable"}
    if schema.get("nullable"):
        if "type" in out:
            out["type"] = [out["type"], "null"]
        if "enum" in out:
            out["enum"] = out["enum"] + [None]
    return out


def _validator(doc, schema):
    """A validator for a schema, with the description's shared schemas reachable through #/components or
    #/definitions. OpenAPI 3.1 schemas are JSON Schema 2020-12; 3.0 and Swagger 2.0 are close to draft 4."""
    modern = str(doc.get("openapi", "")).startswith("3.1")
    convert = (lambda s: s) if modern else _json_schema
    root = convert(schema)
    if isinstance(root, dict):
        root = dict(root)
        for shared in ("components", "definitions"):
            if doc.get(shared):
                root[shared] = convert(doc[shared])
    cls = jsonschema.Draft202012Validator if modern else jsonschema.Draft4Validator
    return cls(root)


def check(method, path, resp):
    """Prints one line saying whether the answer matches the documented shape, then any mismatches."""
    c = pack.active().contract
    if c is None:
        return
    route = client.plain_route(path)
    if client.is_url(route):
        return  # not under base_url, so not in this description
    try:
        version, doc = description()
    except LookupError as e:
        print("shape: not checked (%s)" % e)
        return
    build = " build %s" % version[:12] if version else ""
    template, op = _operation(doc, method, route)
    if op is None:
        print("shape: %s %s is not in the API description%s" % (method, route, " (%s)" % build.strip() if build else ""))
        return
    documented = op.get("responses", {})
    entry = _response_entry(doc, documented, resp.status)
    schema = _body_schema(entry)
    # An error answer the description gives no body for, on a route that documents no errors or with no schema for
    # this one, is checked against the pack's error envelope, and the line says so: it is not a check against the docs.
    against = ""
    if (resp.status >= 400 and schema is None and c.error_envelope is not None
            and (entry is not None or not _documents_errors(documented))):
        schema = c.error_envelope
        against = " against the shared error envelope: the API description %s" % (
            "gives no body for this error" if entry is not None else "documents no error answer for it")
    elif entry is None:
        print("shape: %d is not documented for %s %s (documented: %s)" % (
            resp.status, method, template, ", ".join(map(str, documented)) or "none"))
        return
    elif schema is None:
        print("shape: ok (documented without a body)" if not resp.text.strip()
              else "shape: documented without a body, but the answer has one")
        return
    if resp.json is None:
        print("shape: %s, but the answer is not JSON" % ("expected the error envelope" if against else "documented as JSON"))
        return
    issues = sorted(_validator(doc, schema).iter_errors(resp.json), key=lambda e: [str(p) for p in e.path])
    if not issues:
        print("shape: ok%s (%s %s %d%s)" % (against, method, template, resp.status, "," + build if build else ""))
        return
    print("shape: %d mismatch(es)%s (%s %s %d)" % (len(issues), against, method, template, resp.status))
    for e in issues[:MAX_ISSUES]:
        where = "".join("[%d]" % p if isinstance(p, int) else ".%s" % p for p in e.path) or "(top)"
        print("  %s: %s" % (where, e.message[:200]))
    if len(issues) > MAX_ISSUES:
        print("  … %d more" % (len(issues) - MAX_ISSUES))
