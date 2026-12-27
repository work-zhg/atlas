# 跑集成测试

用例怎么写见[指南](../../docs/guides/integration-test.md)，这里只说怎么跑。测试程序在自己的电脑上，用本机的 Chrome 打开部署好的平台；大模型用平台上配好的真实模型，不用假的。

| 文件 | 做什么 |
|---|---|
| `atlas_itest/` | 各产品的测试共用的部分：登录、开临时企业、查库、截图、整页走查 |
| `run.sh` | 在自己的电脑上：装依赖、开临时企业、跑用例、关企业 |
| `server.sh` | 在服务器上：建只读数据库账号，起假的 MCP 服务和测试用的 Gitea，测完删掉 |
| `issues.md` | 发现的问题 |
| `runs/` | 每一轮的执行记录 |

## 准备

1. 和负责人说好时间，确认服务器可用内存大于 1 GB、磁盘低于 85%，默认模型能对话。
2. 服务器上跑 `server.sh grant <放口令的文件>` 和 `server.sh fakes`。跑代码仓库的用例时，再用 `gitea admin user create` 在两台 Gitea 里各建一个管理员。
3. 本机到服务器开一条 SSH 隧道，把数据库转到 `127.0.0.1:15432`。
4. 写配置文件，权限设成 600，放在仓库外面，用 `ITEST_CONFIG` 指向它：

   | 字段 | 写什么 |
   |---|---|
   | `base_url` | 平台的地址 |
   | `work_dir` | 放截图、临时企业账号的目录，在仓库外面 |
   | `db_host`、`db_port`、`db_user`、`db_password` | 隧道和只读账号 |
   | `platform_password` | 平台管理员的密码。开关企业、跑运营中心的用例要用，测完删掉 |
   | `chat_model` | 用哪个模型，不写就是默认的 |
   | `tools_url`、`tools_token` | 假的 MCP 服务 |
   | `gitea` | 两台测试 Gitea 的地址、端口和管理员 |
   | `server_shell` | 一个脚本，把第一个参数当命令在服务器上执行。对照原始日志、内存、磁盘时用 |

5. `run.sh setup`，再开临时企业。标签 `agent` 给智能体平台，`flow` 给 TeamFlow，`jia` 给其他产品，`yi` 空着，用来验证企业之间隔离：

   ```bash
   infra-platform/itest/run.sh open agent itest-0101-c 甲管理员 "页面测试丙（临时）" atlas,skill,mcp-gateway,model-gateway,memory
   ```

## 跑

```bash
infra-platform/itest/run.sh test usercenter jia page               # 一个产品的全部页面用例
infra-platform/itest/run.sh test agent-platform agent page -k run_p01 -s
infra-platform/itest/run.sh test opscenter page                    # 用平台管理员跑，不用标签
```

- 截图和失败原因在 `<work_dir>/report/<产品>/`，文件名以用例编号开头。每条都要看截图，不能只看通过没有。
- 要模型的用例一次只跑一个产品：每个企业每分钟能调模型的次数有限。
- 运营中心的 `TNT-P12` 要单独跑，别的用例同时开关企业会让数量对不上。
- 用例要查新的表时，加到这个产品的 `tests/tables.txt`，在服务器上再跑一次 `server.sh grant`。
- 用真实模型，回答的文字和用量每次不一样：核对页面、数据库和模型平台的调用记录对得上，不核对原文。

## 收尾

1. `run.sh close <标签>` 关掉每个临时企业。
2. 服务器上跑 `server.sh clean`，删掉放口令的文件。
3. 停掉隧道，删掉配置里的平台管理员密码。报告里可能有临时企业的 Key，不要提交。
4. 新问题记进 [issues.md](issues.md)，执行记录写到 `runs/<日期>.md`，页面用例的写到 `runs/<日期>-page.md`。
