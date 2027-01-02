import { useState, type ReactNode } from "react";
import { Pressable, StyleSheet, Text, TextInput, View } from "react-native";

import { useDeclineTakeover } from "@atlas/chat-ui/src/api/browser";
import { useApprovalStillPending, useDecideApproval } from "@atlas/chat-ui/src/api/runs";
import type {
  AgentModeData,
  ApprovalMode,
  AskUserQuestionArgs,
  QuestionAnswerData,
  QuestionAnsweredData,
  QuestionSpec,
  TakeoverArgs,
  TakeoverSettledData,
  Todo,
} from "@atlas/chat-ui/src/lib/events";
import { type ArgField, argFields, knownCall } from "@atlas/chat-ui/src/lib/approval-args";
import type { ApprovalOrder } from "@atlas/chat-ui/src/lib/conversation";
import { compactNumber, durationMs } from "@atlas/chat-ui/src/lib/format";
import { ApiError } from "@atlas/web-core";
import { APPROVAL_MODE_LABEL, cliModeLabel, mcpDriftText } from "@atlas/chat-ui/src/lib/labels";
import { loadedLabels } from "@atlas/chat-ui/src/lib/progress";
import type { CompactionMark, Notice, PendingApproval, RunState, SubagentRun } from "@atlas/chat-ui/src/lib/run-reducer";
import { useToolSteps } from "@atlas/chat-ui/src/api/tools";
import { toolLabel } from "@atlas/chat-ui/src/lib/steps";
import { t } from "@/i18n";
import { Markdown } from "@/components/Markdown";
import { Avatar, Button, Icon, Sheet, Spin, Tag, type IconName, type Tone } from "@/components/ui";
import { Rich } from "@/components/Rich";
import { C, F, MONO, R } from "@/theme";
import { useChat } from "./context";

type ExecutionMode = Exclude<ApprovalMode, "plan">;

export function TakeoverCard({
  approval,
  waiting,
  settled,
}: {
  approval: PendingApproval;
  waiting: boolean;
  settled?: TakeoverSettledData;
}) {
  const args = (approval.args ?? {}) as Partial<TakeoverArgs>;
  const decline = useDeclineTakeover();
  const [declined, setDeclined] = useState(false);
  const [note, setNote] = useState("");
  const [showNote, setShowNote] = useState(false);
  const stillPending = useApprovalStillPending(
    waiting && !declined && !settled ? approval.runId : undefined,
    approval.approvalId,
  );
  const canAct = waiting && !declined && !settled && (stillPending.data === true || stillPending.isError);
  const closedElsewhere = waiting && !declined && !settled && stillPending.isSuccess && !stillPending.data;

  const doDecline = () => {
    if (!approval.runId) return;
    decline.mutate(
      { runId: approval.runId, approvalId: approval.approvalId, note },
      {
        onSuccess: () => setDeclined(true),
        onError: (err) => {
          if (err instanceof ApiError && err.status === 409) void stillPending.refetch();
        },
      },
    );
  };

  const result: TakeoverResult | null =
    settled ?? (declined ? { decision: "rejected", note: note.trim() || undefined } : null);

  let status: { tone: Tone; label: string };
  if (result?.decision === "approved") status = { tone: "success", label: t("takeover.handedBack") };
  else if (result?.decision === "rejected") status = { tone: "default", label: t("takeover.declined") };
  else if (result) status = { tone: "default", label: t("takeover.expired") };
  else if (canAct) status = { tone: "warning", label: t("takeover.waitingForYou") };
  else if (closedElsewhere) status = { tone: "default", label: t("card.handled") };
  else if (!waiting) status = { tone: "default", label: t("card.ended") };
  else status = { tone: "default", label: t("card.checking") };

  return (
    <View style={[s.card, canAct && s.cardWarn]}>
      <View style={s.cardHead}>
        <Icon name="globe" size={18} />
        <Text style={s.cardTitle}>{t("takeover.needsYou")}</Text>
        <View style={{ marginLeft: "auto" }}>
          <Tag tone={status.tone}>{status.label}</Tag>
        </View>
      </View>
      <Text style={s.text}>{args.reason || t("takeover.defaultReason")}</Text>
      {args.url ? <Text style={[s.mono, { color: C.ink3, marginTop: 4 }]}>{args.url}</Text> : null}

      {result ? (
        <Text style={[s.text, { marginTop: 8 }]}>{takeoverResultText(result)}</Text>
      ) : canAct ? (
        <>
          <Text style={[s.muted, { marginTop: 8 }]}>
            {t("takeover.useComputer")}
          </Text>
          {showNote ? (
            <>
              <Text style={s.label}>{t("takeover.noteLabel")}</Text>
              <TextInput
                style={s.input}
                multiline
                maxLength={500}
                value={note}
                onChangeText={setNote}
                placeholder={t("takeover.noteExample")}
                placeholderTextColor={C.ink4}
              />
            </>
          ) : (
            <Pressable onPress={() => setShowNote(true)} hitSlop={8}>
              <Text style={s.link}>{t("takeover.writeNote")}</Text>
            </Pressable>
          )}
          <View style={s.btns}>
            <Button style={{ flex: 1 }} loading={decline.isPending} onPress={doDecline}>
              {t("takeover.decline")}
            </Button>
          </View>
          <Text style={s.hint}>{t("takeover.declineNote")}</Text>
        </>
      ) : null}
      {decline.isError && !result ? <Text style={s.error}>{t("card.submitFailed", { message: decline.error.message })}</Text> : null}
    </View>
  );
}

