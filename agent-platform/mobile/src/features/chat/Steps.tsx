import { useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

import type { ToolCall } from "@atlas/chat-ui/src/lib/run-reducer";
import { useToolSteps } from "@atlas/chat-ui/src/api/tools";
import { isDoing, isFailed, stepDuration, stepsMark, stepsTitle, stepView, type StepsMark } from "@atlas/chat-ui/src/lib/steps";
import { t } from "@/i18n";
import { Button, Icon, iconOf, Sheet, Spin } from "@/components/ui";
import { C, F, MONO } from "@/theme";
import { useChat } from "./context";

const isAutoDenied = (c: ToolCall) => c.status === "error" && c.errorKind === "auto_mode_denied";

function stopNote(call: ToolCall): string | undefined {
  if (isAutoDenied(call)) return t("step.blocked");
  if (call.held) return t("step.notStarted");
  if (call.outcome === "not_run") return t("step.notRun");
  return call.outcome === "unknown" ? t("step.unknown") : undefined;
}

const MARK_COLOR: Record<StepsMark, string> = { alert: C.warning, ban: C.ink4, check: C.success, clock: C.warning };

const WRITES_FILE = new Set(["write_file", "edit_file"]);

function filePathOf(call: ToolCall): string | undefined {
  if (!WRITES_FILE.has(call.name) || !call.args || typeof call.args !== "object") return undefined;
  const v = (call.args as Record<string, unknown>).file_path;
  return typeof v === "string" ? v : undefined;
}

export function Steps({ calls, live }: { calls: ToolCall[]; live: boolean }) {
  const vocab = useToolSteps();
  const running = live && calls.some(isDoing);
  const unsettled = live && calls.some((c) => c.status === "running");
  const mark = stepsMark(calls);
  const [open, setOpen] = useState(unsettled);
  const touched = useRef(false);
  useEffect(() => {
    if (!touched.current) setOpen(unsettled);
  }, [unsettled]);

  return (
    <View style={s.box}>
      <Pressable
        style={s.head}
        onPress={() => {
          touched.current = true;
          setOpen((o) => !o);
        }}
      >
        {running ? <Spin /> : <Icon name={mark} size={16} color={MARK_COLOR[mark]} />}
        <Text style={s.headText} numberOfLines={1}>
          {stepsTitle(calls, vocab, live)}
        </Text>
        <View style={{ transform: [{ rotate: open ? "90deg" : "0deg" }] }}>
          <Icon name="right" size={16} color={C.ink4} />
        </View>
      </Pressable>
      {open && calls.map((c) => <Step key={c.callId} call={c} live={live} />)}
    </View>
  );
}

function Step({ call, live }: { call: ToolCall; live: boolean }) {
  const { openStep, openFile, resolveFile } = useChat();
  const v = stepView(call, useToolSteps());
  const denied = isAutoDenied(call);
  const failed = isFailed(call) && !denied;
  const running = live && isDoing(call);
  const toolPath = filePathOf(call);
  const file = toolPath && call.status === "ok" ? resolveFile(toolPath) : null;
  return (
    <Pressable style={({ pressed }) => [s.step, pressed && { backgroundColor: C.hover }]} onPress={() => openStep(call)}>
      <Icon
        name={failed ? "x" : iconOf(v.icon)}
        size={16}
        color={failed ? C.danger : denied || call.outcome === "unknown" ? C.warning : C.ink3}
      />
      <Text style={s.label}>{v.label}</Text>
      <Text style={s.target} numberOfLines={1}>
        {stopNote(call) ?? v.target}
      </Text>
      {running ? (
        <Spin />
      ) : file ? (
        <Pressable hitSlop={10} onPress={() => openFile(file)}>
          <Text style={s.preview}>{t("common.preview")}</Text>
        </Pressable>
      ) : (
        <Text style={s.time}>{stepDuration(call.durationMs)}</Text>
      )}
    </Pressable>
  );
}

function json(v: unknown): string {
  try {
    return JSON.stringify(v, null, 2);
  } catch {
    return String(v);
  }
}

export function StepSheet({ call, onClose }: { call: ToolCall | null; onClose: () => void }) {
  const { openFile, resolveFile } = useChat();
  const vocab = useToolSteps();
  if (!call) return null;
  const v = stepView(call, vocab);
  const hasArgs = call.args !== undefined && !(call.args && typeof call.args === "object" && Object.keys(call.args).length === 0);
  const args = hasArgs ? json(call.args) : call.argsPreview;
  const result =
    call.status === "error"
      ? call.error ?? call.resultPreview ?? t("step.noReason")
      : call.resultPreview ?? (call.result !== undefined ? json(call.result) : call.status === "running" ? t("step.inProgress") : t("step.noOutput"));
  const toolPath = filePathOf(call);
  const file = toolPath && call.status === "ok" ? resolveFile(toolPath) : null;
  const sub =
    call.status === "running"
      ? t("common.inProgress")
      : isAutoDenied(call)
        ? t("step.blockedBecause", { reason: call.deniedReason ? t("step.reason", { deniedReason: call.deniedReason }) : "" })
        : call.status === "error" && !isFailed(call)
          ? stopNote(call)
        : call.status === "error"
          ? t("step.failedAfter", { duration: stepDuration(call.durationMs) })
          : t("step.took", { duration: stepDuration(call.durationMs) || "—" });
  return (
    <Sheet
      open
      onClose={onClose}
      title={`${v.label}${v.target ? ` ${v.target}` : ""}`}
      subtitle={sub}
      footer={
        file ? (
          <View style={{ paddingHorizontal: 16, paddingTop: 8 }}>
            <Button
              kind="primary"
              icon="eye"
              onPress={() => {
                onClose();
                openFile(file);
              }}
            >
              {t("step.previewFile", { file: file.split("/").pop() })}
            </Button>
          </View>
        ) : undefined
      }
    >
      <ScrollView contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 12 }}>
        {args ? (
          <>
            <Text style={s.kvLabel}>{t("common.parameters")}</Text>
            <Text selectable style={s.pre}>
              {args}
            </Text>
          </>
        ) : null}
        <Text style={s.kvLabel}>{isFailed(call) ? t("step.failed") : t("common.result")}</Text>
        <Text selectable style={s.pre}>
          {result}
        </Text>
      </ScrollView>
    </Sheet>
  );
}

const s = StyleSheet.create({
  box: { borderWidth: 1, borderColor: C.line, borderRadius: 14, marginBottom: 12, overflow: "hidden", backgroundColor: C.surface2 },
  head: { flexDirection: "row", alignItems: "center", gap: 8, minHeight: 44, paddingHorizontal: 12 },
  headText: { flex: 1, fontSize: 13.5, color: C.ink2 },
  step: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    minHeight: 44,
    paddingHorizontal: 12,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: C.line,
    backgroundColor: C.surface,
  },
  label: { fontSize: 13.5, color: C.ink3, flexShrink: 0, maxWidth: "60%" },
  target: { flex: 1, fontFamily: MONO, fontSize: 12.5, color: C.ink },
  time: { fontSize: F.xs, color: C.ink4 },
  preview: { fontSize: 12.5, color: C.primary, fontWeight: "700", paddingLeft: 6 },
  kvLabel: { fontSize: F.xs, color: C.ink3, marginTop: 12, marginBottom: 4 },
  pre: {
    fontFamily: MONO,
    fontSize: 12,
    lineHeight: 19,
    color: C.ink,
    backgroundColor: "#f6f7fb",
    borderWidth: 1,
    borderColor: C.line2,
    borderRadius: 10,
    padding: 10,
  },
});
