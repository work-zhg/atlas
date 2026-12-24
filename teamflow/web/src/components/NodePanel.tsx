"use client";

/**
 * 步骤页上对话以外的几块：评审卡片（轮到我评审时固定在对话上方），其余在顶栏按钮打开的抽屉里——
 * 工作空间 · 提交评审（负责人）· 交付（别人看）· 评审记录。
 *
 * ★ 工作空间：这条流程的文件（后端叫流程空间，数字员工的会话里挂在 /space）。上一步交的文件在它的文件夹里，
 *   成员上传的在「资料」里；文件标出已交付 / 评审中 / 草稿。
 * ★ 提交评审：负责人在这里填这一步要填的信息（按表单规则：要填的、能改的）、勾文件、提交（默认勾上这一步
 *   文件夹里的文件；别的文件夹的另外选）。要填的没填齐、没勾文件不能提交，按钮下面说还差什么。
 *   只记这一轮交了哪些文件，文件本身不做版本管理。
 * ★ 准出评审：审这一步交的文件和填的信息 → 同意 / 退回修改（这一步再做一轮）。
 *   准入评审：审上一步交的文件 → 同意，开始这一步 / 退回上一步（上一步重做）。退回必须写意见，意见就是下一轮的要求。
 * ★ 文件点了都在新标签页打开。
 */
import { errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Empty as AntEmpty, Button, Checkbox, Input, Select, Skeleton, Upload } from "antd";
import Link from "next/link";
import { Fragment, useEffect, useState, type ReactNode } from "react";

import styles from "@atlas/chat-ui/src/chat/chat.module.css";

import { api } from "@/lib/api";
import { emptyValue } from "@/lib/form";
import { ago, base, dt, NODE_STATUS, RULE, size, STAGE } from "@/lib/format";
import { useUpload } from "@/lib/flow";
import { useSpace } from "@/lib/queries";
import { ancestors, roleNames, upstreams } from "@/lib/structure";
import type { NodeDetail, ProcessDetail, ProcessNode, Review, SpaceEntry } from "@/lib/types";

import { downloadUrl } from "./FilePreview";
import { StepForm, useProcessForm, useStepNeeds } from "./FormCard";
import { FieldText } from "./FormFields";
import { PickFilesModal } from "./PickFilesModal";
import { FileChip, Icon, viewHref, Who } from "./ui";

export interface PanelProps {
  process: ProcessDetail;
  node: ProcessNode;
  detail: NodeDetail | undefined;
  nameOf: (id: string | null | undefined) => string;
  agent: string | null;
}
type Props = PanelProps;

/** 一行文件：点名字在新标签页打开。label 不给就显示完整路径 */
function FileRow({ processId, path, label, extra, check }: { processId: string; path: string; label?: string; extra?: ReactNode; check?: ReactNode }) {
  return (
    <div className="pickrow" style={{ cursor: "default" }}>
      {check}
      <Icon name="file" size={14} />
      <Link className="grow ellipsis" href={viewHref(processId, path)} target="_blank" rel="noopener" title={`${path}（在新标签页打开）`} style={{ color: "var(--fg)" }}>
        {label ?? path}
      </Link>
      {extra}
    </div>
  );
}

// ───────────────────────────── 评审卡片（固定在对话上方）

