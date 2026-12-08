"""告诉模型这一轮沙箱里有哪些凭据、怎么用：CredentialNotice。

模型不知道平台代它放了凭据，就会自己去找（~/.git-credentials、环境变量、别的进程），CLI 的自动模式
把这当成翻找凭据拦下来；令牌由 egress 在出口带上，模型看不到，还会误以为网站允许匿名访问
（2026-12-05 推送验证）。这里只给名字和用在哪，**不含原文**。

    CredentialNotice.build(opened, ssh_usable)   和三条路的排布器用同一份输入，只列这一轮真放进去的
    CredentialNotice.render(egress=…, masked=…)  原生追加进系统提示词，CLI 经 systemPromptAppend
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ..kinds import CredentialKind, Slot
from ..sites.values import SshEndpoint
from .layouts import Opened
from .mask import REDACTED

__all__ = ["CredentialNotice"]


@dataclass(frozen=True)
class _Item:
    kind: CredentialKind
    name: str
    #: SSH：主机（非 22 端口带端口）；令牌、账号密码：主机；环境变量：变量名；文件：~/ 路径
    targets: tuple[str, ...]


def _ssh_target(e: SshEndpoint) -> str:
    return e.host if e.port == 22 else f"{e.host}:{e.port}"


def _quoted(items: Sequence[_Item]) -> str:
    return "、".join(f"「{i.name}」" for i in items)


@dataclass(frozen=True)
class CredentialNotice:
    items: tuple[_Item, ...] = ()

    @classmethod
    def build(cls, opened: Sequence[Opened], ssh_usable: set[SshEndpoint]) -> CredentialNotice:
        """ssh_usable：这一轮写进 ~/.ssh 的主机（没有可信主机公钥的不写，也不提）。"""
        out: list[_Item] = []
        for o in opened:
            c = o.credential
            kind = CredentialKind(c.kind)
            slots = [Slot(s) for s in o.slots]
            if kind == CredentialKind.SSH:
                if c.secret is None:
                    continue
                ends = [s.endpoint() for s in slots if s.kind == "ssh"]
                targets = tuple(_ssh_target(e) for e in ends if e in ssh_usable)
            elif kind in (CredentialKind.TOKEN, CredentialKind.PASSWORD):
                targets = tuple(s.target for s in slots if s.kind == "http")
            elif kind == CredentialKind.ENV:
                targets = (c.name,)
            else:
                targets = (c.name if c.name.startswith("~/") else f"~/{c.name}",)
            if targets:
                out.append(_Item(kind, c.name, targets))
        return cls(tuple(out))

    def empty(self) -> bool:
        return not self.items

    def render(self, *, egress: bool, masked: bool) -> str | None:
        """egress：这个沙箱开没开凭据代理（带浏览器的没开：令牌、账号密码不生效）。
        masked：工具结果会不会打码（原生会；CLI 的模型看到的是原始输出）。"""
        if not self.items:
            return None

        def of(*kinds: CredentialKind) -> list[_Item]:
            return [i for i in self.items if i.kind in kinds]

        lines = ["平台按「凭据管理」里的配置，这一轮已把下面的凭据放进沙箱（这里只有名字和用途）："]
        for i in of(CredentialKind.SSH):
            hosts = "、".join(i.targets)
            lines.append(
                f"- SSH 密钥「{i.name}」：连 {hosts} 时自动使用，私钥和主机公钥平台都配好了，"
                "直接 git clone / git push / ssh 即可"
            )
        http = of(CredentialKind.TOKEN, CredentialKind.PASSWORD)
        if http and egress:
            for i in http:
                hosts = "、".join(i.targets)
                lines.append(
                    f"- {'令牌' if i.kind == CredentialKind.TOKEN else '账号密码'}「{i.name}」："
                    f"HTTPS 访问 {hosts} 时平台在出口自动带上认证（git、curl、调接口都一样）。"
                    "沙箱里没有它的原文，"
                    "也不需要配 credential helper、~/.git-credentials 或环境变量"
                )
        elif http:
            hosts = "、".join(dict.fromkeys(h for i in http for h in i.targets))
            lines.append(
                f"- 令牌 / 账号密码{_quoted(http)}在这个沙箱里不生效"
                "（它带浏览器，平台不在出口代带认证）："
                f"访问 {hosts} 时不会自动带上；需要写权限时改用 SSH，或请用户换不带浏览器的智能体"
            )
        envs = of(CredentialKind.ENV)
        if envs:
            names = "、".join(t for i in envs for t in i.targets)
            lines.append(f"- 环境变量 {names}：每条命令的环境里都有")
        for i in of(CredentialKind.FILE):
            lines.append(f"- 文件 {i.targets[0]}：已放在家目录")
        lines.append(
            "不要去翻找凭据文件、环境变量或别的进程来找凭据：能用的都在上面了，上面没列的网站平台没有凭据，"
            "需要时请用户在「凭据管理」里添加。"
        )
        if masked:
            lines.append(
                f"命令输出里出现的凭据原文会被替换成「{REDACTED}」；回答里也不要写出原文。"
            )
        else:
            lines.append("回答里不要写出凭据原文（文件内容、变量值）。")
        return "\n".join(lines)
