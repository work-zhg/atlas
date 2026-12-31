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
  ColumnType,
  ConnectionOut,
  ConnectionOut as Connection,
  KindOut as ConnectionKind,
  TableRow as TableInfo,
  TableColumn,
  TestReportOut as TestReport,
  DbKind,
  SslMode,
  DatasetBriefOut as DatasetBrief,
  DatasetColumn,
  DatasetFieldOut as DatasetField,
  DatasetIn,
  DatasetMetric,
  DatasetOut as Dataset,
  DefinitionOut as DatasetDef,
  DataType,
  FieldKind,
  TimeGrain,
  Visibility,
  MeasuredOut as Measured,
  MetricIn,
  Origin,
  RanOut,
  SourceIn,
  ViewOut,
  Condition,
  QueryFailureOut as Failure,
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
export type Grain = NonNullable<DimRef["grain"]>;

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

export const asDashboard = (d: DashboardOut) => d as Dashboard;
