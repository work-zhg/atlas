# 报表看板技能

给智能体的一份说明：在对话里用现成的数据集取数，查看、新建、修改、发布报表看板。
方案见 [report-chat-design.html](../../agent-platform/doc/design/report-chat-design.html)，
类图见 [code-outline.html](../../c4-model/report/code-outline.html)。

| 文件 | 内容 |
|---|---|
| `package/SKILL.md` | 主说明：什么时候用、按什么顺序做、怎么处理结果 |
| `package/references/design-dashboard.md` | 怎么排一个看板：问什么、放哪几张图、用什么图形、做不到的怎么说。只在新建看板时读 |

这里只写方法。图形、权限、取数、保存都在报表平台里，规则变了不用改技能。
里面写到的工具名、参数和返回的值要和登记文件、接口对得上，`report/services/report/tests/test_outline_tools.py` 会查。

## 发布

技能市场的命令在技能服务里（`kubectl -n atlas-system exec deploy/atlas-skill -- …`），先把目录拷进 Pod：

```bash
kubectl -n atlas-system cp report/skill/package <atlas-skill 的 Pod>:/tmp/report-dashboards
python -m atlas_skill market publish /tmp/report-dashboards            # 发布到技能市场
python -m atlas_skill market install --tenant <企业> report-dashboards  # 给已有的企业装
```

没有安装报表平台的环境，不发布这个技能，也不登记工具。

## 七个工具从哪来

七个工具是平台服务 `report-dashboards`，登记文件 [mcp-report-dashboards.yaml](../../deploy/server/mcp-report-dashboards.yaml)。
智能体启用这个技能就自动带上，不用另外勾选；哪个技能带哪个平台服务，是 Agent 服务的系统参数 `skill.platform_services`，
所以技能的名称必须是 `report-dashboards`。

- 用的是使用者本人的权限，只给以人为权限的智能体；以数字员工为权限的调了会说明原因。
- 能看哪些数据集、能改哪些看板，和他在报表平台页面上一样。
- 通用助手默认不带。开通了报表平台的企业，在智能体里启用；新企业默认带哪些，在运营中心的「新企业初始化」里配。

## 怎么验收

改了技能的写法，用 20 段描述各跑 3 次：指标和口径对不对、图形选得合不合适、没说发布时有没有发布、改已发布的有没有先问、没取到数时有没有说明、做不到的有没有直接说。
描述六类都要有：只问一个数的、新建的、改已有看板的、没说清要问的、做不到的、没有数据集权限的。
