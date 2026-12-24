/** 接口的返回形状：由后端生成（@atlas/api-types），这里只起页面上用的名字。时间都是 ISO 字符串。 */
import type { CapabilityOut } from "@atlas/api-types/coderepo";

export type { Level } from "@atlas/web-core";
export type {
  AccountOut as Account,
  AddResultOut as AddResult,
  BlockResultOut as BlockResult,
  CandidateOut as Candidate,
  CapabilityOut as Capability,
  DirectoryPageOut as DirectoryPage,
  DirectoryRowOut as DirectoryRow,
  GroupRefOut as GroupRef,
  Health,
  HostInfoOut as HostInfo,
  HostKind,
  InstanceOut as Instance,
  KeyOut as Key,
  LinkState,
  MemberDetailOut as MemberDetail,
  MemberRowOut as MemberRow,
  MemberSource as Source,
  MembersOut as MembersPage,
  MeOut as Me,
  ProjectDetailOut as ProjectDetail,
  ProjectKind,
  ProjectOut as Project,
  ProjectsOut as ProjectsPage,
  RemoteUserOut as RemoteUser,
  RoleOut as Role,
  SubjectOut as Subject,
} from "@atlas/api-types/coderepo";

export type CapabilityKey = CapabilityOut["key"];
