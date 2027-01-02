from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from atlas_agent.telemetry import semconv as sc
from atlas_agent.telemetry.model_observer import ModelSpanObserver
from atlas_agent.telemetry.run_trace import RunTrace
from atlas_engine.contracts.events import EventFactory, EventType, TraceEvent
from atlas_engine.contracts.spec import AgentSpec, CliSpec, ModelSpec

RUN_ID = UUID("77777777-7777-7777-7777-777777777777")
THREAD_ID = UUID("88888888-8888-8888-8888-888888888888")
_T0 = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def spans():
    from atlas_agent.telemetry import make_id_generator
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    provider = TracerProvider(id_generator=make_id_generator())
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider, exporter


@pytest.fixture
def traced(spans, monkeypatch):
    provider, exporter = spans
    import atlas_agent.telemetry as telemetry
    import atlas_agent.telemetry.run_trace as run_trace_mod

    monkeypatch.setattr(telemetry, "tracer", lambda: provider.get_tracer("test"))
    monkeypatch.setattr(run_trace_mod, "tracer", lambda: provider.get_tracer("test"), raising=False)
    return exporter


def make_spec(kind: str = "native") -> AgentSpec:
    return AgentSpec(
        slug="analyst",
        name="分析师",
        system_prompt="",
        model=ModelSpec(model="claude-sonnet-5"),
        kind=kind,  # type: ignore[arg-type]
        cli=CliSpec(cli_type="claude-code") if kind == "cli" else None,
    )


class _Prepared:
    def __init__(self, spec: AgentSpec) -> None:
        self.spec = spec
        self.thread_id = THREAD_ID


def events_of(*pairs: tuple[EventType, dict], depth: int = 0) -> list[TraceEvent]:
    factory = EventFactory(RUN_ID, lambda: _T0)
    out: list[TraceEvent] = []
    for i, (kind, data) in enumerate(pairs):
        event = factory.make(kind, data, depth)
        out.append(event.model_copy(update={"ts": _T0 + timedelta(seconds=i)}))
    return out


def by_name(exporter) -> dict[str, object]:
    return {s.name: s for s in exporter.get_finished_spans()}


def test_disabled_setup_installs_nothing() -> None:
    from atlas_agent.settings import Settings
    from atlas_agent.telemetry import setup_telemetry, shutdown_telemetry

    settings = Settings(database_url="x", redis_url="x")
    assert settings.otel_enabled is False

    setup_telemetry(settings)
    import atlas_agent.telemetry as telemetry

    assert telemetry._provider is None
    shutdown_telemetry()


def test_run_trace_survives_a_broken_event(traced) -> None:
    rt = RunTrace.start(_Prepared(make_spec()), run_id=str(RUN_ID))
    bogus = events_of((EventType.TOOL_STARTED, {"call_id": "c1", "name": "x"}))[0]
    bogus = bogus.model_copy(update={"ts": "不是时间"})
    rt.observe(bogus)
    rt.close()
    assert "invoke_agent analyst" in by_name(traced)


def test_run_is_the_root_with_genai_attributes(traced) -> None:
    with RunTrace.start(_Prepared(make_spec()), run_id=str(RUN_ID)) as rt:
        rt.observe(events_of((EventType.RUN_STARTED, {}))[0])

    root = by_name(traced)["invoke_agent analyst"]
    attrs = root.attributes
    assert attrs[sc.OPERATION_NAME] == sc.OP_INVOKE_AGENT
    assert attrs[sc.CONVERSATION_ID] == str(THREAD_ID)
    assert attrs[sc.RUN_ID] == str(RUN_ID)
    assert attrs[sc.AGENT_KIND] == "native"


def test_spans_started_inside_the_run_nest_under_it(traced) -> None:
    import atlas_agent.telemetry as telemetry

    with RunTrace.start(_Prepared(make_spec()), run_id=str(RUN_ID)):  # noqa: SIM117
        with telemetry.tracer().start_as_current_span("chat deepseek-chat"):
            pass

    spans = by_name(traced)
    assert spans["chat deepseek-chat"].parent is not None, "chat span 成了孤儿"
    assert (
        spans["chat deepseek-chat"].parent.span_id == spans["invoke_agent analyst"].context.span_id
    )


