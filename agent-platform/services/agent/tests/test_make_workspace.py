"""make_workspace 装出来的工作区：客户端怎么配，路径落到桶里哪个前缀。

不连对象存储：桶是 moto 的内存 S3，发给 GCS / OSS 的请求在发出去之前截下来看。
moto 不校验签名、也不完整实现 delimiter 的语义，「真的 GCS / OSS 收不收」这里证明不了。
"""

from __future__ import annotations

import io
from collections.abc import Callable, Iterator
from typing import Any
from uuid import uuid4

import boto3
import pytest
from atlas_agent.providers.filesystem import PathEscape, make_s3_client, make_workspace
from atlas_agent.settings import Settings
from botocore.awsrequest import AWSResponse
from moto import mock_aws

BUCKET = "atlas-make-workspace"
#: 用例里用的技能版本（绑在每个工作区上）
_SKILL = ("demo-skill", 1)
_SKILL_DIR = f"/data/skills/{_SKILL[0]}/{_SKILL[1]}"


class _Empty(io.BytesIO):
    """空的响应正文。"""

    def stream(self) -> Iterator[bytes]:
        yield b""


@pytest.fixture
def workspaces() -> Iterator[Callable[..., Any]]:
    """按 thread id 造工作区的工厂，共用一个空桶。"""
    settings = Settings(_env_file=None, oss_bucket=BUCKET)

    def _make(thread_id: str, *, workspace_dir: str | None = None) -> Any:
        workspace = make_workspace(
            settings, "test-user", thread_id, workspace_dir or f"test/{thread_id}", skills=[_SKILL]
        )
        assert workspace is not None
        return workspace

    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket=BUCKET)
        yield _make


@pytest.fixture
def fs(workspaces: Callable[..., Any]) -> Any:
    return workspaces(f"test-{uuid4()}")


def _keys_under(workspace: Any, prefix: str) -> list[str]:
    return sorted(workspace.search(prefix).keys)


# ──────────────────────────────────────────────── 发给 GCS / OSS 的请求


def test_uploads_carry_no_checksum_headers() -> None:
    """★ 回归钉：PutObject 不带 boto3 默认的校验和头。

    带了的话 GCS 回 SignatureDoesNotMatch —— 整个文件能力一条都用不了，
    而错误信息会把人引去查凭据。
    """
    settings = Settings(
        _env_file=None,
        oss_endpoint="https://storage.test",
        oss_bucket=BUCKET,
        oss_access_key_id="id",
        oss_access_key_secret="secret",
        oss_region="auto",
        oss_addressing_style="path",
    )
    client = make_s3_client(settings)
    sent: list[Any] = []

    def intercept(request: Any, **_: Any) -> AWSResponse:
        sent.append(request)
        return AWSResponse(request.url, 200, {}, _Empty())

    client.meta.events.register("before-send.s3.PutObject", intercept)
    client.put_object(Bucket=BUCKET, Key="notes/a.md", Body=b"hello")

    (request,) = sent
    assert request.url == f"https://storage.test/{BUCKET}/notes/a.md"
    assert [h for h in request.headers if "checksum" in h.lower()] == []


def test_the_client_disables_default_checksums(fs: Any) -> None:
    """把原因钉在配置上，而不只是钉在症状上：哪个开关被改回了默认，一眼看得出来。"""
    config = fs._s3.meta.config
    assert config.request_checksum_calculation == "when_required"
    assert config.response_checksum_validation == "when_required"


# ──────────────────────────────────────────────── 双前缀路由


def test_workspace_and_skills_land_on_different_prefixes(fs) -> None:
    """工作区和技能是这个人前缀下两个不同的目录：{user}/files/{工作目录}、{user}/skills/…。

    路由错了的表现不是报错，是技能写进了工作区 —— 一个静默的越权写。
    """
    fs.write("report.md", "工作区")
    fs.write(f"{_SKILL_DIR}/SKILL.md", "技能")

    assert _keys_under(fs, "") == ["report.md"], "技能漏进了工作区列表"
    skill_key = f"test-user{_SKILL_DIR.removeprefix('/data')}/SKILL.md"
    assert fs.key_of(f"{_SKILL_DIR}/SKILL.md") == skill_key
    assert fs.key_of("report.md") == f"test-user/{fs.layout.workspace}/report.md"


def test_deleting_the_workspace_leaves_skills_alone(fs) -> None:
    """清空工作区不该连技能一起清掉 —— 技能是这个人所有会话共用的另一份资产。"""
    fs.write("scratch.txt", "x")
    fs.write(f"{_SKILL_DIR}/SKILL.md", "技能")

    fs.delete("", recursive=True)

    assert _keys_under(fs, "") == []
    assert fs.search(f"{_SKILL_DIR}/").keys == [f"{_SKILL_DIR}/SKILL.md"]


def test_a_subagent_shares_the_parents_workspace_and_the_persons_skills(workspaces) -> None:
    """子会话：工作目录用根会话的；技能一个人一份，父子看到的是同一份。

    共享工作区是有意的（委派常常就是「帮我处理这批文件」，产物要互相看得见）。
    """
    parent_thread = f"test-parent-{uuid4()}"
    parent = workspaces(parent_thread)
    child = workspaces(f"test-child-{uuid4()}", workspace_dir=f"test/{parent_thread}")

    parent.write("parent-note.md", "父写的")
    assert child.read("parent-note.md").file_data["content"] == "父写的"

    child.write("child-note.md", "子写的")
    assert parent.read("child-note.md").file_data["content"] == "子写的"

    parent.write(f"{_SKILL_DIR}/SKILL.md", "父改的技能")
    assert child.read(f"{_SKILL_DIR}/SKILL.md").file_data["content"] == "父改的技能"


