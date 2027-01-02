from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..db.models import AnyTool
from ..errors import Invalid
from ..i18n import t
from ..upstream import grpc as grpc_up
from ..upstream import rest as rest_up
from ..upstream.kinds import Effect, ServiceKind
from ..upstream.spec import Discovered
from .definitions import annotations_for, define, normalize, schema_from_params
from .effects import EffectPolicy
from .sync import tool_from

__all__ = ["NewTool", "ToolMaker"]


@dataclass(frozen=True)
class NewTool:
    name: str
    description: str
    effect: Effect
    mapping: Mapping[str, Any]


class ToolMaker:
    def __init__(self, service: str, model: Any) -> None:
        self._service = service
        self._model = model

    def every(self, found: Discovered) -> list[AnyTool]:
        match found.kind:
            case ServiceKind.MCP:
                return [
                    tool_from(normalize(self._service, raw), self._model) for raw in found.tools
                ]
            case ServiceKind.REST:
                return self._operations([o for o in found.operations if not o.unsupported])
            case _:
                return self._methods([m for m in found.methods if not m.unsupported])

    def chosen(self, found: Discovered, selected: Sequence[str]) -> list[AnyTool]:
        wanted = list(dict.fromkeys(selected))
        match found.kind:
            case ServiceKind.MCP:
                return self.every(found)
            case ServiceKind.REST:
                return self._operations(self._chosen_operations(found.operations, wanted))
            case _:
                return self._methods(self._chosen_methods(found.methods, wanted))

    def rest(self, new: NewTool) -> AnyTool:
        mapping = rest_up.validate(new.mapping)
        schema = schema_from_params(mapping["params"])
        return self._converted(new.name, new.description, schema, new.effect, mapping)

    def _operations(self, operations: Collection[rest_up.Operation]) -> list[AnyTool]:
        return [
            self.rest(NewTool(o.name, o.description, o.effect, o.mapping())) for o in operations
        ]

    def _methods(self, methods: Collection[grpc_up.Method]) -> list[AnyTool]:
        return [
            self._converted(m.name, f"gRPC {m.key}", m.input_schema, m.effect, m.mapping())
            for m in methods
        ]

    def _converted(
        self,
        name: str,
        description: str,
        schema: Mapping[str, Any],
        declared: Effect,
        mapping: dict[str, Any],
    ) -> AnyTool:
        effect = EffectPolicy.judge(declared, name)
        d = define(self._service, name, description, schema, annotations_for(effect))
        tool = tool_from(d, self._model)
        tool.mapping = mapping
        return tool

    @staticmethod
    def _chosen_operations(
        operations: Collection[rest_up.Operation], wanted: Sequence[str]
    ) -> list[rest_up.Operation]:
        by_key = {o.key: o for o in operations}
        missing = [k for k in wanted if k not in by_key]
        if missing:
            raise Invalid(t("rest.operationsMissing", missing=missing))
        bad = [k for k in wanted if by_key[k].unsupported]
        if bad:
            raise Invalid(t("rest.operationsUnsupported", bad=bad))
        if operations and not wanted:
            raise Invalid(t("rest.selectOperation"))
        return [by_key[k] for k in wanted]

    @staticmethod
    def _chosen_methods(
        methods: Collection[grpc_up.Method], wanted: Sequence[str]
    ) -> list[grpc_up.Method]:
        by_key = {m.key: m for m in methods}
        missing = [k for k in wanted if k not in by_key]
        if missing:
            raise Invalid(t("grpc.methodsMissing", missing=missing))
        bad = [k for k in wanted if by_key[k].unsupported]
        if bad:
            raise Invalid(t("grpc.methodsUnsupported", bad=bad))
        if not wanted:
            raise Invalid(t("grpc.selectMethod"))
        return [by_key[k] for k in wanted]