type TakeoverResult = Pick<TakeoverSettledData, "decision" | "note" | "login">;

function takeoverResultText(r: TakeoverResult): string {
  if (r.decision === "approved") {
    const saved =
      r.login?.saved === false
        ? t("takeover.loginNotSaved")
        : r.login?.sites?.length
          ? t("takeover.loginSaved", { sites: r.login.sites.join(t("common.listSeparator")) })
          : "";
    return t("takeover.resultHandedBack", { saved, note: r.note ? t("takeover.yourNote", { note: r.note }) : "" });
  }
  if (r.decision === "rejected") return t("takeover.resultDeclined", { note: r.note ? t("takeover.noteAfter", { note: r.note }) : "" });
  return t("takeover.resultExpired");
}

function titleOf(isPlan: boolean, open: boolean): string {
  if (isPlan) return open ? t("approval.planPending") : t("approval.plan");
  return open ? t("approval.needsYou") : t("approval.operation");
}

export function ApprovalCard({ approval, waiting, order }: { approval: PendingApproval; waiting: boolean; order: ApprovalOrder }) {
  const vocab = useToolSteps();
  const decide = useDecideApproval();
  const [decided, setDecided] = useState<{ decision: "approved" | "rejected"; mode?: ExecutionMode } | null>(null);
  const [feedback, setFeedback] = useState("");
  const [showFeedback, setShowFeedback] = useState(false);
  const isPlan = approval.kind === "plan";
  const modes = approval.executionModes as ExecutionMode[];
  const [planMode, setPlanMode] = useState<ExecutionMode | undefined>(modes[modes.length - 1]);
  const stillPending = useApprovalStillPending(waiting && !decided ? approval.runId : undefined, approval.approvalId);
  const canDecide = waiting && !decided && (stillPending.data === true || stillPending.isError);
  const closedElsewhere = waiting && !decided && stillPending.isSuccess && !stillPending.data;

  const submit = (decision: "approved" | "rejected", mode?: ExecutionMode) => {
    if (!approval.runId) return;
    const reason = feedback.trim();
    decide.mutate(
      {
        runId: approval.runId,
        approvalId: approval.approvalId,
        decision,
        approvalMode: mode,
        feedback: decision === "rejected" && reason ? reason : undefined,
      },
      {
        onSuccess: () => setDecided({ decision, mode }),
        onError: (err) => {
          if (err instanceof ApiError && err.status === 409) void stillPending.refetch();
        },
      },
    );
  };

  const open = waiting && !decided && !closedElsewhere;
  const skipped = order.notRun && decided?.decision !== "rejected";

  let status: { tone: Tone; label: string };
  if (skipped) {
    status = { tone: "default", label: decided ? t("approval.approvedNotRun") : t("step.notRun") };
  } else if (decided?.decision === "approved" && order.behind) {
    status = { tone: "primary", label: t("approval.approvedBehind") };
  } else if (decided?.decision === "approved") {
    status = { tone: "success", label: decided.mode ? t("approval.approvedMode", { mode: APPROVAL_MODE_LABEL[decided.mode] }) : t("approval.approved") };
  } else if (decided) status = { tone: "danger", label: isPlan ? t("approval.sentBack") : t("common.rejected") };
  else if (canDecide) status = { tone: "warning", label: t("approval.waitingForYou") };
  else if (closedElsewhere) status = { tone: "default", label: t("card.handled") };
  else if (!waiting) status = { tone: "default", label: t("card.ended") };
  else status = { tone: "default", label: t("card.checking") };

  return (
    <View style={[s.card, canDecide && s.cardWarn]}>
      <View style={s.cardHead}>
        <Icon name={isPlan ? "list" : "shield"} size={18} />
        <Text style={s.cardTitle}>{titleOf(isPlan, open)}</Text>
        {!isPlan && (
          <Text style={s.muted} numberOfLines={1}>
            {toolLabel(approval.toolName, vocab)}
          </Text>
        )}
        <View style={{ marginLeft: "auto" }}>
          <Tag tone={status.tone}>{status.label}</Tag>
        </View>
      </View>
      {approval.reason && !isPlan ? <Text style={s.text}>{approval.reason}</Text> : null}
      {isPlan ? <PlanView args={approval.args} /> : <ArgsView name={approval.toolName} args={approval.args} />}

      {skipped && order.afterFailure ? <Text style={s.hint}>{t("approval.afterFailure")}</Text> : null}

      {canDecide && isPlan && modes.length > 0 && (
        <>
          <Text style={s.label}>{t("approval.howToRun")}</Text>
          <View style={s.segm}>
            {modes.map((m) => (
              <Pressable key={m} style={[s.segmItem, planMode === m && s.segmOn]} onPress={() => setPlanMode(m)}>
                <Text style={[s.segmText, planMode === m && { color: C.ink, fontWeight: "700" }]}>{APPROVAL_MODE_LABEL[m]}</Text>
              </Pressable>
            ))}
          </View>
        </>
      )}

      {canDecide && approval.acceptsFeedback && (
        showFeedback || isPlan ? (
          <>
            <Text style={s.label}>{isPlan ? t("approval.planFeedback") : t("approval.rejectReason")}</Text>
            <TextInput
              style={s.input}
              multiline
              maxLength={4000}
              value={feedback}
              onChangeText={setFeedback}
              placeholder={isPlan ? t("approval.planFeedbackHint") : undefined}
              placeholderTextColor={C.ink4}
            />
          </>
        ) : (
          <Pressable onPress={() => setShowFeedback(true)} hitSlop={8}>
            <Text style={s.link}>{t("approval.writeReason")}</Text>
          </Pressable>
        )
      )}

      {canDecide && (
        <>
          <View style={s.btns}>
            <Button kind="danger" style={{ flex: 1 }} loading={decide.isPending} onPress={() => submit("rejected")}>
              {isPlan ? (feedback.trim() ? t("approval.suggestChanges") : t("approval.disapprove")) : t("common.reject")}
            </Button>
            <Button
              kind="primary"
              style={{ flex: 1 }}
              loading={decide.isPending}
              onPress={() => submit("approved", isPlan ? planMode : undefined)}
            >
              {t("approval.approve")}
            </Button>
          </View>
          {isPlan && <Text style={s.hint}>{t("approval.planApproveNote")}</Text>}
          {order.following > 0 && <Text style={s.hint}>{t("approval.rejectStops", { count: order.following })}</Text>}
        </>
      )}
      {decide.isError && !decided ? <Text style={s.error}>{t("card.submitFailed", { message: decide.error.message })}</Text> : null}
    </View>
  );
}

