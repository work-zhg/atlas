from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import grpc
from atlas_base import localize, localize_all
from atlas_netguard import AddressGuard, IPAddress, host_port
from google.protobuf import (  # noqa: F401
    any_pb2,
    descriptor_pb2,
    descriptor_pool,
    duration_pb2,
    empty_pb2,
    field_mask_pb2,
    json_format,
    message_factory,
    struct_pb2,
    timestamp_pb2,
    wrappers_pb2,
)
from google.protobuf.descriptor import Descriptor, FieldDescriptor
from grpc_reflection.v1alpha import reflection_pb2, reflection_pb2_grpc
from opentelemetry import trace
from opentelemetry.trace import SpanKind

from ..i18n import t
from . import (
    AuthHint,
    ConnectProblem,
    DiscoveryFailed,
    InvalidArguments,
    UpstreamUnavailable,
    describe_error,
    tool_result,
    trace_headers,
)
from .kinds import Effect, GrpcStream
from .spec import Discovered, ToolBinding, UpstreamAuth, UpstreamSpec

__all__ = [
    "TLS_MODES",
    "Channels",
    "GrpcConverter",
    "Method",
    "Pools",
    "call",
    "effect_of_method",
    "load_pool",
    "methods",
    "reflect",
    "services_in",
]

TLS_MODES = ("plaintext", "tls", "mtls")
_SYSTEM = ("grpc.reflection.", "grpc.health.")
_STREAM_LIMIT = 100
_MAX_DEPTH = 4

_SCALARS = {
    FieldDescriptor.TYPE_DOUBLE: "number",
    FieldDescriptor.TYPE_FLOAT: "number",
    FieldDescriptor.TYPE_INT32: "integer",
    FieldDescriptor.TYPE_SINT32: "integer",
    FieldDescriptor.TYPE_SFIXED32: "integer",
    FieldDescriptor.TYPE_UINT32: "integer",
    FieldDescriptor.TYPE_FIXED32: "integer",
    FieldDescriptor.TYPE_INT64: "integer",
    FieldDescriptor.TYPE_SINT64: "integer",
    FieldDescriptor.TYPE_SFIXED64: "integer",
    FieldDescriptor.TYPE_UINT64: "integer",
    FieldDescriptor.TYPE_FIXED64: "integer",
    FieldDescriptor.TYPE_BOOL: "boolean",
    FieldDescriptor.TYPE_STRING: "string",
    FieldDescriptor.TYPE_BYTES: "string",
}
_WELL_KNOWN: dict[str, dict[str, Any]] = {
    "google.protobuf.Timestamp": {"type": "string", "format": "date-time"},
    "google.protobuf.Duration": {"type": "string", "description": t("grpc.durationExample")},
    "google.protobuf.FieldMask": {"type": "string"},
    "google.protobuf.Struct": {"type": "object"},
    "google.protobuf.Value": {},
    "google.protobuf.ListValue": {"type": "array"},
    "google.protobuf.Empty": {"type": "object"},
    "google.protobuf.Any": {"type": "object"},
    "google.protobuf.StringValue": {"type": "string"},
    "google.protobuf.BytesValue": {"type": "string"},
    "google.protobuf.BoolValue": {"type": "boolean"},
    "google.protobuf.DoubleValue": {"type": "number"},
    "google.protobuf.FloatValue": {"type": "number"},
    "google.protobuf.Int32Value": {"type": "integer"},
    "google.protobuf.UInt32Value": {"type": "integer"},
    "google.protobuf.Int64Value": {"type": "integer"},
    "google.protobuf.UInt64Value": {"type": "integer"},
}


def effect_of_method(method: str) -> Effect:
    if re.match(r"^(Get|List|Search|Query|Find|Export|Watch|Describe|Check)", method):
        return "read"
    if re.match(r"^(Delete|Remove|Purge|Drop)", method):
        return "destructive"
    return "write"


def _snake(text: str) -> str:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", text)
    text = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower()
    return (text if text and text[0].isalpha() else f"rpc_{text}")[:64]


@dataclass
class Method:
    service: str
    method: str
    stream: GrpcStream
    request: str
    response: str
    name: str
    input_schema: dict[str, Any]
    unsupported: str | None = None

    @property
    def key(self) -> str:
        return f"{self.service}/{self.method}"

    @property
    def effect(self) -> Effect:
        return effect_of_method(self.method)

    def mapping(self) -> dict[str, Any]:
        return {
            "method": self.key,
            "stream": self.stream,
            "request": self.request,
            "response": self.response,
        }


