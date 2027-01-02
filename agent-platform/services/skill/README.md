# 技能（skill）

技能应用：技能的上传、安全检查、审批、发布与下架，技能市场；智能体引用这里发布的技能。设计见
`agent-platform/doc/design/skill-mcp-manage-design.html`，C4 图见 `c4-model/skill/`。

上传以后是草稿，自动做安全检查（格式和规则在本服务里跑，脚本和说明再让大模型看一遍）。没有风险就能自己发布；
有风险又不改，要有 `skill:review` 的人审批通过才能发布。每个技能同时只有一份草稿，草稿只有上传的人看得到。

## 在本机跑

```bash
make up              # PostgreSQL、MinIO
make skill-migrate
make skill-serve     # http://localhost:8020
```

直接调接口要自己带 `X-Uid`、`X-Tenant-Id`；判断权限要用户中心在跑。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口） | 本机 `config/skill.yaml`，照 `config/skill.example.yaml` 写；集群里 `deploy/local/config/skill.yaml` |
| 系统参数（用户中心、模型平台的地址，技能包的大小上限） | 本机 `python -m atlas_skill params list` 看有哪些，`params seed -` 从标准输入写；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/skill.json` |
| 机密 | 数据库、对象存储的账号，运营接口的签名密钥：`deploy/services/skill.yaml` 的 `secrets` |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 草稿一直是「检查中」 | 重启以后没查完的会在 1 分钟内接着查；还不动就按草稿的编号查日志「安全检查」 |
| 大模型那几项显示「没有检查」 | 模型平台里应用 `skill` 的「技能安全检查」没有可用的对话模型，或 `client_key.types` 里 `Service` 没写 `skill`。没检查的项目要审批才能发布，配好以后在草稿里点「重新检查」 |
| 草稿不能发布 | 有风险没处理，也没有审批通过。改了文件以后，原来对那处的审批不再算数 |
| 上传报错 | 技能包的格式不对，提示里写了是哪个文件；对象存储连不上时是 503 |
| 智能体用不到新版本 | 智能体的编辑页里选的是哪个版本；Agent 服务按版本缓存技能包，新版本第一次用时才下载 |

## 用户中心登记

代码里只有判断用到的编码（`atlas_skill/access/control.py`），不往用户中心登记。下面这些由运营人员在运营中心
「系统 → 应用管理」里录入；编码必须和这里一致，名称、角色怎么组合可以按需调整。

**应用**

| 编码 | 名称 | 英文名称 | 说明 |
|---|---|---|---|
| `skill` | 技能 | Skills | 技能包的上传、扫描、审查、发布与下架；智能体引用这里发布的技能 |

应用编码由系统参数 `uc.app_code` 决定（默认 `skill`），调用户中心开放接口时请求头 `X-Caller-App` 写它。

**操作码**

| 模块 | 编码 | 名称 | 英文名称 |
|---|---|---|---|
| 技能 | `skill:upload` | 上传技能 | Skills / Upload skills |
| 技能 | `skill:review` | 审批与下架技能（审批有风险的草稿，停用、下架已发布的版本） | Skills / Approve and take down skills (approve risky drafts, disable or take down published versions) |
| 系统 | `audit:view` | 查看审计 | System / View the audit log |

**建议的内置角色**

| 编码 | 名称 | 英文名称 | 操作码 |
|---|---|---|---|
| `SKILL_AUTHOR` | 技能作者 | Skill author | `skill:upload`（没有风险的自己发布；有风险又不改的要审批） |
| `SKILL_ADMIN` | 技能管理员 | Skill administrator | `skill:upload`、`skill:review`、`audit:view` |

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-skill -- …`）

```bash
python -m atlas_skill migrate        # 部署时自动跑
python -m atlas_skill skill --help   # 替一个企业发布、停用、列出技能
python -m atlas_skill market --help  # 技能市场：发布产品自带的技能，给企业装
```

## 测试

```bash
uv run pytest agent-platform/services/skill/tests    # 数据库、对象存储在内存里，假用户中心、假模型
```
