# D17 · KMS 只凭请求头认调用方，接受这个风险的前提不成立

**严重程度**：高　**类型**：设计不合理

## 位置

- `c4-model/kms/code-access.html:382`
- `kms/services/kms/src/atlas_kms/access/control.py:42`
- `deploy/server/10-infra.yaml:53`
- `deploy/local/50-kms.yaml:43`
- `deploy/local/38-modelgateway.yaml:48`
- `deploy/local/37-mcpgateway.yaml:39`

## 设计和现状

KMS 看请求头 `X-Caller-App` 决定谁能解密，没有令牌或证书。设计承认能连到 KMS 的 Pod 可以冒充别人，接受它的理由是：「密文在各应用自己的库里，要有那个库的账号才拿得到」。

部署清单里这个前提不成立：所有服务都用同一个 PostgreSQL 账号 `atlas`，它是实例的初始账号，也就是超级用户，密码写在清单里。任何一个服务都能读到其他服务的库。平台服务所在的 `atlas-system`、`atlas-infra` 也没有限制入站的 NetworkPolicy。

已有的防护：经 API 网关来的请求不能加解密；沙箱和会话 Pod 的出站策略不放行到 KMS。

## 影响

平台里任何一个后端服务被攻破，就能读出全部密文，再冒充对应的应用解开：供应商密钥、上游凭据、用户的 SSH 私钥。KMS 的按应用授权形同虚设，只剩审计记录能事后发现。

## 建议

按成本从低到高：
1. 每个服务用自己的数据库账号，只能连自己的库；密码放 Secret。这样设计里的前提才成立。
2. 给 KMS 加入站 NetworkPolicy，只放行需要加解密的应用。
3. 调用方改用 Kubernetes ServiceAccount 令牌认证，请求头不再作为凭据。

代码仓库的内部接口（`X-Caller-App = atlas`）是同一种做法，一起考虑。

只看了仓库里的部署清单，没有核对线上是否另外改过账号或网络策略。
