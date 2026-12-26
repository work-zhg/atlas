# 系统参数的初始值

各服务的系统参数（代码里用 `atlas_appconfig.param()` 声明）**不从环境变量读**，值在各服务的应用配置里，
由运营人员在运营中心「系统 → 系统参数」改。这里每个文件是一个服务部署时的初始值：`{key: 值}`。

- 部署命令把 `<服务>.json` 建成 ConfigMap `atlas-params-<服务>`（换掉 `__PUBLIC_ORIGIN__` 这类占位；指向没装的服务的不写）。
- 服务的 initContainer 跑 `python -m <包> params seed /etc/atlas/params.json`：**只写库里还没覆盖的**，
  运营后来改过的再部署也不动。要改已经生效的值，去运营中心改。
- key 写错（代码里没有声明）`make config-check` 会报；没查出来的 initContainer 直接失败，Pod 起不来，自动退回。
- 看某个服务声明了哪些参数、默认值和说明：`python -m <包> params list`。

只放和代码默认值不一样的：多是这个集群里各服务的地址、这台机器的规格。连自己的库和 Redis 这类部署配置
在 `../config/`，口令和密钥在 K8s Secret。