function rec(args: unknown): Record<string, unknown> {
  return args && typeof args === "object" ? (args as Record<string, unknown>) : {};
}
function str(a: Record<string, unknown>, key: string): string | undefined {
  const v = a[key];
  return typeof v === "string" ? v : undefined;
}

function PlanView({ args }: { args: unknown }) {
  return <Markdown>{str(rec(args), "plan") ?? ""}</Markdown>;
}

function ArgsView({ name, args }: { name: string; args: unknown }) {
  const a = rec(args);
  const path = str(a, "file_path");
  const [open, setOpen] = useState(false);
  switch (name) {
    case "execute": {
      const command = str(a, "command");
      if (command !== undefined) return <Code>{command}</Code>;
      break;
    }
    case "write_file": {
      const content = str(a, "content");
      if (path === undefined || content === undefined) break;
      return (
        <View>
          <Pressable onPress={() => setOpen((o) => !o)} style={s.row}>
            <Text style={s.mono} numberOfLines={1}>
              {path}
            </Text>
            <Text style={s.muted}>
              {t("approval.fileSize", { count: content.length.toLocaleString(), action: open ? t("common.collapse") : t("approval.expand") })}
            </Text>
          </Pressable>
          {open && <Code>{content}</Code>}
        </View>
      );
    }
    case "edit_file": {
      const before = str(a, "old_string");
      const after = str(a, "new_string");
      if (path === undefined || before === undefined || after === undefined) break;
      return (
        <View>
          <Text style={s.mono}>
            {path}
            {a.replace_all === true ? t("approval.replaceAll") : ""}
          </Text>
          <Text style={s.label}>{t("approval.before")}</Text>
          <Code tint={C.dangerWeak}>{before}</Code>
          <Text style={s.label}>{t("approval.after")}</Text>
          <Code tint={C.successWeak}>{after}</Code>
        </View>
      );
    }
    case "delete":
      if (path !== undefined) return <Text style={s.text}><Rich>{t.rich("approval.deletePath", { path: <Text style={s.mono}>{path}</Text> })}</Rich></Text>;
      break;
    case "task": {
      const brief = str(a, "prompt");
      if (brief === undefined) break;
      return (
        <View>
          <Text style={s.label}>{t("approval.delegateTo")}</Text>
          <Text style={s.text}>
            {str(a, "subagent_type")} {str(a, "description") ? `· ${str(a, "description")}` : ""}
          </Text>
          <Text style={s.label}>{t("approval.taskBrief")}</Text>
          <Code>{brief}</Code>
        </View>
      );
    }
  }
  const known = knownCall(a);
  if (known && known.name !== name) return <ArgsView name={known.name} args={known.args} />;
  return <FieldList fields={argFields(a)} />;
}