class Channels:
    def __init__(self) -> None:
        self._rows: dict[tuple[str, str, str, str], grpc.aio.Channel] = {}

    def get(
        self,
        address: str,
        tls: str,
        *,
        cert: str | None,
        key: str | None,
        pinned: IPAddress | None = None,
    ) -> grpc.aio.Channel:
        ident = hashlib.sha256(f"{cert or ''}\n{key or ''}".encode()).hexdigest()
        slot = (address, str(pinned or ""), tls, ident)
        row = self._rows.get(slot)
        if row is not None:
            return row
        target, options = address, []
        if pinned is not None:
            host, port = host_port(address)
            port = port or 443
            target = f"ipv4:{pinned}:{port}" if pinned.version == 4 else f"ipv6:[{pinned}]:{port}"
            authority = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
            options = [("grpc.default_authority", authority)]
            if tls != "plaintext":
                options.append(("grpc.ssl_target_name_override", host))
        if tls == "plaintext":
            channel = grpc.aio.insecure_channel(target, options=options)
        elif tls == "mtls":
            creds = grpc.ssl_channel_credentials(
                private_key=(key or "").encode(), certificate_chain=(cert or "").encode()
            )
            channel = grpc.aio.secure_channel(target, creds, options=options)
        else:
            channel = grpc.aio.secure_channel(
                target, grpc.ssl_channel_credentials(), options=options
            )
        self._rows[slot] = channel
        return channel

    async def aclose(self) -> None:
        for channel in self._rows.values():
            await channel.close()
        self._rows.clear()


async def reflect(
    channel: grpc.aio.Channel,
    *,
    metadata: Sequence[tuple[str, str]],
    timeout_s: float,
    with_credential: bool = False,
) -> bytes:
    stub = reflection_pb2_grpc.ServerReflectionStub(channel)
    files: dict[str, descriptor_pb2.FileDescriptorProto] = {}
    try:
        call = stub.ServerReflectionInfo(metadata=list(metadata), timeout=timeout_s)

        async def ask(**kw: Any) -> reflection_pb2.ServerReflectionResponse:
            await call.write(reflection_pb2.ServerReflectionRequest(**kw))
            resp = await call.read()
            if resp is grpc.aio.EOF:
                raise DiscoveryFailed(t("grpc.reflectionEnded"), ConnectProblem.SERVICE_ERROR)
            if resp.HasField("error_response"):
                raise DiscoveryFailed(
                    t("grpc.reflectionError", error_message=resp.error_response.error_message),
                    ConnectProblem.SERVICE_ERROR,
                )
            return resp

        def keep(resp: reflection_pb2.ServerReflectionResponse) -> None:
            for raw in resp.file_descriptor_response.file_descriptor_proto:
                proto = descriptor_pb2.FileDescriptorProto.FromString(raw)
                files.setdefault(proto.name, proto)

        listed = await ask(list_services="")
        services = [s.name for s in listed.list_services_response.service]
        # 逐个：gRPC 反射一次只能问一个服务，都在同一条流上
        for name in services:
            if not name.startswith(_SYSTEM):
                keep(await ask(file_containing_symbol=name))
        pending = [d for f in list(files.values()) for d in f.dependency if d not in files]
        while pending:
            dep = pending.pop()
            if dep in files or _well_known(dep):
                continue
            keep(await ask(file_by_filename=dep))
            pending.extend(d for f in list(files.values()) for d in f.dependency if d not in files)
        await call.done_writing()
    except grpc.aio.AioRpcError as exc:
        if exc.code() == grpc.StatusCode.UNIMPLEMENTED:
            raise DiscoveryFailed(t("grpc.reflectionOff"), ConnectProblem.NO_REFLECTION) from exc
        problem = ConnectProblem.UNREACHABLE
        if exc.code() == grpc.StatusCode.UNAUTHENTICATED:
            problem = ConnectProblem.refused(with_credential=with_credential)
        raise DiscoveryFailed(
            t("grpc.reflectionFailed", name=exc.code().name, details=exc.details()),
            problem,
            AuthHint("metadata", key="authorization"),
        ) from exc
    if not files:
        raise DiscoveryFailed(t("grpc.noServices"), ConnectProblem.SERVICE_ERROR)
    return descriptor_pb2.FileDescriptorSet(file=list(files.values())).SerializeToString()


def _well_known(name: str) -> bool:
    try:
        descriptor_pool.Default().FindFileByName(name)
    except KeyError:
        return False
    return True


