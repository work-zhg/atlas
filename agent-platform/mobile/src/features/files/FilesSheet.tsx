import { useMemo, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

import type { Thread } from "@atlas/chat-ui/src/api/types";
import { relativeTime } from "@atlas/chat-ui/src/lib/format";
import { byName } from "@atlas/web-core";
import { t } from "@/i18n";
import { useDeviceChanges, useDeviceDir, useThreadFiles } from "@/api/queries";
import { Button, Empty, Icon, Loading, Sheet } from "@/components/ui";
import { C, F, MONO } from "@/theme";
import { baseName, dirName, FileIcon, fmtSize } from "./look";

interface Node {
  name: string;
  path: string;
  isDir: boolean;
  size?: number;
  time?: string;
  children: Node[];
}

function buildTree(files: { path: string; size: number; modified_at?: string | null }[]): Node[] {
  const root: Node = { name: "", path: "", isDir: true, children: [] };
  for (const f of files) {
    const parts = f.path.split("/");
    let cur = root;
    parts.forEach((part, i) => {
      const path = parts.slice(0, i + 1).join("/");
      const isFile = i === parts.length - 1;
      let child = cur.children.find((c) => c.name === part && c.isDir === !isFile);
      if (!child) {
        child = { name: part, path, isDir: !isFile, children: [], ...(isFile ? { size: f.size, time: f.modified_at ?? undefined } : {}) };
        cur.children.push(child);
      }
      cur = child;
    });
  }
  const sort = (n: Node) => {
    n.children.sort((a, b) => (a.isDir === b.isDir ? byName(a.name, b.name) : a.isDir ? -1 : 1));
    n.children.forEach(sort);
  };
  sort(root);
  return root.children;
}

export function FilesSheet({
  open,
  onClose,
  thread,
  running,
  onOpenFile,
  onOpenWorkspace,
}: {
  open: boolean;
  onClose: () => void;
  thread: Thread;
  running: boolean;
  onOpenFile: (path: string) => void;
  onOpenWorkspace: () => void;
}) {
  const device = thread.device ?? undefined;
  if (device) {
    return (
      <Sheet open={open} onClose={onClose} title={t("files.onComputer")} subtitle={<Text style={s.subMono} numberOfLines={1}>{`${device.name} · ${device.project_dir}`}</Text>} tall>
        <DeviceFiles threadId={thread.id} online={device.status === "online"} enabled={open} onOpenFile={onOpenFile} />
      </Sheet>
    );
  }
  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={t("files.ofChat")}
      subtitle={<Text style={s.subMono} numberOfLines={1}>{thread.workspace_dir}</Text>}
      tall
      footer={
        <View style={{ paddingHorizontal: 16, paddingTop: 8 }}>
          <Button icon="external" onPress={onOpenWorkspace}>
            {t("files.openInWorkspace")}
          </Button>
        </View>
      }
    >
      <WorkspaceFiles threadId={thread.id} running={running} onOpenFile={onOpenFile} />
    </Sheet>
  );
}