function FieldList({ fields }: { fields: ArgField[] }) {
  return (
    <View>
      {fields.map((f, i) => (
        <View key={i}>
          <Text style={s.label}>{f.label}</Text>
          {f.fields?.length ? (
            <View style={s.argGroup}>
              <FieldList fields={f.fields} />
            </View>
          ) : (
            f.text !== undefined && <Code>{f.text}</Code>
          )}
        </View>
      ))}
    </View>
  );
}

function Code({ children, tint }: { children: string; tint?: string }) {
  return (
    <Text selectable style={[s.code, tint ? { backgroundColor: tint } : null]}>
      {children}
    </Text>
  );
}

interface Draft {
  selected: string[];
  other: string;
}

function initialDraft(q: QuestionSpec): Draft {
  return { selected: q.options.filter((o) => o.recommended).map((o) => o.label), other: "" };
}

export function QuestionCard({
  approval,
  waiting,
  answered,
}: {
  approval: PendingApproval;
  waiting: boolean;
  answered?: QuestionAnsweredData;
}) {
  const questions = (approval.args as AskUserQuestionArgs | undefined)?.questions ?? [];
  const decide = useDecideApproval();
  const [drafts, setDrafts] = useState<Draft[]>(() => questions.map(initialDraft));
  const [submitted, setSubmitted] = useState<QuestionAnswerData[] | null>(null);
  const stillPending = useApprovalStillPending(
    waiting && !submitted && !answered ? approval.runId : undefined,
    approval.approvalId,
  );
  const canAnswer = waiting && !submitted && !answered && (stillPending.data === true || stillPending.isError);
  const closedElsewhere = waiting && !submitted && !answered && stillPending.isSuccess && !stillPending.data;
  const setDraft = (i: number, patch: Partial<Draft>) => setDrafts((all) => all.map((d, j) => (j === i ? { ...d, ...patch } : d)));

  const submit = (skip: boolean) => {
    if (!approval.runId) return;
    const answers = drafts.map((d) => (skip ? { selected: [], other: null } : { selected: d.selected, other: d.other.trim() || null }));
    decide.mutate(
      { runId: approval.runId, approvalId: approval.approvalId, decision: "approved", answers },
      {
        onSuccess: () =>
          setSubmitted(
            answers.map((a, i) => ({
              header: questions[i]?.header ?? "",
              question: questions[i]?.question ?? "",
              ...a,
              by: a.selected.length || a.other ? "user" : "skipped",
            })),
          ),
        onError: (err) => {
          if (err instanceof ApiError && err.status === 409) void stillPending.refetch();
        },
      },
    );
  };

  const shown = answered?.answers ?? submitted;
  let status: { tone: Tone; label: string };
  if (answered || submitted) status = { tone: "success", label: t("question.answered") };
  else if (canAnswer) status = { tone: "warning", label: t("chat.waitingAnswer") };
  else if (closedElsewhere) status = { tone: "default", label: t("card.handled") };
  else if (!waiting) status = { tone: "default", label: t("card.ended") };
  else status = { tone: "default", label: t("card.checking") };

  return (
    <View style={[s.card, canAnswer && s.cardWarn]}>
      <View style={s.cardHead}>
        <Icon name="help" size={18} />
        <Text style={s.cardTitle}>{t("question.asksYou")}</Text>
        <View style={{ marginLeft: "auto" }}>
          <Tag tone={status.tone}>{status.label}</Tag>
        </View>
      </View>
      {shown ? (
        shown.length === 0 ? (
          <Text style={s.text}>{answered?.feedback ? t("question.freeform", { feedback: answered.feedback }) : t("question.unanswered")}</Text>
        ) : (
          shown.map((a, i) => (
            <View key={i}>
              <Text style={s.label}>{a.header || a.question}</Text>
              <Text style={s.text}>{answerText(a)}</Text>
            </View>
          ))
        )
      ) : canAnswer ? (
        <>
          {questions.map((q, i) => {
            const d = drafts[i] ?? initialDraft(q);
            return (
              <View key={i}>
                <Text style={s.question}>
                  {q.question}
                  {q.multi_select ? <Text style={s.muted}>{t("question.multiSelect")}</Text> : null}
                </Text>
                {q.options.map((o) => {
                  const on = d.selected.includes(o.label);
                  return (
                    <Pressable
                      key={o.label}
                      style={[s.opt, on && s.optOn]}
                      onPress={() =>
                        q.multi_select
                          ? setDraft(i, { selected: on ? d.selected.filter((x) => x !== o.label) : [...d.selected, o.label] })
                          :
                            setDraft(i, { selected: [o.label], other: "" })
                      }
                    >
                      {q.multi_select ? (
                        <View style={[s.cb, on && s.cbOn]}>{on && <Icon name="check" size={12} color="#fff" strokeWidth={3} />}</View>
                      ) : (
                        <View style={[s.rd, on && s.rdOn]} />
                      )}
                      <View style={{ flex: 1 }}>
                        <Text style={s.optText}>
                          {o.label}
                          {o.recommended ? <Text style={{ color: C.primaryInk, fontSize: F.xs }}>  {t("question.recommended")}</Text> : null}
                        </Text>
                        {o.description ? <Text style={s.muted}>{o.description}</Text> : null}
                      </View>
                    </Pressable>
                  );
                })}
                <TextInput
                  style={s.other}
                  placeholder={t("question.other")}
                  placeholderTextColor={C.ink4}
                  maxLength={500}
                  value={d.other}
                  onChangeText={(t) => setDraft(i, q.multi_select || !t ? { other: t } : { other: t, selected: [] })}
                />
              </View>
            );
          })}
          <View style={s.btns}>
            <Button style={{ flex: 1 }} loading={decide.isPending} onPress={() => submit(true)}>
              {t("question.skip")}
            </Button>
            <Button kind="primary" style={{ flex: 1 }} loading={decide.isPending} onPress={() => submit(false)}>
              {t("common.submit")}
            </Button>
          </View>
        </>
      ) : (
        questions.map((q, i) => (
          <Text key={i} style={s.text}>
            {q.question}
          </Text>
        ))
      )}
      {decide.isError && !submitted ? <Text style={s.error}>{t("card.submitFailed", { message: decide.error.message })}</Text> : null}
    </View>
  );
}

