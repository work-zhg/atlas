"use client";

import { usePathParams } from "@atlas/site";
import { errorText } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Input, Modal, Select, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { MARKET_CATEGORIES } from "@/components/shell/AppShell";
import { TemplateEditor } from "@/components/TemplateEditor";
import { Icon, LoadError, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import { useMarketTemplate } from "@/lib/queries";
import type { MarketCategory, MarketTemplate, Structure } from "@/lib/types";

const BLANK: Structure = {
  roles: {},
  flow: [{ type: "node", id: "n1" }],
  nodes: { n1: { name: t("market.step1"), instructions: "", exec_role: "", admit: null, exit: { roles: [], rule: "any" } } },
};

export default function MarketEditor() {
  const { id } = usePathParams("/market/[id]/edit");
  const qc = useQueryClient();
  const m = useMarketTemplate(id);
  const [meta, setMeta] = useState(false);

  if (m.error) return <LoadError error={m.error} />;
  if (!m.data) return <Loading />;
  const one = m.data;
  if (one.draft === undefined) return <LoadError error={new ApiError(403, "FORBIDDEN", t("market.opsOnly"))} />;

  const save = async (structure: Structure) => {
    const r = await api.put(`/market/${id}/draft`, { structure });
    return { errors: r.errors, warnings: r.warnings };
  };
  const publish = async (note: string) => {
    await api.post(`/market/${id}/publish`, { note: note || null });
    await qc.invalidateQueries({ queryKey: ["market"] });
  };

  return (
    <>
      <TemplateEditor
        key={one.id}
        title={one.name}
        backHref={`/market/${one.id}`}
        structure={one.draft ?? one.structure ?? BLANK}
        nextVersion={one.latest_version + 1}
        save={save}
        publish={publish}
        roleHint={t("market.rolesNote")}
        publishHint={t("market.publishNote", { version: one.latest_version + 1, more: one.status === "draft" ? t("market.firstVersion") : "" })}
        tags={
          <>
            <Tag color="purple">{t("market.title")}</Tag>
            {one.latest_version > 0 && <Tag>v{one.latest_version}</Tag>}
            <Button size="small" type="text" icon={<Icon name="pencil" size={13} />} onClick={() => setMeta(true)}>
              {t("common.basicInfo")}
            </Button>
          </>
        }
      />
      {meta && <MetaModal t={one} onClose={() => setMeta(false)} />}
    </>
  );
}

function MetaModal({ t: one, onClose }: { t: MarketTemplate; onClose: () => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [name, setName] = useState(one.name);
  const [category, setCategory] = useState<MarketCategory>(one.category);
  const [description, setDescription] = useState(one.description ?? "");
  const [who, setWho] = useState(one.who ?? "");
  const [color, setColor] = useState(one.color ?? "");
  const ok = async () => {
    try {
      await api.put(`/market/${one.id}/draft`, { name: name.trim(), category, description, who, color: color || null });
      await qc.invalidateQueries({ queryKey: ["market"] });
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  };
  return (
    <Modal open title={t("common.basicInfo")} onCancel={onClose} onOk={() => void ok()} okText={t("common.save")} okButtonProps={{ disabled: !name.trim() }}>
      <div className="col" style={{ gap: 10 }}>
        <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} placeholder={t("common.name")} />
        <Select value={category} onChange={setCategory} options={MARKET_CATEGORIES.filter((c) => c.key !== "all").map((c) => ({ value: c.key, label: c.label }))} />
        <Input value={who} onChange={(e) => setWho(e.target.value)} maxLength={64} placeholder={t("market.whoExample")} />
        <Input.TextArea value={description} onChange={(e) => setDescription(e.target.value)} maxLength={500} autoSize={{ minRows: 3 }} placeholder={t("common.notes")} />
        <Input value={color} onChange={(e) => setColor(e.target.value)} maxLength={16} placeholder={t("market.colorExample")} />
      </div>
    </Modal>
  );
}
