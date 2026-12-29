from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import httpx
import yaml
from atlas_base import joined, localize
from opentelemetry import trace
from opentelemetry.trace import SpanKind

from ..errors import Invalid
from ..i18n import t
from . import DiscoveryFailed, UpstreamUnavailable, describe_error, tool_result, trace_headers
from .kinds import Effect
from .spec import Discovered, ToolBinding, UpstreamAuth, UpstreamSpec

__all__ = [
    "METHODS",
    "PARAM_TYPES",
    "TOOL_NAME_PATTERN",
    "Operation",
    "RestConverter",
    "call",
    "check_name",
    "effect_of_method",
    "fetch_spec",
    "load_spec",
    "parse",
    "validate",
]

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
TOOL_NAME_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"
PARAM_TYPES = ("string", "integer", "number", "boolean", "array", "object")
_LOCATIONS = ("path", "query", "header", "body")
_DEFAULT_LIMIT_KB = 32
_MAX_LIMIT_KB = 1024
_TOOL_NAME = re.compile(TOOL_NAME_PATTERN)
_PARAM_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")


def effect_of_method(method: str) -> Effect:
    return "read" if method == "GET" else "destructive" if method == "DELETE" else "write"


@dataclass
class Operation:
    method: str
    path: str
    name: str
    description: str
    params: list[dict[str, Any]] = field(default_factory=list)
    unsupported: str | None = None

    @property
    def key(self) -> str:
        return f"{self.method} {self.path}"

    @property
    def effect(self) -> Effect:
        return effect_of_method(self.method)

    def mapping(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "path": self.path,
            "params": self.params,
            "pick": "",
            "limit_kb": _DEFAULT_LIMIT_KB,
        }


async def fetch_spec(
    http: httpx.AsyncClient,
    url: str,
    *,
    headers: Mapping[str, str],
    query: Mapping[str, str],
    timeout_s: float = 15.0,
) -> dict[str, Any]:
    try:
        r = await http.get(url, headers=dict(headers), params=dict(query), timeout=timeout_s)
    except httpx.HTTPError as exc:
        raise DiscoveryFailed(t("rest.definitionFailed", exc=describe_error(exc))) from exc
    if r.status_code >= 400:
        raise DiscoveryFailed(t("rest.definitionStatus", status=r.status_code))
    return load_spec(r.text)


def load_spec(text: str) -> dict[str, Any]:
    try:
        doc = json.loads(text)
    except ValueError:
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise DiscoveryFailed(t("rest.unreadable")) from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("paths"), dict):
        raise DiscoveryFailed(t("rest.notOpenApi"))
    return doc


def parse(doc: Mapping[str, Any]) -> list[Operation]:
    swagger2 = str(doc.get("swagger") or "").startswith("2")
    ops: list[Operation] = []
    taken: set[str] = set()
    for path, item in doc["paths"].items():
        if not isinstance(item, dict):
            continue
        common = _deref(doc, item).get("parameters") or []
        for method in METHODS:
            raw = item.get(method.lower())
            if isinstance(raw, dict):
                op = _operation(doc, str(path), method, raw, common, swagger2=swagger2)
                op.name = _unique(op.name, taken)
                ops.append(op)
    return ops


def _deref(doc: Mapping[str, Any], obj: Any, depth: int = 0) -> Any:
    while isinstance(obj, dict) and isinstance(obj.get("$ref"), str) and depth < 10:
        ref = obj["$ref"]
        if not ref.startswith("#/"):
            return {}
        node: Any = doc
        for part in ref[2:].split("/"):
            node = (
                node.get(part.replace("~1", "/").replace("~0", "~"))
                if isinstance(node, dict)
                else None
            )
        obj, depth = node or {}, depth + 1
    return obj


def _type(schema: Mapping[str, Any]) -> str:
    t = schema.get("type")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), "string")
    if t in PARAM_TYPES:
        return str(t)
    if "properties" in schema:
        return "object"
    return "string"


def _snake(text: str) -> str:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", text)
    text = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower()
    text = re.sub(r"_+", "_", text)
    if not text or not text[0].isalpha():
        text = f"op_{text}".rstrip("_")
    return text[:64]


def _unique(name: str, taken: set[str]) -> str:
    base, n = name, 2
    while name in taken:
        suffix = f"_{n}"
        name, n = base[: 64 - len(suffix)] + suffix, n + 1
    taken.add(name)
    return name