def test_tool_calls_become_child_spans(traced) -> None:
    with RunTrace.start(_Prepared(make_spec()), run_id=str(RUN_ID)) as rt:
        for e in events_of(
            (EventType.TOOL_STARTED, {"call_id": "c1", "name": "read_file"}),
            (EventType.TOOL_COMPLETED, {"call_id": "c1", "status": "success"}),
        ):
            rt.observe(e)

    tool = by_name(traced)["execute_tool read_file"]
    assert tool.attributes[sc.OPERATION_NAME] == sc.OP_EXECUTE_TOOL
    assert tool.attributes[sc.TOOL_NAME] == "read_file"
    root = by_name(traced)["invoke_agent analyst"]
    assert tool.parent.span_id == root.context.span_id
    assert tool.end_time - tool.start_time == 1_000_000_000


def test_duplicate_tool_started_makes_one_span(traced) -> None:
    with RunTrace.start(_Prepared(make_spec("cli")), run_id=str(RUN_ID)) as rt:
        for e in events_of(
            (EventType.TOOL_STARTED, {"call_id": "c1", "name": "Write"}),
            (EventType.TOOL_STARTED, {"call_id": "c1", "name": "Write /workspace/a.md"}),
            (EventType.TOOL_COMPLETED, {"call_id": "c1", "status": "success"}),
        ):
            rt.observe(e)

    tools = [s for s in traced.get_finished_spans() if s.name.startswith("execute_tool")]
    assert len(tools) == 1, [s.name for s in tools]


def test_unfinished_tool_is_closed_as_error(traced) -> None:
    from opentelemetry.trace import StatusCode

    with RunTrace.start(_Prepared(make_spec()), run_id=str(RUN_ID)) as rt:
        for e in events_of(
            (EventType.TOOL_STARTED, {"call_id": "c1", "name": "bash"}),
            (EventType.RUN_FAILED, {"error_kind": "model_unavailable", "message": "网关挂了"}),
        ):
            rt.observe(e)

    spans = by_name(traced)
    assert spans["execute_tool bash"].status.status_code is StatusCode.ERROR
    root = spans["invoke_agent analyst"]
    assert root.status.status_code is StatusCode.ERROR
    assert root.attributes["error.type"] == "model_unavailable"


def test_subagent_delegation_is_a_child_span(traced) -> None:
    with RunTrace.start(_Prepared(make_spec()), run_id=str(RUN_ID)) as rt:
        for e in events_of(
            (EventType.SUBAGENT_STARTED, {"subagent_run_id": "s1", "name": "coder", "task": "写"}),
            (EventType.SUBAGENT_FINISHED, {"subagent_run_id": "s1", "status": "success"}),
        ):
            rt.observe(e)

    span = by_name(traced)["invoke_agent coder"]
    assert span.attributes[sc.SUBAGENT_NAME] == "coder"


def test_subagent_internal_steps_stay_out_of_the_parent_trace(traced) -> None:
    with RunTrace.start(_Prepared(make_spec()), run_id=str(RUN_ID)) as rt:
        for e in events_of((EventType.TOOL_STARTED, {"call_id": "inner", "name": "grep"}), depth=1):
            rt.observe(e)

    assert not [s for s in traced.get_finished_spans() if s.name.startswith("execute_tool")]


def test_usage_lands_on_the_root_with_cache_split_out(traced) -> None:
    with RunTrace.start(_Prepared(make_spec()), run_id=str(RUN_ID)) as rt:
        rt.observe(
            events_of(
                (
                    EventType.USAGE_UPDATED,
                    {
                        "input_tokens": 100,
                        "output_tokens": 20,
                        "cache_read": 900,
                        "cache_creation": 50,
                        "thinking_tokens": 7,
                    },
                )
            )[0]
        )

    attrs = by_name(traced)["invoke_agent analyst"].attributes
    assert attrs[sc.ATLAS_USAGE_INPUT] == 100
    assert attrs[sc.ATLAS_USAGE_OUTPUT] == 20
    assert attrs[sc.ATLAS_USAGE_CACHE_READ] == 900
    assert attrs[sc.ATLAS_USAGE_CACHE_CREATION] == 50
    assert attrs[sc.ATLAS_USAGE_REASONING] == 7
    assert not any(k.startswith("gen_ai.usage.") for k in attrs)


