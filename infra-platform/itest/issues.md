# 集成测试发现的问题

跑集成测试时发现、还没修的问题记在这里。修好以后重跑对应的用例，通过了再把状态改成「已修」并写上日期。

仓库是公开的：不写服务器地址、账号、口令和真实企业的信息。

| 编号 | 用例 | 级别 | 问题 | 状态 |
|---|---|---|---|---|
| 1 | 运营中心 `TNT-A03` | P1 | 并发开通同一个企业代码，关闭以后企业会被重新建出来 | 待修 |
| 2 | 用户中心 `LGN-A02` | P0 | 几个标签页同时刷新登录，有的被判为登录过期 | 待修 |
| 3 | 用户中心 `USR-A04` | P1 | 并发建人会超过人数上限 | 待修 |
| 4 | 用户中心 `USR-A05` | P1 | 同一个人的新建请求同时发两次，第二个返回 500 | 待修 |
| 5 | TeamFlow `FLW-A02` | P0 | 同时提交两次会数据库死锁，返回 500 | 待修 |
| 6 | 智能体平台 `END-A01` | P0 | 发起过流程的企业关不掉，一直卡在 TeamFlow 这一步 | 待修 |
| 7 | 运营中心 `SGN-A03` | P1 | 两个人同时注册同一个企业代码，两边都显示成功，其中一个登录不了 | 待修 |
| 8 | 代码仓库 `INS-A01` | P0 | 「测试连接」能访问集群里的服务和云主机的元数据地址 | 待修 |
| 9 | 用例以外 | P2 | 同时新建两个同名的模型供应商账号，第二个返回 500 | 待修 |
| 10 | 用例以外 | P2 | 开通企业时一个应用都不选，会一直卡在开通中 | 待修 |
| 11 | 用例以外 | P2 | 刚建好的数据集，创建人自己头一秒左右查不了 | 待修 |

## 2026-12-27 这一轮

本轮 102 条接口用例跑了 80 条：8 条失败，48 条没发现问题，24 条没走完全部步骤。有 P0 没过，这一轮不通过。每条用例的结果、没跑的原因见[执行记录](runs/2026-12-27.md)。

消息服务 `ACC-A02` 的前提要改：现在是按企业开通应用，没有「企业开通了、某个人没开通」这种情况。

### 1. 并发开通同一个企业代码，关闭以后企业会被重新建出来

- **怎么复现**：同时发 2 个 `POST /opscenter/api/tenants`，企业代码相同。
- **应该**：1 个 201；另一个 4xx，说明企业代码已存在。
- **实际**：另一个返回 202，说「用户中心暂时连不上，后台会接着建」。它留下一个一直重试的开通操作，重试时的错误是「HTTP 409：企业代码已存在」。第一个企业关闭以后代码释放了，手动触发这个操作重试，企业真的又建了出来。
- **原因**：第二个请求调用户中心失败，被当成可以重试的错误，见 [tenants.py](../../opscenter/services/opscenter/src/atlas_opscenter/tenants.py) 的 `TenantOps.open`。用户中心那一次返回的是 500（在问题 7 留下的操作里看到的），推测和问题 4 一样，是撞上唯一约束。后台重试时明确收到 409，也没有结束这个操作。

### 2. 几个标签页同时刷新登录，有的被判为登录过期

- **怎么复现**：带同一个刷新 Cookie，同时发 5 个 `POST /uc/api/v1/auth/refresh`。
- **应该**：全部 200。
- **实际**：跑了 5 轮，4 轮里有 1 到 3 个返回 401 `REFRESH_INVALID`。同时发 2 个的跑了 3 轮，都正常。
- **原因**：从代码看，会话只记住当前的和上一个令牌（`prev_token_hash`）。宽限期内每次刷新都换一次令牌，换过两次以后，最早那个令牌就查不到了，宽限期（`refresh_grace_s`）不起作用。见 [login.py](../../usercenter/services/usercenter/src/atlas_usercenter/auth/login.py) 的 `refresh`。

### 3. 并发建人会超过人数上限

- **怎么复现**：把企业的人数上限改成现在的人数加 2，同时发 5 个 `POST /uc/api/v1/users`，账号各不相同。
- **应该**：2 个 201，3 个 409 `TENANT_QUOTA_EXCEEDED`。
- **实际**：5 个都是 201，上限 26 人，最后到了 29 人。之后单独再发一个，正常返回 409。
- **原因**：先数人数再插入，中间没有加锁，见 [persons.py](../../usercenter/services/usercenter/src/atlas_usercenter/directory/persons.py) 的 `_check_quota`。

### 4. 同一个人的新建请求同时发两次，第二个返回 500

- **怎么复现**：同时发 2 个内容完全一样的 `POST /uc/api/v1/users`。
- **应该**：1 个 201，1 个 409 `ACCOUNT_EXISTS`。
- **实际**：5 次都是 1 个 201、1 个 500 `INTERNAL`。
- **原因**：先查重再插入，从代码看，两个请求都通过了查重，后插入的撞上唯一约束，没有转成 409。见 [persons.py](../../usercenter/services/usercenter/src/atlas_usercenter/directory/persons.py) 的 `_check_unique`。

