# 演示企业

一家共用的企业「星河科技」，里面有同事、数字员工、知识库、流程和看板，给人不注册就体验。改坏了就删掉重建。

脚本只调各平台的接口，从任何一台连得上平台的机器都能跑，线上和私有化环境一样用。

```bash
export DEMO_BASE_URL=https://…          # 平台地址
export DEMO_ADMIN_PASSWORD=…            # 平台企业管理员的密码；企业、账号不是 default、admin 时另设 DEMO_ADMIN_TENANT、DEMO_ADMIN_ACCOUNT
export DEMO_PASSWORD=…                  # 体验账号共用的密码

uv run --script deploy/demo/demo.py up        # 装；账号一分钟内能用，最后让数字员工真的走一遍流程，要十来分钟，看模型快慢
uv run --script deploy/demo/demo.py rebuild   # 删了重建
uv run --script deploy/demo/demo.py down      # 删
```

| 账号 | 企业代码 | 能做什么 |
|---|---|---|
| `guest01`～`guest06` | `demo` | 企业里的全部权限。对话、文件、沙箱各人分开。官网上 05、06 给英文访客，其余给中文访客 |
| `demo.ops` | 平台企业 | 运营中心、密钥管理、监控告警、日志查询、数据平台，只读。看不到「Atlas 运营」：它的系统参数里有上游密钥的原文 |

- 要先有一个对话模型：在模型市场上架，设为新企业默认提供。
- 中途失败就跑 `rebuild`，不接着上次继续。
- 内容都在 [content.yaml](content.yaml)，换掉它就是另一个行业的演示。
- 看板用的是平台自己的用量数据，装好以后第二天才有数。代码仓库、消息服务没有放内容，要自己接实例、填凭据。
- 官网的「直接体验」用固定的密码登录，写在 [website/index.html](../../website/index.html) 里，是公开的；给官网用的环境，`DEMO_PASSWORD` 要和它一致，别的环境自己定一个。
