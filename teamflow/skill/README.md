# AI TeamFlow 技能

给智能体的一份说明：在对话里新建、修改、发布 AI TeamFlow 的流程模板，配到项目，发起流程。
方案见 [teamflow-chat-design.html](../../agent-platform/doc/design/teamflow-chat-design.html)，
类图见 [code-outline.html](../../c4-model/teamflow/code-outline.html)。

| 文件 | 内容 |
|---|---|
| `package/SKILL.md` | 主说明：什么时候用、按什么顺序做、怎么处理结果 |
| `package/references/design-flow.md` | 怎么设计流程：问什么、步骤怎么拆、工作说明怎么写、做不到的怎么说。只在建模板、改模板时读 |

这里只写方法。规则、权限、保存都在 TeamFlow 里，规则变了不用改技能。
里面写到的工具名、参数和返回的值要和登记文件、接口对得上，`teamflow/services/teamflow/tests/test_outline_tools.py` 会查。

## 发布

技能市场的命令在技能服务里（`kubectl -n atlas-system exec deploy/atlas-skill -- …`），先把目录拷进 Pod：

```bash
kubectl -n atlas-system cp teamflow/skill/package <atlas-skill 的 Pod>:/tmp/teamflow
python -m atlas_skill market publish /tmp/teamflow            # 发布到技能市场
python -m atlas_skill market install --tenant <企业> teamflow  # 给已有的企业装
```

## 八个工具从哪来

八个工具是平台服务 `teamflow-flows`，登记文件 [mcp-teamflow-flows.yaml](../../deploy/server/mcp-teamflow-flows.yaml)。
智能体启用这个技能就自动带上，不用另外勾选；哪个技能带哪个平台服务，是 Agent 服务的系统参数 `skill.platform_services`，
所以技能的名称必须是 `teamflow`。

- 用的是使用者本人的权限，只给以人为权限的智能体；以数字员工为权限的调了会说明原因。
- 通用助手默认不带。开通了 AI TeamFlow 的企业，在智能体里启用；新企业默认带哪些，在运营中心的「新企业初始化」里配。

## 怎么验收

改了技能的写法，用设计第 15 章的 20 段描述各跑 3 次，看草稿有没有错误、步骤和角色对不对、没说发布和发起时有没有动。
