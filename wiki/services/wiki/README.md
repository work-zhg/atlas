# Wiki

企业的文件库：Markdown、Word、Excel、PPT、PDF、图片放在一起，打开就能找到、看懂。文件和全部历史只存在 Git 仓库里，一个项目就是一个仓库；
Wiki 管项目、成员、预览、搜索、修改记录和撤销。没有编辑器：上传、重命名、删除在页面上点，改内容在智能平台的对话里做，会用 Git 的在本机改。

方案 `agent-platform/doc/design/wiki-design.html`；原型 `agent-platform/doc/prototype/wiki.html`；C4 图 `c4-model/wiki/`。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_wiki`（领域：access / projects / members / repo / content / preview / search / changes / conversations / ops；入口 api/） | `wiki/services/wiki/` |
| 界面 wiki-ui（Next.js，basePath `/wiki-ui`）：项目列表；阅读（目录、预览、修改记录、项目设置） | `wiki/web/` |
| 公共库：提取文字 `atlas_doctext`（和知识库共用），链接改写、合并、撤销的算法 `atlas_gitdoc` | `infra-platform/libs/doctext/`、`infra-platform/libs/gitdoc/` |
| 部署 | `deploy/services/wiki.yaml`；文档转换 `deploy/local/50-converter.yaml`；页面在 `deploy/images.yaml` 的 `sites`；网关 `infra-platform/gateway/routes.yaml` |

它依赖三个系统：**用户中心**判断级别、存成员授权；**代码仓库**建仓库、读写文件、设 Git 角色、转来推送通知（Wiki 自己不认识 Gitea、GitLab）；
**文档转换**（Gotenberg）把 Word、PPT 转成 PDF，没有它只是这两类不能预览。

## 在本机跑

```bash
make up                                 # PostgreSQL、Redis、对象存储
uv run python -m atlas_wiki migrate
uv run python -m atlas_wiki serve       # http://localhost:8180
pnpm --filter atlas-wiki-web dev        # http://localhost:3800
```

要用户中心和代码仓库在跑，代码仓库里要有一台平台的 Gitea（见 `coderepo/services/coderepo/README.md`）。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库、Redis、对象存储的地址，端口） | 本机 `config/wiki.yaml`，照 `config/wiki.example.yaml` 写；集群里 `deploy/local/config/wiki.yaml` |
| 系统参数（见下面的「系统参数」） | 本机 `python -m atlas_wiki params list` 看有哪些；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/wiki.json` |
| 机密 | 数据库、Redis、对象存储的账号，运营接口的密钥：`deploy/services/wiki.yaml` |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 一直「创建中」，或「创建失败」 | 失败的原因写在 `wk_project.error`，页面上也有；断了会每 30 秒接着做。再看代码仓库服务的日志 |
| 页面顶部「Git 服务连接失败」 | 代码仓库服务、Gitea 通不通。这时给的是上次读到的内容，恢复后自动变回来 |
| 加了成员，网页能改，本机推不上去 | 项目设置的「成员」里有没有「Git 同步失败」和原因；进度在 `wk_role_sync`。每分钟自动重试；每 5 分钟取一次用户中心的名单，每小时和 Git 核对一次 |
| 在本机拉取时说「没能开通账号」 | 只有企业自己接入的代码仓库会出现：邮箱已经被另一个账号用了，要在代码仓库里把那个账号关联给本人 |
| Word、PPT 一直「正在生成预览」 | 转换组件在不在（`kubectl -n atlas-converter get pods`）；LibreOffice 一次只转一个，排队时会慢 |
| Word、PPT「无法预览」 | 文件加密、损坏，或转换超过 `preview.convert_seconds`；同一个版本不会再转，上传新版本就重新转 |
| 本机推送以后搜不到 | `wk_index` 里这个项目处理到了哪次提交；推送通知没到也会每 5 分钟补一次。通知走代码仓库的 `POST /hooks/v1/…` |
| 对话里改完，回复下面没有改动 | 这段对话有没有在 `wk_conversation_project` 里：没有就是「准备修改」没带上 `X-Thread-Id`。有的话看那次提交的说明末尾有没有 `Conversation:`，没有就是沙箱里缺 `ATLAS_THREAD_ID` |
| 打开大文件是几行文字（`version https://git-lfs…`） | 代码仓库没认出这是 LFS 的取件单，或 Gitea 上没有这份内容 |
| 提示「项目正在保存其他修改」 | 同一个项目的保存排着队，等了 30 秒还没轮到，或连续 3 次被 Git 推送抢先。正常一次一两秒；一直这样就看代码仓库服务和 Gitea 是不是慢了，再看有没有程序在不停地推送 |
| 停了用户中心 | 判断不了级别，页面一律打不开；本机推送不受影响 |

★ 对象存储里 `{企业}/_wiki/` 下面的都是缓存，删了会重新取；**例外是 `staged/`**，那是用户刚上传、还没提交的文件，超过一天才清。

## 接口

