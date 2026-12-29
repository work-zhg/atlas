import { useQuery } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { useMemo, useState } from "react";
import { FlatList, Pressable, ScrollView, StyleSheet, Switch, Text, View } from "react-native";
import Pdf from "react-native-pdf";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import WebView from "react-native-webview";

import { useThread } from "@atlas/chat-ui/src/api/threads";
import { relativeTime } from "@atlas/chat-ui/src/lib/format";
import { extOf, IMAGE_MAX_BYTES, previewKind, TEXT_MAX_BYTES } from "@atlas/chat-ui/src/lib/previewKind";
import { t } from "@/i18n";
import { previewFileUrl, useDeviceDir, usePreviewSession, useThreadFiles, useWorkspaceDir } from "@/api/queries";
import { Markdown } from "@/components/Markdown";
import { Banner, Button, Empty, Header, IconButton, Loading, Sheet, SheetRow, useToast } from "@/components/ui";
import { C, F, MONO } from "@/theme";
import { openWithOtherApp, saveToDevice, shareFile } from "./actions";
import { baseName, dirName, fmtSize, lookOf } from "./look";

interface Meta {
  size?: number;
  version?: string;
  time?: string;
}

function useMeta(src: string, path: string, isDevice: boolean, running: boolean): Meta | undefined {
  const isWs = src === "ws";
  const wsDir = useWorkspaceDir(isWs ? dirName(path) : "");
  const threadFiles = useThreadFiles(!isWs && !isDevice ? src : undefined, running);
  const devDir = useDeviceDir(src, dirName(path), !isWs && isDevice);
  if (isWs) {
    const f = wsDir.data?.files.find((x) => x.path === path);
    return f ? { size: f.size, version: f.etag ?? f.modified_at ?? undefined, time: f.modified_at ?? undefined } : undefined;
  }
  if (isDevice) {
    const f = devDir.data?.entries.find((x) => x.name === baseName(path));
    return f ? { size: f.size ?? undefined, version: `${f.size}:${f.modified_at}` } : undefined;
  }
  const f = threadFiles.data?.data.find((x) => x.path === path);
  return f ? { size: f.size, version: f.etag ?? f.modified_at ?? undefined, time: f.modified_at ?? undefined } : undefined;
}

interface PreviewText {
  text: string;
  truncated: boolean;
  total: number;
  binary: boolean;
}

async function fetchPreviewText(url: string, maxBytes: number): Promise<PreviewText> {
  const res = await fetch(url, { headers: { Range: `bytes=0-${maxBytes - 1}` } });
  if (!res.ok) throw new Error(res.status === 410 ? t("files.previewExpired") : res.status === 404 ? t("files.gone") : t("files.readFailed", { status: res.status }));
  const bytes = new Uint8Array(await res.arrayBuffer());
  const range = res.headers.get("Content-Range");
  const total = range ? Number(range.split("/")[1]) : bytes.length;
  const binary = bytes.subarray(0, 8192).includes(0);
  let text = binary ? "" : new TextDecoder("utf-8").decode(bytes);
  const truncated = total > bytes.length;
  if (truncated && text.endsWith("�")) text = text.slice(0, -1);
  return { text, truncated, total: Number.isFinite(total) ? total : bytes.length, binary };
}

