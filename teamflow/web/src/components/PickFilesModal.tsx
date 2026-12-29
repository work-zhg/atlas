"use client";

import { errorText } from "@atlas/ui";
import { Checkbox, Modal, Spin } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { useSpace } from "@/lib/queries";

import { Icon } from "./ui";

export function PickFilesModal({
  processId,
  startDir,
  picked,
  onPick,
  onClose,
}: {
  processId: string;
  startDir: string;
  picked: string[];
  onPick: (paths: string[]) => void;
  onClose: () => void;
}) {
  const [dir, setDir] = useState(startDir);
  const space = useSpace(processId, dir);
  const [sel, setSel] = useState<string[]>([]);
  const parts = dir ? dir.split("/") : [];
  const on = (p: string) => sel.includes(p) || picked.includes(p);
  const toggle = (p: string) => {
    if (picked.includes(p)) return;
    setSel((s) => (s.includes(p) ? s.filter((x) => x !== p) : [...s, p]));
  };

  return (
    <Modal open width={600} title={t("pick.otherFolders")} onCancel={onClose} onOk={() => onPick(sel)} okText={t("pick.add", { count: sel.length })} okButtonProps={{ disabled: !sel.length }}>
      <div className="row sm" style={{ margin: "4px 0 8px" }}>
        <a onClick={() => setDir("")}>{t("common.all")}</a>
        {parts.map((seg, i) => (
          <span key={i} className="row" style={{ gap: 4 }}>
            <span className="faint">/</span>
            <a onClick={() => setDir(parts.slice(0, i + 1).join("/"))}>{seg}</a>
          </span>
        ))}
      </div>
      <div className="col" style={{ gap: 6, maxHeight: 340, overflowY: "auto" }}>
        {space.isPending ? (
          <Spin />
        ) : space.error ? (
          <div className="sm muted">{errorText(space.error)}</div>
        ) : !space.data?.entries.length ? (
          <div className="sm muted">{t("pick.emptyFolder")}</div>
        ) : (
          space.data.entries.map((e) =>
            e.is_dir ? (
              <div key={e.path} className="pickrow" onClick={() => setDir(e.path)}>
                <Icon name="folder" size={15} />
                <span className="grow">{e.name}</span>
                <Icon name="right" size={14} />
              </div>
            ) : (
              <div key={e.path} className={`pickrow ${on(e.path) ? "on" : ""}`} onClick={() => toggle(e.path)}>
                <Checkbox checked={on(e.path)} disabled={picked.includes(e.path)} />
                <span className="grow ellipsis">{e.name}</span>
              </div>
            ),
          )
        )}
      </div>
    </Modal>
  );
}