function WorkspaceFiles({ threadId, running, onOpenFile }: { threadId: string; running: boolean; onOpenFile: (p: string) => void }) {
  const filesQ = useThreadFiles(threadId, running);
  const tree = useMemo(() => buildTree(filesQ.data?.data ?? []), [filesQ.data]);
  const [openDirs, setOpenDirs] = useState<Set<string>>(new Set());
  if (filesQ.isPending) return <Loading />;
  if (tree.length === 0) return <Empty icon="folder" title={t("files.empty")}>{t("files.appearHere")}</Empty>;
  const rows = (nodes: Node[], depth: number): React.ReactNode[] =>
    nodes.flatMap((n) => {
      if (n.isDir) {
        const isOpen = openDirs.has(n.path);
        return [
          <Pressable
            key={`d:${n.path}`}
            style={({ pressed }) => [s.row, { paddingLeft: 8 + depth * 22 }, pressed && { backgroundColor: C.hover }]}
            onPress={() =>
              setOpenDirs((cur) => {
                const next = new Set(cur);
                if (next.has(n.path)) next.delete(n.path);
                else next.add(n.path);
                return next;
              })
            }
          >
            <View style={{ transform: [{ rotate: isOpen ? "90deg" : "0deg" }] }}>
              <Icon name="right" size={16} color={C.ink4} />
            </View>
            <FileIcon path={n.path} dir size={32} />
            <Text style={s.name} numberOfLines={1}>
              {n.name}
            </Text>
            <Text style={s.meta}>{t("files.items", { count: n.children.length })}</Text>
          </Pressable>,
          ...(isOpen ? rows(n.children, depth + 1) : []),
        ];
      }
      return [
        <Pressable
          key={`f:${n.path}`}
          style={({ pressed }) => [s.row, { paddingLeft: 8 + depth * 22 + 26 }, pressed && { backgroundColor: C.hover }]}
          onPress={() => onOpenFile(n.path)}
        >
          <FileIcon path={n.path} size={32} />
          <View style={{ flex: 1, minWidth: 0 }}>
            <Text style={s.name} numberOfLines={1}>
              {n.name}
            </Text>
            <Text style={s.meta}>{[fmtSize(n.size), n.time ? relativeTime(n.time) : ""].filter(Boolean).join(" · ")}</Text>
          </View>
        </Pressable>,
      ];
    });
  return <ScrollView contentContainerStyle={{ paddingHorizontal: 8, paddingBottom: 12 }}>{rows(tree, 0)}</ScrollView>;
}

const GIT_COLOR: Record<string, string> = { M: C.warning, A: C.success, D: C.danger, R: C.primary };

function DeviceFiles({ threadId, online, enabled, onOpenFile }: { threadId: string; online: boolean; enabled: boolean; onOpenFile: (p: string) => void }) {
  const [tab, setTab] = useState<"changes" | "all">("changes");
  const changesQ = useDeviceChanges(threadId, enabled && online);
  return (
    <View style={{ flex: 1 }}>
      <View style={s.tabs}>
        {(
          [
            ["changes", t("files.changes", { count: changesQ.data ? ` ${changesQ.data.entries.length}` : "" })],
            ["all", t("common.all")],
          ] as const
        ).map(([v, label]) => (
          <Pressable key={v} style={[s.tab, tab === v && s.tabOn]} onPress={() => setTab(v)}>
            <Text style={[s.tabText, tab === v && { color: C.ink, fontWeight: "700" }]}>{label}</Text>
          </Pressable>
        ))}
      </View>
      {!online ? (
        <Empty icon="offline" title={t("files.deviceOffline")}>{t("files.deviceOfflineHint")}</Empty>
      ) : tab === "changes" ? (
        changesQ.isPending ? (
          <Loading />
        ) : !changesQ.data || changesQ.data.entries.length === 0 ? (
          <Empty icon="check" title={changesQ.data?.is_repo === false ? t("files.notGit") : t("files.noChanges")}>
            {t("files.seeAll")}
          </Empty>
        ) : (
          <ScrollView contentContainerStyle={{ paddingHorizontal: 8, paddingBottom: 12 }}>
            {changesQ.data.entries.map((e) => (
              <Pressable
                key={e.path}
                disabled={e.status === "D"}
                style={({ pressed }) => [s.row, pressed && { backgroundColor: C.hover }]}
                onPress={() => onOpenFile(e.path)}
              >
                <Text style={[s.git, { color: GIT_COLOR[e.status] ?? C.ink3 }]}>{e.status}</Text>
                <FileIcon path={e.path} size={32} />
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Text style={[s.name, e.status === "D" && { textDecorationLine: "line-through", color: C.ink4 }]} numberOfLines={1}>
                    {baseName(e.path)}
                  </Text>
                  <Text style={s.meta} numberOfLines={1}>
                    {dirName(e.path) || t("files.projectRoot")}
                  </Text>
                </View>
              </Pressable>
            ))}
          </ScrollView>
        )
      ) : (
        <ScrollView contentContainerStyle={{ paddingHorizontal: 8, paddingBottom: 12 }}>
          <DeviceDir threadId={threadId} path="" depth={0} onOpenFile={onOpenFile} />
        </ScrollView>
      )}
      <Text style={s.foot}>{t("files.liveNote")}</Text>
    </View>
  );
}

