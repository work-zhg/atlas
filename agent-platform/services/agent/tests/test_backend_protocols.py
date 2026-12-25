from __future__ import annotations

import importlib
import inspect

import pytest
from atlas_engine.contracts import (
    DEFAULT_WORKDIR,
    EDIT_MAX_BYTES,
    SEARCH_MAX_KEYS,
    FilesystemProtocol,
    SandboxProtocol,
    SearchResult,
)


def _method_names(proto: type) -> set[str]:
    return {
        name
        for name, member in inspect.getmembers(proto)
        if not name.startswith("_") and (inspect.isfunction(member) or isinstance(member, property))
    }


def test_protocols_are_disjoint() -> None:
    overlap = _method_names(FilesystemProtocol) & _method_names(SandboxProtocol)
    assert overlap == set(), f"两个协议出现了共享方法：{sorted(overlap)}"


def test_filesystem_protocol_surface() -> None:
    names = _method_names(FilesystemProtocol)
    assert names == {
        "read",
        "aread",
        "search",
        "asearch",
        "write",
        "awrite",
        "edit",
        "aedit",
        "delete",
        "adelete",
    }, sorted(names)


def test_sandbox_protocol_surface() -> None:
    names = _method_names(SandboxProtocol)
    assert names == {"id", "execute", "aexecute"}, sorted(names)


def test_sandbox_protocol_is_structural_not_inherited() -> None:
    class MinimalSandbox:
        @property
        def id(self) -> str:
            return "probe"

        def execute(self, command, *, timeout=None, cwd=None): ...
        async def aexecute(self, command, *, timeout=None, cwd=None): ...

    box = MinimalSandbox()
    assert isinstance(box, SandboxProtocol)
    assert not isinstance(box, FilesystemProtocol)


def test_search_result_defaults_are_safe() -> None:
    empty = SearchResult()
    assert empty.keys == [] and empty.common_prefixes == []
    assert empty.truncated is False and empty.error is None


def test_limits_are_pinned() -> None:
    assert EDIT_MAX_BYTES == 2 * 1024 * 1024
    assert SEARCH_MAX_KEYS == 1000
    assert DEFAULT_WORKDIR == "/workspace"


def test_old_protocol_module_is_gone() -> None:
    for gone in (
        "atlas_engine.kernel.backends",
        "atlas_engine.kernel._api",
    ):
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module(gone)


def test_result_types_live_with_their_protocol() -> None:
    from atlas_engine.contracts import filesystem as fsp
    from atlas_engine.contracts import sandbox as sbp

    assert {"ReadResult", "WriteResult", "EditResult", "DeleteResult", "FileData"} <= set(
        fsp.__all__
    )
    assert {"ExecuteResponse", "ExecuteArtifact"} <= set(sbp.__all__)