function answerText(a: QuestionAnswerData): string {
  if (a.by === "skipped") return t("question.leftToAgent");
  const parts = [...a.selected, ...(a.other ? [t("question.otherAnswer", { other: a.other })] : [])].join(t("common.listSeparator"));
  return a.by === "recommended" ? t("question.byRecommendation", { parts }) : parts;
}

const SUB_STATUS: Record<SubagentRun["status"], { tone: Tone; label: string }> = {
  running: { tone: "primary", label: t("subAgent.running") },
  ok: { tone: "success", label: t("common.completed") },
  error: { tone: "danger", label: t("common.failed") },
};

const NOT_STARTED = { tone: "default" as Tone, label: t("step.notStarted") };

export function subStatusOf(run: SubagentRun): { tone: Tone; label: string } {
  if (run.status === "error" && run.outcome === "not_run") return { tone: "default", label: t("step.notRun") };
  if (run.status === "error" && run.outcome === "unknown") return { tone: "warning", label: t("step.unknown") };
  return SUB_STATUS[run.status];
}

interface SubAgentCardProps {
  run: SubagentRun;
  sub?: RunState;
  subId?: string;
  root: RunState;
  held?: boolean;
}

export function SubAgentCard({ run, sub, subId, root, held = false }: SubAgentCardProps) {
  const { openSubRun } = useChat();
  const [briefOpen, setBriefOpen] = useState(false);
  const status = held ? NOT_STARTED : subStatusOf(run);
  const steps = sub ? sub.toolCalls.length : 0;
  const hasProcess = (sub?.timeline.length ?? 0) > 0;
  const spoke = sub?.timeline.some((t) => t.kind === "text") ?? false;
  return (
    <View style={s.card}>
      <View style={s.cardHead}>
        <Avatar name={run.name} color="#d97706" size={24} square />
        <Text style={s.cardTitle} numberOfLines={1}>
          {run.name}
        </Text>
        <Text style={s.muted}>{t("subAgent.title")}</Text>
        <View style={{ marginLeft: "auto" }}>
          <Tag tone={status.tone}>
            {run.status === "running" ? status.label : `${status.label} · ${durationMs(run.durationMs)}`}
          </Tag>
        </View>
      </View>
      {run.title && run.title !== run.task ? <Text style={[s.text, { fontWeight: "600" }]}>{run.title}</Text> : null}
      {(run.task || !hasProcess) && (
        <Pressable onPress={() => setBriefOpen((o) => !o)}>
          <Text style={s.label}>{t("subAgent.delegate")}</Text>
          <Text style={s.text} numberOfLines={briefOpen ? undefined : 2}>
            {run.task || t("subAgent.noDescription")}
          </Text>
        </Pressable>
      )}
      {hasProcess && (
        <Pressable style={s.linkRow} onPress={() => openSubRun(run, subId, root)}>
          {run.status === "running" ? <Spin /> : <Icon name="list" size={18} />}
          <Text style={{ flex: 1, fontSize: F.md, color: C.ink2 }}>
            {t("subAgent.process", { steps: steps ? t("subAgent.steps", { count: steps }) : "" })}
          </Text>
          <Icon name="right" size={18} color={C.ink4} />
        </Pressable>
      )}
      {sub?.status === "failed" && sub.error ? <Text style={s.error}>{t("subAgent.failed", { message: sub.error.message })}</Text> : null}
      {sub?.status === "cancelled" ? <Text style={s.muted}>{t("common.canceled")}</Text> : null}
      {run.result && !spoke ? (
        <>
          <Text style={s.label}>{t("subAgent.returned")}</Text>
          <Text style={s.text} numberOfLines={6}>
            {run.result}
          </Text>
        </>
      ) : null}
    </View>
  );
}

