"use client";

/**
 * 发起流程：选模板、写标题、填信息（流程表单，页面上叫「信息」）。角色和数字员工按项目配置；没配齐的模板不能选。
 * 发起时后端先查表单（发起阶段的规则），再向 Agent 平台申请流程空间、建流程；步骤都未开始，
 * 第一步由负责人传资料后点「开始」。
 *
 * ★ 表单只摆发起必填的字段，其余收在「展开其他字段」里（发起阶段有可改规则时只列能填的）；
 *   文件字段不出现：发起时流程里还没有文件。按字段名称传，值用接口写法。
 */
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Input, Modal } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { api, errorText } from "@/lib/api";
import { canEdit, defaultInput, emptyValue, formOf, isRequired, START, violationsOf } from "@/lib/form";
import { useTeamMembers } from "@/lib/queries";
import { summary } from "@/lib/structure";
import type { Binding, FormField, Process, ProjectDetail, Structure } from "@/lib/types";

import { FieldInput } from "./FormFields";
import { Icon, useNameOf } from "./ui";

const MISSING = { no_member: "没有成员", no_agent: "没有数字员工", not_published: "模板还没发布" } as Record<string, string>;

export function StartFlowModal({ project, onClose }: { project: ProjectDetail; onClose: () => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const router = useRouter();
  const ready = project.bindings.filter((b) => b.ready && b.version_no > 0);
  const [tpl, setTpl] = useState<string | undefined>(ready[0]?.template.id);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  /** 表单（接口写法，按字段名称）；切模板时清空 */
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [more, setMore] = useState(false);
  const members = useTeamMembers(project.team_id);
  const picked = project.bindings.find((b) => b.template.id === tpl);
  const nameOf = useNameOf(Object.values(picked?.assignments ?? {}).flatMap((a) => a.members));
  // 每张模板卡片都显示步骤概要（只有选中的那张显示的话，切换时弹窗高度会跳）
  const versions = useQueries({
    queries: project.bindings
      .filter((b) => b.version_no > 0)
      .map((b) => ({
        queryKey: ["template", b.template.id, "version", b.version_no],
        queryFn: () => api.get<{ structure: Structure }>(`/templates/${b.template.id}/versions/${b.version_no}`),
        staleTime: 5 * 60_000,
      })),
  });
  const structureOf = (b: Binding) =>
    versions[project.bindings.filter((x) => x.version_no > 0).indexOf(b)]?.data?.structure;
  const version = useQuery({
    queryKey: ["template", tpl, "version", picked?.version_no],
    queryFn: () => api.get<{ structure: Structure }>(`/templates/${tpl}/versions/${picked!.version_no}`),
    enabled: !!picked && picked.version_no > 0,
    staleTime: Infinity,
  });

  // 第一步的负责人：模板第一步的执行角色，现在分配给了谁
  const first = version.data?.structure;
  const firstRoles = first ? first.flow.slice(0, 1).flatMap((st) => (st.type === "node" ? [st.id] : st.tracks.map((t) => t.nodes[0]!))).map((n) => first.nodes[n]?.exec_role ?? "") : [];
  const firstOwners = [...new Set(firstRoles.flatMap((r) => picked?.assignments[r]?.members ?? []))].map(nameOf).join("、");

  const form = formOf(version.data?.structure ?? {});
  const required = form.fields.filter((f) => isRequired(form, f.key, START));
  const rest = form.fields.filter((f) => !isRequired(form, f.key, START) && f.type !== "file" && canEdit(form, f.key, START));
  const valueOf = (f: FormField) => (f.label in values ? values[f.label] : defaultInput(f));
  const memberOpts = (members.data?.members ?? []).filter((m) => m.account).map((m) => ({ account: m.account, name: m.name }));

  const go = async () => {
    setBusy(true);
    const formIn = Object.fromEntries(
      [...required, ...rest].map((f) => [f.label, valueOf(f)] as const).filter(([, v]) => !emptyValue(v)),
    );
    try {
      const proc = await api.post<Process>(`/projects/${project.id}/processes`, { template_id: tpl, title: title.trim(), form: formIn });
      await qc.invalidateQueries({ queryKey: ["project", project.id] });
      onClose();
      router.push(`/flows/${proc.id}`);
    } catch (e) {
      const bad = violationsOf(e);
      if (bad) {
        setErrs(bad);
        if (rest.some((f) => bad[f.label])) setMore(true);
      }
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const block = (f: FormField, star: boolean) => (
    <div key={f.key} className="ffield">
      <div className="flabel">
        {star && <span className="star">*</span>}
        {f.label}
      </div>
      <FieldInput
        field={f}
        value={valueOf(f)}
        members={memberOpts}
        invalid={!!errs[f.label]}
        onChange={(v) => {
          setValues((x) => ({ ...x, [f.label]: v }));
          setErrs(({ [f.label]: _, ...x }) => x);
        }}
      />
      {errs[f.label] ? <div className="ferr">{errs[f.label]}</div> : f.help && <div className="fhelp">{f.help}</div>}
    </div>
  );

  const card = (b: Binding) => {
    const off = !b.ready || b.version_no === 0;
    return (
      <div
        key={b.template.id}
        className={`radio-card ${b.template.id === tpl ? "on" : ""} ${off ? "off" : ""}`}
        onClick={() => {
          if (off || b.template.id === tpl) return;
          setTpl(b.template.id);
          setValues({});
          setErrs({});
        }}
      >
        <input type="radio" readOnly checked={b.template.id === tpl} disabled={off} style={{ marginTop: 3 }} />
        <div className="grow">
          <div className="row">
            <b className="sm">{b.template.name}</b>
            <span className="xs faint">{b.version_no ? `v${b.version_no}` : "还没发布"}</span>
          </div>
          {structureOf(b) && <div className="mini">{summary(structureOf(b)!)}</div>}
          {!b.ready && (
            <div className="xs warn-text" style={{ marginTop: 6 }}>
              还差：{b.missing.map((m) => `${b.roles_of_template[m.role] ?? m.role}${MISSING[m.what] ?? ""}`).join("、")}，配齐才能发起 ·{" "}
              <Link href={`/projects/${project.id}/config`} onClick={onClose}>
                去项目配置
              </Link>
            </div>
          )}
        </div>
      </div>
    );
  };

  return (
    <Modal
      open
      width={620}
      title={`发起流程 · ${project.name}`}
      onCancel={onClose}
      onOk={go}
      okText="发起"
      confirmLoading={busy}
      okButtonProps={{ disabled: !tpl || !title.trim() }}
    >
      <div className="sm" style={{ margin: "4px 0 6px", fontWeight: 600 }}>
        流程模板
      </div>
      <div className="col" style={{ gap: 8, marginBottom: 14 }}>
        {project.bindings.length ? project.bindings.map(card) : <div className="sm muted">项目还没绑定流程模板</div>}
      </div>
      <div className="sm" style={{ marginBottom: 6, fontWeight: 600 }}>
        标题
      </div>
      <Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} placeholder="一句话说清要做什么" />
      {!!form.fields.length && (
        <div style={{ marginTop: 16, borderTop: "1px solid var(--tf-line-soft)", paddingTop: 10 }}>
          <div className="sm row" style={{ marginBottom: 8, fontWeight: 600, gap: 8 }}>
            信息
          </div>
          {required.map((f) => block(f, true))}
          {!!rest.length && (
            <a className="sm row" style={{ gap: 4, margin: "4px 0 8px" }} onClick={() => setMore((x) => !x)}>
              <Icon name={more ? "up" : "down"} size={14} />
              {more ? "收起" : "展开"}其他 {rest.length} 项
            </a>
          )}
          {more && rest.map((f) => block(f, false))}
        </div>
      )}
      {firstOwners && (
        <div className="xs muted" style={{ marginTop: 10 }}>
          发起后先上传资料，再由 {firstOwners} 开始第一步
        </div>
      )}
    </Modal>
  );
}
