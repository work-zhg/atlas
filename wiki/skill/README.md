# Wiki 技能

放进沙箱里的一份说明（`package/SKILL.md`）和三个脚本：打开、保存、撤销。智能体把项目拉到沙箱里直接改文件，
提交、合并、推送由脚本做。类图见 [code-skill.html](../../c4-model/wiki/code-skill.html)，
方案见 [wiki-design.html](../../agent-platform/doc/design/wiki-design.html) 第 9 到 11 章。

| 目录 | 内容 |
|---|---|
| `package/` | 发布出去的内容。`scripts/*.py` 是三个脚本，`scripts/wikiskill/` 是实现，只用 Python 标准库 |
| `pack.py` | 打包：把 `package/` 和公共库 `atlas_gitdoc`（更新链接、撤销的规则，和 Wiki 服务共用）放到一起 |
| `tests/` | 用本地的裸仓库跑真 Git |

## 发布

技能市场的命令在技能服务里（`kubectl -n atlas-system exec deploy/atlas-skill -- …`），先打包，再把目录拷进 Pod：

```bash
python wiki/skill/pack.py /tmp/wiki
kubectl -n atlas-system cp /tmp/wiki <atlas-skill 的 Pod>:/tmp/wiki
python -m atlas_skill market publish /tmp/wiki            # 发布到技能市场
python -m atlas_skill market install --tenant <企业> wiki  # 给已有的企业装
```

技能的名称必须是 `wiki`：对话页按这个名称判断要不要显示「Wiki」目录和改动（`packages/chat-ui/src/references/wiki.ts`），
启用了它的智能体也按这个名称自动带上三个工具（见下面）。

三个工具（查找、读取、准备修改）是平台服务 `wiki`，登记文件 `deploy/server/mcp-wiki.yaml`。智能体启用这个技能就自动带上，不用另外勾选；
哪个技能带哪个平台服务，是 Agent 服务的系统参数 `skill.platform_services`。
新企业的通用助手默认带哪些技能和工具，在运营中心的「新企业初始化」里配。

## 沙箱里要有什么

- Python 3.11 以上、Git、[Git LFS](https://git-lfs.com)、LibreOffice、python-docx、openpyxl、python-pptx、poppler-utils。
  默认沙箱和命令行智能体的镜像用 `docker/sandbox/office.sh` 装好了。没有 Git LFS 时不能读写大文件，没有 LibreOffice 时不重算公式。
- 环境变量 `ATLAS_THREAD_ID`（每段对话一个目录）、`ATLAS_AGENT_NAME`（提交记录里的「由谁修改」）、`ATLAS_LOCALE`（提交标题用什么语言写，没有就用中文）：Agent 服务给每条命令带上。
- 访问令牌不在沙箱里，由沙箱的出口加上。

项目拉到 `/repos/wiki/<对话>/<项目>`。沙箱收回以后就没了，下次重新拉取。

## 测试

```bash
uv run pytest wiki/skill/tests
```

大文件的测试要真的 Git LFS 和 Git 服务，不在单元测试里。
