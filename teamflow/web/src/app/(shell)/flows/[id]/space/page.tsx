"use client";

import { usePathParams } from "@atlas/site";
import { Button, Upload } from "antd";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { FileViewer } from "@/components/FilePreview";
import { FlowHeader } from "@/components/FlowHeader";
import { deliveryOf, SpaceTree } from "@/components/NodePanel";
import { AgentChip, Empty, Icon, LoadError, Loading, Page, viewHref, Who } from "@/components/ui";
import { useFlow, useUpload } from "@/lib/flow";
import type { SpaceEntry } from "@/lib/types";

export default function FilesPage() {
  const { id } = usePathParams("/flows/[id]/space");
  const router = useRouter();
  const params = useSearchParams();
  const dir = params.get("dir") ?? "";
  const picked = params.get("file") ?? undefined;
  const { proc, nameOf, agentOf, version } = useFlow(id);
  const upload = useUpload(id);
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set(dir ? [dir] : []));
  const toggle = (path: string) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (!next.delete(path)) next.add(path);
      return next;
    });
  const pick = (path: string) => router.replace(`/flows/${id}/space?file=${encodeURIComponent(path)}`);

  if (proc.error) return <LoadError error={proc.error} />;
  if (!proc.data) return <Loading />;
  const p = proc.data;
  const canWrite = p.can_run && p.status === "running";
  const working = p.status === "running" && p.nodes.some((n) => n.status === "working");
  const byName = Object.fromEntries(p.nodes.map((n) => [n.name, n]));

  const author = (e: SpaceEntry) => {
    if (e.uploaded_by) return <Who name={nameOf(e.uploaded_by)} size={16} />;
    const n = byName[e.path.split("/")[0] ?? ""];
    const agent = n ? agentOf(n) : null;
    return agent ? <AgentChip name={agent} size={16} /> : null;
  };
  const materials = p.materials_dir;
  const put = (file: File) => upload(file, materials).then(() => setOpen((s) => new Set([...s, materials])));

  return (
    <Page>
      <FlowHeader process={p} tab="files" version={version} nameOf={nameOf} />
      {p.status !== "running" && (
        <div className="banner info" style={{ marginBottom: 12 }}>
          <Icon name="lock" size={15} />
          <div>{t("space.closed", { state: p.status === "completed" ? t("common.completed") : t("flow.isTerminated") })}</div>
        </div>
      )}
      <div className="tf-files">
        <div className="card" style={{ padding: 6 }}>
          <SpaceTree
            processId={p.id}
            dir=""
            depth={0}
            working={working}
            open={open}
            toggle={toggle}
            delivered={deliveryOf(p)}
            onPick={pick}
            picked={picked}
            meta={author}
          />
          {canWrite && (
            <Upload multiple showUploadList={false} customRequest={({ file, onSuccess }) => void put(file as File).then(() => onSuccess?.({}))}>
              <Button block icon={<Icon name="upload" size={14} />} style={{ marginTop: 6 }} title={t("space.uploadTo", { dir: materials })}>
                {t("space.uploadMaterials")}
              </Button>
            </Upload>
          )}
        </div>
        <div className="card pad" style={{ minHeight: 360 }}>
          {picked ? (
            <>
              <div className="row" style={{ marginBottom: 10 }}>
                <b className="ellipsis">{picked}</b>
                <span className="sp" />
                <Link className="sm row" style={{ gap: 4 }} href={viewHref(p.id, picked)} target="_blank" rel="noopener">
                  <Icon name="expand" size={14} />
                  {t("space.newTab")}
                </Link>
              </div>
              <FileViewer key={picked} processId={p.id} path={picked} />
            </>
          ) : (
            <Empty icon="file" title={t("space.pickFile")} />
          )}
        </div>
      </div>
    </Page>
  );
}
