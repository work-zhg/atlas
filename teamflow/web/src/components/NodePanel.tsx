"use client";

import { errorText, Rich } from "@atlas/ui";
import { byName } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { App, Empty as AntEmpty, Button, Checkbox, Input, Select, Skeleton, Upload } from "antd";
import Link from "next/link";
import { Fragment, useEffect, useState, type ReactNode } from "react";

import styles from "@atlas/chat-ui/src/chat/chat.module.css";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { emptyValue } from "@/lib/form";
import { ago, base, dt, NODE_STATUS, RULE, size, STAGE, STAGE_INLINE } from "@/lib/format";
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

function FileRow({ processId, path, label, extra, check }: { processId: string; path: string; label?: string; extra?: ReactNode; check?: ReactNode }) {
  return (
    <div className="pickrow" style={{ cursor: "default" }}>
      {check}
      <Icon name="file" size={14} />
      <Link className="grow ellipsis" href={viewHref(processId, path)} target="_blank" rel="noopener" title={t("panel.opensInTab", { path })} style={{ color: "var(--fg)" }}>
        {label ?? path}
      </Link>
      {extra}
    </div>
  );
}

export function Decide({ process, node, detail, nameOf, agent, stage }: Props & { stage: "admit" | "exit" }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const s = process.structure;
  const review = detail?.reviews.find((r) => r.status === "open" && r.stage === stage);
  const ups = (upstreams(s)[node.id] ?? []).map((u) => process.nodes.find((n) => n.id === u)!).filter(Boolean);
  const backs = ancestors(s, node.id).map((u) => process.nodes.find((n) => n.id === u)!).filter(Boolean);
  const subs = stage === "exit" ? [node.latest_submission] : ups.map((u) => u.latest_submission);
  const files = review?.files ?? subs.flatMap((x) => x?.paths ?? []);
  const by = subs.find((x) => x)?.submitted_by;
  const at = subs.find((x) => x)?.submitted_at;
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
      message.success(t("panel.decided"));
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const opts =
    stage === "exit"
      ? ([
          ["approve", t("panel.approve"), t("panel.toNext"), "var(--success)"],
          ["reject", t("panel.returnToFix"), t("panel.anotherRound"), "var(--danger)"],
        ] as const)
      : ([
          ["approve", t("panel.approveStart"), t("panel.agentGoesOn"), "var(--success)"],
          ["reject", t("panel.returnToRedo"), t("panel.earlierRedo"), "var(--danger)"],
        ] as const);
  const needWhy = decision === "reject" && !comment.trim();

  return (
    <div className={`reviewcard ${stage}`}>
      <div className="row" style={{ cursor: "pointer" }} onClick={() => setFolded((x) => !x)}>
        <Icon name="shield" size={16} />
        <b>
          {t("panel.waitYou", { stage: STAGE_INLINE[stage], round: review ? t("panel.roundSuffix", { round: review.round }) : "" })}
        </b>
        <span className="sm muted ellipsis grow">
          {stage === "exit"
            ? t("panel.submittedBy", { who: by ? nameOf(by) : t("node.theOwner"), count: files.length, time: at ? ` · ${ago(at)}` : "" })
            : t("panel.deliveredBy", { names: ups.map((u) => u.name).join(t("common.listSeparator")), count: files.length })}
        </span>
        <a className="xs">{folded ? t("panel.expand") : t("common.collapse")}</a>
      </div>
      {!folded && (
        <div className="rbody">
          <div className="xs muted">{t("panel.files")}</div>
          <div>
            {files.map((f) => (
              <FileChip key={f} processId={process.id} path={f} />
            ))}
          </div>
          {!!info.length && (
            <>
              <div className="xs muted" style={{ marginTop: 10 }}>
                {t("panel.stepForm")}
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
                label: t("panel.returnTo", { name: u.name, mark: ups.some((x) => x.id === u.id) ? t("panel.previousStep") : "" }),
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
                ? t("panel.commentToAgent", { agent: agent ?? t("common.digitalEmployee") })
                : t("panel.commentToPrevious")
            }
          />
          <div className="row" style={{ marginTop: 10 }}>
            <span className="sp" />
            <Button type="primary" loading={busy} disabled={!decision || needWhy} onClick={() => void go()}>
              {t("panel.submitDecision")}
            </Button>
          </div>
          {review && review.reviewers.length > 1 && <Votes review={review} nameOf={nameOf} title={t("panel.reviewersRule", { rule: RULE[review.rule] })} />}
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
              {v ? <Decision v={v} /> : <span className="rtag" style={{ background: "var(--warning-soft)", color: "var(--warning)" }}>{t("panel.notReviewed")}</span>}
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
      {ok ? t("panel.approve") : v.return_to ? t("panel.returnToRedo") : t("panel.returnToFix")}
    </span>
  );
}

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
      message.success(t("panel.submitted"));
      onDone();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const rows = [...files.map((f) => ({ path: f.path, at: f.modified_at })), ...extra.map((x) => ({ path: x, at: null }))];
  const why = !chosen.length ? t("panel.noFileChosen") : missing.length ? t("panel.stillMissing", { fields: missing.map((f) => f.label).join(t("common.listSeparator")) }) : null;
  const people = [...new Set(spec.exit.roles.flatMap((r) => process.roles[r] ?? []))].map(nameOf);
  return (
    <div className="dpanel">
      <div className="dsec">
        <h4>
          {t("panel.deliverFiles")}
          <span className="sp" />
          <span className="xs faint">{t("panel.selectedCount", { count: chosen.length })}</span>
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
        {!rows.length && <div className="sm faint" style={{ marginBottom: 6 }}>{t("panel.noFiles")}</div>}
        <a className="sm" onClick={() => setPicking(true)}>
          {t("panel.addOthers")}
        </a>
      </div>
      <StepForm process={process} node={node.id} />
      <div className="dfoot">
        <div className="row">
          <span className="sm muted">{t("panel.reviewers")}</span>
          <span className="sm ellipsis grow">
            {people.join(t("common.listSeparator")) || roleNames(process.structure, spec.exit.roles)}
            {people.length > 1 && <span className="faint">{t("panel.rule", { rule: RULE[spec.exit.rule] })}</span>}
          </span>
          <Button type="primary" icon={<Icon name="send" size={14} />} loading={busy} disabled={!!why} onClick={() => void submit()}>
            {t("node.submitReview")}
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

export function Delivered({ process, node }: Props) {
  const own = useSpace(process.id, node.name);
  const files = (own.data?.entries ?? []).filter((e) => !e.is_dir);
  const sub = node.latest_submission;
  return (
    <div className="col" style={{ gap: 12 }}>
      {sub ? (
        <div className="pcard">
          <div className="row">
            <b className="sm">{t("panel.roundDelivery", { round: sub.round })}</b>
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
        <div className="sm muted">{t("panel.neverDelivered")}</div>
      )}
      <div>
        <div className="xs muted" style={{ marginBottom: 4 }}>
          {t("panel.folder", { name: node.name })}
        </div>
        {files.length ? (
          files.map((f) => <FileRow key={f.path} processId={process.id} path={f.path} label={f.name} extra={f.modified_at && <span className="xs faint">{ago(f.modified_at)}</span>} />)
        ) : (
          <div className="sm muted">{node.status === "pending" ? t("node.notStarted") : t("panel.agentNoFiles")}</div>
        )}
      </div>
    </div>
  );
}

const STEP = 19;
const indent = (depth: number) => 7 + depth * STEP;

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
      message.success(t("panel.uploadedCount", { count: files.length }));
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
            <Button icon={<Icon name="upload" size={14} />} loading={uploading} title={t("panel.uploadTo", { name: node.name })}>
              {t("common.upload")}
            </Button>
          </Upload>
        </div>
      )}
    </div>
  );
}