async def test_requesting_an_approval_is_recorded_as_a_span(traced, monkeypatch) -> None:
    import atlas_agent.approval.service as approval_mod
    from atlas_agent.approval import RunApprovalGate

    provider_tracer = traced
    import atlas_agent.telemetry as telemetry

    monkeypatch.setattr(approval_mod, "_tracer", telemetry.tracer, raising=False)

    class _Session:
        def add(self, _row: object) -> None: ...
        async def flush(self) -> None: ...
        async def execute(self, *_a: object, **_k: object) -> None: ...
        async def commit(self) -> None: ...

    class _Maker:
        def __call__(self) -> _Maker:
            return self

        async def __aenter__(self) -> _Session:
            return _Session()

        async def __aexit__(self, *_exc: object) -> None: ...

    class _Approvals:
        def __init__(self, _session: object) -> None: ...
        async def get(self, _aid: object) -> None:
            return None

        async def create(self, **_kw: object) -> None: ...

    monkeypatch.setattr(approval_mod, "ApprovalRepository", _Approvals)

    gate = RunApprovalGate(_Maker(), RUN_ID)
    state = await gate.check(approval_id=str(THREAD_ID), tool_name="Write /workspace/a.md", args={})

    assert state == "pending"
    span = by_name(provider_tracer)["approval_requested"]
    assert span.attributes[sc.TOOL_NAME] == "Write /workspace/a.md"
    assert span.attributes[sc.RUN_ID] == str(RUN_ID)


ROOT_THREAD = UUID("99999999-9999-9999-9999-999999999999")
USER = UUID("11111111-2222-3333-4444-555555555555")


class _Thread:
    def __init__(self, *, parent: UUID | None = None) -> None:
        self.thread_uuid = THREAD_ID
        self.created_by_uuid = USER
        self.stream_thread_id = parent or THREAD_ID


class _Run:
    def __init__(
        self,
        spec: AgentSpec,
        *,
        parent_thread: UUID | None = None,
        text: str = "在工作区写一个 hello.py",
        resume: bool = False,
        base_depth: int = 0,
    ) -> None:
        self.spec = spec
        self.thread = _Thread(parent=parent_thread)
        self.thread_id = THREAD_ID
        self.input_content = text
        self.resume = resume
        self.base_depth = base_depth


@pytest.fixture
def capture(monkeypatch):
    def set_level(level: str) -> None:
        import atlas_agent.telemetry.content as content_mod

        monkeypatch.setattr(content_mod, "level", lambda: level)

    set_level("off")
    return set_level


def test_trace_id_is_the_run_id_and_segments_share_it(traced) -> None:
    with RunTrace.start(_Run(make_spec()), run_id=str(RUN_ID)):
        pass
    with RunTrace.start(_Run(make_spec(), resume=True), run_id=str(RUN_ID)):
        pass
    roots = traced.get_finished_spans()
    assert len(roots) == 2
    assert {s.context.trace_id for s in roots} == {RUN_ID.int}
    assert all(s.parent is None for s in roots)
    assert [s.attributes[sc.RESUMED] for s in roots] == [False, True]


def test_the_root_carries_the_tenant(traced) -> None:
    from atlas_tenancy import TenantScope

    tenant = UUID("00000000-0000-0000-0000-0000000000c1")
    with TenantScope.enter(tenant), RunTrace.start(_Run(make_spec()), run_id=str(RUN_ID)):
        pass
    attrs = traced.get_finished_spans()[0].attributes
    assert attrs[sc.TENANT_ID] == str(tenant)
    assert attrs[f"{sc.LF_TRACE_METADATA}tenant_id"] == str(tenant)


def test_session_is_the_root_thread_and_user_is_the_owner(traced) -> None:
    parent_run = "12121212-1212-1212-1212-121212121212"
    with RunTrace.start(
        _Run(make_spec("cli"), parent_thread=ROOT_THREAD, base_depth=1),
        run_id=str(RUN_ID),
        parent_run_id=parent_run,
    ):
        pass
    attrs = traced.get_finished_spans()[0].attributes
    assert attrs[sc.LF_SESSION_ID] == str(ROOT_THREAD)
    assert attrs[sc.CONVERSATION_ID] == str(ROOT_THREAD)
    assert attrs[sc.THREAD_ID] == str(THREAD_ID)
    assert attrs[sc.LF_USER_ID] == str(USER)
    assert attrs[sc.PARENT_RUN_ID] == parent_run
    assert attrs[f"{sc.LF_TRACE_METADATA}parent_run_id"] == parent_run
    assert attrs[sc.LF_TRACE_NAME] == "analyst"
    assert list(attrs[sc.LF_TRACE_TAGS]) == ["cli", "analyst"]
    assert attrs[sc.LF_OBSERVATION_TYPE] == sc.OBS_AGENT


def test_child_run_keeps_its_own_steps(traced) -> None:
    run = _Run(make_spec("cli"), parent_thread=ROOT_THREAD, base_depth=1)
    with RunTrace.start(run, run_id=str(RUN_ID)) as rt:
        for e in events_of(
            (EventType.TOOL_STARTED, {"call_id": "c1", "name": "Write"}),
            (EventType.TOOL_COMPLETED, {"call_id": "c1", "status": "success"}),
            depth=1,
        ):
            rt.observe(e)
        for e in events_of((EventType.TOOL_STARTED, {"call_id": "c2", "name": "x"}), depth=2):
            rt.observe(e)
    names = set(by_name(traced))
    assert "execute_tool Write" in names
    assert "execute_tool x" not in names


