# @atlas/shell-ui

各应用（Atlas、AI TeamFlow、报表平台、代码仓库……）顶栏共用的部分：

- `AppSwitcher`：切换应用。列出我能访问、登记了入口地址的应用（用户中心 `GET /api/v1/me/apps`），用户中心放第一个。
- `ucProfileUrl()`：用户中心的个人中心（个人资料、改密码）。头像菜单里的「个人中心」都去这里。
- `UserAvatar`：顶栏「我」的头像。中文名取最后一个字、英文名取首字母大写，平台主色，各应用一个样子。

地址都是同源路径，构建时可换：`NEXT_PUBLIC_UC_API_BASE`（用户中心接口，默认 `/uc`）、`NEXT_PUBLIC_UC_UI_BASE`（用户中心前端，默认 `/uc-ui`）。

不带样式依赖（只用 antd 和内联样式），没有加载 chat-ui 主题的应用也能直接用。
