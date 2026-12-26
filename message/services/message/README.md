# 消息服务（message）

别的系统经它建机器人、收发消息，不用各自接钉钉。它屏蔽渠道的实现：守连接、认人、投递、拆分格式、限速重试。
它不认识智能体、告警、流程，只记机器人是哪个系统的；一条消息是什么意思由那个系统自己处理。
设计、原理、C4 图见 `c4-model/message/design-message.html`；方案 `agent-platform/doc/design/message-channel-design.html`。

现在能用的：渠道只有**钉钉**，接入的系统有 **Agent 平台**（智能体编辑页的「机器人」）和**监控告警**（给个人发通知）。下面的「还没有做的」列了设计里其余的部分。

| 部分 | 位置 |
|---|---|
| 服务 `atlas_message`（领域：access / accounts / bots / channels / inbound / delivery / outbound / links / ops；console 是管理员页面的查询；入口 api/） | `message/services/message/` |
| 界面 message-ui（Next.js，basePath `/message-ui`）：我的渠道账号；管理员还有机器人、消息记录、账号匹配 | `message/web/` |
| 部署 | `deploy/services/message.yaml`、页面在 `deploy/images.yaml` 的 `sites`；网关 `infra-platform/gateway/routes.yaml` |

一个镜像两个进程：`message` 答接口，`message-connector` 守长连接、处理收到的消息、投递、发送。改接口、重启接口不会断开和渠道的连接。

## 在本机跑

```bash
make up                                      # PostgreSQL、Redis
uv run python -m atlas_message migrate
uv run python -m atlas_message serve         # http://localhost:8170
uv run python -m atlas_message connector     # 另开一个终端；和 serve 同时跑要换一个 http_port
```

要用户中心和 KMS 在跑。`config/message.yaml` 的 `systems` 要写上来调的系统，否则它的请求一律 403。

## 配置在哪

| 要改的 | 在哪改 |
|---|---|
| 启动配置（库的地址、端口、接入的系统 `systems`） | 本机 `config/message.yaml`，照 `config/message.example.yaml` 写；集群里 `deploy/local/config/message.yaml` |
| 系统参数（见下面的「系统参数」） | 本机 `python -m atlas_message params list` 看有哪些，`params seed -` 从标准输入写；部署后在运营中心「系统 → 系统参数」改。初始值 `deploy/local/params/message.json` |
| 机密 | 数据库、Redis 的账号，运营接口的密钥：`deploy/services/message.yaml`。机器人的凭据在所属系统的页面里填，交 KMS 加密存库 |

## 出事先看哪里

通用的几步（按编号查日志、看 Pod、看指标）在 [出事先看哪里](../../../docs/guides/troubleshooting.md)。这里只列它特有的：

| 现象 | 先看 |
|---|---|
| 有人没收到、机器人没回 | 「消息记录」页面打开那条，看处理过程和原因，能重发的可以直接重发 |
| 按人发的通知没到 | 「账号匹配」页面选那个机器人，看这个人为什么没匹配上；改好以后点「重新匹配」 |
| 给机器人发消息没有反应 | 机器人详情的「运行状态」：`未连接` 看 `message-connector` 的日志；`凭据失效` 在机器人详情里更换凭据 |
| 显示已连接，还是没有反应 | 钉钉应用里机器人的消息接收模式是不是 Stream；应用有没有发布、发消息的人在不在可见范围 |
| 收到了，所属系统没有处理 | `msg_delivery` 那一行的状态和尝试次数；`systems` 里的 `receive_url` 从 Pod 里能不能访问 |
| 回答没有发出去 | `msg_outbound`、`msg_send` 的状态和原因：渠道返回的错误原样记在里面 |
| 一直提示要验证 | 系统参数 `accounts.url` 是不是员工能打开的地址；员工有没有开通消息服务（没开通打不开页面） |
| 外部联系人发消息没有回应 | 正常：只给企业内部员工用。单聊里不回，群里会说明 |

★ 日志里不记凭据，也不记说了什么。要看内容查 `msg_inbound`、`msg_outbound`，过了 `retention.content_days` 会清空。