# ──────────────────────────────────────────────── 目录感


def test_common_prefixes_are_real_directories(fs) -> None:
    """★ search 的目录感是用 delimiter **模拟**出来的。

    它直接决定模型看到的"目录树"。
    """
    fs.write("reports/q3.md", "a")
    fs.write("reports/q4.md", "b")
    fs.write("archive/old.md", "c")
    fs.write("top.md", "d")

    result = fs.search("")
    assert result.keys == ["top.md"], "深层文件被平铺进了当前层"
    assert sorted(result.common_prefixes) == ["archive/", "reports/"]

    nested = fs.search("reports/")
    assert sorted(nested.keys) == ["reports/q3.md", "reports/q4.md"]


def test_glob_reaches_across_directories(fs) -> None:
    """`**/*.csv` 要能穿透层级 —— 它走的是全量列举而不是 delimiter。"""
    fs.write("a/b/c/deep.csv", "1")
    fs.write("a/top.csv", "2")
    fs.write("a/notes.md", "3")

    assert sorted(fs.search("", pattern="**/*.csv").keys) == ["a/b/c/deep.csv", "a/top.csv"]


# ──────────────────────────────────────────────── 读写边界


def test_reading_pages_through_a_large_file(fs) -> None:
    fs.write("big.txt", "\n".join(f"line{i}" for i in range(500)))

    page = fs.read("big.txt", offset=100, limit=5)
    assert page.file_data["content"].splitlines() == [f"line{i}" for i in range(100, 105)]
    assert page.next_offset == 105


def test_edit_is_a_real_read_modify_write(fs) -> None:
    """edit 在对象存储上没有原子替换可用 —— 它是读回来、改、再整体写。"""
    fs.write("cfg.yaml", "mode: draft\nowner: draft-team\n")

    result = fs.edit("cfg.yaml", "draft", "published", replace_all=True)
    assert result.error is None
    assert result.occurrences == 2
    assert fs.read("cfg.yaml").file_data["content"] == "mode: published\nowner: published-team\n"


def test_non_ascii_survives_the_round_trip(fs) -> None:
    """UTF-8 要原样回来 —— 对象存储不该按平台 locale 解释字节。"""
    fs.write("中文/笔记.md", "带 emoji 的正文 🚀\n第二行")
    assert fs.read("中文/笔记.md").file_data["content"] == "带 emoji 的正文 🚀\n第二行"
    assert _keys_under(fs, "中文/") == ["中文/笔记.md"]


# ──────────────────────────────────────────────── 逃逸


def test_the_workspace_mount_point_is_not_a_subdirectory(fs) -> None:
    """★ 沙箱里的真实路径 `/data/files/{工作目录}/a.md` 指的是工作区根上的 a.md。

    模型看得见这个路径 —— 命令和 CLI 的 cwd 就是它 —— 所以它会很自然地写出绝对路径。
    不认的话对象会落在一层子目录里，而错法是**静默**的：写入成功、事件照发，只是文件出现在
    一个谁也不会去看的地方（旧布局真跑第一轮就撞上过：.../workspace/workspace/domain.md）。
    """
    fs.write(f"{fs.workdir}/absolute.md", "用绝对路径写的")

    # 落在工作区根上，search("") 就看得见 —— 而不是藏在一层子目录里
    assert "absolute.md" in fs.search("").keys
    assert fs.read("absolute.md").file_data["content"] == "用绝对路径写的"
    assert fs.read(f"{fs.workdir}/absolute.md").file_data["content"] == "用绝对路径写的"
    key = f"test-user/{fs.layout.workspace}/absolute.md"
    assert fs.key_of(f"{fs.workdir}/absolute.md") == key


def test_a_relative_workspace_directory_still_means_a_directory(fs) -> None:
    """★ 相对的 `workspace/x` 仍然是子目录 —— 与绝对路径是两个意思。

    两者归一化之后长得一样，但原始入参分得出来，所以不该合并：
    合并了的话，用户真建一个叫 workspace 的目录就再也访问不到。
    """
    fs.write("workspace/nested.md", "这是子目录")

    assert fs.key_of("workspace/nested.md") == (
        f"test-user/{fs.layout.workspace}/workspace/nested.md"
    )
    assert fs.search("").common_prefixes == ["workspace/"]
    assert fs.read("workspace/nested.md").file_data["content"] == "这是子目录"


def test_search_and_write_agree_on_the_mount_prefix(fs) -> None:
    """列举与读写必须对同一个前缀说同一件事。

    不一致的表现是"写进去了但 search 看不见" —— 模型会以为自己没写成功，
    然后重写一遍。
    """
    fs.write(f"{fs.workdir}/reports/q3.md", "季报")

    assert fs.search(f"{fs.workdir}/").common_prefixes == ["reports/"]
    assert fs.search(f"{fs.workdir}/reports/").keys == ["reports/q3.md"]
    assert fs.search("reports/").keys == ["reports/q3.md"]


def test_path_escape_is_rejected_before_it_reaches_the_key_namespace(fs) -> None:
    """★ `../` 越出区根直接拒绝，绝不真的爬出去。

    对象存储的 key 是扁平字符串，`..` 没有特殊含义 —— 所以这条只能靠我们自己的路径关卡。
    漏了的话，一个用户能读写另一个用户的前缀。
    """
    with pytest.raises(PathEscape):
        fs.key_of("../../../other-user/secrets.txt")
    assert "越出" in (fs.write("../../escaped.txt", "x").error or "")
    assert _keys_under(fs, "") == []
