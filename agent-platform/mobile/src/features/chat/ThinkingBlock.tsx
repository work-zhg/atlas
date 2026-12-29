import { useEffect, useRef, useState, type ComponentRef } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

import { useElapsed } from "@atlas/chat-ui/src/lib/elapsed";
import { thinkingDuration } from "@atlas/chat-ui/src/lib/format";
import type { ThinkingBlock as Block } from "@atlas/chat-ui/src/lib/run-reducer";
import { t } from "@/i18n";
import { Icon, Spin } from "@/components/ui";
import { C, F } from "@/theme";

const seconds = (ms: number) => Math.floor(ms / 1000);

export function ThinkingBlock({ block, live }: { block: Block; live: boolean }) {
  const active = live && block.active;
  const elapsed = useElapsed(block.startedAtMs, active);
  const hasText = block.text.trim().length > 0;
  const [open, setOpen] = useState(active);
  const touched = useRef(false);
  useEffect(() => {
    if (!touched.current) setOpen(active);
  }, [active]);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);

  const title = active ? t("thinking.activeFor", { elapsed: seconds(elapsed) }) : t("thinking.done", { duration: thinkingDuration(block.durationMs) });
  const icon = active ? <Spin /> : <Icon name="spark" size={15} color={C.ink4} />;
  if (!hasText) {
    return (
      <View style={s.head}>
        {icon}
        <Text style={s.title}>{block.redacted ? t("thinking.redacted", { title }) : title}</Text>
      </View>
    );
  }
  return (
    <View style={s.box}>
      <Pressable
        style={s.head}
        onPress={() => {
          touched.current = true;
          setOpen((o) => !o);
        }}
      >
        {icon}
        <Text style={s.title}>{title}</Text>
        <View style={{ transform: [{ rotate: open ? "90deg" : "0deg" }] }}>
          <Icon name="right" size={14} color={C.ink4} />
        </View>
      </Pressable>
      {open && (
        <ScrollView
          ref={scroll}
          style={s.body}
          nestedScrollEnabled
          onContentSizeChange={() => {
            if (active) scroll.current?.scrollToEnd({ animated: false });
          }}
        >
          <Text style={s.text}>{block.text}</Text>
        </ScrollView>
      )}
    </View>
  );
}

export function ThinkingWait({ sinceMs, thinkingOff }: { sinceMs: number; thinkingOff: boolean }) {
  const secs = seconds(useElapsed(sinceMs, true));
  return (
    <View style={s.head}>
      <Spin />
      <Text style={s.title}>
        {thinkingOff ? t("thinking.generating") : t("thinking.active")}
        {secs >= 1 ? t("thinking.seconds", { secs }) : ""}
      </Text>
    </View>
  );
}

const s = StyleSheet.create({
  box: { marginBottom: 8 },
  head: { flexDirection: "row", alignItems: "center", gap: 8, paddingVertical: 6 },
  title: { fontSize: F.sm, color: C.ink3 },
  body: { maxHeight: 220, marginLeft: 4, paddingLeft: 10, borderLeftWidth: 2, borderLeftColor: C.line },
  text: { fontSize: F.sm, lineHeight: 21, color: C.ink3 },
});