export function Decide({ process, node, detail, nameOf, agent, stage }: Props & { stage: "admit" | "exit" }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const s = process.structure;
  const review = detail?.reviews.find((r) => r.status === "open" && r.stage === stage);
  const ups = (upstreams(s)[node.id] ?? []).map((u) => process.nodes.find((n) => n.id === u)!).filter(Boolean);
  // 退回目标：直接的上一步在前，也能退到更早的步骤（测试发现缺陷时退回开发）
  const backs = ancestors(s, node.id).map((u) => process.nodes.find((n) => n.id === u)!).filter(Boolean);
  const subs = stage === "exit" ? [node.latest_submission] : ups.map((u) => u.latest_submission);
  const files = review?.files ?? subs.flatMap((x) => x?.paths ?? []);
  const by = subs.find((x) => x)?.submitted_by;
  const at = subs.find((x) => x)?.submitted_at;
  // 准出评审连同这一步填的信息一起看
  const form = useProcessForm(process.id, node.id).data;
  const info = stage === "exit" && form?.stage ? form.fields.filter((f) => form.stage!.required.includes(f.key) || form.stage!.editable?.includes(f.key)) : [];
  const [folded, setFolded] = useState(false);
  const [decision, setDecision] = useState<"approve" | "reject" | null>(null);
  const [comment, setComment] = useState("");
  const [returnTo, setReturnTo] = useState<string | undefined>(ups[0]?.id);
  const [busy, setBusy] = useState(false);

  const go = async () => {
    if (!decision) return;
    setBusy(true);
    try {
      await api.post(`/processes/${process.id}/nodes/${node.id}/votes`, {
        decision,
        comment: comment.trim() || null,
        return_to: stage === "admit" && decision === "reject" ? returnTo : null,
      });
      await qc.invalidateQueries({ queryKey: ["process", process.id] });
      await qc.invalidateQueries({ queryKey: ["node", process.id, node.id] });
      await qc.invalidateQueries({ queryKey: ["todos"] });
      message.success("结论已提交");
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const opts =
    stage === "exit"
      ? ([
          ["approve", "同意", "交给下一步", "var(--success)"],
          ["reject", "退回修改", "这一步再做一轮", "var(--danger)"],
        ] as const)
      : ([
          ["approve", "同意，开始这一步", "数字员工接着做", "var(--success)"],
          ["reject", "退回重做", "上一步或更早的步骤重做", "var(--danger)"],
        ] as const);
  const needWhy = decision === "reject" && !comment.trim();

  return (
    <div className={`reviewcard ${stage}`}>
      <div className="row" style={{ cursor: "pointer" }} onClick={() => setFolded((x) => !x)}>
        <Icon name="shield" size={16} />
        <b>
          等你{STAGE[stage]}评审{review ? ` · 第 ${review.round} 轮` : ""}
        </b>
        <span className="sm muted ellipsis grow">
          {stage === "exit"
            ? `${by ? nameOf(by) : "负责人"} 提交了 ${files.length} 个文件${at ? ` · ${ago(at)}` : ""}`
            : `上一步「${ups.map((u) => u.name).join("、")}」交付了 ${files.length} 个文件：能开始就同意，不能就退回`}
        </span>
        <a className="xs">{folded ? "展开" : "收起"}</a>
      </div>
      {!folded && (
        <div className="rbody">
          <div className="xs muted">交的文件（点开在新标签页看）</div>
          <div>
            {files.map((f) => (
              <FileChip key={f} processId={process.id} path={f} />
            ))}
          </div>
          {!!info.length && (
            <>
              <div className="xs muted" style={{ marginTop: 10 }}>
                这一步填的信息
              </div>
              <div className="fform">
                {info.map((f) => (
                  <div key={f.key} className="frow">
                    <div className="fk">{f.label}</div>
                    <div className="fvv">{emptyValue(f.value) ? <span className="faint">—</span> : <FieldText field={f} processId={process.id} />}</div>
                  </div>
                ))}
              </div>
            </>
          )}
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 12 }}>
            {opts.map(([v, t, sub, color]) => (
              <div key={v} className={`radio-card ${decision === v ? "on" : ""}`} onClick={() => setDecision(v)} style={{ padding: "9px 10px" }}>
                <input type="radio" readOnly checked={decision === v} style={{ marginTop: 3 }} />
                <div>
                  <b className="sm" style={{ color }}>
                    {t}
                  </b>
                  <div className="xs muted">{sub}</div>
                </div>
              </div>
            ))}
          </div>
          {stage === "admit" && decision === "reject" && backs.length > 1 && (
            <Select
              style={{ width: "100%", marginTop: 8 }}
              value={returnTo}
              onChange={setReturnTo}
              options={backs.map((u) => ({
                value: u.id,
                label: `退回「${u.name}」${ups.some((x) => x.id === u.id) ? "（上一步）" : ""}`,
              }))}
            />
          )}
          <Input.TextArea
            style={{ marginTop: 8 }}
            autoSize={{ minRows: 2, maxRows: 6 }}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            maxLength={2000}
            placeholder={
              stage === "exit"
                ? `意见（退回时必填：会发给${agent ?? "数字员工"}，作为下一轮的要求）`
                : "意见（退回时必填：会发给上一步，作为重做的要求）"
            }
          />
          <div className="row" style={{ marginTop: 10 }}>
            <span className="sp" />
            <Button type="primary" loading={busy} disabled={!decision || needWhy} onClick={() => void go()}>
              提交结论
            </Button>
          </div>
          {review && review.reviewers.length > 1 && <Votes review={review} nameOf={nameOf} title={`评审人（${RULE[review.rule]}）`} />}
        </div>
      )}
    </div>
  );
}