function DeviceDir({ threadId, path, depth, onOpenFile }: { threadId: string; path: string; depth: number; onOpenFile: (p: string) => void }) {
  const q = useDeviceDir(threadId, path, true);
  const [openDirs, setOpenDirs] = useState<Set<string>>(new Set());
  if (q.isPending) return <Loading style={{ padding: 12 }} />;
  if (q.isError) return <Text style={[s.meta, { paddingLeft: 8 + depth * 22 }]}>{(q.error as Error).message}</Text>;
  const entries = [...(q.data?.entries ?? [])].sort((a, b) =>
    a.is_dir === b.is_dir ? byName(a.name, b.name) : a.is_dir ? -1 : 1,
  );
  return (
    <>
      {entries.map((e) => {
        const p = path ? `${path}/${e.name}` : e.name;
        if (e.is_dir) {
          const isOpen = openDirs.has(p);
          return (
            <View key={p}>
              <Pressable
                style={({ pressed }) => [s.row, { paddingLeft: 8 + depth * 22 }, pressed && { backgroundColor: C.hover }]}
                onPress={() =>
                  setOpenDirs((cur) => {
                    const next = new Set(cur);
                    if (next.has(p)) next.delete(p);
                    else next.add(p);
                    return next;
                  })
                }
              >
                <View style={{ transform: [{ rotate: isOpen ? "90deg" : "0deg" }] }}>
                  <Icon name="right" size={16} color={C.ink4} />
                </View>
                <FileIcon path={p} dir size={32} />
                <Text style={s.name} numberOfLines={1}>
                  {e.name}
                </Text>
              </Pressable>
              {isOpen && <DeviceDir threadId={threadId} path={p} depth={depth + 1} onOpenFile={onOpenFile} />}
            </View>
          );
        }
        return (
          <Pressable
            key={p}
            style={({ pressed }) => [s.row, { paddingLeft: 8 + depth * 22 + 26 }, pressed && { backgroundColor: C.hover }]}
            onPress={() => onOpenFile(p)}
          >
            <FileIcon path={p} size={32} />
            <View style={{ flex: 1, minWidth: 0 }}>
              <Text style={s.name} numberOfLines={1}>
                {e.name}
              </Text>
              <Text style={s.meta}>{fmtSize(e.size)}</Text>
            </View>
          </Pressable>
        );
      })}
      {q.data?.truncated && <Text style={[s.meta, { paddingLeft: 8 + depth * 22 }]}>{t("files.partial")}</Text>}
    </>
  );
}

const s = StyleSheet.create({
  subMono: { fontFamily: MONO, fontSize: 11.5, color: C.ink3, marginTop: 2 },
  row: { flexDirection: "row", alignItems: "center", gap: 10, minHeight: 50, paddingRight: 8, borderRadius: 10 },
  name: { flex: 1, fontSize: 14.5, color: C.ink },
  meta: { fontSize: 12, color: C.ink3 },
  git: { width: 20, textAlign: "center", fontFamily: MONO, fontWeight: "700", fontSize: F.xs },
  tabs: { flexDirection: "row", gap: 4, padding: 2, backgroundColor: C.hover, borderRadius: 10, marginHorizontal: 16, marginBottom: 8 },
  tab: { flex: 1, height: 34, borderRadius: 8, alignItems: "center", justifyContent: "center" },
  tabOn: { backgroundColor: C.surface, elevation: 1 },
  tabText: { fontSize: F.md, color: C.ink3 },
  foot: { fontSize: F.xs, color: C.ink4, textAlign: "center", paddingVertical: 8 },
});
