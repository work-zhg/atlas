from __future__ import annotations

OPERATION_NAME = "gen_ai.operation.name"
PROVIDER_NAME = "gen_ai.provider.name"
REQUEST_MODEL = "gen_ai.request.model"
RESPONSE_MODEL = "gen_ai.response.model"
FINISH_REASONS = "gen_ai.response.finish_reasons"
CONVERSATION_ID = "gen_ai.conversation.id"

USAGE_INPUT = "gen_ai.usage.input_tokens"
USAGE_OUTPUT = "gen_ai.usage.output_tokens"
USAGE_CACHE_READ = "gen_ai.usage.cache_read.input_tokens"
USAGE_CACHE_CREATION = "gen_ai.usage.cache_creation.input_tokens"
USAGE_REASONING = "gen_ai.usage.reasoning.output_tokens"

AGENT_ID = "gen_ai.agent.id"
AGENT_NAME = "gen_ai.agent.name"
TOOL_NAME = "gen_ai.tool.name"
TOOL_CALL_ID = "gen_ai.tool.call.id"

OP_INVOKE_AGENT = "invoke_agent"
OP_CHAT = "chat"
OP_EXECUTE_TOOL = "execute_tool"

RUN_ID = "atlas.run_id"
AGENT_KIND = "atlas.agent.kind"
SUBAGENT_NAME = "atlas.subagent.name"

THREAD_ID = "atlas.thread_id"
PARENT_RUN_ID = "atlas.parent_run_id"
RESUMED = "atlas.resumed"
TENANT_ID = "atlas.tenant_id"

ATLAS_USAGE_INPUT = "atlas.usage.input_tokens"
ATLAS_USAGE_OUTPUT = "atlas.usage.output_tokens"
ATLAS_USAGE_CACHE_READ = "atlas.usage.cache_read_tokens"
ATLAS_USAGE_CACHE_CREATION = "atlas.usage.cache_creation_tokens"
ATLAS_USAGE_REASONING = "atlas.usage.reasoning_tokens"
USAGE_SCOPE = "atlas.usage.scope"

INPUT_MESSAGES = "gen_ai.input.messages"
OUTPUT_MESSAGES = "gen_ai.output.messages"

LF_SESSION_ID = "langfuse.session.id"
LF_USER_ID = "langfuse.user.id"
LF_ENVIRONMENT = "langfuse.environment"
LF_TRACE_NAME = "langfuse.trace.name"
LF_TRACE_TAGS = "langfuse.trace.tags"
LF_TRACE_INPUT = "langfuse.trace.input"
LF_TRACE_OUTPUT = "langfuse.trace.output"
LF_TRACE_METADATA = "langfuse.trace.metadata."
LF_OBSERVATION_TYPE = "langfuse.observation.type"
LF_OBSERVATION_INPUT = "langfuse.observation.input"
LF_OBSERVATION_OUTPUT = "langfuse.observation.output"

OBS_AGENT = "agent"
OBS_GENERATION = "generation"
OBS_TOOL = "tool"
OBS_EVENT = "event"

CONTENT_ATTRIBUTES = (
    INPUT_MESSAGES,
    OUTPUT_MESSAGES,
    LF_TRACE_INPUT,
    LF_TRACE_OUTPUT,
    LF_OBSERVATION_INPUT,
    LF_OBSERVATION_OUTPUT,
)
