"use client";

import { DataTable, errorText, NameCell } from "@atlas/ui";
import { EffectTag } from "@atlas/mcp-forms-ui";
import { App as AntdApp, Button, Modal } from "antd";
import { useEffect, useState } from "react";

import { type GwDiscoveredTool, type GwServiceDetail, useServiceActions } from "@/api/mcp-gateway";
import { t } from "@/i18n";
import type { Address } from "./address";
import { Field, FilePicker } from "./AddressFields";
import { ConnectProblem } from "./ConnectProblem";
import styles from "./mcp.module.css";

export function ImportModal({ service, onClose }: { service: GwServiceDetail; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const { rediscover, importTools } = useServiceActions(service.name);
  const byFile = service.manage?.connection.discovery === "descriptor";
  const [file, setFile] = useState<Address["file"]>();
  const [picked, setPicked] = useState<string[]>([]);
  const { mutate: read, data: found } = rediscover;
  const content = file?.content ?? null;

  useEffect(() => {
    if (!byFile || content) read(content);
  }, [read, byFile, content]);

  const more = (found?.tools ?? []).filter((one) => !one.exists);
  const save = () =>
    importTools.mutate(
      { selected: picked, file: content },
      {
        onSuccess: () => {
          message.success(t("mcp.importedCount", { count: picked.length }));
          onClose();
        },
        onError: (e) => void message.error(errorText(e)),
      },
    );

  return (
    <Modal
      open
      width={860}
      title={t("mcp.importMore")}
      onCancel={onClose}
      footer={[
        <Button key="cancel" onClick={onClose}>
          {t("common.cancel")}
        </Button>,
        <Button key="save" type="primary" disabled={picked.length === 0} loading={importTools.isPending} onClick={save}>
          {picked.length > 0 ? t("mcp.importCount", { count: picked.length }) : t("mcp.import")}
        </Button>,
      ]}
    >
      {byFile && (
        <Field label={t("connect.descriptor")}>
          <FilePicker accept=".pb,.desc,.protoset,.bin" file={file} onPick={setFile} />
        </Field>
      )}
      <ConnectProblem error={rediscover.error} />
      <DataTable<GwDiscoveredTool>
        inset
        rowKey="key"
        loading={rediscover.isPending}
        dataSource={more}
        scroll={{ y: 380 }}
        empty={found ? t("mcp.nothingNew") : " "}
        rowSelection={{
          selectedRowKeys: picked,
          onChange: (keys) => setPicked(keys as string[]),
          getCheckboxProps: (one) => ({ disabled: !!one.unsupported }),
        }}
        columns={[
          {
            title: t("gateway.tool"),
            render: (_, one) => (
              <NameCell
                name={<span className={styles.toolName}>{one.unsupported ? one.label : one.name}</span>}
                sub={<span className={styles.oneLine}>{one.unsupported ? t("gateway.notSupported", { reason: one.unsupported }) : one.description}</span>}
              />
            ),
          },
          { title: t("mcp.impact"), width: 130, render: (_, one) => (one.unsupported ? "—" : <EffectTag effect={one.effect} />) },
        ]}
      />
    </Modal>
  );
}