def test_acp_turn_usage_becomes_one_synthetic_generation(traced) -> None:
    with RunTrace.start(_Run(make_spec("cli")), run_id=str(RUN_ID)) as rt:
        rt.observe(
            events_of(
                (
                    EventType.USAGE_UPDATED,
                    {
                        "input_tokens": 19659,
                        "output_tokens": 278,
                        "cache_read": 57856,
                        "model": "deepseek-chat",
                    },
                )
            )[0]
        )
    spans = by_name(traced)
    gen = spans["chat deepseek-chat"]
    assert gen.attributes[sc.LF_OBSERVATION_TYPE] == sc.OBS_GENERATION
    assert gen.attributes[sc.REQUEST_MODEL] == "deepseek-chat"
    assert gen.attributes[sc.USAGE_INPUT] == 19659
    assert gen.attributes[sc.USAGE_CACHE_READ] == 57856
    assert gen.attributes[sc.USAGE_SCOPE] == "turn"
    assert gen.parent.span_id == spans["invoke_agent analyst"].context.span_id
    assert not any(k.startswith("gen_ai.usage.") for k in spans["invoke_agent analyst"].attributes)


def test_native_usage_does_not_synthesize_a_generation(traced) -> None:
    with RunTrace.start(_Run(make_spec()), run_id=str(RUN_ID)) as rt:
        rt.observe(events_of((EventType.USAGE_UPDATED, {"input_tokens": 5}))[0])
    assert list(by_name(traced)) == ["invoke_agent analyst"]


def test_off_level_writes_no_content_at_all(traced, capture) -> None:
    capture("off")
    with RunTrace.start(_Run(make_spec()), run_id=str(RUN_ID)) as rt:
        for e in events_of(
            (EventType.TOOL_STARTED, {"call_id": "c1", "name": "Bash", "args": {"cmd": "ls"}}),
            (EventType.TOOL_COMPLETED, {"call_id": "c1", "result_preview": "a.txt"}),
            (EventType.MESSAGE_COMPLETED, {"content": [{"type": "text", "text": "好了"}]}),
        ):
            rt.observe(e)
    for span in traced.get_finished_spans():
        assert not set(span.attributes) & set(sc.CONTENT_ATTRIBUTES), span.name


def test_io_level_records_trace_and_tool_io(traced, capture) -> None:
    capture("io")
    with RunTrace.start(_Run(make_spec()), run_id=str(RUN_ID)) as rt:
        for e in events_of(
            (EventType.TOOL_STARTED, {"call_id": "c1", "name": "Bash", "args": {"cmd": "ls"}}),
            (EventType.TOOL_COMPLETED, {"call_id": "c1", "result_preview": "a.txt"}),
            (EventType.MESSAGE_COMPLETED, {"content": [{"type": "text", "text": "好了"}]}),
        ):
            rt.observe(e)
    spans = by_name(traced)
    root = spans["invoke_agent analyst"].attributes
    assert root[sc.LF_TRACE_INPUT] == "在工作区写一个 hello.py"
    assert root[sc.LF_TRACE_OUTPUT] == "好了"
    tool = spans["execute_tool Bash"].attributes
    assert tool[sc.LF_OBSERVATION_INPUT] == '{"cmd": "ls"}'
    assert tool[sc.LF_OBSERVATION_OUTPUT] == "a.txt"


def test_resumed_segment_does_not_repeat_the_input(traced, capture) -> None:
    capture("io")
    with RunTrace.start(_Run(make_spec(), resume=True), run_id=str(RUN_ID)):
        pass
    assert sc.LF_TRACE_INPUT not in traced.get_finished_spans()[0].attributes


def test_mode_and_denial_become_root_events(traced) -> None:
    with RunTrace.start(_Run(make_spec("cli")), run_id=str(RUN_ID)) as rt:
        for e in events_of(
            (EventType.AGENT_MODE, {"requested": "auto", "effective": "auto", "degraded": False}),
            (EventType.TOOL_STARTED, {"call_id": "c1", "name": "Bash"}),
            (
                EventType.TOOL_FAILED,
                {
                    "call_id": "c1",
                    "error_kind": "auto_mode_denied",
                    "denied_reason": "Unverifiable Deletion Target",
                },
            ),
        ):
            rt.observe(e)
    events = {e.name: e for e in by_name(traced)["invoke_agent analyst"].events}
    assert events["agent.mode"].attributes["effective"] == "auto"
    assert events["tool.denied"].attributes["reason"] == "Unverifiable Deletion Target"
    spans = by_name(traced)
    for name in ("agent.mode", "tool.denied"):
        assert spans[name].attributes[sc.LF_OBSERVATION_TYPE] == sc.OBS_EVENT
        assert spans[name].start_time == spans[name].end_time