export function Preview({ src, path }: { src: string; path: string }) {
  const router = useRouter();
  const toast = useToast();
  const insets = useSafeAreaInsets();
  const isWs = src === "ws";
  const threadQ = useThread(isWs ? undefined : src);
  const device = threadQ.data?.device ?? undefined;
  const isDevice = Boolean(device);
  const running = Boolean(threadQ.data?.active_run_id);
  const sessionQ = usePreviewSession(src);
  const meta = useMeta(src, path, isDevice, running && !isWs);
  const [seen, setSeen] = useState<string | undefined>();
  if (seen === undefined && meta?.version) setSeen(meta.version);
  const updated = Boolean(seen && meta?.version && meta.version !== seen);
  const [reloadKey, setReloadKey] = useState(0);

  const url = sessionQ.data ? previewFileUrl(sessionQ.data.base_url, path) : undefined;
  const kind = previewKind(path, meta?.size);
  const [mode, setMode] = useState<"view" | "source">("view");
  const [wrap, setWrap] = useState(false);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);

  const needText = kind === "text" || kind === "unknown" || ((kind === "markdown" || kind === "html") && (kind === "markdown" || mode === "source"));
  const textQ = useQuery({
    queryKey: ["preview-text", url, reloadKey],
    queryFn: () => fetchPreviewText(url!, TEXT_MAX_BYTES),
    enabled: Boolean(url) && needText,
    staleTime: Infinity,
  });

  const act = async (fn: () => Promise<unknown>, ok?: string) => {
    if (!url) return;
    setMore(false);
    setBusy(true);
    try {
      const r = await fn();
      if (ok) toast(typeof r === "string" ? t("preview.savedTo", { done: ok, path: r }) : ok);
    } catch (e) {
      const msg = (e as Error).message;
      if (!/cancel/i.test(msg)) toast(msg);
    } finally {
      setBusy(false);
    }
  };

  const metaText = isDevice
    ? t("preview.readOnly", { name: device!.name, size: meta?.size !== undefined ? ` · ${fmtSize(meta.size)}` : "" })
    : [fmtSize(meta?.size), meta?.time ? relativeTime(meta.time) : ""].filter(Boolean).join(" · ");
  const offline = isDevice && device!.status !== "online" && device!.status !== "unknown";
  const [look0, look1, look2] = lookOf(path);

  let body: React.ReactNode;
  if (offline) {
    body = <Empty icon="offline" title={t("preview.deviceOffline", { name: device!.name })}>{t("files.deviceOfflineHint")}</Empty>;
  } else if (sessionQ.isError) {
    body = <Empty icon="alert" title={t("preview.cantOpen")}>{(sessionQ.error as Error).message}</Empty>;
  } else if (!url) {
    body = <Loading />;
  } else if (kind === "empty") {
    body = <Empty icon="file" title={t("preview.emptyFile")}>{t("preview.noContent")}</Empty>;
  } else if (kind === "image") {
    body =
      meta?.size !== undefined && meta.size > IMAGE_MAX_BYTES ? (
        <Empty icon="image" title={t("preview.imageTooLarge")}>{t("preview.imageSize", { size: fmtSize(meta.size) })}</Empty>
      ) : (
        <WebView
          key={reloadKey}
          style={{ flex: 1, backgroundColor: "#0f1115" }}
          originWhitelist={["*"]}
          source={{ html: imageHtml(url), baseUrl: url }}
          setBuiltInZoomControls
          setDisplayZoomControls={false}
        />
      );
  } else if (kind === "pdf") {
    body = <PdfView url={url} key={reloadKey} />;
  } else if (kind === "html" && mode === "view") {
    body = <WebView key={reloadKey} style={{ flex: 1 }} source={{ uri: url }} scalesPageToFit setBuiltInZoomControls setDisplayZoomControls={false} />;
  } else if (textQ.isPending) {
    body = <Loading />;
  } else if (textQ.isError) {
    body = <Empty icon="alert" title={t("preview.unreadable")}>{(textQ.error as Error).message}</Empty>;
  } else if (textQ.data && (kind === "unknown" && textQ.data.binary)) {
    body = (
      <Empty icon={look0} iconBg={look1} iconColor={look2} title={t("preview.unsupported")} footer={
        <View style={{ flexDirection: "row", gap: 8, marginTop: 18 }}>
          <Button icon="share" onPress={() => void act(() => shareFile(url, path))}>{t("preview.share")}</Button>
          <Button kind="primary" icon="external" onPress={() => void act(() => openWithOtherApp(url, path))}>{t("preview.openWith")}</Button>
        </View>
      }>
        {t("preview.otherAppsHint", { path: extOf(path).toUpperCase() })}
      </Empty>
    );
  } else if (textQ.data) {
    const d = textQ.data;
    body = (
      <View style={{ flex: 1 }}>
        {d.truncated && (
          <Banner tone="warn" icon="alert" action={{ label: t("preview.share"), onPress: () => void act(() => shareFile(url, path)) }}>
            {t("preview.partial", { total: fmtSize(d.total) })}
          </Banner>
        )}
        {kind === "markdown" && mode === "view" ? (
          <ScrollView contentContainerStyle={{ padding: 20, paddingBottom: insets.bottom + 40 }}>
            <Markdown>{d.text}</Markdown>
          </ScrollView>
        ) : (
          <CodeView text={d.text} wrap={wrap} bottom={insets.bottom} />
        )}
      </View>
    );
  }

  const bar =
    kind === "markdown" || kind === "html" ? (
      <View style={s.pvbar}>
        <View style={s.segm}>
          {(
            [
              ["view", kind === "html" ? t("preview.run") : t("common.preview")],
              ["source", t("preview.source")],
            ] as const
          ).map(([v, label]) => (
            <Pressable key={v} style={[s.segmItem, mode === v && s.segmOn]} onPress={() => setMode(v)}>
              <Text style={[s.segmText, mode === v && { color: C.ink, fontWeight: "700" }]}>{label}</Text>
            </Pressable>
          ))}
        </View>
        {kind === "html" && <Text style={s.barHint}>{t("preview.sandboxRun")}</Text>}
      </View>
    ) : kind === "text" ? (
      <View style={s.pvbar}>
        <Text style={s.barHint}>{extOf(path).toUpperCase()}</Text>
        <View style={{ flex: 1 }} />
        <Text style={s.barLabel}>{t("preview.wrap")}</Text>
        <Switch value={wrap} onValueChange={setWrap} trackColor={{ true: C.primary, false: "#cbd0da" }} thumbColor="#fff" />
      </View>
    ) : null;

  return (
    <View style={{ flex: 1, backgroundColor: C.surface, paddingTop: insets.top }}>
      <Header
        line
        left={<IconButton name="back" label={t("common.back")} onPress={() => router.back()} />}
        title={baseName(path)}
        subtitle={metaText || undefined}
        right={<IconButton name="more" label={t("common.more")} onPress={() => setMore(true)} disabled={!url || busy} />}
      />
      {bar}
      {updated && (
        <Banner
          tone="info"
          icon="refresh"
          action={{
            label: t("common.refresh"),
            onPress: () => {
              setSeen(meta?.version);
              setReloadKey((k) => k + 1);
            },
          }}
        >
          {t("preview.updated")}
        </Banner>
      )}
      <View style={{ flex: 1 }}>{body}</View>
      {busy && (
        <View style={s.busy}>
          <Loading />
        </View>
      )}
      <Sheet open={more} onClose={() => setMore(false)} title={baseName(path)}>
        <View style={{ paddingHorizontal: 12, paddingBottom: 8 }}>
          <SheetRow icon="share" title={t("preview.share")} sub={t("preview.shareHint")} onPress={() => void act(() => shareFile(url!, path))} />
          <SheetRow icon="external" title={t("preview.openWith")} onPress={() => void act(() => openWithOtherApp(url!, path))} />
          <SheetRow icon="download" title={t("preview.save")} sub={t("preview.saveHint")} onPress={() => void act(() => saveToDevice(url!, path), t("preview.saved"))} />
          {isWs && (
            <SheetRow
              icon="chat"
              title={t("preview.newChatInDir")}
              onPress={() => {
                setMore(false);
                router.navigate({ pathname: "/", params: { dir: dirName(path) } });
              }}
            />
          )}
          {!isWs && !isDevice && threadQ.data && (
            <SheetRow
              icon="folder"
              title={t("preview.showInWorkspace")}
              onPress={() => {
                setMore(false);
                const full = `${threadQ.data!.workspace_dir}/${path}`;
                router.push({ pathname: "/folder", params: { dir: dirName(full) } });
              }}
            />
          )}
        </View>
      </Sheet>
    </View>
  );
}

