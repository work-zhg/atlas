"use client";

import { INTERFACE_LABEL } from "@atlas/model-params-ui";
import { DataTable, Icon, ListToolbar, LOCAL_PAGING, NameCell, PageHead, RowActions, SearchInput } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Select } from "antd";
import { useState } from "react";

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
        title="模型市场"
        extra={
          <>
            <Button onClick={() => setMapping(true)}>参数映射</Button>
            <Button type="primary" icon={<Icon name="plus" />} disabled={!can.write} title={can.writeHint} onClick={() => setCreating(true)}>
              上架模型
            </Button>
          </>
        }
      />
      <ListToolbar>
        <SearchInput placeholder="搜索模型名称、模型 ID" value={keyword} onChange={setKeyword} />
        <Select
          allowClear
          aria-label="类型"
          placeholder="全部类型"
          style={{ width: 120 }}
          value={kind}
          onChange={setKind}
          options={(["chat", "embedding", "rerank"] as const).map((value) => ({ value, label: INTERFACE_LABEL[value] }))}
        />
        <Select
          allowClear
          aria-label="供应商"
          placeholder="全部供应商"
          style={{ width: 150 }}
          value={provider}
          onChange={setProvider}
          options={used.map((value) => ({ value, label: providerName(value) }))}
        />
        <Select allowClear aria-label="状态" placeholder="全部状态" style={{ width: 120 }} value={status} onChange={setStatus} options={STATUS_OPTIONS} />
      </ListToolbar>
      <DataTable<OpsMarketModel>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="id"
        loading={q.isLoading}
        dataSource={rows}
        pagination={LOCAL_PAGING}
        empty={kw || kind || provider || status ? "没有符合条件的模型" : "暂无模型"}
        onOpen={(m) => setOpen(m.id)}
        columns={[
          { title: "模型", minWidth: 220, render: (_, m) => <NameCell name={m.display_name} sub={m.name} mono /> },
          { title: "类型", width: 110, render: (_, m) => typeText(m) },
          { title: "供应商", width: 140, render: (_, m) => providerName(m.upstream.provider) },
          {
            title: "输入 / 输出价格",
            width: 170,
            align: "right",
            render: (_, m) => <span title="元 / 百万 token">{`¥${price(m.price.input)} / ¥${price(m.price.output)}`}</span>,
          },
          { title: "连接", width: 90, render: (_, m) => <ConnectionTag upstream={m.upstream} /> },
          { title: "状态", width: 90, render: (_, m) => <StatusTag status={m.status} /> },
          { title: "操作", width: 150, render: (_, m) => <RowActions items={actions.items(m)} /> },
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
