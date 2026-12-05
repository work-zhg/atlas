"""凭据组件（c4-model/agent/credentials/code-credentials.html）：智能体在沙箱里干活要用的凭据。

五种类型（SSH 密钥、令牌、账号密码、环境变量、文件），三级归属（租户的共享凭据、人、数字员工），
同一个槽主体自己的覆盖共享的。六个领域，依赖只往一个方向：

    repo（代码仓库账号）、delivery（下发） → effective（生效） → store（凭据库） → kinds（类型）
    → sites（网站与主机信任）

    store      保管和管理：判权、占槽、KMS 加密；删除、换新发领域事件
    kinds      五种凭据怎么校验、占哪些槽、怎么下发；认私钥、生成 SSH 密钥
    sites      可选网站；SSH 主机第一次用时记住主机公钥，每天复查
    effective  一个主体这一轮实际用哪些（只看主体，不看智能体和会话）
    delivery   每轮交给沙箱：HOME 文件、命令环境、egress 注入，和工具输出的打码规则
    repo       对接 coderepo：显示账号、为数字员工建账号、登记公钥

交给沙箱的只有沙箱基座的三个值对象（HomeSecrets、SandboxEnv、CredentialBinding），沙箱不认识凭据。
平台自己用的密钥（模型 Key、MCP Key、沙箱令牌）不归这里；本机 CLI 智能体用电脑自己的凭据。

★ 包本身不导出东西：各领域要连库、连 KMS，用到时从子包导入。
"""
