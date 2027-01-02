from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal, TypedDict

from pydantic import BaseModel

from atlas_engine.contracts.calls import calls_in
from atlas_engine.contracts.ledger import Entry, EntryKind
from atlas_engine.contracts.permission import ToolEffect
from atlas_engine.contracts.tools import OnBreak, ToolResult, ToolSpec
from atlas_engine.kernel.turn import Turn

__all__ = [
    "TODO_REMINDER_AFTER",
    "TODO_STATE",
    "WRITE_TODOS",
    "WRITE_TODOS_SYSTEM_PROMPT",
    "TodoTool",
    "open_todos",
    "todo_lines",
    "todo_notes",
    "todo_reminder",
]

WRITE_TODOS = "write_todos"
TODO_STATE = "todos"
TODO_REMINDER_AFTER = 8
_LISTED = 20


class Todo(TypedDict):
    """A single todo item with content and status."""

    content: str

    status: Literal["pending", "in_progress", "completed"]


class _WriteTodosArgs(BaseModel):
    todos: list[Todo]


WRITE_TODOS_TOOL_DESCRIPTION = """Use this tool to create and manage a structured task list for your current work session. This helps you track progress and organize complex tasks.

Only use this tool if you think it will be helpful in staying organized. If the user's request is trivial and takes less than 3 steps, it is better to NOT use this tool and just do the task directly.

## When to Use This Tool

Use this tool in these scenarios:

1. Complex multi-step tasks - When a task requires 3 or more distinct steps or actions
2. Non-trivial and complex tasks - Tasks that require careful planning or multiple operations
3. User explicitly requests todo list - When the user directly asks you to use the todo list
4. User provides multiple tasks - When users provide a list of things to be done (numbered or comma-separated)
5. The plan may need future revisions or updates based on results from the first few steps

## How to Use This Tool

1. When you start working on a task - Mark it as in_progress BEFORE beginning work.
2. After completing a task - Mark it as completed and add any new follow-up tasks discovered during implementation.
3. You can also update future tasks, such as deleting them if they are no longer necessary, or adding new tasks that are necessary. Don't change previously completed tasks.
4. You can make several updates to the todo list at once. For example, when you complete a task, you can mark the next task you need to start as in_progress.

## When NOT to Use This Tool

It is important to skip using this tool when:
1. There is only a single, straightforward task
2. The task is trivial and tracking it provides no benefit
3. The task can be completed in less than 3 trivial steps
4. The task is purely conversational or informational

## Task States and Management

1. **Task States**: Use these states to track progress:
    - pending: Task not yet started
    - in_progress: Currently working on (you can have multiple tasks in_progress at a time if they are not related to each other and can be run in parallel)
    - completed: Task finished successfully

2. **Task Management**:
    - Update task status in real-time as you work
    - Mark tasks complete IMMEDIATELY after finishing (don't batch completions)
    - Complete current tasks before starting new ones
    - Remove tasks that are no longer relevant from the list entirely
    - IMPORTANT: When you write this todo list, you should mark your first task (or tasks) as in_progress immediately!.
    - IMPORTANT: Unless all tasks are completed, you should always have at least one task in_progress.

3. **Task Completion Requirements**:
    - ONLY mark a task as completed when you have FULLY accomplished it
    - If you encounter errors, blockers, or cannot finish, keep the task as in_progress
    - When blocked, create a new task describing what needs to be resolved
    - Never mark a task as completed if:
        - There are unresolved issues or errors
        - Work is partial or incomplete
        - You encountered blockers that prevent completion
        - You couldn't find necessary resources or dependencies
        - Quality standards haven't been met

4. **Task Breakdown**:
    - Create specific, actionable items
    - Break complex tasks into smaller, manageable steps
    - Use clear, descriptive task names

Being proactive with task management ensures you complete all requirements successfully
Remember: If you only need to make a few tool calls to complete a task, and it is clear what you need to do, it is better to just do the task directly and NOT call this tool at all.

## When You Finish

`write_todos` tracks your work; it does not deliver the answer. Whatever the user asked for — computations, summaries, comparisons, data — must appear as text content in a message after your final `write_todos` call. Marking the last todo complete is not itself an answer to the user."""  # noqa: E501

WRITE_TODOS_SYSTEM_PROMPT = """## `write_todos`

You have access to the `write_todos` tool to help you manage and plan complex objectives.
Use this tool for complex objectives to ensure that you are tracking each necessary step.
This tool is very helpful for planning complex objectives, and for breaking down these larger complex objectives into smaller steps.

It is critical that you mark todos as completed as soon as you are done with a step. Do not batch up multiple steps before marking them as completed.
For simple objectives that only require a few steps, it is better to just complete the objective directly and NOT use this tool.
Writing todos takes time and tokens, use it when it is helpful for managing complex many-step problems! But not for simple few-step requests.

## Important To-Do List Usage Notes to Remember

- The `write_todos` tool should never be called multiple times in parallel.
- Don't be afraid to revise the To-Do list as you go. New information may reveal new tasks that need to be done, or old tasks that are irrelevant.

## Finishing a task

When you finish all work, write your final answer in the message AFTER your last `write_todos` call — not in the same turn as that call. Start the final message with the substantive content the user asked for — the data, computation, summary, or analysis. The user wants the result, not confirmation that the work is done."""  # noqa: E501


class TodoTool:
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=WRITE_TODOS,
            description=WRITE_TODOS_TOOL_DESCRIPTION,
            parameters=_WriteTodosArgs,
            call=self.write,
            effect=ToolEffect.PLAN,
            on_break=OnBreak.RERUN,
            timeout_s=30,
        )

    async def write(self, todos: list[Todo]) -> ToolResult:
        return ToolResult(f"Updated todo list to {todos}", state={TODO_STATE: todos})


def open_todos(state: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        item
        for item in state.get(TODO_STATE) or []
        if isinstance(item, dict) and item.get("status") != "completed"
    ]


def todo_lines(items: Sequence[Mapping[str, Any]]) -> str:
    return "\n".join(f"- [{item.get('status')}] {item.get('content')}" for item in items[:_LISTED])


def todo_reminder(
    state: Mapping[str, Any], entries: Sequence[Entry], *, after: int = TODO_REMINDER_AFTER
) -> str | None:
    left = open_todos(state)
    if not left:
        return None
    since = 0
    for entry in reversed(entries):
        if entry.kind is EntryKind.REPLY:
            if any(call.name == WRITE_TODOS for call in calls_in(entry.content)):
                break
            since += 1
    if since < after or since % after:
        return None
    text = (
        f"待办清单已有 {since} 步没有更新，当前未完成的事项：\n{todo_lines(left)}\n"
        "完成或调整后请更新待办。"
    )
    return text


def todo_notes(turn: Turn) -> list[tuple[str, str, str]]:
    mine = turn.mine
    text = todo_reminder(turn.state, mine)
    steps = sum(entry.kind is EntryKind.REPLY for entry in mine)
    return [("todo", f"{turn.run_id}:{steps}", text)] if text else []