### 5. 同时提交两次会数据库死锁，返回 500

- **怎么复现**：第一步开始以后上传一个文件，同时发 2 个 `POST /teamflow/api/v1/processes/{process_id}/nodes/{node_id}/submissions`。
- **应该**：1 个 201，1 个 409 `ALREADY_IN_REVIEW`。
- **实际**：跑了 11 次，8 次正常。有两次两个都是 500，这次提交没有成功；有一次 1 个 201、1 个 500。单独提交跑了 13 次，都正常。
- **原因**：日志里是 `DeadlockDetectedError`。提交时先锁流程，再改节点会话；后台投递指令时先锁节点会话，再锁流程去记事件，两边顺序相反。见 [process/service.py](../../teamflow/services/teamflow/src/atlas_teamflow/process/service.py) 的 `submit` 和 [dispatcher.py](../../teamflow/services/teamflow/src/atlas_teamflow/collab/dispatcher.py) 的 `deliver`。从代码看，只提交一次也可能撞上后台投递。

### 6. 发起过流程的企业关不掉

- **怎么复现**：在企业里用 TeamFlow 发起一条流程，然后停用、关闭这个企业。
- **应该**：10 分钟内全部步骤完成。
- **实际**：TeamFlow 这一步一直失败，运营中心显示「HTTP 502：系统忙不过来了」，手动重试也一样。后面的代码仓库、消息服务、数据平台、报表平台、用户中心都没有清理，企业停在已停用。没有发起过流程的企业能正常关闭。
- **原因**：TeamFlow 删数据之前，要请智能体平台释放流程的文件空间，智能体平台返回 401「请先登录」。从代码看，这是运营接口触发的，请求里没有登录的人。见 [ops.py](../../teamflow/services/teamflow/src/atlas_teamflow/api/ops.py) 的 `delete_external` 和 [agentplatform.py](../../teamflow/services/teamflow/src/atlas_teamflow/agentplatform.py) 的 `release_workspaces`。
- **留下的**：这一轮的临时企业甲（代码以 `itest-` 开头、`-a` 结尾）卡在这里，修好以后重试那个关闭操作就能清掉。

### 7. 两个人同时注册同一个企业代码，两边都显示成功

- **怎么复现**：同时发 2 个 `POST /opscenter/api/v1/signup`，企业代码相同、账号不同。
- **应该**：1 个 201；另一个 4xx，指出是企业代码这一项。
- **实际**：两个都是 201，一个是 `READY`，一个是 `OPENING`。`READY` 的能登录；`OPENING` 的等了 50 秒，登录一直是 401。
- **原因**：和问题 1 是同一处，自助注册也走 `TenantOps.open`。

### 8. 「测试连接」能访问集群里的服务

- **怎么复现**：`POST /coderepo/v1/instances/test`，类型选 Gitea，地址写集群里的服务或者云主机的元数据地址。
- **应该**：说明连不上，不带对方返回的内容。
- **实际**：没有带回对方的内容，但请求真的发出去了。密钥管理的内部地址和元数据地址都返回「没有找到：/version」，数据库返回「对方断开了连接」，没人监听的端口返回「连接失败」，可以用来探测内网有什么。填的令牌也会一起发给对方。
- **原因**：只检查了地址的开头，没有检查解析到哪里，见 [registry.py](../../coderepo/services/coderepo/src/atlas_coderepo/instances/registry.py) 的 `test_spec`。报表平台、MCP 网关会先拦下内网地址。企业自建的 Gitea、GitLab 可能就在内网，修的时候要留一个允许名单。

### 9. 同时新建两个同名的模型供应商账号，第二个返回 500

- **怎么复现**：同时发 2 个名字相同的 `POST /model/api/v1/accounts`。
- **应该**：1 个 201，1 个 409，说明名字已经有了。
- **实际**：碰到 1 次，第二个返回 500 `INTERNAL`。
- **原因**：和问题 4 同一类。日志里是撞上了唯一约束 `uq_gw_account_tenant_uuid_name`，见 [accounts.py](../../agent-platform/services/modelgateway/src/atlas_modelgateway/accounts.py) 的 `_ensure_name_free`。

### 10. 开通企业时一个应用都不选，会一直卡在开通中

- **怎么复现**：`POST /opscenter/api/tenants`，`apps` 传空的。
- **应该**：要么说明至少选一个应用，要么能建完。
- **实际**：返回成功，后台卡在智能体平台这一步，错误是「HTTP 403：这个企业没有开通「Agent 平台」」。操作没结束，企业也停用不了（409）。给它补开应用再重试才建完。
- **原因**：没有开通应用的系统，也排了建数据的步骤。没有细查代码，也没有试只少选一部分应用会怎样。

### 11. 刚建好的数据集，创建人自己头一秒左右查不了

- **怎么复现**：`POST /report/v1/datasets` 建好以后，马上用它 `POST /report/v1/query`。
- **应该**：能查到数据。
- **实际**：3 次都是先返回 `NO_PERMISSION`，说「请联系 甲管理员 授权」，而甲管理员就是创建人自己。1 秒多以后正常。
- **原因**：没有细查，推测是建好以后权限还没刷新。
