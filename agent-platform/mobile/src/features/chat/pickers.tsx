import * as Clipboard from "expo-clipboard";
import { useEffect, useMemo, useState } from "react";
import { ScrollView, StyleSheet, Text, TextInput, View } from "react-native";

import { useSetFeedback, useThreadFeedback, type Rating } from "@atlas/chat-ui/src/api/feedback";
import { selectableModels, useAgentModels } from "@atlas/chat-ui/src/api/models";
import type { Agent } from "@atlas/chat-ui/src/api/types";
import type { ApprovalMode } from "@atlas/chat-ui/src/lib/events";
import { APPROVAL_MODES, approvalMode, FEEDBACK_REASONS, type FeedbackReason } from "@atlas/chat-ui/src/lib/labels";
import { t } from "@/i18n";
import { useDeviceChoices, useDeviceProjects, type DeviceChoice } from "@/api/queries";
import { Avatar, Button, IconButton, Sheet, SheetGroup, SheetRow, Tag, useToast } from "@/components/ui";
import { C, F, MONO, R } from "@/theme";
import { Pill } from "./Composer";

export function ModePill({
  value,
  allowed,
  onChange,
  disabled,
}: {
  value: ApprovalMode;
  allowed: ApprovalMode[];
  onChange: (m: ApprovalMode) => void;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const options = APPROVAL_MODES.filter((m) => allowed.includes(m.value));
  return (
    <>
      <Pill icon={value === "plan" ? "list" : "shield"} label={approvalMode(value).label} onPress={options.length > 1 ? () => setOpen(true) : undefined} disabled={disabled} />
      <Sheet open={open} onClose={() => setOpen(false)} title={t("mode.pickerLabel")}>
        <View style={{ paddingHorizontal: 12, paddingBottom: 8 }}>
          {options.map((m) => (
            <SheetRow
              key={m.value}
              icon={m.value === "plan" ? "list" : "shield"}
              title={m.label}
              sub={m.hint}
              checked={m.value === value}
              onPress={() => {
                onChange(m.value);
                setOpen(false);
              }}
            />
          ))}
        </View>
      </Sheet>
    </>
  );
}

export function ModelPill({
  agentId,
  value,
  defaultModel,
  onChange,
  disabled,
}: {
  agentId: string;
  value: string;
  defaultModel: string;
  onChange: (m: string) => void;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const modelsQ = useAgentModels(agentId);
  const models = selectableModels(modelsQ.data);
  const label = models.find((m) => m.model === value)?.display_name || value;
  return (
    <>
      <Pill icon="brain" label={label} onPress={models.length > 0 ? () => setOpen(true) : undefined} disabled={disabled} />
      <Sheet open={open} onClose={() => setOpen(false)} title={t("common.model")} subtitle={t("model.onlyThisChat")}>
        <ScrollView contentContainerStyle={{ paddingHorizontal: 12, paddingBottom: 8 }}>
          {models.map((m) => (
            <SheetRow
              key={m.model}
              icon="brain"
              title={m.display_name || m.model}
              sub={m.is_available ? undefined : t("model.unavailable")}
              disabled={!m.is_available}
              right={m.model === defaultModel ? <Tag>{t("model.agentDefault")}</Tag> : undefined}
              checked={m.model === value}
              onPress={() => {
                onChange(m.model);
                setOpen(false);
              }}
            />
          ))}
        </ScrollView>
      </Sheet>
    </>
  );
}

export function AgentSheet({
  open,
  onClose,
  agents,
  value,
  defaultId,
  onChange,
}: {
  open: boolean;
  onClose: () => void;
  agents: Agent[];
  value?: string;
  defaultId?: string;
  onChange: (id: string) => void;
}) {
  const [q, setQ] = useState("");
  const filtered = useMemo(() => {
    const k = q.trim().toLowerCase();
    return k ? agents.filter((a) => a.name.toLowerCase().includes(k) || a.description.toLowerCase().includes(k)) : agents;
  }, [agents, q]);
  const recent = filtered
    .filter((a) => a.last_used_at || a.id === defaultId)
    .sort((a, b) => (b.last_used_at ?? "").localeCompare(a.last_used_at ?? ""))
    .slice(0, 5);
  const rest = filtered.filter((a) => !recent.includes(a));
  const row = (a: Agent) => (
    <SheetRow
      key={a.id}
      left={<Avatar name={a.name} avatarKey={a.avatar_key} size={40} square />}
      title={
        <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
          <Text style={{ fontSize: F.body, fontWeight: "600", color: C.ink, flexShrink: 1 }} numberOfLines={1}>
            {a.name}
          </Text>
          {a.placement === "device" && <Tag tone="success">{t("agent.local")}</Tag>}
          {a.kind === "cli" && <Tag tone="blue">Claude Code</Tag>}
          {a.id === defaultId && <Tag>{t("agent.default")}</Tag>}
        </View>
      }
      sub={a.description ? <Text style={st.sub} numberOfLines={1}>{a.description}</Text> : undefined}
      checked={a.id === value}
      onPress={() => {
        onChange(a.id);
        onClose();
      }}
    />
  );
  return (
    <Sheet open={open} onClose={onClose} title={t("agent.choose")} tall>
      <View style={st.search}>
        <TextInput style={st.searchInput} value={q} onChangeText={setQ} placeholder={t("agent.search")} placeholderTextColor={C.ink4} />
      </View>
      <ScrollView contentContainerStyle={{ paddingHorizontal: 12, paddingBottom: 12 }}>
        {recent.length > 0 && <SheetGroup>{t("agent.recent")}</SheetGroup>}
        {recent.map(row)}
        {rest.length > 0 && <SheetGroup>{recent.length > 0 ? t("common.all") : t("common.agent")}</SheetGroup>}
        {rest.map(row)}
        <Text style={st.foot}>{t("agent.useComputer")}</Text>
      </ScrollView>
    </Sheet>
  );
}

export interface DevicePick {
  deviceId?: string;
  dir?: string;
}

export function preferredDevice(choices: DeviceChoice[]): DeviceChoice | undefined {
  return choices.find((c) => c.is_default && c.selectable) ?? choices.find((c) => c.selectable);
}

export function useDevicePick(cliType: string | undefined, value: DevicePick, onChange: (p: DevicePick) => void) {
  const choicesQ = useDeviceChoices(cliType);
  const device = choicesQ.data?.find((c) => c.id === value.deviceId);
  useEffect(() => {
    if (choicesQ.data && !device?.selectable) {
      const next = preferredDevice(choicesQ.data);
      if (next?.id !== value.deviceId) onChange({ deviceId: next?.id, dir: undefined });
    }
  }, [choicesQ.data, device?.selectable, value.deviceId, onChange]);
  return { choices: choicesQ.data ?? [], device, loading: choicesQ.isPending };
}

export function DeviceSheet({
  open,
  onClose,
  cliType,
  defaultProjectDir,
  choices,
  value,
  onChange,
}: {
  open: boolean;
  onClose: () => void;
  cliType: string;
  defaultProjectDir: string;
  choices: DeviceChoice[];
  value: DevicePick;
  onChange: (p: DevicePick) => void;
}) {
  const projectsQ = useDeviceProjects(value.deviceId, open);
  const why = (c: DeviceChoice) => (!c.online ? t("device.notOnline") : !c.has_cli ? t("device.cliMissing", { cli: cliType }) : "");
  return (
    <Sheet open={open} onClose={onClose} title={t("device.which")} tall>
      <ScrollView contentContainerStyle={{ paddingHorizontal: 12, paddingBottom: 12 }}>
        {choices.length === 0 && <Text style={st.foot}>{t("device.nonePaired")}</Text>}
        {choices.map((c) => (
          <SheetRow
            key={c.id}
            icon="laptop"
            title={
              <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
                <Text style={{ fontSize: F.body, color: C.ink }}>{c.name}</Text>
                {c.is_default && <Tag>{t("agent.default")}</Tag>}
              </View>
            }
            sub={c.selectable ? <Text style={{ color: C.success, fontSize: 12.5 }}>{t("device.online")}</Text> : why(c)}
            disabled={!c.selectable}
            checked={c.id === value.deviceId}
            onPress={() => onChange({ deviceId: c.id, dir: undefined })}
          />
        ))}
        <SheetGroup>{t("directory.title")}</SheetGroup>
        <SheetRow
          icon="plus"
          title={t("directory.new")}
          sub={<Text style={st.mono}>{t("directory.chatId", { dir: defaultProjectDir || "~/atlas-projects" })}</Text>}
          checked={!value.dir}
          onPress={() => onChange({ ...value, dir: undefined })}
        />
        {projectsQ.data?.roots.flatMap((r) =>
          r.entries.map((e) => (
            <SheetRow
              key={e.path}
              icon="folder"
              title={e.name}
              sub={<Text style={st.mono}>{e.path}</Text>}
              right={e.is_repo ? <Tag>git</Tag> : undefined}
              checked={value.dir === e.path}
              onPress={() => onChange({ ...value, dir: e.path })}
            />
          )),
        )}
        <Text style={st.foot}>{t("directory.allowedOnly")}</Text>
      </ScrollView>
      <View style={{ paddingHorizontal: 16, paddingTop: 8 }}>
        <Button kind="primary" onPress={onClose}>
          {t("common.done")}
        </Button>
      </View>
    </Sheet>
  );
}

export function MessageActions({
  threadId,
  messageId,
  text,
  onRegenerate,
}: {
  threadId: string;
  messageId: string;
  text: string;
  onRegenerate?: () => void;
}) {
  const toast = useToast();
  const fbQ = useThreadFeedback(threadId);
  const setFb = useSetFeedback(threadId);
  const mine = fbQ.data?.[messageId];
  const [ask, setAsk] = useState(false);
  const [reasons, setReasons] = useState<FeedbackReason[]>([]);
  const [comment, setComment] = useState("");
  const rate = (rating: Rating | null, extra?: { reasons: FeedbackReason[]; comment: string }) =>
    setFb.mutate({ messageId, rating, ...extra }, { onError: (e) => toast(t("message.submitFailed", { message: (e as Error).message })) });

  return (
    <View style={st.acts}>
      <IconButton name="copy" label={t("common.copy")} size={18} color={C.ink4} onPress={() => void Clipboard.setStringAsync(text).then(() => toast(t("common.copied")))} />
      {onRegenerate && <IconButton name="refresh" label={t("message.regenerate")} size={18} color={C.ink4} onPress={onRegenerate} />}
      <IconButton name="like" label={t("message.helpful")} size={18} color={mine?.rating === "up" ? C.primary : C.ink4} onPress={() => rate(mine?.rating === "up" ? null : "up")} />
      <IconButton
        name="dislike"
        label={t("message.notHelpful")}
        size={18}
        color={mine?.rating === "down" ? C.primary : C.ink4}
        onPress={() => {
          if (mine?.rating === "down") return rate(null);
          rate("down");
          setReasons([]);
          setComment("");
          setAsk(true);
        }}
      />
      <Sheet
        open={ask}
        onClose={() => setAsk(false)}
        title={t("message.whatsWrong")}
        subtitle={t("message.feedbackHint")}
        footer={
          <View style={{ paddingHorizontal: 16, paddingTop: 8 }}>
            <Button
              kind="primary"
              onPress={() => {
                rate("down", { reasons, comment: comment.trim() });
                setAsk(false);
                toast(t("message.thanks"));
              }}
            >
              {t("common.submit")}
            </Button>
          </View>
        }
      >
        <View style={st.chips}>
          {FEEDBACK_REASONS.map(({ value: r, label }) => {
            const on = reasons.includes(r);
            return (
              <Text key={r} onPress={() => setReasons(on ? reasons.filter((x) => x !== r) : [...reasons, r])} style={[st.chip, on && st.chipOn]}>
                {label}
              </Text>
            );
          })}
        </View>
        <View style={{ paddingHorizontal: 16 }}>
          <TextInput
            style={st.textarea}
            multiline
            value={comment}
            onChangeText={setComment}
            maxLength={2000}
            placeholder={t("message.feedbackNote")}
            placeholderTextColor={C.ink4}
          />
        </View>
      </Sheet>
    </View>
  );
}

const st = StyleSheet.create({
  sub: { fontSize: 12.5, color: C.ink3, marginTop: 1 },
  search: { paddingHorizontal: 20, paddingBottom: 4 },
  searchInput: { height: 40, borderRadius: R.md, backgroundColor: C.hover, paddingHorizontal: 12, fontSize: F.input, color: C.ink },
  foot: { fontSize: F.xs, color: C.ink4, textAlign: "center", paddingVertical: 12 },
  mono: { fontFamily: MONO, fontSize: F.xs, color: C.ink3 },
  acts: { flexDirection: "row", marginLeft: -10, marginTop: -2, marginBottom: 6 },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: 8, paddingHorizontal: 16, paddingBottom: 12 },
  chip: {
    height: 36,
    lineHeight: 34,
    paddingHorizontal: 14,
    borderRadius: 18,
    borderWidth: 1,
    borderColor: C.line,
    fontSize: F.md,
    color: C.ink2,
    overflow: "hidden",
  },
  chipOn: { borderColor: C.primary2, backgroundColor: C.primaryWeak, color: C.primaryInk, fontWeight: "600" },
  textarea: { minHeight: 80, borderWidth: 1, borderColor: C.line, borderRadius: R.md, padding: 12, fontSize: F.input, textAlignVertical: "top", color: C.ink },
});