export function TodoCard({ todos }: { todos: Todo[] }) {
  if (todos.length === 0) return null;
  const done = todos.filter((t) => t.status === "completed").length;
  return (
    <View style={s.card}>
      <View style={s.cardHead}>
        <Icon name="todo" size={18} />
        <Text style={s.cardTitle}>{t("todo.plan")}</Text>
        <View style={{ marginLeft: "auto" }}>
          <Tag>{`${done}/${todos.length}`}</Tag>
        </View>
      </View>
      {todos.map((t, i) => {
        const isDone = t.status === "completed";
        const doing = t.status === "in_progress";
        return (
          <View key={t.id ?? i} style={s.todo}>
            <View style={[s.todoBox, isDone && s.todoBoxDone, doing && { borderWidth: 0 }]}>
              {isDone ? <Icon name="check" size={13} color="#fff" strokeWidth={3} /> : doing ? <Spin /> : null}
            </View>
            <Text
              style={[
                s.todoText,
                isDone && { color: C.ink4, textDecorationLine: "line-through" },
                doing && { color: C.ink, fontWeight: "600" },
              ]}
            >
              {t.content}
            </Text>
          </View>
        );
      })}
    </View>
  );
}

export function CompactionDivider({ mark }: { mark: CompactionMark }) {
  const [open, setOpen] = useState(false);
  let text: string;
  if (mark.variant === "cleared") {
    text = t("compaction.cleared", { why: mark.reason === "idle" ? t("compaction.idle") : t("compaction.nearlyFull"), count: mark.cleared ?? 0, tokens: compactNumber(mark.tokensFreed ?? 0) });
  } else if (mark.degraded) {
    text = t("compaction.truncated", { count: mark.messagesSummarized });
  } else {
    text = t("compaction.summarized", { why: mark.reason === "overflow" ? t("compaction.overflow") : t("compaction.nearlyFull"), count: mark.messagesSummarized });
  }
  const hasSummary = mark.variant !== "cleared";
  return (
    <View style={s.divider}>
      <View style={s.dividerLine} />
      <Text style={s.dividerText}>
        {text}
        {hasSummary ? (
          <Text style={{ color: C.primary, fontWeight: "700" }} onPress={() => setOpen(true)}>
            {t("compaction.viewSummary")}
          </Text>
        ) : null}
      </Text>
      <View style={s.dividerLine} />
      {open && (
        <Sheet open onClose={() => setOpen(false)} title={t("compaction.summaryTitle")} subtitle={t("compaction.summaryNote", { count: mark.messagesSummarized })}>
          <View style={{ paddingHorizontal: 20, paddingBottom: 16 }}>
            <Text selectable style={[s.text, { lineHeight: 23 }]}>
              {mark.summary || t("compaction.noSummary")}
            </Text>
          </View>
        </Sheet>
      )}
    </View>
  );
}

