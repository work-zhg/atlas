/**
 * 接口的返回形状：由后端生成（@atlas/api-types），这里只起页面上用的名字。
 * 只有「怎么画」归前端定（图的画法、看板样式、筛选器的显示方式）：后端原样存取，形状写在这里。
 */
import type {
  BoardFilterOut,
  ChartDataOut,
  ChartFailedOut,
  ChartOut,
  DashboardOut,
  DimRef,
  TimeGrain,
} from "@atlas/api-types/report";

export type {
  ConnectionOut as Connection,
  KindOut as ConnectionKind,
  TableRow as TableInfo,
  TableColumn as ColumnInfo,
  TestReportOut as TestReport,
  DbKind,
  SslMode,
  DatasetBriefOut as DatasetBrief,
  DatasetFieldOut as DatasetField,
  DatasetMetric,
  DatasetOut as Dataset,
  DefinitionOut as DatasetDef,
  DataType,
  FieldKind,
  TimeGrain,
  Visibility,
  ImpactOut as Impact,
  UsageRow as Usage,
  Condition,
  QueryFailureOut as Failure,
  PromqlOut,
  QueryResult,
  ResultColumn,
  Rollup,
  SkippedFilter as Skipped,
  StructuredQuery,
  DashboardBriefOut as DashboardBrief,
  DashboardView,
  MeOut as Me,
} from "@atlas/api-types/report";

export type QueryOut = ChartDataOut | ChartFailedOut;
/** 时间按什么分组 */
export type Grain = NonNullable<DimRef["grain"]>;

// ── 怎么画：前端定、前端用

export type ChartType =
  | "Line"
  | "Area"
  | "Column"
  | "Bar"
  | "Pie"
  | "Scatter"
  | "DualAxes"
  | "Funnel"
  | "Radar"
  | "Heatmap"
  | "Kpi"
  | "Table";

/** 一个指标在这张图里的显示名和格式（不设就按数据类型的默认格式） */
export type NumberFormat = {
  type: "number" | "percent" | "bytes";
  unit?: "none" | "auto" | "k" | "w" | "yi";
  dec?: number;
  sep?: boolean;
  prefix?: string;
  suffix?: string;
};

export type MetricProps = {
  label?: string;
  fmt?: NumberFormat;
};

export type TitleStyle = {
  show?: boolean;
  size?: number;
  color?: string;
  align?: "left" | "center";
  weight?: number;
};

/** 参考线：折线图上画一条横线，指标卡上是超过就变红的那个数 */
export type RefLine = { value: number; label: string };

export type ChartViewSpec = {
  type: ChartType;
  options?: {
    stack?: boolean;
    compare?: "yoy" | "pop" | null;
    spark?: boolean;
    upBad?: boolean;
    legend?: "top" | "bottom" | "none";
    refs?: RefLine[];
  };
  metric_props?: Record<string, MetricProps>;
};

export type CardStyle = TitleStyle & { bg?: string };

export type FilterProps = {
  grain?: TimeGrain;
  default?: unknown;
  mode?: "single" | "multi";
  allow_all?: boolean;
  options?: string[];
  presets?: string[];
};

export type BoardStyle = {
  bg?: string;
  gap?: number;
  cardBg?: string;
  radius?: number;
  border?: boolean;
  shadow?: boolean;
  titleSize?: number;
  titleWeight?: number;
  titleColor?: string;
  titleAlign?: "left" | "center";
};

export type Chart = Omit<ChartOut, "view" | "card_style"> & { view: ChartViewSpec; card_style: CardStyle | null };
export type BoardFilter = Omit<BoardFilterOut, "props"> & { props: FilterProps };
export type Dashboard = Omit<DashboardOut, "style" | "charts" | "filters"> & {
  style: BoardStyle;
  charts: Chart[];
  filters: BoardFilter[];
};

/** 接口给的看板 → 页面用的：「怎么画」的几项按上面的形状看（只有本应用写它们） */
export const asDashboard = (d: DashboardOut) => d as Dashboard;
