"use client";

import type { ObjectOut, RulePreviewOut } from "@atlas/api-types/monitoring";
import { DataTable } from "@atlas/ui";
import { Modal } from "antd";

import { t } from "@/i18n";
import { useChannelNames } from "@/lib/channels";

import styles from "./biz.module.css";
import { LevelTag } from "./tags";

export function PublishModal({
  rising,
  dimension,
  busy,
  onPublish,
  onClose,
}: {
  rising: RulePreviewOut["rising"];
  dimension: string | undefined;
  busy: boolean;
  onPublish: () => void;
  onClose: () => void;
}) {
  const names = useChannelNames();
  return (
    <Modal open title={t("rule.publish")} okText={t("common.publish")} confirmLoading={busy} onOk={onPublish} onCancel={onClose}>
      <div className={styles.stack}>
        <div>{t("rule.willFire", { count: rising.count, who: names(rising.channels) })}</div>
        <DataTable<ObjectOut>
          inset
          rowKey="key"
          dataSource={rising.objects}
          columns={[
            { title: dimension ?? t("alert.object"), render: (_, o) => o.name || t("alert.whole") },
            { title: t("alert.value"), align: "right", render: (_, o) => o.value ?? "—" },
            { title: t("level.title"), width: 100, render: (_, o) => o.level && <LevelTag level={o.level} /> },
          ]}
        />
        {rising.count > rising.objects.length && <span className={styles.sub}>{t("preview.objects", { count: rising.count })}</span>}
      </div>
    </Modal>
  );
}