export type Delivery = Record<string, "delivered" | "reviewing">;

export function deliveryOf(process: ProcessDetail): Delivery {
  const out: Delivery = {};
  for (const n of process.nodes)
    for (const x of n.latest_submission?.paths ?? []) out[x] = n.status === "exit_review" || n.status === "admit_review" ? "reviewing" : "delivered";
  return out;
}

interface TreeProps {
  processId: string;
  dir: string;
  depth: number;
  open: ReadonlySet<string>;
  toggle: (p: string) => void;
  delivered: Delivery;
  working?: boolean;
  onPick?: (path: string) => void;
  picked?: string;
  meta?: (e: SpaceEntry) => ReactNode;
}

export function SpaceTree({ processId, dir, depth, open, toggle, delivered, working, onPick, picked, meta }: TreeProps) {
  const q = useSpace(processId, dir, working);
  if (q.isPending) return depth ? null : <Skeleton active paragraph={{ rows: 4 }} />;
  if (q.isLoadingError)
    return (
      <div className="xs" role="alert" style={{ paddingLeft: indent(depth) + STEP, color: "var(--danger)" }}>
        <Rich>{t.rich("panel.filesFailed", { error: errorText(q.error), a: (said) => <a onClick={() => void q.refetch()}>{said}</a> })}</Rich>
      </div>
    );
  const entries = [...(q.data?.entries ?? [])].sort((a, b) => Number(b.is_dir) - Number(a.is_dir) || byName(a.name, b.name));
  if (!entries.length) return depth ? null : <AntEmpty description={t("panel.noFiles")} image={AntEmpty.PRESENTED_IMAGE_SIMPLE} />;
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
              <SpaceTree processId={processId} dir={e.path} depth={depth + 1} open={open} toggle={toggle} delivered={delivered} working={working} onPick={onPick} picked={picked} meta={meta} />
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
            {delivered[e.path] === "reviewing" && <span className="rtag exit">{t("delivery.reviewing")}</span>}
            {delivered[e.path] === "delivered" && <span className="rtag done">{t("delivery.delivered")}</span>}
            {meta?.(e)}
            <span className={styles.fileSize}>
              {size(e.size)} · {ago(e.modified_at)}
            </span>
            <Button size="small" type="text" aria-label={t("panel.download", { name: e.name })} href={downloadUrl(processId, e.path)} icon={<Icon name="download" size={13} />} />
          </div>
        ),
      )}
      {q.data?.truncated && <div className="xs faint" style={{ paddingLeft: indent(depth) + STEP }}>{t("panel.tooManyFiles")}</div>}
    </>
  );
}

export function History({ process, detail, nameOf }: Props) {
  if (!detail?.reviews.length) return <div className="sm muted">{t("panel.noReviews")}</div>;
  return (
    <div className="col" style={{ gap: 10 }}>
      {[...detail.reviews].reverse().map((r) => (
        <div key={r.id} className="pcard">
          <div className="row">
            <b className="sm">
              {t("panel.reviewRound", { stage: STAGE[r.stage], round: r.round })}
            </b>
            <span className="xs faint">{dt(r.opened_at)}</span>
            <span className="sp" />
            {r.status === "open" ? (
              <span className="rtag exit">{t("delivery.reviewing")}</span>
            ) : r.status === "approved" ? (
              <span className="rtag" style={{ background: "var(--success-soft)", color: "var(--success)" }}>{t("panel.approved")}</span>
            ) : r.status === "rejected" ? (
              <span className="rtag" style={{ background: "var(--danger-soft)", color: "var(--danger)" }}>{t("panel.returned")}</span>
            ) : (
              <span className="rtag">{t("common.cancel")}</span>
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
              {t("panel.waitFor", { names: r.reviewers.filter((u) => !r.votes.some((v) => v.reviewer === u)).map(nameOf).join(t("common.listSeparator")) })}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