| 谁来调 | 接口 |
|---|---|
| 页面、智能体（经网关 `/wiki/v1/…`） | 项目 `GET、POST /v1/projects`、`GET、PATCH、DELETE /v1/projects/{id}`、`/counts`、`/archive`、`/retry`；使用已有仓库 `/v1/repo-choices`；阅读 `/tree`、`/preview`、`/raw`、`/converted`、`/text`；修改 `PUT /v1/uploads`、`/files/{upload,replace,rename,delete}`；记录 `/history`、`/commits/{commit}/diff`、`/commits/{commit}/standing`（现在是不是已撤销）、`/commits/{commit}/revert`；一段对话的改动 `GET /v1/conversations/{thread}/changes`；成员 `/members`，仓库里现在的成员 `/members/git`；搜索 `GET /v1/search`；本机 `/clone` |
| 智能体修改之前 | `POST /v1/projects/{id}/checkout`：当场确认能不能改，给出仓库地址；请求头 `X-Thread-Id` 是哪段对话，记下来给对话页找改动用 |
| 代码仓库服务（集群内，`X-Caller-App: coderepo`） | `POST /internal/v1/pushes`：有人推送了 |

`GET /v1/search` 是页面、对话页的目录、智能体的「查找」共用的；`agent_uid` 写数字员工时，只给本人和它都看得到的。

## 级别

| 级别 | 能做什么 | Git 里的角色 |
|---|---|---|
| 只读（公开项目对全企业） | 看、搜、下载、拉取 | Read |
| 读写 | 上传、重命名、删除、撤销、推送，在对话中修改 | Write |
| Owner | 改名称、可见范围、成员，归档 | Admin |

看用 30 秒内查过的级别；修改每次当场问用户中心。推送由 Git 按同步过去的角色再判断一次。

## 用户中心登记

代码里只用到下面的编码，不往用户中心写应用目录。由运营人员在运营中心「系统 → 应用管理」里录入，编码必须一致。

| 应用编码 | 名称 | 英文名称 | 入口地址 |
|---|---|---|---|
| `wiki` | Wiki | Wiki | `/wiki-ui/` |

| 数据编码 | 名称 | 英文名称 | 说明 |
|---|---|---|---|
| `WikiProject` | Wiki 项目 | Wiki projects | 数据 id 是项目编号；建项目时自动登记，建的人是 Owner |

| 操作码 | 英文名称 | 角色（建议） | 能做什么 |
|---|---|---|---|
| `project:create` | Create projects（模块 Projects） | 全体员工 | 新建项目 |

## 运营中心登记

系统 `wiki`，能力 `lifecycle`、`settings`、`jobs`，模块数据编码 `OpsWiki`（`deploy/local/params/opscenter.json`）；运营密钥是 Secret
`atlas-ops-keys` 的 `wiki`（`secrets.sh` 建）。关闭企业时排在代码仓库前面。

## 系统参数（运营中心「系统 → 系统参数」里改）

| 键 | 默认 | 说明 |
|---|---|---|
| `limit.file_mb` | 100 | 单个文件最大多少 MB。调大要连网关的上传上限（`large_upload.conf`）一起改 |
| `limit.files` | 5000 | 一个项目最多多少个文件 |
| `preview.source_kb` | 1024 | 文本文件最多显示前多少 KB；CSV 也只读这么多 |
| `preview.sheet_rows`、`preview.sheet_cols` | 2000、100 | 表格每个工作表最多显示多少，CSV 算一个工作表 |
| `preview.convert_seconds` | 60 | 一次转换最多多少秒 |
| `preview.convert_slots` | 2 | 同时最多转几个，全部副本共用 |
| `preview.warm_files` | 5 | 一次提交里的 Office 文件不超过这么多个就提前转好 |
| `search.max_chars` | 200000 | 搜索最多收录一个文件的前多少个字 |
| `search.max_file_mb` | 20 | 更大的文件只能按文件名搜 |

`uc.*`、`coderepo.*`、`preview.converter_url`、`internal.coderepo_caller`、`commit.mail_domain` 是依赖的地址和编码，重启生效。

## 使用已有的仓库

新建项目时可以选企业已经接入代码仓库的仓库，只列本人是 Owner 的，看的是仓库里现在的角色。仓库里的成员按角色写进用户中心，之后以用户中心为准；
对不上企业成员的账号不导入也不删，在项目设置的「成员」里列出来。文件一个都不改。和平台新建的仓库有两处不同：

- **没有「全体成员」团队**，公开项目也只能逐个人给：谁第一次在本机拉取，就给他建账号、设只读，项目改成私有时去掉（`wk_synced_member.visitor`）。没有账号的成员先记着（`waiting`），不算同步失败
- **推送规则由仓库自己定**：默认分支不许直接推送时，在网页和对话里也不能改。每小时读一次，记在 `wk_project.push_rule`

现在只支持 Gitea：GitLab、GitHub 的读写文件，代码仓库服务还没有做，选仓库时会说明。企业自己接入的 Gitea 上，账号没有分配访问令牌，智能体要改这样的项目，
本人先在代码仓库里添加令牌或公钥。

## 还没有验证的

文档转换、集群里的部署清单还没有在真的集群里跑过；代码仓库和真的 Gitea 一起验证过。

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-wiki -- …`）

```bash
python -m atlas_wiki migrate   # Pod 的 initContainer 也会跑
```

## 测试

```bash
uv run pytest -q wiki/services/wiki/tests
uv run pytest -q infra-platform/libs/doctext/tests
uv run pytest -q infra-platform/libs/gitdoc/tests
pnpm --filter atlas-wiki-web test
```