def load_pool(data: bytes) -> descriptor_pool.DescriptorPool:
    try:
        fds = descriptor_pb2.FileDescriptorSet.FromString(data)
    except Exception as exc:
        raise DiscoveryFailed(t("grpc.badDescriptor"), ConnectProblem.BAD_DESCRIPTOR) from exc
    files = {f.name: f for f in fds.file}
    pool = descriptor_pool.DescriptorPool()
    added: set[str] = set()

    def add(name: str, depth: int = 0) -> None:
        if name in added:
            return
        if depth > 50:
            raise DiscoveryFailed(t("grpc.circular"), ConnectProblem.BAD_DESCRIPTOR)
        proto = files.get(name)
        if proto is None:
            try:
                found = descriptor_pool.Default().FindFileByName(name)
            except KeyError as exc:
                raise DiscoveryFailed(
                    t("grpc.dependencyMissing", name=name), ConnectProblem.BAD_DESCRIPTOR
                ) from exc
            proto = descriptor_pb2.FileDescriptorProto()
            found.CopyToProto(proto)
        for dep in proto.dependency:
            add(dep, depth + 1)
        pool.Add(proto)
        added.add(name)

    for name in files:
        add(name)
    return pool


def methods(data: bytes) -> list[Method]:
    pool = load_pool(data)
    fds = descriptor_pb2.FileDescriptorSet.FromString(data)
    out: list[Method] = []
    taken: set[str] = set()
    for f in fds.file:
        for svc in f.service:
            full = f"{f.package}.{svc.name}" if f.package else svc.name
            if full.startswith(_SYSTEM):
                continue
            desc = pool.FindServiceByName(full)
            for m in desc.methods:
                stream: GrpcStream = (
                    "bidi"
                    if m.client_streaming and m.server_streaming
                    else "client"
                    if m.client_streaming
                    else "server"
                    if m.server_streaming
                    else "unary"
                )
                name = _snake(m.name)
                base, n = name, 2
                while name in taken:
                    name, n = f"{base[:60]}_{n}", n + 1
                taken.add(name)
                out.append(
                    Method(
                        service=full,
                        method=m.name,
                        stream=stream,
                        request=m.input_type.full_name,
                        response=m.output_type.full_name,
                        name=name,
                        input_schema=localize_all(message_schema(m.input_type)),
                        unsupported={
                            "client": t("grpc.clientStream"),
                            "bidi": t("grpc.bidiStream"),
                        }.get(stream),
                    )
                )
    return out


def services_in(data: bytes) -> list[str]:
    fds = descriptor_pb2.FileDescriptorSet.FromString(data)
    return [
        name
        for f in fds.file
        for s in f.service
        if not (name := f"{f.package}.{s.name}" if f.package else s.name).startswith(_SYSTEM)
    ]


def message_schema(desc: Descriptor, depth: int = 0) -> dict[str, Any]:
    if desc.full_name in _WELL_KNOWN:
        return dict(_WELL_KNOWN[desc.full_name])
    if depth >= _MAX_DEPTH:
        return {"type": "object"}
    props = {f.name: _field_schema(f, depth) for f in desc.fields}
    return {"type": "object", "properties": props}


def _field_schema(f: FieldDescriptor, depth: int) -> dict[str, Any]:
    if f.message_type is not None and f.message_type.GetOptions().map_entry:
        value = f.message_type.fields_by_name["value"]
        return {"type": "object", "additionalProperties": _single(value, depth + 1)}
    single = _single(f, depth + 1)
    if f.is_repeated:
        return {"type": "array", "items": single}
    return single


def _single(f: FieldDescriptor, depth: int) -> dict[str, Any]:
    if f.type == FieldDescriptor.TYPE_ENUM:
        return {"type": "string", "enum": [v.name for v in f.enum_type.values]}
    if f.type in (FieldDescriptor.TYPE_MESSAGE, FieldDescriptor.TYPE_GROUP):
        return message_schema(f.message_type, depth)
    schema: dict[str, Any] = {"type": _SCALARS.get(f.type, "string")}
    if f.type == FieldDescriptor.TYPE_BYTES:
        schema["description"] = "base64"
    return schema


_BROKEN = (
    grpc.ChannelConnectivity.TRANSIENT_FAILURE,
    grpc.ChannelConnectivity.SHUTDOWN,
)


class Pools:
    def __init__(self) -> None:
        self._rows: dict[str, descriptor_pool.DescriptorPool] = {}

    def get(self, data: bytes) -> descriptor_pool.DescriptorPool:
        digest = hashlib.sha256(data).hexdigest()
        pool = self._rows.get(digest)
        if pool is None:
            if len(self._rows) > 200:
                self._rows.clear()
            pool = self._rows[digest] = load_pool(data)
        return pool


async def _connected(channel: grpc.aio.Channel) -> None:
    state = channel.get_state(try_to_connect=True)
    while state is not grpc.ChannelConnectivity.READY:
        if state in _BROKEN:
            raise UpstreamUnavailable(t("grpc.notConnected"))
        await channel.wait_for_state_change(state)
        state = channel.get_state(try_to_connect=True)


