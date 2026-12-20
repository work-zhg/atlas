/** 用户中心的地址（同源路径，构建时可换） */
export const UC_API_BASE = (process.env.NEXT_PUBLIC_UC_API_BASE ?? "/uc").replace(/\/+$/, "");
export const UC_UI_BASE = (process.env.NEXT_PUBLIC_UC_UI_BASE ?? "/uc-ui").replace(/\/+$/, "");

/** 用户中心的个人中心：个人资料、改密码。各应用头像菜单里的「个人中心」都去这里 */
export function ucProfileUrl(): string {
  return `${UC_UI_BASE}/me`;
}
