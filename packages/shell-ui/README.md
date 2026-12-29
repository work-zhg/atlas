# @atlas/shell-ui

应用外壳，各应用一个样子：

- `ConsoleFrame`：顶栏（品牌、一级菜单、切换应用、头像）加左侧二级菜单。一级菜单下只有一页时不出左侧栏；`bare` 用于自己排版的页面（报表平台的看板和编辑器），只出顶栏。
- `AppSwitcher`：切换应用。列出我能访问、登记了入口地址的应用（用户中心 `GET /api/v1/me/apps`），用户中心放第一个；`extra` 可以多放几个不在用户中心登记的。
- `ucProfileUrl()`：用户中心的个人中心（个人资料、改密码）。头像菜单里的「个人中心」都去这里。
- `UserAvatar`：「我」的头像。中文名取最后一个字、英文名取首字母大写。

```tsx
<ConsoleFrame app="report" title="报表平台" icon="chart" home={{ href: "/boards" }}
  menus={[{ label: "密钥", icon: "key", pages: [{ href: "/keys", label: "密钥", icon: "key" }] }]}
  user={{ name: me.name }}>
  {children}
</ConsoleFrame>
```

登录、有没有权限由应用自己先判，都过了再画外壳。地址都是同源路径，构建时可换：`NEXT_PUBLIC_UC_API_BASE`（用户中心接口，默认 `/uc`）、`NEXT_PUBLIC_UC_UI_BASE`（用户中心前端，默认 `/uc-ui`）。

颜色、尺寸用 `@atlas/ui/src/theme/tokens.css` 里的变量，用外壳的应用要引入它。