def _operation(
    doc: Mapping[str, Any],
    path: str,
    method: str,
    raw: Mapping[str, Any],
    common: Sequence[Any],
    *,
    swagger2: bool,
) -> Operation:
    op_id = raw.get("operationId")
    name = _snake(str(op_id)) if op_id else _snake(f"{method.lower()}_{path}")
    summary = str(raw.get("summary") or "").strip()
    detail = str(raw.get("description") or "").strip()
    description = "\n".join(x for x in (summary, detail) if x)[:2000]
    params: list[dict[str, Any]] = []
    problems: list[str] = []
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for p in [
        *(_deref(doc, x) for x in common),
        *(_deref(doc, x) for x in raw.get("parameters") or []),
    ]:
        if not isinstance(p, dict) or not p.get("name"):
            continue
        loc = p.get("in")
        if loc in ("path", "query", "header"):
            schema = p if swagger2 else _deref(doc, p.get("schema") or {})
            seen[(str(p["name"]), str(loc))] = {
                "name": str(p["name"]),
                "in": loc,
                "type": _type(schema),
                "required": bool(p.get("required")) or loc == "path",
                "description": str(p.get("description") or "")[:500],
            }
        elif loc == "body":
            _body_params(doc, _deref(doc, p.get("schema") or {}), seen)
        elif loc == "formData":
            problems.append(t("rest.formParams"))
        elif loc == "cookie":
            problems.append(t("rest.cookieParams"))
    if not swagger2 and raw.get("requestBody"):
        body = _deref(doc, raw["requestBody"])
        content = body.get("content") or {}
        json_type = next(
            (c for c in content if c == "application/json" or c.endswith("+json")), None
        )
        if json_type is not None:
            _body_params(doc, _deref(doc, content[json_type].get("schema") or {}), seen)
        elif content:
            problems.append(t("rest.bodyKind", kind=next(iter(content))))
    response_types = _response_types(doc, raw, swagger2=swagger2)
    if response_types and not any(_textual(t) for t in response_types):
        problems.append(t("rest.responseKind", kind=response_types[0]))
    names: set[str] = set()
    for (pname, loc), p in seen.items():
        tool_name = pname if pname not in names else f"{loc}_{pname}"
        names.add(tool_name)
        whole = p.pop("whole", False)
        params.append({**p, "name": tool_name, "field": "$" if whole else pname, "fixed": ""})
    return Operation(
        method=method,
        path=path,
        name=name,
        description=description,
        params=params,
        unsupported=joined(problems) or None,
    )


def _body_params(
    doc: Mapping[str, Any], schema: Mapping[str, Any], seen: dict[tuple[str, str], dict[str, Any]]
) -> None:
    props = schema.get("properties")
    if isinstance(props, dict) and props:
        required = set(schema.get("required") or [])
        for pname, prop in props.items():
            prop = _deref(doc, prop)
            seen[(str(pname), "body")] = {
                "name": str(pname),
                "in": "body",
                "type": _type(prop),
                "required": pname in required,
                "description": str(prop.get("description") or "")[:500],
            }
    elif schema:
        seen[("body", "body")] = {
            "name": "body",
            "in": "body",
            "type": _type(schema),
            "required": True,
            "description": localize(t("rest.body")),
            "whole": True,
        }


def _response_types(doc: Mapping[str, Any], raw: Mapping[str, Any], *, swagger2: bool) -> list[str]:
    out: list[str] = []
    if swagger2:
        return [str(t) for t in raw.get("produces") or doc.get("produces") or []]
    for code, resp in (raw.get("responses") or {}).items():
        if str(code).startswith("2"):
            out.extend(str(c) for c in (_deref(doc, resp).get("content") or {}))
    return out


def _textual(content_type: str) -> bool:
    ct = content_type.lower()
    return "json" in ct or ct.startswith("text/") or ct == "*/*"


def validate(mapping: Mapping[str, Any]) -> dict[str, Any]:
    method = str(mapping.get("method") or "").upper()
    if method not in METHODS:
        raise Invalid(t("rest.badMethod", methods=list(METHODS)))
    path = str(mapping.get("path") or "").strip()
    if not path.startswith("/"):
        raise Invalid(t("rest.badPath"))
    params: list[dict[str, Any]] = []
    names: set[str] = set()
    for raw in mapping.get("params") or []:
        name = str(raw.get("name") or "").strip()
        if not _PARAM_NAME.match(name):
            raise Invalid(t("rest.badParamName", name=repr(name)))
        if name in names:
            raise Invalid(t("rest.paramRepeated", name=name))
        names.add(name)
        loc = str(raw.get("in") or "")
        if loc not in _LOCATIONS:
            raise Invalid(t("rest.badParamPlace", name=name, locations=list(_LOCATIONS)))
        ptype = str(raw.get("type") or "string")
        if ptype not in PARAM_TYPES:
            raise Invalid(t("rest.badParamType", name=name, param_types=list(PARAM_TYPES)))
        params.append(
            {
                "name": name,
                "in": loc,
                "type": ptype,
                "required": bool(raw.get("required")) or loc == "path",
                "fixed": str(raw.get("fixed") or "").strip(),
                "description": str(raw.get("description") or "").strip()[:500],
                "field": str(raw.get("field") or name).strip() or name,
            }
        )
    holes = re.findall(r"\{([^}]+)\}", path)
    path_fields = [p["field"] for p in params if p["in"] == "path"]
    missing = [h for h in holes if h not in path_fields]
    if missing:
        raise Invalid(t("rest.pathParamMissing", name=f"{{{missing[0]}}}"))
    extra = [f for f in path_fields if f not in holes]
    if extra:
        raise Invalid(t("rest.pathParamUnused", extra=extra[0]))
    limit = int(mapping.get("limit_kb") or _DEFAULT_LIMIT_KB)
    if not 1 <= limit <= _MAX_LIMIT_KB:
        raise Invalid(t("rest.badLimit", max_limit_kb=_MAX_LIMIT_KB))
    pick = str(mapping.get("pick") or "").strip()
    if pick and not re.match(r"^\$(\.[A-Za-z0-9_-]+|\[\d+\])*$", pick):
        raise Invalid(t("rest.badPick"))
    return {"method": method, "path": path, "params": params, "pick": pick, "limit_kb": limit}


