"use client";

import { CardGrid, CountFilter, EmptyState, ErrorBox, errorText, ItemCard, ListToolbar, PageHead, Rich, SearchInput } from "@atlas/ui";
import { App as AntdApp, Button, Modal, Radio, Skeleton, Space, Tag } from "antd";
import Link from "next/link";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
import {
  interfacesText,
  type MgKind,
  type MgMarketModel,
  type MgVisibility,
  marketLimitText,
  useMgMarket,
  useMgMarketActions,
} from "@/api/model-gateway";
import { PageFrame } from "@/components/PageFrame";
import pageStyles from "@/features/agents/agents.module.css";
import styles from "@/features/catalog/catalog.module.css";
import { MgGate } from "./ModelsPage";
import { fmtTokens, priceText } from "./shared";


export function MarketPage() {
  return <MgGate>{(me) => <Market manage={me.can_manage} />}</MgGate>;
}

function Market({ manage }: { manage: boolean }) {
  const marketQ = useMgMarket();
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("all");
  const [adding, setAdding] = useState<MgMarketModel>();

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (marketQ.data ?? []).filter(
      (m) =>
        (kind === "all" || m.caps.interfaces.includes(kind as MgKind)) &&
        (!needle || m.name.toLowerCase().includes(needle) || m.display_name.toLowerCase().includes(needle)),
    );
  }, [marketQ.data, q, kind]);

  return (
    <PageFrame
      head={
        <>
          <PageHead
            title={t("nav.modelMarket")}
            sub={t("modelMarket.intro")}
          />
          <ListToolbar>
            <SearchInput value={q} onChange={setQ} placeholder={t("modelMarket.search")} />
            <CountFilter
              value={kind}
              onChange={setKind}
              options={[
                { value: "all", label: t("common.all") },
                { value: "chat", label: t("agent.chat") },
                { value: "embedding", label: t("model.embedding") },
              ]}
            />
          </ListToolbar>
        </>
      }
    >
      <ErrorBox error={marketQ.error} onRetry={() => void marketQ.refetch()} />
      {marketQ.isPending ? (
        <Skeleton active paragraph={{ rows: 6 }} />
      ) : marketQ.isLoadingError ? null : rows.length === 0 ? (
        <EmptyState>{q ? t("modelMarket.noMatch") : t("modelMarket.empty")}</EmptyState>
      ) : (
        <CardGrid>
          {rows.map((m) => (
            <MarketCard key={m.id} model={m} manage={manage} onAdd={() => setAdding(m)} />
          ))}
        </CardGrid>
      )}
      {adding && <AdoptModal model={adding} onClose={() => setAdding(undefined)} />}
    </PageFrame>
  );
}

function MarketCard({ model: m, manage, onAdd }: { model: MgMarketModel; manage: boolean; onAdd: () => void }) {
  const added = m.adoption;
  return (
    <ItemCard
      title={m.display_name}
      tags={m.status !== "listed" && <Tag color={m.status === "disabled" ? "error" : "default"}>{m.status_text}</Tag>}
      sub={<span style={{ fontFamily: "var(--mono)" }}>{m.name}</span>}
      desc={m.description || undefined}
      foot={added ? <Link href="/models">{t("modelMarket.manageInModels")}</Link> : !manage && t("modelMarket.askAdmin")}
      actions={
        added ? (
          <Tag color="success">{t("service.added")}</Tag>
        ) : (
          manage && (
            <Button size="small" type="primary" onClick={onAdd}>
              {t("modelMarket.addToOrg")}
            </Button>
          )
        )
      }
    >
      <div className={pageStyles.cardTags}>
        <CapTags model={m} />
      </div>
      <div className={styles.muted} style={{ fontSize: 12.5 }}>
        {t("modelMarket.priceAndLimit", { price: priceText(m.price), limit: marketLimitText(added?.limit ?? m.limit) })}
      </div>
      {m.delist_reason && m.status === "delisted" && (
        <div className={styles.muted} style={{ fontSize: 12.5 }}>
          {t("modelMarket.delisted", { reason: m.delist_reason })}
        </div>
      )}
    </ItemCard>
  );
}

function CapTags({ model: m }: { model: MgMarketModel }) {
  const c = m.caps;
  return (
    <>
      <Tag>{interfacesText(c)}</Tag>
      {c.vision && <Tag color="blue">{t("model.vision")}</Tag>}
      {c.interfaces.includes("chat") && c.tools && <Tag>{t("studio.tools")}</Tag>}
      {c.interfaces.includes("chat") && c.thinking !== "none" && <Tag>{t("model.thinking")}</Tag>}
      {c.context_window ? <Tag>{t("model.context", { size: fmtTokens(c.context_window) })}</Tag> : null}
    </>
  );
}

function AdoptModal({ model: m, onClose }: { model: MgMarketModel; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const { adopt } = useMgMarketActions();
  const [visibility, setVisibility] = useState<MgVisibility>("public");
  return (
    <Modal
      open
      title={t("modelMarket.addTitle", { name: m.display_name })}
      okText={t("common.add")}
      cancelText={t("common.cancel")}
      confirmLoading={adopt.isPending}
      onCancel={onClose}
      onOk={() =>
        adopt.mutate(
          { market_model_id: m.id, visibility },
          {
            onSuccess: () => {
              message.success(t("modelMarket.addedNamed", { name: m.display_name }));
              onClose();
            },
            onError: (e) => message.error(errorText(e)),
          },
        )
      }
    >
      <div style={{ fontWeight: 600, margin: "4px 0 8px" }}>{t("modelMarket.whoCanSelect")}</div>
      <Radio.Group value={visibility} onChange={(e) => setVisibility(e.target.value as MgVisibility)}>
        <Space direction="vertical">
          <Radio value="public">
            <Rich>{t.rich("modelMarket.everyone", { span: (said) => <span className={styles.muted}>{said}</span> })}</Rich>
          </Radio>
          <Radio value="private">
            <Rich>{t.rich("modelMarket.authorizedOnly", { span: (said) => <span className={styles.muted}>{said}</span> })}</Rich>
          </Radio>
        </Space>
      </Radio.Group>
      <ul className={styles.muted} style={{ margin: "16px 0 0", paddingLeft: 18, lineHeight: 1.8 }}>
        <li>{t("modelMarket.upstreamNote")}</li>
        <li>
          {t("modelMarket.usageNote", { price: priceText(m.price), limit: marketLimitText(m.limit) })}
        </li>
        <li>
          {t("modelMarket.nameReserved")} <span style={{ fontFamily: "var(--mono)" }}>{m.name}</span>
        </li>
        <li>{t("modelMarket.delistNote")}</li>
      </ul>
    </Modal>
  );
}
