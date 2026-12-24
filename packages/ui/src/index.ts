/// <reference path="./css.d.ts" />
/**
 * @atlas/ui —— 各应用共用的界面规范：主题、列表页（页头、工具栏、表格、卡片网格）、服务端分页。
 *
 * 规范就是这里的组件：页面不直接用 antd 的 Table，不自己写卡片网格和页头（scripts/check_conventions.py 守着）。
 * 样式变量：layout.tsx 里引入 "@atlas/ui/src/theme/tokens.css"。
 */
export { avatarText, colorOf, PersonAvatar } from "./avatar";
export { copyText } from "./clipboard";
export { CardGrid, EmptyState, ItemCard, type ItemCardProps } from "./card";
export { ErrorBox, errorText, reportId } from "./error";
export { CountFilter, ListToolbar, PageHead, type PageHeadProps, SearchInput } from "./head";
export { LOCAL_PAGING, PAGE_SIZE, useDebounced, usePaging } from "./hooks";
export { Icon, type IconName, type IconProps } from "./icon";
export { LoadMore, type LoadMoreProps } from "./load-more";
export { DataTable, type DataTableProps, type RowAction, RowActions } from "./table";
export { atlasTheme, FONT_STACK, palette } from "./theme/antd";