def check_name(name: str) -> None:
    if not _TOOL_NAME.match(name):
        raise Invalid(t("rest.badToolName"))


def _pick(data: Any, expr: str) -> Any:
    if not expr or expr == "$":
        return data
    node = data
    for name, index in re.findall(r"\.([A-Za-z0-9_-]+)|\[(\d+)\]", expr):
        if name and isinstance(node, dict) and name in node:
            node = node[name]
        elif index and isinstance(node, list) and int(index) < len(node):
            node = node[int(index)]
        else:
            return data
    return node


def _limit(text: str, limit_kb: int) -> str:
    cap = limit_kb * 1024
    if len(text) <= cap:
        return text
    return text[:cap] + localize(t("result.cut", limit_kb=limit_kb))


async def call(
    http: httpx.AsyncClient,
    base_url: str,
    mapping: Mapping[str, Any],
    arguments: Mapping[str, Any],
    *,
    headers: Mapping[str, str],
    query: Mapping[str, str],
) -> dict[str, Any]:
    path_values: dict[str, str] = {}
    q: dict[str, Any] = {}
    h: dict[str, str] = {}
    body: Any = None
    for p in mapping.get("params") or []:
        value = p.get("fixed") or arguments.get(p["name"])
        if value is None or value == "":
            continue
        target = p.get("field") or p["name"]
        match p["in"]:
            case "path":
                path_values[target] = str(value)
            case "query":
                q[target] = value
            case "header":
                h[target] = str(value)
            case "body":
                if target == "$":
                    body = value
                else:
                    body = body if isinstance(body, dict) else {}
                    body[target] = value
    url_path = re.sub(
        r"\{([^}]+)\}", lambda m: quote(path_values.get(m.group(1), ""), safe=""), mapping["path"]
    )
    url = base_url.rstrip("/") + url_path
    try:
        r = await http.request(
            mapping["method"],
            url,
            params={**q, **query},
            headers={**h, **headers, **trace_headers()},
            json=body,
        )
    except httpx.HTTPError as exc:
        raise UpstreamUnavailable(describe_error(exc)) from exc
    limit_kb = int(mapping.get("limit_kb") or _DEFAULT_LIMIT_KB)
    content_type = r.headers.get("content-type", "").lower()
    if r.status_code >= 300:
        excerpt = r.text[:2000]
        return tool_result(f"HTTP {r.status_code}\n{excerpt}".strip(), is_error=True)
    if "json" in content_type:
        try:
            data = _pick(r.json(), str(mapping.get("pick") or ""))
        except ValueError:
            return tool_result(_limit(r.text, limit_kb))
        text = _limit(json.dumps(data, ensure_ascii=False), limit_kb)
        return tool_result(text, structured=data if isinstance(data, dict) else None)
    return tool_result(_limit(r.text, limit_kb))


_tracer = trace.get_tracer("atlas_mcpgateway")


class RestConverter:
    def __init__(self, http: httpx.AsyncClient, *, platform: httpx.AsyncClient) -> None:
        self._http = http
        self._platform = platform

    def _client(self, spec: UpstreamSpec) -> httpx.AsyncClient:
        return self._platform if spec.platform else self._http

    async def discover(
        self, spec: UpstreamSpec, auth: UpstreamAuth, *, timeout_s: float
    ) -> Discovered:
        url = spec.connection.get("spec_url")
        if not url:
            return Discovered("rest")
        doc = await fetch_spec(
            self._client(spec),
            str(url),
            headers=auth.headers,
            query=auth.query,
            timeout_s=timeout_s,
        )
        return Discovered("rest", operations=parse(doc))

    async def call(
        self,
        spec: UpstreamSpec,
        binding: ToolBinding,
        arguments: Mapping[str, Any],
        auth: UpstreamAuth,
        identity: Mapping[str, str],
    ) -> dict[str, Any]:
        mapping = binding.mapping
        with _tracer.start_as_current_span(
            f"{mapping.get('method')} {mapping.get('path')}",
            kind=SpanKind.CLIENT,
            attributes={
                "http.request.method": str(mapping.get("method")),
                "url.template": str(mapping.get("path")),
            },
        ):
            return await call(
                self._client(spec),
                spec.connection["base_url"],
                mapping,
                arguments,
                headers={**auth.headers, **identity},
                query=auth.query,
            )
