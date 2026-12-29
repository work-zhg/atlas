"use client";

import { CardGrid, errorText, ItemCard, PageHead } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Input, Modal, Select, Tag } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { MARKET_CATEGORIES } from "@/components/shell/AppShell";
import { Empty, Icon, LoadError, Loading, Page } from "@/components/ui";
import { api } from "@/lib/api";
import { MARKET_STATUS } from "@/lib/format";
import { useMarket, useTemplates } from "@/lib/queries";
import { summary } from "@/lib/structure";
import { useCurrentTeam } from "@/lib/team";
import type { MarketCategory } from "@/lib/types";

export default function MarketPage() {
  const cat = useSearchParams().get("cat") ?? "all";
  const router = useRouter();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const market = useMarket(cat);
  const { team } = useCurrentTeam();
  const mine = useTemplates(team?.id);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [category, setCategory] = useState<MarketCategory>("rd");
  const maintainer = !!market.data?.maintainer;
  const copied = (mid: string) => (mine.data ?? []).filter((t) => t.origin?.market_template_id === mid);
  const label = MARKET_CATEGORIES.find((c) => c.key === cat)?.label;

  const create = async () => {
    try {
      const t = await api.post("/market", { name: name.trim(), category });
      await qc.invalidateQueries({ queryKey: ["market"] });
      router.push(`/market/${t.id}/edit`);
    } catch (e) {
      message.error(errorText(e));
    }
  };

  return (
    <Page>
      <PageHead
        title={t("market.titleWith", { label: cat === "all" ? "" : ` · ${label}` })}
        extra={
          maintainer && (
            <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
              {t("market.new")}
            </Button>
          )
        }
      />
      {market.isPending ? (
        <Loading />
      ) : market.isLoadingError ? (
        <LoadError error={market.error} onRetry={() => void market.refetch()} />
      ) : !market.data?.items.length ? (
        <div className="card">
          <Empty icon="grid" title={t("market.noneInCategory")} />
        </div>
      ) : (
        <CardGrid>
          {market.data.items.map((m) => (
            <ItemCard
              key={m.id}
              href={`/market/${m.id}`}
              icon={
                <span className="ic2" style={{ background: m.color || "var(--primary)" }}>
                  <Icon name="share" size={16} />
                </span>
              }
              title={m.name}
              tags={maintainer && <Tag color={MARKET_STATUS[m.status][1]}>{MARKET_STATUS[m.status][0]}</Tag>}
              sub={[m.category_name, m.who].filter(Boolean).join(" · ")}
              desc={m.description ?? undefined}
              foot={[
                m.latest_version ? `v${m.latest_version}` : t("common.draft"),
                maintainer && m.copies != null && t("market.copies", { copies: m.copies, tenants: m.tenants }),
              ]
                .filter(Boolean)
                .join(" · ")}
              actions={copied(m.id).length > 0 && <Tag color="success">{t("market.copiedBy", { name: team?.name })}</Tag>}
            >
              {m.structure && <div className="mini">{summary(m.structure)}</div>}
            </ItemCard>
          ))}
        </CardGrid>
      )}
      <Modal open={creating} title={t("market.newTitle")} onCancel={() => setCreating(false)} onOk={() => void create()} okText={t("common.new")} okButtonProps={{ disabled: !name.trim() }}>
        <div className="col" style={{ gap: 10 }}>
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} placeholder={t("market.nameHint")} />
          <Select
            value={category}
            onChange={setCategory}
            options={MARKET_CATEGORIES.filter((c) => c.key !== "all").map((c) => ({ value: c.key, label: c.label }))}
          />
        </div>
      </Modal>
    </Page>
  );
}