function Votes({ review, nameOf, title }: { review: Review; nameOf: Props["nameOf"]; title: string }) {
  return (
    <div className="pcard">
      <h3>{title}</h3>
      {review.reviewers.map((u) => {
        const v = review.votes.find((x) => x.reviewer === u);
        return (
          <div key={u} className="vote">
            <Who name={nameOf(u)} size={20} />
            <div className="grow">
              {v ? <Decision v={v} /> : <span className="rtag" style={{ background: "var(--warning-soft)", color: "var(--warning)" }}>还没评</span>}
              {v?.comment && <div className="sm" style={{ marginTop: 3 }}>{v.comment}</div>}
            </div>
            {v && <span className="xs faint">{dt(v.at)}</span>}
          </div>
        );
      })}
    </div>
  );
}

function Decision({ v }: { v: Review["votes"][number] }) {
  const ok = v.decision === "approve";
  return (
    <span className="rtag" style={ok ? { background: "var(--success-soft)", color: "var(--success)" } : { background: "var(--danger-soft)", color: "var(--danger)" }}>
      {ok ? "同意" : v.return_to ? "退回重做" : "退回修改"}
    </span>
  );
}

// ───────────────────────────── 抽屉里的几块

/** 提交评审（负责人）：填这一步要填的信息、勾这一步文件夹里的文件（可以再从别的文件夹加），提交 */
export function Submit({ process, node, nameOf, onDone }: Props & { onDone: () => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const spec = process.structure.nodes[node.id]!;
  const own = useSpace(process.id, node.name);
  const files = (own.data?.entries ?? []).filter((e) => !e.is_dir);
  const [sel, setSel] = useState<string[] | null>(null);
  const [extra, setExtra] = useState<string[]>([]);
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState(false);
  const { missing } = useStepNeeds(process.id, node.id);
  // 默认：上一轮交过的接着交；没交过就勾上文件夹里的全部
  useEffect(() => {
    if (sel !== null || !own.data) return;
    const last = node.latest_submission?.paths ?? [];
    setSel(last.length ? last : files.map((f) => f.path));
    setExtra(last.filter((x) => !files.some((f) => f.path === x)));
  }, [own.data, sel, files, node.latest_submission]);
  const chosen = sel ?? [];
  const toggle = (x: string) => setSel(chosen.includes(x) ? chosen.filter((y) => y !== x) : [...chosen, x]);

  const submit = async () => {
    setBusy(true);
    try {
      await api.post(`/processes/${process.id}/nodes/${node.id}/submissions`, { paths: chosen });
      await qc.invalidateQueries({ queryKey: ["process", process.id] });
      await qc.invalidateQueries({ queryKey: ["node", process.id, node.id] });
      message.success("已提交评审");
      onDone();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const rows = [...files.map((f) => ({ path: f.path, at: f.modified_at })), ...extra.map((x) => ({ path: x, at: null }))];
  const why = !chosen.length ? "还没选文件" : missing.length ? `还差：${missing.map((f) => f.label).join("、")}` : null;
  const people = [...new Set(spec.exit.roles.flatMap((r) => process.roles[r] ?? []))].map(nameOf);
  return (
    <div className="dpanel">
      <div className="dsec">
        <h4>
          交付文件
          <span className="sp" />
          <span className="xs faint">已选 {chosen.length}</span>
        </h4>
        {rows.map((r) => (
          <FileRow
            key={r.path}
            processId={process.id}
            path={r.path}
            label={r.path.startsWith(`${node.name}/`) ? base(r.path) : r.path}
            check={<Checkbox checked={chosen.includes(r.path)} onChange={() => toggle(r.path)} />}
            extra={r.at && <span className="xs faint">{ago(r.at)}</span>}
          />
        ))}
        {!rows.length && <div className="sm faint" style={{ marginBottom: 6 }}>还没有文件</div>}
        <a className="sm" onClick={() => setPicking(true)}>
          + 添加其他文件
        </a>
      </div>
      <StepForm process={process} node={node.id} />
      <div className="dfoot">
        <div className="row">
          <span className="sm muted">评审人</span>
          <span className="sm ellipsis grow">
            {people.join("、") || roleNames(process.structure, spec.exit.roles)}
            {people.length > 1 && <span className="faint">（{RULE[spec.exit.rule]}）</span>}
          </span>
          <Button type="primary" icon={<Icon name="send" size={14} />} loading={busy} disabled={!!why} onClick={() => void submit()}>
            提交评审
          </Button>
        </div>
        {why && (
          <div className="xs warn-text" style={{ marginTop: 6, textAlign: "right" }}>
            {why}
          </div>
        )}
      </div>
      {picking && (
        <PickFilesModal
          processId={process.id}
          startDir=""
          picked={chosen}
          onClose={() => setPicking(false)}
          onPick={(paths) => {
            setExtra((x) => [...new Set([...x, ...paths.filter((y) => !files.some((f) => f.path === y))])]);
            setSel([...new Set([...chosen, ...paths])]);
            setPicking(false);
          }}
        />
      )}
    </div>
  );
}

/** 交付（别人看、或者不在进行中）：最近一轮交了什么，加上这一步文件夹里的文件 */
export function Delivered({ process, node }: Props) {
  const own = useSpace(process.id, node.name);
  const files = (own.data?.entries ?? []).filter((e) => !e.is_dir);
  const sub = node.latest_submission;
  return (
    <div className="col" style={{ gap: 12 }}>
      {sub ? (
        <div className="pcard">
          <div className="row">
            <b className="sm">第 {sub.round} 轮交付</b>
            <span className="xs faint">{ago(sub.submitted_at)}</span>
            <span className="sp" />
            <span className="xs muted">{NODE_STATUS[node.status].label}</span>
          </div>
          <div style={{ marginTop: 4 }}>
            {sub.paths.map((f) => (
              <FileChip key={f} processId={process.id} path={f} />
            ))}
          </div>
        </div>
      ) : (
        <div className="sm muted">还没交付过</div>
      )}
      <div>
        <div className="xs muted" style={{ marginBottom: 4 }}>
          「{node.name}」文件夹
        </div>
        {files.length ? (
          files.map((f) => <FileRow key={f.path} processId={process.id} path={f.path} label={f.name} extra={f.modified_at && <span className="xs faint">{ago(f.modified_at)}</span>} />)
        ) : (
          <div className="sm muted">{node.status === "pending" ? "还没开始" : "数字员工还没写文件"}</div>
        )}
      </div>
    </div>
  );
}

/** 每深一层缩进 = 展开箭头 + 间距（和 Agent 平台的文件抽屉一样） */
const STEP = 19;
const indent = (depth: number) => 7 + depth * STEP;

/** 工作空间：这条流程的文件夹，目录树（照 Agent 平台的文件抽屉）；这一步的文件夹默认展开，上传进这一步的文件夹 */
export function Workspace({ process, node }: Props) {
  const { message } = App.useApp();
  const upload = useUpload(process.id);
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set([node.name]));
  const [uploading, setUploading] = useState(false);
  const canWrite = process.can_run && process.status === "running";
  const delivered = deliveryOf(process);
  const toggle = (path: string) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (!next.delete(path)) next.add(path);
      return next;
    });
  const put = async (files: File[]) => {
    setUploading(true);
    try {
      for (const f of files) await upload(f, node.name);
      message.success(`已上传 ${files.length} 个文件`);
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="dpanel">
      <div style={{ margin: "-6px -8px 0" }}>
        <SpaceTree processId={process.id} dir="" depth={0} open={open} toggle={toggle} delivered={delivered} />
      </div>
      {canWrite && (
        <div className="dfoot row">
          <span className="sp" />
          <Upload multiple showUploadList={false} beforeUpload={(_, list) => (list.length && void put(list), false)}>
            <Button icon={<Icon name="upload" size={14} />} loading={uploading} title={`上传到「${node.name}」`}>
              上传
            </Button>
          </Upload>
        </div>
      )}
    </div>
  );
}

export type Delivery = Record<string, "已交付" | "评审中">;

/** 每个文件最近一轮的交付状态（流程「文件」页和步骤页的工作空间共用） */
export function deliveryOf(process: ProcessDetail): Delivery {
  const out: Delivery = {};
  for (const n of process.nodes)
    for (const x of n.latest_submission?.paths ?? []) out[x] = n.status === "exit_review" || n.status === "admit_review" ? "评审中" : "已交付";
  return out;
}

interface TreeProps {
  processId: string;
  dir: string;
  depth: number;
  open: ReadonlySet<string>;
  toggle: (p: string) => void;
  delivered: Delivery;
  /** 点文件名：给了就在页面里预览（流程「文件」页），不给就在新标签打开 */
  onPick?: (path: string) => void;
  picked?: string;
  /** 文件行上的附加信息（谁写的） */
  meta?: (e: SpaceEntry) => ReactNode;
}

/**
 * 流程空间的目录树（照 Agent 平台的文件抽屉）：目录在前、文件在后；展开的目录接着列它下面的（按需加载）。
 * 流程「文件」页和步骤页的工作空间是同一份数据，用同一个树（TeamFlow 走查 2026-12-16 #9）。
 */
export function SpaceTree({ processId, dir, depth, open, toggle, delivered, onPick, picked, meta }: TreeProps) {
  const q = useSpace(processId, dir);
  if (q.isPending) return depth ? null : <Skeleton active paragraph={{ rows: 4 }} />;
  if (q.isLoadingError)
    return (
      <div className="xs" role="alert" style={{ paddingLeft: indent(depth) + STEP, color: "var(--danger)" }}>
        没有取到文件：{errorText(q.error)} <a onClick={() => void q.refetch()}>重试</a>
      </div>
    );
  const entries = [...(q.data?.entries ?? [])].sort((a, b) => Number(b.is_dir) - Number(a.is_dir) || a.name.localeCompare(b.name, "zh-CN", { numeric: true }));
  if (!entries.length) return depth ? null : <AntEmpty description="还没有文件" image={AntEmpty.PRESENTED_IMAGE_SIMPLE} />;
  return (
    <>
      {entries.map((e) =>
        e.is_dir ? (
          <Fragment key={e.path}>
            <button type="button" className={`${styles.fileRow} wsdir`} style={{ paddingLeft: indent(depth) }} aria-expanded={open.has(e.path)} onClick={() => toggle(e.path)}>
              <Icon name={open.has(e.path) ? "down" : "right"} size={12} />
              <Icon name="folder" size={14} />
              <span className={styles.fileName}>{e.name}</span>
            </button>
            {open.has(e.path) && (
              <SpaceTree processId={processId} dir={e.path} depth={depth + 1} open={open} toggle={toggle} delivered={delivered} onPick={onPick} picked={picked} meta={meta} />
            )}
          </Fragment>
        ) : (
          <div
            key={e.path}
            className={`${styles.fileRow} wsfile`}
            style={{ paddingLeft: indent(depth) + STEP, background: picked === e.path ? "var(--bg-3)" : undefined }}
            title={e.path}
          >
            <Icon name="file" size={14} />
            {onPick ? (
              <a className={`${styles.fileName} ${styles.fileLink}`} onClick={() => onPick(e.path)}>
                {e.name}
              </a>
            ) : (
              <Link className={`${styles.fileName} ${styles.fileLink}`} href={viewHref(processId, e.path)} target="_blank" rel="noopener">
                {e.name}
              </Link>
            )}
            {delivered[e.path] && <span className={`rtag ${delivered[e.path] === "评审中" ? "exit" : "done"}`}>{delivered[e.path]}</span>}
            {meta?.(e)}
            <span className={styles.fileSize}>
              {size(e.size)} · {ago(e.modified_at)}
            </span>
            <Button size="small" type="text" aria-label={`下载 ${e.name}`} href={downloadUrl(processId, e.path)} icon={<Icon name="download" size={13} />} />
          </div>
        ),
      )}
      {q.data?.truncated && <div className="xs faint" style={{ paddingLeft: indent(depth) + STEP }}>文件太多，只列了一部分</div>}
    </>
  );
}

/** 评审记录：每一轮评审交了什么、谁怎么评的 */
export function History({ process, detail, nameOf }: Props) {
  if (!detail?.reviews.length) return <div className="sm muted">还没有评审</div>;
  return (
    <div className="col" style={{ gap: 10 }}>
      {[...detail.reviews].reverse().map((r) => (
        <div key={r.id} className="pcard">
          <div className="row">
            <b className="sm">
              {STAGE[r.stage]}评审 · 第 {r.round} 轮
            </b>
            <span className="xs faint">{dt(r.opened_at)}</span>
            <span className="sp" />
            {r.status === "open" ? (
              <span className="rtag exit">评审中</span>
            ) : r.status === "approved" ? (
              <span className="rtag" style={{ background: "var(--success-soft)", color: "var(--success)" }}>通过</span>
            ) : r.status === "rejected" ? (
              <span className="rtag" style={{ background: "var(--danger-soft)", color: "var(--danger)" }}>退回</span>
            ) : (
              <span className="rtag">取消</span>
            )}
          </div>
          <div style={{ marginTop: 2 }}>
            {r.files.map((x) => (
              <FileChip key={x} processId={process.id} path={x} />
            ))}
          </div>
          {r.votes.map((v, i) => (
            <div key={i} style={{ marginTop: 8 }}>
              <div className="row">
                <Who name={nameOf(v.reviewer)} size={18} />
                <Decision v={v} />
                <span className="xs faint">{dt(v.at)}</span>
              </div>
              {v.comment && <div className="sm" style={{ marginTop: 3, whiteSpace: "pre-wrap" }}>{v.comment}</div>}
            </div>
          ))}
          {r.status === "open" && (
            <div className="xs warn-text" style={{ marginTop: 6 }}>
              等 {r.reviewers.filter((u) => !r.votes.some((v) => v.reviewer === u)).map(nameOf).join("、")}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
