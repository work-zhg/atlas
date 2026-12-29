"use client";

import { usePathParams } from "@atlas/site";
import { errorText, PageHead, Rich } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Tag } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { FlowGraph } from "@/components/FlowGraph";
import { FieldIcon } from "@/components/FormFields";
import { Icon, LoadError, Loading, Page } from "@/components/ui";
import { api } from "@/lib/api";
import { FIELD_TYPES, formOf, requiredSummary } from "@/lib/form";
import { MARKET_STATUS, RULE } from "@/lib/format";
import { useMarketTemplate, useTemplates } from "@/lib/queries";
import { nodeIds, roleDuties, roleNames } from "@/lib/structure";
import { useCan, useCurrentTeam } from "@/lib/team";
import type { FormStage, Structure } from "@/lib/types";

export default function MarketDetail() {
  const { id } = usePathParams("/market/[id]");
  const router = useRouter();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const m = useMarketTemplate(id);
  const { team } = useCurrentTeam();
  const can = useCan();
  const mine = useTemplates(team?.id);
  const [sel, setSel] = useState<string>();
  const [busy, setBusy] = useState(false);

  if (m.error) return <LoadError error={m.error} />;
  if (!m.data) return <Loading />;
  const one = m.data;
  const maintainer = one.draft !== undefined;
  const s = one.structure ?? one.draft ?? null;
  const nid = sel && s?.nodes[sel] ? sel : s ? nodeIds(s)[0] : undefined;
  const n = nid && s ? s.nodes[nid] : undefined;
  const copies = (mine.data ?? []).filter((x) => x.origin?.market_template_id === one.id);

  const copy = async () => {
    if (!team) return;
    setBusy(true);
    try {
      const tpl = await api.post(`/teams/${team.id}/templates`, { market_template_id: one.id });
      await qc.invalidateQueries({ queryKey: ["team", team.id, "templates"] });
      message.success(t("market.copied", { name: tpl.name }));
      router.push(`/team/templates/${tpl.id}`);
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const toggle = async () => {
    try {
      await api.post(`/market/${one.id}/listing`, { listed: one.status !== "listed" });
      await qc.invalidateQueries({ queryKey: ["market"] });
    } catch (e) {
      message.error(errorText(e));
    }
  };

  const canCopy = !maintainer || (can.configFlow && one.status === "listed");
  const copyButton = canCopy && (
    <Button
      type={maintainer ? "default" : "primary"}
      icon={<Icon name="copy" size={14} />}
      disabled={!can.configFlow || !team}
      loading={busy}
      onClick={() => void copy()}
      title={can.configFlow ? undefined : t("market.adminOnly")}
    >
      {t("market.copyTo", { name: team?.name ?? t("market.thisTeam") })}
    </Button>
  );

  return (
    <Page>
      <PageHead
        back="/market"
        title={one.name}
        tags={maintainer && <Tag color={MARKET_STATUS[one.status][1]}>{MARKET_STATUS[one.status][0]}</Tag>}
        sub={
          <span className="row" style={{ flexWrap: "wrap" }}>
            {one.category_name}
            <span>·</span>
            {one.latest_version ? `v${one.latest_version}` : t("common.draft")}
            {one.who && (
              <>
                <span>·</span>
                {one.who}
              </>
            )}
            {maintainer && one.copies != null && (
              <>
                <span>·</span>
                {t("market.copies", { copies: one.copies, tenants: one.tenants })}
              </>
            )}
            {copies.length > 0 && (
              <>
                <span>·</span>
                <span>
                  {t("market.alreadyCopied", { name: team?.name })}
                  {copies.map((c, i) => (
                    <span key={c.id}>
                      {i > 0 && t("common.listSeparator")}
                      <Rich>{t.rich("market.copyLine", { link: <Link href={`/team/templates/${c.id}`}>{t("text.quoted", { name: c.name })}</Link>, version: c.origin!.version })}</Rich>
                    </span>
                  ))}
                </span>
              </>
            )}
          </span>
        }
        extra={
          maintainer ? (
            <>
              {copyButton}
              <Button disabled={one.status === "draft"} title={one.status === "draft" ? t("market.publishFirst") : undefined} onClick={() => void toggle()}>
                {one.status === "listed" ? t("market.unpublish") : t("market.publish")}
              </Button>
              <Button type="primary" icon={<Icon name="pencil" size={14} />} onClick={() => router.push(`/market/${one.id}/edit`)}>
                {t("common.edit")}
              </Button>
            </>
          ) : (
            copyButton
          )
        }
      />
      {one.description && (
        <div className="card pad" style={{ marginBottom: 14 }}>
          <div className="sm">{one.description}</div>
        </div>
      )}
      {s ? (
        <>
          <div className="card">
            <FlowGraph structure={s} selected={nid} onSelect={setSel} />
          </div>
          <div className="tf-two" style={{ marginTop: 16 }}>
            <div className="card pad">
              {n && (
                <>
                  <h2 style={{ marginBottom: 10 }}>{n.name}</h2>
                  <dl className="kv" style={{ gridTemplateColumns: "82px 1fr" }}>
                    <dt>{t("template.instructions")}</dt>
                    <dd className="sm" style={{ whiteSpace: "pre-wrap" }}>
                      {n.instructions || "—"}
                    </dd>
                    <dt>{t("template.whoDoes")}</dt>
                    <dd className="sm">{s.roles[n.exec_role] ?? "—"}</dd>
                    {n.admit && (
                      <>
                        <dt>{t("stage.admit")}</dt>
                        <dd className="sm">
                          {roleNames(s, n.admit.roles)} · {RULE[n.admit.rule]}
                        </dd>
                      </>
                    )}
                    <dt>{t("stage.exit")}</dt>
                    <dd className="sm">
                      {roleNames(s, n.exit.roles)} · {RULE[n.exit.rule]}
                    </dd>
                  </dl>
                </>
              )}
            </div>
            <div className="card pad">
              <h2 style={{ marginBottom: 4 }}>{t("common.roles")}</h2>
              <div className="xs muted" style={{ marginBottom: 6 }}>
                {t("market.assignLater")}
              </div>
              {Object.entries(s.roles).map(([rk, rn]) => {
                const d = roleDuties(s, rk);
                return (
                  <div key={rk} className="row" style={{ padding: "6px 0", borderBottom: "1px solid var(--tf-line-soft)", alignItems: "flex-start" }}>
                    <b className="sm" style={{ width: 72, flex: "none" }}>
                      {rn}
                    </b>
                    <span className="sm muted">
                      {t("market.execAndReview", { exec: d.exec.join(t("common.listSeparator")) || "—", review: [...new Set([...d.admit, ...d.exit])].join(t("common.listSeparator")) || "—" })}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
          <FormPreview structure={s} />
        </>
      ) : (
        <div className="card pad sm muted">{t("market.empty")}</div>
      )}
    </Page>
  );
}

function FormPreview({ structure: s }: { structure: Structure }) {
  const form = formOf(s);
  if (!form.fields.length) return null;
  const stageName = (st: FormStage) => (st.stage === "start" ? t("form.atStart") : t("text.quoted", { name: s.nodes[st.node]?.name ?? st.node }));
  return (
    <div className="card pad" style={{ marginTop: 16 }}>
      <h2 style={{ marginBottom: 10 }}>{t("form.info")}</h2>
      {form.fields.map((f) => (
        <div key={f.key} className="row" style={{ padding: "6px 0", borderBottom: "1px solid var(--tf-line-soft)" }}>
          <FieldIcon type={f.type} />
          <b className="sm" style={{ minWidth: 120 }}>
            {f.label}
          </b>
          <span className="xs muted">{FIELD_TYPES[f.type].name}</span>
          <span className="sp" />
          <span className="xs muted">{requiredSummary(form, f.key, stageName)}</span>
        </div>
      ))}
    </div>
  );
}
