"use client";

/**
 * 流程 · 文件：这条流程共用的文件夹（后端叫流程空间）。左边是目录树（和步骤页的工作空间同一个），
 * 右边预览点中的文件。文件行上标交付状态（已交付 / 评审中）和谁写的。
 *
 * ★ 文件不做版本管理：只有当前内容；评审记录记的是「这一轮交了哪些文件」。
 * ★ 每一步的数字员工按约定把文件写在「步骤名/」下；成员上传默认放进「资料/」，数字员工开工时会收到清单。
 */
import { usePathParams } from "@atlas/site";
import { Button, Upload } from "antd";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { FileViewer } from "@/components/FilePreview";
import { FlowHeader } from "@/components/FlowHeader";
import { deliveryOf, SpaceTree } from "@/components/NodePanel";
import { AgentChip, Empty, Icon, LoadError, Loading, Page, viewHref, Who } from "@/components/ui";
import { MATERIALS_DIR } from "@/lib/format";
import { useFlow, useUpload } from "@/lib/flow";
import type { SpaceEntry } from "@/lib/types";

export default function FilesPage() {
  const { id } = usePathParams("/flows/[id]/space");
  const router = useRouter();
  const params = useSearchParams();
  // ?dir= 是从别处跳来时要展开的文件夹（如步骤页「先把资料传到 文件 · 资料」）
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
  const byName = Object.fromEntries(p.nodes.map((n) => [n.name, n]));

  const author = (e: SpaceEntry) => {
    if (e.uploaded_by) return <Who name={nameOf(e.uploaded_by)} size={16} />;
    const n = byName[e.path.split("/")[0] ?? ""];
    const agent = n ? agentOf(n) : null;
    return agent ? <AgentChip name={agent} size={16} /> : null;
  };
  const put = (file: File) => upload(file, MATERIALS_DIR).then(() => setOpen((s) => new Set([...s, MATERIALS_DIR])));

  return (
    <Page>
      <FlowHeader process={p} tab="files" version={version} nameOf={nameOf} />
      {p.status !== "running" && (
        <div className="banner info" style={{ marginBottom: 12 }}>
          <Icon name="lock" size={15} />
          <div>流程{p.status === "completed" ? "已完成" : "已终止"}：文件只能看、不能改</div>
        </div>
      )}
      <div style={{ display: "grid", gridTemplateColumns: "minmax(320px, 420px) minmax(0,1fr)", gap: 14, alignItems: "start" }}>
        <div className="card" style={{ padding: 6 }}>
          <SpaceTree
            processId={p.id}
            dir=""
            depth={0}
            open={open}
            toggle={toggle}
            delivered={deliveryOf(p)}
            onPick={pick}
            picked={picked}
            meta={author}
          />
          {canWrite && (
            <Upload multiple showUploadList={false} customRequest={({ file, onSuccess }) => void put(file as File).then(() => onSuccess?.({}))}>
              <Button block icon={<Icon name="upload" size={14} />} style={{ marginTop: 6 }} title={`上传到「${MATERIALS_DIR}」`}>
                上传资料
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
                  新标签打开
                </Link>
              </div>
              <FileViewer key={picked} processId={p.id} path={picked} />
            </>
          ) : (
            <Empty icon="file" title="点左边的文件在这里看" />
          )}
        </div>
      </div>
    </Page>
  );
}
