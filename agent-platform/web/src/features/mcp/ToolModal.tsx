"use client";

import { DataTable } from "@atlas/ui";
import { EffectTag, type GwGrpcMapping, restMappingOf, STREAM_LABEL } from "@atlas/mcp-forms-ui";
import { Button, Modal } from "antd";

import type { GwServiceDetail, GwTool } from "@/api/mcp-gateway";
import { DescriptionBox } from "@/features/descriptions/DescriptionBox";
import { t } from "@/i18n";
import type { Tested } from "./descriptions";
import styles from "./mcp.module.css";
import { type Param, paramsOf } from "./params";
import { aboutTool, isOn } from "./words";

interface ToolModalProps {
  service: GwServiceDetail;
  tool: GwTool;
  tested: Tested;
  onTry: () => void;
  onEdit: () => void;
  onClose: () => void;
}

export function ToolModal({ service, tool, tested, onTry, onEdit, onClose }: ToolModalProps) {
  const manage = service.can_manage && !service.platform;
  return (
    <Modal
      open
      width={760}
      title={
        <span className={styles.modalTitle}>
          <span className={styles.mono}>{tool.name}</span>
          <EffectTag effect={tool.effect} />
        </span>
      }
      onCancel={onClose}
      footer={[
        <Button key="close" onClick={onClose}>
          {t("common.close")}
        </Button>,
        manage && (
          <Button key="try" onClick={onTry}>
            {t("mcp.try")}
          </Button>
        ),
      ]}
    >
      <div className={styles.fieldLabel}>{t("common.description")}</div>
      {manage && isOn(tool) ? (
        <DescriptionBox
          result={tested.tool(tool.name)}
          error={tested.error}
          text={tool.scene}
          original={tool.description}
          adopted={service.status === "draft" ? t("common.saved") : t("mcp.adoptedNow")}
          onSave={(text) => tested.save({ kind: "tool", name: tool.name }, text)}
          onRetry={tested.retry}
        />
      ) : (
        <div className={styles.text}>{aboutTool(tool) || t("common.noDescription")}</div>
      )}
      <div className={styles.fieldLabel}>{t("common.parameters")}</div>
      <DataTable<Param>
        inset
        rowKey="name"
        dataSource={paramsOf(tool)}
        empty={t("service.noParams")}
        columns={[
          { title: t("common.name"), render: (_, one) => <span className={styles.mono}>{one.name}</span> },
          { title: t("common.notes"), render: (_, one) => one.about || "—" },
          { title: t("common.required"), width: 80, render: (_, one) => (one.required ? t("description.yes") : "") },
        ]}
      />
      {manage && tool.mapping && (
        <>
          <div className={styles.fieldLabel}>{service.kind === "grpc" ? t("gateway.method") : t("mcp.behindApi")}</div>
          <div className={styles.mapping}>
            <code>{mappingText(service, tool)}</code>
            <a onClick={onEdit}>{t("common.edit")}</a>
          </div>
        </>
      )}
    </Modal>
  );
}

function mappingText(service: GwServiceDetail, tool: GwTool): string {
  if (service.kind === "grpc") {
    const { method, stream } = tool.mapping as unknown as GwGrpcMapping;
    return stream === "unary" ? method : `${method} · ${STREAM_LABEL[stream]}`;
  }
  const { method, path } = restMappingOf(tool.mapping);
  return `${method} ${path}`;
}
