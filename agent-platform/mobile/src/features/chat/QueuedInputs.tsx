import { Pressable, StyleSheet, Text, View } from "react-native";

import type { PendingInput } from "@atlas/chat-ui/src/api/types";
import type { Interjection } from "@atlas/chat-ui/src/chat/useInterjection";
import { textOf, type WaitsFor } from "@atlas/chat-ui/src/lib/conversation";
import { t } from "@/i18n";
import { Icon, Spin } from "@/components/ui";
import { C, F } from "@/theme";

function whenHandled(waitsFor: WaitsFor | undefined): string {
  if (!waitsFor) return t("input.afterStep");
  return waitsFor === "answer" ? t("input.afterAnswer") : t("input.afterDecision");
}

export function QueuedInputs({ interjection, waitsFor }: { interjection: Interjection; waitsFor?: WaitsFor }) {
  const { waiting, returned, error, clearError } = interjection;
  if (!waiting.length && !returned.length && !error) return null;
  return (
    <View style={s.queue}>
      {returned.length > 0 && <Text style={s.head}>{t("input.unsentCount", { count: returned.length })}</Text>}
      {returned.map((one) => (
        <Item key={one.id} input={one}>
          <Act label={t("common.delete")} onPress={() => void interjection.withdraw(one)} />
          <Act label={t("common.edit")} onPress={() => void interjection.takeBack(one)} />
          <Act label={t("common.send")} strong onPress={() => void interjection.resend(one)} />
        </Item>
      ))}
      {waiting.length > 0 && (
        <Text style={s.head}>
          {t("input.waitingCount", { count: waiting.length })}
          <Text style={[s.when, waitsFor && { color: C.warningInk }]}> · {whenHandled(waitsFor)}</Text>
        </Text>
      )}
      {waiting.map((one) => (
        <Item key={one.id} input={one} stopping={interjection.sendingNow === one.id}>
          <Act label={t("input.edit")} disabled={Boolean(interjection.sendingNow)} onPress={() => void interjection.takeBack(one)} />
          <Act label={t("input.withdraw")} disabled={Boolean(interjection.sendingNow)} onPress={() => void interjection.withdraw(one)} />
          <Act label={t("input.stopAndSend")} strong disabled={Boolean(interjection.sendingNow)} onPress={() => void interjection.sendNow(one)} />
        </Item>
      ))}
      {error ? (
        <Pressable style={s.error} onPress={clearError}>
          <Text style={s.errorText}>{error.message}</Text>
          <Icon name="x" size={14} color={C.ink3} />
        </Pressable>
      ) : null}
    </View>
  );
}

function Item({
  input,
  stopping = false,
  children,
}: {
  input: PendingInput;
  stopping?: boolean;
  children: React.ReactNode;
}) {
  return (
    <View style={s.item}>
      <Text style={s.text} numberOfLines={2}>
        {textOf(input.content)}
      </Text>
      <View style={s.row}>
        {stopping && <Spin />}
        {stopping && <Text style={s.state}>{t("input.stopping")}</Text>}
        <View style={s.acts}>{children}</View>
      </View>
    </View>
  );
}

function Act({ label, strong = false, disabled = false, onPress }: { label: string; strong?: boolean; disabled?: boolean; onPress: () => void }) {
  return (
    <Pressable hitSlop={8} disabled={disabled} style={disabled && { opacity: 0.4 }} onPress={onPress} accessibilityRole="button">
      <Text style={[s.act, strong && { color: C.primary }]}>{label}</Text>
    </Pressable>
  );
}

const s = StyleSheet.create({
  queue: { gap: 6, marginBottom: 8 },
  head: { fontSize: F.sm, fontWeight: "600", color: C.ink2, paddingHorizontal: 4 },
  when: { fontWeight: "400", color: C.ink3 },
  item: { borderWidth: 1, borderColor: C.line, borderRadius: 14, backgroundColor: C.surface2, paddingHorizontal: 12, paddingVertical: 8, gap: 6 },
  text: { fontSize: F.md, color: C.ink, lineHeight: 21 },
  row: { flexDirection: "row", alignItems: "center", gap: 6 },
  state: { fontSize: F.xs, color: C.ink3 },
  acts: { flexDirection: "row", gap: 16, marginLeft: "auto" },
  act: { fontSize: F.sm, fontWeight: "600", color: C.ink2 },
  error: { flexDirection: "row", alignItems: "center", gap: 8, paddingHorizontal: 4 },
  errorText: { flex: 1, fontSize: F.sm, color: C.warningInk },
});
