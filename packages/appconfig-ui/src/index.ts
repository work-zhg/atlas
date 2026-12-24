/**
 * @atlas/appconfig-ui —— 应用配置（infra-platform/libs/appconfig，atlas_appconfig）的管理界面。
 *
 * 任何挂了 ConfigRoutes 的应用都能直接嵌入：组件只调用库自带的五个管理接口（列表、查看、改值、历史、
 * 回滚），接口地址由宿主给，登录态是全平台统一的（@atlas/web-core），样式跟着宿主的 antd 主题走。
 *
 *   <AppConfigPanel endpoint={`${API_BASE}/v1/configs`} readOnly={!canEdit} />
 *
 * 宿主要有 antd 5 与 @tanstack/react-query 5（QueryClientProvider）。
 */
export { AppConfigPanel, type AppConfigPanelProps } from "./AppConfigPanel";
export type { ConfigOut, RevisionOut } from "./api";
export { parseType, type ConfigValue, type ValueType } from "./value";