## 接口

| 谁来调 | 接口 |
|---|---|
| 接入的系统（集群内直接调，`X-Caller-App` 写自己的编码） | `GET /v1/channels`；`POST /v1/bots`、`POST /v1/bots/batch`、`PUT /v1/bots/{id}/{credential,options}`、`DELETE /v1/bots/{id}`；`POST /v1/messages`、`POST /v1/messages/batch`、`PUT /v1/messages/live` |
| 管理员（`message:manage`，经网关 `/message/v1/…`） | `GET /v1/bots`、`GET /v1/bots/{id}`、`POST /v1/bots/{id}/{disable,enable,credential,test}`；`GET /v1/records`、`GET /v1/records/{in或out}/{id}`、`POST /v1/records/out/{id}/{resend,settle}`；`GET、POST /v1/bots/{id}/matches`；`GET /v1/options` |
| 员工（经网关） | `GET /v1/me`、`GET /v1/me/accounts`、`POST /v1/me/accounts/{channel}/code`、`DELETE /v1/me/accounts/{channel}` |

系统只看得到自己建的机器人。收到的消息由本服务 `POST` 到那个系统的 `receive_url`，对方回 2xx 才算收下，否则稍后再送，
所以**同一条可能送到两次**，接收的一方要按消息 id 去重。

## 接一个新系统

1. `deploy/local/config/message.yaml` 的 `systems` 加一条：编码、名称、接收地址（集群内）。
2. 那个系统实现接收接口（先存下来再回 2xx，按 id 去重），用 `POST /v1/bots` 建机器人、`POST /v1/messages` 发消息。
   照 Agent 平台的 `atlas_agent/bots/` 写。

只发通知、不收消息的系统，`systems` 里不写 `receive_url`，也不用做第 2 步的接收接口；有人对它的机器人说话，本服务回一句「只发通知」。

## 流式输出和按钮

- **按钮**：消息、通知都可以带 `button`（文字、地址），钉钉用按钮卡片（ActionCard）发，不用建模板。
- **流式输出**：`PUT /v1/messages/live` 每次交到目前为止的全文，返回还要不要继续交、过多久再交；写完用 `POST /v1/messages` 发全文，
  `live` 填同一个编号。更新丢了不补；收尾 3 次不成就改发普通消息。状态在 `msg_live`，失败原因在「消息记录」的处理过程里。

机器人要开流式输出：