function Line({ icon, children, tone }: { icon: IconName; children: ReactNode; tone?: "warn" }) {
  return (
    <View style={s.line}>
      <Icon name={icon} size={14} color={tone ? C.warning : C.ink3} />
      <Text style={[s.lineText, tone && { color: C.warningInk }]}>{children}</Text>
    </View>
  );
}

export function NoticeRow({ notice }: { notice: Notice }) {
  switch (notice.type) {
    case "stage.completed":
      return <Line icon="spark">{t("notice.loaded", { names: loadedLabels(notice.data).join(t("common.listSeparator")) })}</Line>;
    case "skill.loaded":
      return <Line icon="spark">{t("notice.loadedSkill", { slug: notice.data.slug, version: notice.data.version })}</Line>;
    case "skill.skipped":
      return (
        <Line icon="warn" tone="warn">
          {t("notice.skillSkipped", { slug: notice.data.slug, version: notice.data.version, reason: notice.data.reason === "revoked" ? t("notice.skillRevoked") : t("notice.skillNotLoaded", { reason: notice.data.reason }) })}
        </Line>
      );
    case "knowledge.skipped": {
      const [what, skipped] = notice.data.set_ids ? [t("notice.knowledgeCollection"), notice.data.set_ids] : [t("common.knowledgeBase"), notice.data.dataset_ids ?? []];
      return (
        <Line icon="book" tone="warn">
          {`${skipped.length > 0 ? t("notice.skipped", { what, count: skipped.length }) : ""}${notice.data.message}`}
        </Line>
      );
    }
    case "memory.skipped":
      return <Line icon="warn" tone="warn">{t("notice.memorySkipped", { message: notice.data.message })}</Line>;
    case "mcp.tool_skipped":
      return <Line icon="plug" tone="warn">{t("notice.mcpServer", { server: notice.data.server, message: notice.data.message })}</Line>;
    case "mcp.tool_drift":
      return (
        <Line icon="plug" tone={notice.data.action === "used" ? undefined : "warn"}>
          {t("notice.mcpTool", { tool: notice.data.tool, action: mcpDriftText(notice.data.action) })}
        </Line>
      );
  }
}

export function ModeBadge({ mode }: { mode: AgentModeData }) {
  if (mode.source === "plan_approved") {
    return <Line icon="check">{t("notice.planApproved", { mode: APPROVAL_MODE_LABEL[mode.effective as ApprovalMode] ?? mode.effective })}</Line>;
  }
  if (!mode.degraded) return <Line icon="shield">{t("notice.cliMode", { mode: cliModeLabel(mode.effective) })}</Line>;
  return (
    <Line icon="warn" tone="warn">
      {t("notice.cliModeDegraded", { requested: cliModeLabel(mode.requested), effective: cliModeLabel(mode.effective), why: mode.effective ? t("notice.modeNotApplied") : t("notice.modeUnsupported") })}
    </Line>
  );
}

