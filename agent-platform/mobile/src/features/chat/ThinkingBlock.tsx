/**
 * 模型的思考（同网页 chat-ui 的 ThinkingBlock）：进行中「正在思考… N 秒」，结束后「已思考 N 秒」，
 * 点开看思考内容。等模型开口时的一行「正在思考… N 秒」也在这里（替掉原来孤零零的三个点）。
 *
 * ★ 进行中默认展开、结束自动收起；用户点过就按用户的来（同 Steps）。
 * ★ 没有思考正文的（加密 / 省略，只有用时）只是一行字，不能展开。
 * ★ 计时规则与网页同一份（chat-ui 的 lib/elapsed.ts）。
 */
import { useEffect, useRef, useState, type ComponentRef } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

import { useElapsed } from "@atlas/chat-ui/src/lib/elapsed";
import { thinkingDuration } from "@atlas/chat-ui/src/lib/format";
import type { ThinkingBlock as Block } from "@atlas/chat-ui/src/lib/run-reducer";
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
  // 流式时贴底：展开着看的是最新的思考
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);

  const title = active ? `正在思考… ${seconds(elapsed)} 秒` : `已思考 ${thinkingDuration(block.durationMs)}`;
  const icon = active ? <Spin /> : <Icon name="spark" size={15} color={C.ink4} />;
  if (!hasText) {
    return (
      <View style={s.head}>
        {icon}
        <Text style={s.title}>{block.redacted ? `${title}（模型没有给出思考内容）` : title}</Text>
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

/** 等模型开口：「正在思考… N 秒」。关了思考的说「正在生成」；不到 1 秒不显示秒数 */
export function ThinkingWait({ sinceMs, thinkingOff }: { sinceMs: number; thinkingOff: boolean }) {
  const secs = seconds(useElapsed(sinceMs, true));
  return (
    <View style={s.head}>
      <Spin />
      <Text style={s.title}>
        {thinkingOff ? "正在生成…" : "正在思考…"}
        {secs >= 1 ? ` ${secs} 秒` : ""}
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
