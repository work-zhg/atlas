"use client";

import { INTERFACE_LABEL } from "@atlas/model-params-ui";
import { DataTable, Icon, ListToolbar, LOCAL_PAGING, NameCell, PageHead, RowActions, SearchInput } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { ModelForm } from "@/components/ModelForm";
import { ModelView } from "@/components/ModelView";
import { ParamMaps } from "@/components/ParamMaps";
import { ConnectionTag, STATUS_OPTIONS, StatusTag, typeText } from "@/components/tags";
import { useModelActions } from "@/components/useModelActions";
import { gateway, MODELS, useCan, useProviders } from "@/lib/api";
import type { MarketStatus, OpsMarketModel } from "@/lib/types";

type Kind = OpsMarketModel["caps"]["interfaces"][number];

const price = (v: string) => Number(v).toFixed(2);

export default function ModelMarketPage() {
  const can = useCan();
  const actions = useModelActions();
  const q = useQuery({ queryKey: MODELS, queryFn: () => gateway.get("/market/models") });
  const providers = useProviders().data ?? [];
  const [keyword, setKeyword] = useState("");
  const [kind, setKind] = useState<Kind>();
  const [provider, setProvider] = useState<string>();
  const [status, setStatus] = useState<MarketStatus>();
  const [creating, setCreating] = useState(false);
  const [mapping, setMapping] = useState(false);
  const [open, setOpen] = useState<string | null>(null);

  const providerName = (code: string) => providers.find((p) => p.code === code)?.name ?? code;
  const kw = keyword.trim().toLowerCase();
  const rows = q.data?.filter(
    (m) =>
      (!kw || m.display_name.toLowerCase().includes(kw) || m.name.toLowerCase().includes(kw)) &&
      (!kind || m.caps.interfaces.includes(kind)) &&
      (!provider || m.upstream.provider === provider) &&
      (!status || m.status === status),
  );
  const used = [...new Set((q.data ?? []).map((m) => m.upstream.provider))];
  const shown = q.data?.find((m) => m.id === open);

  return (
    <>
      <PageHead
        title={t("market.title")}
        extra={
          <>
            <Button onClick={() => setMapping(true)}>{t("market.paramMaps")}</Button>
            <Button type="primary" icon={<Icon name="plus" />} disabled={!can.write} title={can.writeHint} onClick={() => setCreating(true)}>
              {t("market.listModel")}
            </Button>
          </>
        }
      />
      <ListToolbar>
        <SearchInput placeholder={t("market.search")} value={keyword} onChange={setKeyword} />
        <Select
          allowClear
          aria-label={t("common.type")}
          placeholder={t("common.allTypes")}
          style={{ width: 120 }}
          value={kind}
          onChange={setKind}
          options={(["chat", "embedding", "rerank"] as const).map((value) => ({ value, label: INTERFACE_LABEL[value] }))}
        />
        <Select
          allowClear
          aria-label={t("model.vendor")}
          placeholder={t("market.allVendors")}
          style={{ width: 150 }}
          value={provider}
          onChange={setProvider}
          options={used.map((value) => ({ value, label: providerName(value) }))}
        />
        <Select allowClear aria-label={t("common.status")} placeholder={t("common.allStatuses")} style={{ width: 120 }} value={status} onChange={setStatus} options={STATUS_OPTIONS} />
      </ListToolbar>
      <DataTable<OpsMarketModel>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="id"
        loading={q.isLoading}
        dataSource={rows}
        pagination={LOCAL_PAGING}
        empty={kw || kind || provider || status ? t("market.noMatch") : t("market.empty")}
        onOpen={(m) => setOpen(m.id)}
        columns={[
          { title: t("common.model"), minWidth: 220, render: (_, m) => <NameCell name={m.display_name} sub={m.name} mono /> },
          { title: t("common.type"), width: 110, render: (_, m) => typeText(m) },
          { title: t("model.vendor"), width: 140, render: (_, m) => providerName(m.upstream.provider) },
          {
            title: t("market.price"),
            width: 170,
            align: "right",
            render: (_, m) => <span title={t("market.priceUnit")}>{`¥${price(m.price.input)} / ¥${price(m.price.output)}`}</span>,
          },
          { title: t("market.connection"), width: 90, render: (_, m) => <ConnectionTag upstream={m.upstream} /> },
          { title: t("common.status"), width: 90, render: (_, m) => <StatusTag status={m.status} /> },
          { title: t("common.actions"), width: 150, render: (_, m) => <RowActions items={actions.items(m)} /> },
        ]}
      />
      {shown && (
        <ModelView model={shown} provider={providerName(shown.upstream.provider)} actions={actions.items(shown)} onClose={() => setOpen(null)} />
      )}
      {creating && <ModelForm onClose={() => setCreating(false)} />}
      {mapping && <ParamMaps onClose={() => setMapping(false)} />}
      {actions.element}
    </>
  );
}
