# 用户中心

用户、组织、租户与权限的唯一数据源，也是所有应用统一登录的地方。

- **登录**：员工按企业代码、账号、密码登录，用户中心发一枚 15 分钟的访问令牌（JWT）和一枚 14 天的刷新令牌。API 网关用公钥在本地验访问令牌，
  通过后把 `X-Uid`、`X-Tenant-Id` 写进请求头，不用每个请求都来问用户中心。
- **权限**：分两种。操作码管「能不能做这类事」，经角色授给人、部门、岗位；数据权限管「对哪一条数据」，级别是只读、读写、Owner。
  各应用在服务端调开放接口取一个人的授权快照，在自己那边判。
- **租户**：一个企业一个租户，开通、停用、关闭由运营中心发起。每个数据库会话同一时刻只属于一个企业，漏写条件会报错，不会串到别家。

**设计**：[`c4-model/usercenter/`](../c4-model/usercenter/)，从 `component-server.html` 看起，登录和判权限的过程在 `dynamic/`。

## 组成

| 部分 | 目录 | 说明 |
|---|---|---|
| 后端 | [`services/usercenter/`](services/usercenter/README.md) · `atlas_usercenter` | 登录、组织、人员、应用目录、授权；四组接口（登录、管理、开放、运营）见它的 README |
| 前端 | `web/`（Next.js） | 登录页、自助注册、组织、人员、授权、个人中心 |

其他应用接入：用 Python 的话直接用 [`atlas_ucclient`](../infra-platform/libs/ucclient)，它带好了身份头、错误分类、分批和 30 秒的授权快照缓存。

## 本机开发

```bash
make up                       # 依赖服务，会建 atlas_usercenter 库
make uc-migrate               # 升级库，同步内置应用（用户中心自己的操作、菜单、内置角色）
make uc-bootstrap COMPANY=星海科技 ACCOUNT=admin NAME=管理员 EMAIL=admin@example.com
                              # 第一次：根部门和首个超级管理员（临时密码只输出这一次）
make web-install
make uc-dev                   # 后端 :8030 + 前端 :3100（/api 由 Next 转发到后端）
```
