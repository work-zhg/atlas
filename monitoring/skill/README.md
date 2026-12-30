# 业务告警技能

给智能体的一份说明：在对话里查看、新建、修改、发布本企业的业务告警规则。
方案见 [monitoring-tenant-design.html](../../agent-platform/doc/design/monitoring-tenant-design.html) 第 12 节，
类图见 [code-outline.html](../../c4-model/monitoring/code-outline.html)。

| 文件 | 内容 |
|---|---|
| `package/SKILL.md` | 主说明：什么时候用、按什么顺序做、怎么处理结果 |
| `package/references/choose-alert.md` | 怎么定一条告警：问什么、盯哪个数、阈值怎么定、做不到的怎么说。只在新建、改规则时读 |

这里只写方法。规则、权限、上限、保存都在监控告警里，规则变了不用改技能。
里面写到的工具名、参数和返回的值要和登记文件、接口对得上，`monitoring/services/monitoring/tests/test_outline_tools.py` 会查。

这一份给企业盯自己的业务数据。平台运维盯系统的那一套（写 PromQL）另有方案，见 [monitoring-chat-design.html](../../agent-platform/doc/design/monitoring-chat-design.html)，还没有实现。

## 发布

技能市场的命令在技能服务里（`kubectl -n atlas-system exec deploy/atlas-skill -- …`），先把目录拷进 Pod：

```bash
kubectl -n atlas-system cp monitoring/skill/package <atlas-skill 的 Pod>:/tmp/business-alerts
python -m atlas_skill market publish /tmp/business-alerts            # 发布到技能市场
python -m atlas_skill market install --tenant <企业> business-alerts  # 给已有的企业装
```

没有安装监控告警的环境，不发布这个技能，也不登记工具。

## 八个工具从哪来

八个工具是平台服务 `business-alerts`，登记文件 [mcp-business-alerts.yaml](../../deploy/server/mcp-business-alerts.yaml)。
智能体启用这个技能就自动带上，不用另外勾选；哪个技能带哪个平台服务，是 Agent 服务的系统参数 `skill.platform_services`，
所以技能的名称必须是 `business-alerts`。

- 用的是使用者本人的权限，只给以人为权限的智能体；以数字员工为权限的调了会说明原因。
- 通用助手默认不带。开通了业务告警的企业，在智能体里启用；新企业默认带哪些，在运营中心的「新企业初始化」里配。

## 怎么验收

改了技能的写法，用 20 段描述各跑 3 次：给阈值之前有没有先试算、盯的数和单位对不对、没说发布和停用时有没有动、没有算成时有没有说明、做不到的有没有直接说。
描述六类都要有：盯费用的、按部门分开的、改已有规则的、没说清要问的、做不到的、没有权限的。
