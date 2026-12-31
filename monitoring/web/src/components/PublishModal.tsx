"use client";

import type { RisingOut, RuleRisingOut } from "@atlas/api-types/monitoring";
import { DataTable } from "@atlas/ui";
import { Modal } from "antd";

import { t } from "@/i18n";

import styles from "./biz.module.css";
import { LevelTag } from "./tags";

export function PublishModal({ rising, busy, onPublish, onClose }: { rising: RuleRisingOut; busy: boolean; onPublish: () => void; onClose: () => void }) {
  return (
    <Modal open title={t("rule.publish")} okText={t("common.publish")} confirmLoading={busy} onOk={onPublish} onCancel={onClose}>
      <div className={styles.stack}>
        <div>{t("rule.willFire", { count: rising.count, who: rising.channels.join(t("common.listSeparator")) })}</div>
        <DataTable<RisingOut>
          inset
          rowKey="object"
          dataSource={rising.data}
          columns={[
            { title: t("alert.object"), render: (_, o) => o.object || "—" },
            { title: t("alert.value"), render: (_, o) => o.value },
            { title: t("level.title"), width: 100, render: (_, o) => <LevelTag level={o.level} /> },
          ]}
        />
        {rising.count > rising.data.length && <span className={styles.sub}>{t("rule.objects", { count: rising.count })}</span>}
      </div>
    </Modal>
  );
}
