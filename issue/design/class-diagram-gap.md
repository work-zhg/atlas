# 类图和代码逐图对照

2026-12-23 重新核对，分支 `refactor/align-c4`（未提交）。

**结果**：178 张代码图、1428 个框。上一次有 423 个类在代码里找不到，现在只剩 11 个，都是还没做的功能，图上已标「还没有实现」：

| 图 | 没有实现的类 | 说明 |
|---|---|---|
| `infra-platform/code-jobs` | `ClusterRunner`、`JobExecutor`、`JobSettings`、`JobRepository`、`JobDefinition`、`Trigger`、`JobRun` | [D21](D21-cluster-jobs-missing.md)，以后做 |
| `teamflow/code-inbox` | `WeComChannel`、`DingTalkChannel`、`EmailDigest` | [D22](D22-teamflow-notify-channels.md)，以后做 |
| `agent/browser/code-browser-daemon` | `SecretFiller` | 占位符代填，设计里就写着以后做 |

## 怎么处理的

- **有实际规则或行为的**：代码补成类，对外行为不变。
- **只是名字不同的**：以代码里的名字为准改图。
- **图不合理的**（重复建模、没有行为、已经取消）：先改图，合并进所属的类或去掉。
- **接口网关的 Lua 模块和 Nginx 配置**：不是类，图上改用真实的模块名、文件名。

## 怎么算的

取每张代码图里图内的类（不含图外的），在这张图对应的服务（或公共库）里找同名的类、类型或常量；只在别的服务里有同名的也算没找到。

**方法也核对了一遍**：图上能解析出名字的约 3000 个公开方法，都能在代码的同名类（含基类）里找到。例外只有 D21 的定时任务接口，和沙箱基座的 `pause` / `resume`（图上本来就标了「未接入」）。参数和返回值没有逐个核对。Lua、Nginx 配置和 TypeScript 的类没有核对方法。

这一遍里，实体自己的状态变更（设备的默认与吊销、凭据换机密和启停、会话改名、索引版本的切换、文档暂停与重新排队、批次结算、开通操作的完成与作废、分析库连接的修改与撤销）按图收回到了实体的方法里。运行、数据平台任务这类要按条件更新（防止多个实例互相覆盖）的状态，仍然由仓储用一条 SQL 改，图已改成这样；其余只是改了名、或本来就放在服务和仓储里的，按代码改图。

| 系统 | 图 | 框 | 没实现 |
|---|---|---|---|
| agent | 83 | 645 | 1 |
| modelgateway | 16 | 103 | — |
| teamflow | 11 | 100 | 3 |
| knowledge | 9 | 80 | — |
| dataplatform | 8 | 71 | — |
| infra-platform | 7 | 66 | 7 |
| report | 7 | 58 | — |
| mcpgateway | 6 | 55 | — |
| kms | 7 | 55 | — |
| opscenter | 5 | 51 | — |
| coderepo | 6 | 47 | — |
| skill | 6 | 41 | — |
| memory | 4 | 32 | — |
| apigateway | 3 | 24 | — |