const s = StyleSheet.create({
  card: { borderWidth: 1, borderColor: C.line, borderRadius: R.lg, padding: 14, marginBottom: 12, backgroundColor: C.surface },
  cardWarn: { borderColor: C.warnCardLine, backgroundColor: C.warnCardBg },
  cardHead: { flexDirection: "row", alignItems: "center", gap: 8, marginBottom: 8 },
  cardTitle: { fontSize: 14.5, fontWeight: "700", color: C.ink, flexShrink: 1 },
  muted: { fontSize: 12.5, color: C.ink3, flexShrink: 1 },
  label: { fontSize: F.xs, color: C.ink3, marginTop: 10, marginBottom: 4 },
  argGroup: { paddingLeft: 10, borderLeftWidth: 2, borderLeftColor: C.line },
  text: { fontSize: F.md, color: C.ink, lineHeight: 21 },
  mono: { fontFamily: MONO, fontSize: 13, color: C.ink },
  row: { flexDirection: "row", alignItems: "center", flexWrap: "wrap" },
  code: {
    fontFamily: MONO,
    fontSize: 12.5,
    lineHeight: 19,
    color: C.ink,
    backgroundColor: "#f6f7fb",
    borderWidth: 1,
    borderColor: C.line2,
    borderRadius: 10,
    padding: 10,
    marginTop: 2,
  },
  link: { color: C.primary, fontSize: F.sm, marginTop: 10 },
  input: {
    borderWidth: 1,
    borderColor: C.line,
    borderRadius: R.md,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: F.input,
    minHeight: 64,
    textAlignVertical: "top",
    backgroundColor: C.surface,
    color: C.ink,
  },
  btns: { flexDirection: "row", gap: 8, marginTop: 12 },
  hint: { fontSize: F.xs, color: C.ink4, textAlign: "center", marginTop: 8 },
  error: { fontSize: F.sm, color: C.danger, marginTop: 8 },
  segm: { flexDirection: "row", padding: 2, backgroundColor: C.hover, borderRadius: 10 },
  segmItem: { flex: 1, height: 34, borderRadius: 8, alignItems: "center", justifyContent: "center" },
  segmOn: { backgroundColor: C.surface, elevation: 1 },
  segmText: { fontSize: 13.5, color: C.ink3 },
  question: { fontSize: 14.5, fontWeight: "700", color: C.ink, marginTop: 12, marginBottom: 8 },
  opt: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    minHeight: 46,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderWidth: 1,
    borderColor: C.line,
    borderRadius: R.md,
    marginBottom: 8,
    backgroundColor: C.surface,
  },
  optOn: { borderColor: C.primary2, backgroundColor: C.primaryWeak },
  optText: { fontSize: 14.5, color: C.ink },
  rd: { width: 18, height: 18, borderRadius: 9, borderWidth: 2, borderColor: "#cbd0da" },
  rdOn: { borderWidth: 5, borderColor: C.primary },
  cb: { width: 18, height: 18, borderRadius: 5, borderWidth: 2, borderColor: "#cbd0da", alignItems: "center", justifyContent: "center" },
  cbOn: { backgroundColor: C.primary, borderColor: C.primary },
  other: { height: 44, borderWidth: 1, borderColor: C.line, borderRadius: R.md, paddingHorizontal: 12, fontSize: F.input, color: C.ink },
  linkRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    minHeight: 44,
    marginTop: 8,
    paddingHorizontal: 8,
    borderRadius: 10,
    backgroundColor: C.hover,
  },
  todo: { flexDirection: "row", alignItems: "center", gap: 10, minHeight: 34 },
  todoBox: { width: 20, height: 20, borderRadius: 6, borderWidth: 1.5, borderColor: "#cbd0da", alignItems: "center", justifyContent: "center" },
  todoBoxDone: { backgroundColor: C.success, borderColor: C.success },
  todoText: { flex: 1, fontSize: F.md, color: C.ink2 },
  divider: { flexDirection: "row", alignItems: "center", gap: 10, marginBottom: 18, marginTop: 4 },
  dividerLine: { flex: 1, height: StyleSheet.hairlineWidth, backgroundColor: C.line },
  dividerText: { fontSize: 12.5, color: C.ink4, maxWidth: "80%", textAlign: "center" },
  line: { flexDirection: "row", alignItems: "center", gap: 6, marginBottom: 10 },
  lineText: { flex: 1, fontSize: 12.5, color: C.ink3 },
});
