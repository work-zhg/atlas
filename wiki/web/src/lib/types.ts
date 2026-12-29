export type {
  DoneOut as Done,
  FileDiffOut as FileDiff,
  FileKind,
  FileOut as WikiFile,
  HistoryOut as History,
  HitOut as Hit,
  IssueOut as SyncIssue,
  LineOut as Line,
  MeOut as Me,
  MemberOut as Member,
  PreviewOut as Preview,
  ProjectOut as Project,
  RepoPreviewOut as RepoPreview,
  SheetOut as Sheet,
  TreeOut as Tree,
  Visibility,
} from "@atlas/api-types/wiki";
import type { MemberOut } from "@atlas/api-types/wiki";

export type GrantLevel = MemberOut["level"];
