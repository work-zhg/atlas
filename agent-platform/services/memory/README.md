# 记忆（memory）

记忆服务：按作用域隔离的主题与条目存储（Atlas 的跨会话记忆存在这里）。设计见 `agent-platform/doc/design/memory-design.html`，C4 图见 `c4-model/memory/`。

## 在本机跑

```bash
make up               # PostgreSQL
make memory-migrate
make memory-scopes    # 建「用户」作用域，Agent 服务要用
make memory-serve     # http://localhost:8060
```

只有 Agent 服务调它，API 网关不转发。直接调要自己带 `X-Uid`、`X-Tenant-Id`、`X-Caller-App`。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/memory.yaml`，照 `config/memory.example.yaml` 写；集群里 `deploy/local/config/memory.yaml` |
| 系统参数（用户中心的地址） | 本机 `python -m atlas_memory params list` 看有哪些，`params seed -` 从标准输入写；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/memory.json` |
| 机密 | 数据库账号、运营接口的签名密钥：`deploy/services/memory.yaml` 的 `secrets` |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 对话里说「记忆暂时不可用」 | 对话照常，只是这轮没用上记忆。用同一个编号查本服务的日志 |
| 第一次写记忆就失败 | 数据编码 `MemoryUser` 有没有录进用户中心（见下面的登记）；作用域有没有建：`scope list` |
| 写入报冲突（409） | 两处同时改了同一个主题，后写的那次没写进去；重新读一次再写 |

## 用户中心登记

本服务不往用户中心登记任何东西。下面这些由运营人员在运营中心「系统 → 应用管理」里录入；编码必须和这里一致。

**应用**

| 编码 | 名称 | 英文名称 | 说明 |
|---|---|---|---|
| `memory` | 记忆服务 | Memory | 按作用域隔离的主题与条目存储（Atlas 的跨会话记忆存在这里） |

应用编码由系统参数 `uc.app_code` 决定（默认 `memory`）。没有操作码：作用域的定义是产品自带的，
由运营中心经运营接口维护。

**数据编码**：每个打开了数据权限开关（`check_permission`）的作用域一个，编码是作用域的 `data_code`
（不填时按作用域编码生成，如 `user` → `MemoryUser`）。

| 编码 | 名称 | 英文名称 | 说明 |
|---|---|---|---|
| `MemoryUser` | 记忆 · 用户 | Memories: users | 一个作用域实例一条：只读（列目录、加载）/ 读写（写入、拆分、撤销）/ Owner（彻底删除） |

以后新打开开关的作用域，也要把它的数据编码录进来，否则校验数据权限时用户中心会说编码不存在。

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-memory -- …`）

```bash
python -m atlas_memory migrate        # 部署时自动跑
python -m atlas_memory scope list     # 有哪些作用域
python -m atlas_memory scope --help   # 新建、修改作用域；平时在运营中心「智能平台 → 记忆作用域」里改
```

## 测试

```bash
uv run pytest agent-platform/services/memory/tests    # 数据库在内存里，假用户中心
```
