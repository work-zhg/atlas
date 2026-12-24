# AI TeamFlow

让数字员工作为团队成员参与团队的流程。团队把「先做什么、再做什么、谁来把关」写成流程模板；项目绑定模板，给每个角色配成员和数字员工；
发起一条流程以后，每个节点是一个数字员工的会话，人在会话里指点，执行人从流程空间里勾文件提交评审，上一步准出、下一步准入以后才往下走。

例：研发一部的「软件研发（标准）」是 需求澄清 → PRD → 技术方案 → 编码与测试用例并行 → 测试执行。「技术方案」由架构师和它的数字员工一起做，
交出去时架构师评审，编码那边再看一遍收不收。

**设计**：[`c4-model/teamflow/design-teamflow.html`](../c4-model/teamflow/design-teamflow.html) 讲原理并列出全部图（一条流程怎么往下走、产出物放在哪、打回怎么办、权限）。

## 组成

| 部分 | 目录 | 说明 |
|---|---|---|
| 后端 | [`services/teamflow/`](services/teamflow/README.md) · `atlas_teamflow` | 模板、项目、流程运行、评审、待办；命令、用户中心登记、依赖的接口见它的 README |
| 前端 | `web/`（Next.js） | 流程、项目、团队、流程市场、我的待办 |
| 状态机用例 | `testdata/flow-cases.json` | 前后端各写了一份「谁等谁」的推导，跑同一份用例 |

## 不归它管的

| 事情 | 归谁 |
|---|---|
| 登录、人员、部门、角色、团队的数据权限 | 用户中心（开放接口） |
| 数字员工（以数字员工为权限的智能体）、会话、对话、流程空间里的文件 | Agent 平台；TeamFlow 只引用、不创建智能体 |
| 对话界面 | 共用的 `packages/chat-ui`，浏览器直连 Agent 平台；只有开新 run 经 TeamFlow，这样它才知道这个 run 属于哪个节点 |

产出物都在流程空间里（Agent 平台的对象存储，挂到沙箱的 `/space`），TeamFlow 只记「第几轮交了哪些文件」和评审意见。

## 本机开发

```bash
make up            # 依赖服务，会建 atlas_teamflow 库
make tf-migrate
make uc-serve      # 用户中心 :8030；第一次还要登记应用目录，见 services/teamflow/README.md
make web-install
make tf-dev        # 后端 :8040 + 前端 :3200（/api 由 Next 转发到后端）
```

登录和身份请求头要经 API 网关才有，要走完整流程时在本机 K8s 里跑全套，见[根 README](../README.md#2-在本机-k8s-里跑全套)。
