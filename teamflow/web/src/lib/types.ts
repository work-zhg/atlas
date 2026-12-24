/** 接口的返回形状：由后端生成（@atlas/api-types），这里只起页面上用的名字。uuid 都是字符串，时间都是 ISO 字符串。 */
import type { MeOut, TeamMemberOut } from "@atlas/api-types/teamflow";

export type { Level } from "@atlas/web-core";
export type {
  AgentCandidateOut as AgentCandidate,
  AgentCardOut as AgentCard,
  BindingOut as Binding,
  Category as MarketCategory,
  EventOut as ProcessEvent,
  FieldOut as FormField,
  FieldType,
  FormDef,
  FormFieldOut as FormFieldView,
  FormOut as FormView,
  GrantOut as TeamGrant,
  InstructionOut as Instruction,
  Issue,
  MarketOut as MarketTemplate,
  MeOut as Me,
  NodeDetailOut as NodeDetail,
  NodeOut as NodeRow,
  NodeSpec,
  NodeStatus,
  NotificationOut as Notification,
  PersonOut as Person,
  ProcessDetailOut as ProcessDetail,
  ProcessNodeOut as ProcessNode,
  ProcessOut as Process,
  ProcessRow,
  ProcessStatus,
  ProjectDetailOut as ProjectDetail,
  ProjectOut as Project,
  ProjectRow,
  ReviewRule,
  ReviewSpec,
  ReviewWithFilesOut as Review,
  RuleOut as FormRule,
  SessionOut as NodeSession,
  SpaceEntryOut as SpaceEntry,
  SpaceOut as SpaceListing,
  Step,
  StructureOut as Structure,
  SubmissionOut as Submission,
  TeamAgentOut as TeamAgent,
  TeamChannelsOut as TeamChannels,
  TeamMemberOut as TeamMember,
  TeamMembersOut as TeamMembers,
  TeamOut as Team,
  TemplateCardOut as TemplateCard,
  TemplateOut as Template,
  TodoOut as Todo,
  VoteOut as Vote,
} from "@atlas/api-types/teamflow";

export type MarketLevel = MeOut["market"];
/** 团队里能授的级别：没有「无」 */
export type TeamLevel = TeamMemberOut["level"];
/** 阶段：发起，或者某个节点（发起不混进节点 id） */
export type FormStage = { stage: "start" } | { stage: "node"; node: string };

/** 表单违规：422 FORM_INVALID 的 details.violations（错误响应的 details 不在接口说明里） */
export interface FormViolation {
  field: string;
  rule: string;
  message: string;
}