function imageHtml(url: string): string {
  const safe = url.replace(/"/g, "&quot;");
  return `<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=8,user-scalable=yes">
<style>html,body{margin:0;height:100%;background:#0f1115}body{display:flex;align-items:center;justify-content:center}img{max-width:100%;max-height:100%}</style>
</head><body><img src="${safe}"></body></html>`;
}

function PdfView({ url }: { url: string }) {
  const [page, setPage] = useState<{ cur: number; total: number } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  if (err) return <Empty icon="alert" title={t("preview.pdfFailed")}>{err}</Empty>;
  return (
    <View style={{ flex: 1, backgroundColor: "#e9ebf0" }}>
      <Pdf
        source={{ uri: url, cache: true }}
        style={{ flex: 1, backgroundColor: "#e9ebf0" }}
        trustAllCerts={false}
        onLoadComplete={(total) => setPage({ cur: 1, total })}
        onPageChanged={(cur, total) => setPage({ cur, total })}
        onError={(e) => setErr(String((e as Error)?.message ?? e))}
      />
      {page && (
        <View style={s.pageInd} pointerEvents="none">
          <Text style={{ color: "#fff", fontSize: F.sm }}>{`${page.cur} / ${page.total}`}</Text>
        </View>
      )}
    </View>
  );
}

function CodeView({ text, wrap, bottom }: { text: string; wrap: boolean; bottom: number }) {
  const lines = useMemo(() => text.replace(/\r\n/g, "\n").split("\n"), [text]);
  const gutter = String(lines.length).length * 8 + 16;
  const width = useMemo(() => {
    let max = 0;
    for (const l of lines) {
      let w = 0;
      for (const ch of l.slice(0, 1000)) w += ch.charCodeAt(0) > 0x2e80 ? 2 : 1;
      if (w > max) max = w;
    }
    return gutter + Math.max(max, 20) * 7.6 + 24;
  }, [lines, gutter]);
  const list = (
    <FlatList
      data={lines}
      keyExtractor={(_, i) => String(i)}
      initialNumToRender={60}
      windowSize={11}
      contentContainerStyle={{ paddingTop: 8, paddingBottom: bottom + 40 }}
      renderItem={({ item, index }) => (
        <View style={s.line}>
          <Text style={[s.ln, { width: gutter }]}>{index + 1}</Text>
          <Text selectable style={[s.lc, !wrap && { flexShrink: 0 }]}>
            {item || " "}
          </Text>
        </View>
      )}
    />
  );
  if (wrap) return list;
  return (
    <ScrollView horizontal contentContainerStyle={{ width }} showsHorizontalScrollIndicator={false}>
      {list}
    </ScrollView>
  );
}

const s = StyleSheet.create({
  pvbar: { flexDirection: "row", alignItems: "center", gap: 8, paddingHorizontal: 12, paddingVertical: 6, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: C.line },
  segm: { flexDirection: "row", padding: 2, backgroundColor: C.hover, borderRadius: 10 },
  segmItem: { height: 32, paddingHorizontal: 14, borderRadius: 8, alignItems: "center", justifyContent: "center" },
  segmOn: { backgroundColor: C.surface, elevation: 1 },
  segmText: { fontSize: 13.5, color: C.ink3 },
  barHint: { fontSize: F.xs, color: C.ink3, marginLeft: "auto" },
  barLabel: { fontSize: F.sm, color: C.ink2 },
  line: { flexDirection: "row" },
  ln: { fontFamily: MONO, fontSize: 12.5, lineHeight: 22, color: C.ink4, textAlign: "right", paddingRight: 12 },
  lc: { flex: 1, fontFamily: MONO, fontSize: 12.5, lineHeight: 22, color: C.ink, paddingRight: 16 },
  pageInd: {
    position: "absolute",
    bottom: 24,
    alignSelf: "center",
    backgroundColor: "rgba(15,23,42,0.78)",
    paddingHorizontal: 14,
    paddingVertical: 5,
    borderRadius: 14,
  },
  busy: { position: "absolute", top: 0, right: 0, bottom: 0, left: 0, backgroundColor: "rgba(255,255,255,0.6)", justifyContent: "center" },
});