def test_model_call_is_a_generation_with_content_only_at_full(traced, capture) -> None:
    observer = ModelSpanObserver()
    asked = [
        {"role": "system", "content": "你是助手"},
        {"role": "user", "content": "我的密钥是 sk-abcdefghijklmnopqrstuvwxyz"},
    ]
    for level, expect_content in (("io", False), ("full", True)):
        traced.clear()
        capture(level)
        call_id = uuid4()
        observer.started(call_id, model="deepseek-chat", messages=asked)
        observer.finished(
            call_id,
            usage={"input_tokens": 3, "output_tokens": 1},
            message={"role": "assistant", "content": "好的"},
            response_model="deepseek-chat",
            stop_reason="end",
        )
        span = traced.get_finished_spans()[0]
        assert span.attributes[sc.LF_OBSERVATION_TYPE] == sc.OBS_GENERATION
        assert (sc.LF_OBSERVATION_INPUT in span.attributes) is expect_content
        if expect_content:
            text = span.attributes[sc.LF_OBSERVATION_INPUT]
            assert "sk-[REDACTED]" in text and "abcdefghijklmnop" not in text
            assert "好的" in span.attributes[sc.LF_OBSERVATION_OUTPUT]
        assert span.attributes[sc.USAGE_INPUT] == 3


def test_a_failed_model_call_closes_its_span_as_an_error(traced) -> None:
    from opentelemetry.trace import StatusCode

    observer, call_id = ModelSpanObserver(), uuid4()
    observer.started(call_id, model="m", messages=None)
    observer.failed(call_id, TimeoutError("没有回音"))
    observer.failed(call_id, TimeoutError("没有回音"))
    [span] = traced.get_finished_spans()
    assert span.status.status_code is StatusCode.ERROR
    assert span.attributes["error.type"] == "TimeoutError"


def test_redaction_covers_common_secret_shapes() -> None:
    from atlas_agent.telemetry.content import redact

    text = redact(
        "key sk-abcdefghijklmnopqrstuv; aws AKIAABCDEFGHIJKLMNOP; "
        "Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123; "
        'API_KEY="supersecretvalue123"; password: hunter2hunter2\n'
        "-----BEGIN RSA PRIVATE KEY-----\nMIIE...\n-----END RSA PRIVATE KEY-----"
    )
    for leaked in (
        "abcdefghijklmnopqrstuv",
        "ABCDEFGHIJKLMNOP",
        "abcdefghijklmnopqrstuvwxyz0123",
        "supersecretvalue123",
        "hunter2hunter2",
        "MIIE",
    ):
        assert leaked not in text, leaked
    assert "API_KEY=" in text


def test_render_truncates_and_respects_level(monkeypatch) -> None:
    import atlas_agent.telemetry.content as content_mod

    monkeypatch.setattr(content_mod, "level", lambda: "io")
    monkeypatch.setattr(content_mod, "_max_chars", lambda: 10)
    assert content_mod.render("x" * 25, "io") == "x" * 10 + "…[truncated 15 chars]"
    assert content_mod.render("hello", "full") is None
    assert content_mod.render({"a": 1}, "io") == '{"a": 1}'


def test_capture_content_accepts_the_old_boolean(monkeypatch) -> None:
    from atlas_agent.settings import Settings

    for raw, expected in ((True, "full"), (False, "off"), ("true", "full"), ("io", "io")):
        s = Settings(otel_capture_content=raw)  # type: ignore[arg-type]
        assert s.otel_capture_content == expected


@pytest.mark.parametrize("config", ["collector.yaml", "collector-langfuse.yaml"])
def test_collector_strips_every_content_attribute_before_jaeger(config: str) -> None:
    from pathlib import Path

    import yaml

    path = Path(__file__).resolve().parents[4] / "deploy/local/otel" / config
    cfg = yaml.safe_load(path.read_text())
    stripped = {a["key"] for a in cfg["processors"]["attributes/strip-content"]["actions"]}
    assert set(sc.CONTENT_ATTRIBUTES) <= stripped
    for name, pipeline in cfg["service"]["pipelines"].items():
        if "otlp_grpc/jaeger" in pipeline["exporters"]:
            assert "attributes/strip-content" in pipeline["processors"], name