async def call(
    channel: grpc.aio.Channel,
    pool: descriptor_pool.DescriptorPool,
    mapping: Mapping[str, Any],
    arguments: Mapping[str, Any],
    *,
    metadata: Sequence[tuple[str, str]],
    with_credential: bool = False,
) -> dict[str, Any]:
    request_cls = message_factory.GetMessageClass(pool.FindMessageTypeByName(mapping["request"]))
    response_cls = message_factory.GetMessageClass(pool.FindMessageTypeByName(mapping["response"]))
    try:
        request = json_format.ParseDict(dict(arguments), request_cls())
    except json_format.ParseError as exc:
        raise InvalidArguments(str(exc)) from exc
    md = [*metadata, *((k.lower(), v) for k, v in trace_headers().items())]
    path = f"/{mapping['method']}"
    await _connected(channel)
    try:
        if mapping.get("stream") == "server":
            stream = channel.unary_stream(
                path,
                request_serializer=request_cls.SerializeToString,
                response_deserializer=response_cls.FromString,
            )(request, metadata=md)
            messages: list[dict[str, Any]] = []
            truncated = False
            async for msg in stream:
                if len(messages) >= _STREAM_LIMIT:
                    truncated = True
                    stream.cancel()
                    break
                messages.append(json_format.MessageToDict(msg, preserving_proto_field_name=True))
            data: dict[str, Any] = {"messages": messages}
            text = json.dumps(messages, ensure_ascii=False)
            if truncated:
                text += localize(
                    t(
                        "result.streamCut",
                        count=_STREAM_LIMIT,
                    )
                )
            return tool_result(text, structured=data)
        response = await channel.unary_unary(
            path,
            request_serializer=request_cls.SerializeToString,
            response_deserializer=response_cls.FromString,
        )(request, metadata=md)
    except grpc.aio.AioRpcError as exc:
        if exc.code() == grpc.StatusCode.UNAVAILABLE:
            raise UpstreamUnavailable(f"gRPC UNAVAILABLE: {exc.details()}", sent=True) from exc
        if exc.code() == grpc.StatusCode.UNAUTHENTICATED and with_credential:
            raise UpstreamUnavailable(
                f"gRPC UNAUTHENTICATED: {exc.details()}", ConnectProblem.CREDENTIAL_REJECTED
            ) from exc
        return tool_result(f"gRPC {exc.code().name}: {exc.details() or ''}".strip(), is_error=True)
    except grpc.RpcError as exc:
        raise UpstreamUnavailable(describe_error(exc), sent=True) from exc
    data = json_format.MessageToDict(response, preserving_proto_field_name=True)
    return tool_result(json.dumps(data, ensure_ascii=False), structured=data)


_tracer = trace.get_tracer("atlas_mcpgateway")


class GrpcConverter:
    def __init__(self, *, guard: AddressGuard) -> None:
        self._guard = guard
        self.channels = Channels()
        self.pools = Pools()

    async def aclose(self) -> None:
        await self.channels.aclose()

    async def _channel(self, spec: UpstreamSpec) -> grpc.aio.Channel:
        cred = spec.credential
        mtls = cred.type == "mtls"
        address = str(spec.connection["address"])
        pinned = None
        if not spec.platform:
            host, port = host_port(address)
            pinned = await self._guard.pinned(host, port or 443)
        return self.channels.get(
            address,
            str(spec.connection.get("tls") or "plaintext"),
            cert=cred.get("cert") if mtls else None,
            key=cred.secret if mtls else None,
            pinned=pinned,
        )

    async def discover(
        self, spec: UpstreamSpec, auth: UpstreamAuth, *, timeout_s: float
    ) -> Discovered:
        data = spec.descriptor
        if data is None:
            data = await reflect(
                await self._channel(spec),
                metadata=auth.metadata,
                timeout_s=timeout_s,
                with_credential=spec.credential.given,
            )
        found = methods(data)
        services = services_in(data)
        return Discovered(
            "grpc",
            methods=found,
            descriptor=data,
            services=services,
            title=services[0].rpartition(".")[2] if services else "",
        )

    async def call(
        self,
        spec: UpstreamSpec,
        binding: ToolBinding,
        arguments: Mapping[str, Any],
        auth: UpstreamAuth,
        identity: Mapping[str, str],
    ) -> dict[str, Any]:
        if spec.descriptor is None:
            raise UpstreamUnavailable(t("grpc.notDescribed"))
        mapping = binding.mapping
        metadata = [*auth.metadata, *((k.lower(), v) for k, v in identity.items())]
        with _tracer.start_as_current_span(
            str(mapping.get("method")),
            kind=SpanKind.CLIENT,
            attributes={"rpc.system": "grpc", "rpc.method": str(mapping.get("method"))},
        ):
            return await call(
                await self._channel(spec),
                self.pools.get(spec.descriptor),
                mapping,
                arguments,
                metadata=metadata,
                with_credential=spec.credential.given,
            )
