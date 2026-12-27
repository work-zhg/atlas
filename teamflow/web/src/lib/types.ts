import type { MeOut, TeamMemberOut } from "@atlas/api-types/teamflow";

export type { Level } from "@atlas/web-core";
export type {
  AgentCandidateOut as AgentCandidate,
  AgentCardOut as AgentCard,
  AgentOut as TeamAgent,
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
  DeptOut as Dept,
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
export type TeamLevel = TeamMemberOut["level"];
export type FormStage = { stage: "start" } | { stage: "node"; node: string };

export interface FormViolation {
  field: string;
  rule: string;
  message: string;
}