1. 在[钉钉卡片平台](https://open-dev.dingtalk.com/fe/card)新建模板，场景选「AI 卡片」，放一个 Markdown 组件、打开流式、绑定变量 `content`，发布后复制模板 ID。
2. 应用开通「互动卡片实例写权限」「AI 卡片流式更新权限」，重新发布。
3. 所属系统的页面里填「AI 卡片模板 ID」（智能体在编辑页的「机器人 → 设置」）；接口是 `PUT /v1/bots/{id}/options`。清空就不再流式输出。

每更新一次调一次钉钉接口，间隔是系统参数 `dingtalk.stream_interval_s`。标准版每月调用次数有限，见设计稿第 7 节。

| 现象 | 原因 |
|---|---|
| 没有卡片，收到的是普通消息 | 没填模板 ID；或创建失败，看「消息记录」那条的「流式输出失败」和原因 |
| 卡片显示失败，另外收到一条普通消息 | 更新被钉钉拒绝：多半是模板的变量名不是 `content`，或没开流式更新权限 |
| 文字更新很慢 | 被钉钉限速，间隔放大到 3 倍；同时使用的人多时把 `dingtalk.stream_interval_s` 调长 |

## 按人发通知

`POST /v1/notices` 给出机器人、员工编号（用户中心的）、标题和正文（标题会显示在正文上面，正文里不用再写），不用先有会话，也不用对方验证过；
`POST /v1/notices/batch` 按编号逐人查结果。同一个编号只发一次。

一个人在渠道里是哪个账号，按下面的顺序找：和这个机器人验证过的账号；用户中心里的手机号。找到的存在 `msg_match`，
**只用来发通知，不能凭它对话**。发不到的在结果里写明原因：

| 原因 | 怎么办 |
|---|---|
| 用户中心里没有这个人，或者已经停用 | 从收件人里去掉 |
| 用户中心里没有填手机号 | 在用户中心补上 |
| 钉钉里没有用这个手机号的员工 | 核对两边的手机号 |
| 钉钉不让按手机号查人 | 在钉钉开放平台给应用开通「根据手机号姓名获取成员信息的接口访问权限」，再发布 |

手机号从用户中心的 `POST /open/v1/users/phones` 取，用户中心的系统参数 `open.phone_apps` 里要有本应用（默认有）。日志不记手机号。

## 加一个新渠道

在 `channels/` 里照 `dingtalk.py` 实现渠道的接口，并登记进渠道清单。渠道的名称、要填的凭据、添加步骤都由它自己给，页面不用改。

## 用户中心登记

代码里只用到下面的编码，不往用户中心写应用目录。由运营人员在运营中心「系统 → 应用管理」里录入，编码必须一致。

| 应用编码 | 名称 | 入口地址 | 说明 |
|---|---|---|---|
| `message` | 消息服务 | `/message-ui/` | 要和机器人对话的员工都要能进：在这里验证自己的渠道账号 |

| 操作码 | 角色（建议） | 能做什么 |
|---|---|---|
| `message:manage` | 消息管理员 | 看本企业全部机器人，停用、启用 |

添加、更换凭据、删除不归这个操作码：由所属系统按自己的权限决定（智能体的机器人只有智能体的所有者能改）。

## 运营中心、KMS 登记

- 运营中心：系统 `message`，能力 `lifecycle`、`settings`，模块数据编码 `OpsMessage`（`deploy/local/params/opscenter.json`）；
  运营密钥是 Secret `atlas-ops-keys` 的 `message`（`secrets.sh` 建）。
- KMS：密钥 `message.bot-credential`，调用方 `message`（加密、解密、换新），写在 `deploy/local/kms-keys.json`。

## 系统参数（运营中心「系统 → 系统参数」里改）

| 键 | 默认 | 说明 |
|---|---|---|
| `accounts.url` | 本机地址 | 「我的渠道账号」页面的地址，回给没验证过的人 |
| `verify.code_ttl_s` | 600 | 验证码多久过期 |
| `verify.max_wrong` | 5 | 同一个渠道账号连续输错几次就先不收 |
| `verify.hold_hours` | 24 | 没验证的人发来的消息留多久，这期间验证通过就自动处理 |
| `retention.content_days` | 7 | 收发的正文留几天，之后清空只留记录 |
| `retention.record_days` | 180 | 收发记录留几天 |
| `match.keep_hours` | 24 | 按手机号找到的渠道账号用多久，过了重新找 |
| `delivery.timeout_s` | 5 | 投递给所属系统等多久 |
| `dingtalk.text_limit` | 4000 | 钉钉一条消息最多多少个字，更长的拆成几条 |
| `dingtalk.stream_interval_s` | 2 | AI 卡片多久更新一次（秒） |
| `channel.timeout_s` | 10 | 调渠道接口的超时，重启生效 |

`uc.base_url`、`uc.app_code`、`uc.authz_ttl_s`、`kms.url` 是依赖的地址和缓存，重启生效。

## 还没有做的

设计稿和原型里有、代码里没有：企业微信；扫码创建机器人；群机器人 webhook；发送额度；渠道、接入系统、接入指南三个页面；
员工的优先渠道；
图片和文件（收到时只说明暂时只能处理文字，语音用钉钉转好的文字）；已送达、已读回执；AI TeamFlow 的接入。监控告警只有发给个人的经本服务，群机器人和邮件还是它自己发。

钉钉的接口按官方文档和官方 SDK 实现，测试用的是替身，**还没有用真实的钉钉企业验证过**。

## 运维命令（`kubectl -n atlas-system exec deploy/atlas-message -- …`）

```bash
python -m atlas_message migrate   # Pod 的 initContainer 也会跑
```

## 测试

```bash
uv run pytest -q message/services/message/tests   # 钉钉是 tests/fake_dingtalk.py
```
