import * as Clipboard from "expo-clipboard";
import { memo, useMemo, type ReactNode } from "react";
import { ScrollView, StyleSheet, Text, View, type TextStyle, type ViewStyle } from "react-native";
import { Renderer, useMarkdown, type MarkedStyles } from "react-native-marked";

import { t } from "@/i18n";
import { C, F, MONO } from "@/theme";
import { IconButton, useToast } from "./ui";

class AtlasRenderer extends Renderer {
  constructor(private readonly onCopy: (text: string) => void) {
    super({ selectable: true });
  }

  override code(text: string, language?: string, _containerStyle?: ViewStyle, _textStyle?: TextStyle): ReactNode {
    return (
      <View key={this.getKey()} style={s.code}>
        <View style={s.codeHead}>
          <Text style={s.codeLang}>{language || t("markdown.code")}</Text>
          <IconButton name="copy" label={t("markdown.copyCode")} size={16} color={C.ink4} onPress={() => this.onCopy(text)} />
        </View>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ padding: 12 }}>
          <View>
            <Text selectable style={s.codeText}>
              {text}
            </Text>
          </View>
        </ScrollView>
      </View>
    );
  }
}

const styles: MarkedStyles = {
  text: { fontSize: F.body, lineHeight: 25, color: C.ink },
  paragraph: { marginBottom: 10, paddingVertical: 0 },
  strong: { fontWeight: "700" },
  h1: { fontSize: 21, fontWeight: "700", color: C.ink, marginTop: 6, marginBottom: 6, lineHeight: 29, borderBottomWidth: 0 },
  h2: { fontSize: 17, fontWeight: "700", color: C.ink, marginTop: 14, marginBottom: 6, lineHeight: 25, borderBottomWidth: 0 },
  h3: { fontSize: 16, fontWeight: "700", color: C.ink, marginTop: 12, marginBottom: 6, lineHeight: 24 },
  h4: { fontSize: F.body, fontWeight: "700", color: C.ink, marginTop: 10, marginBottom: 4 },
  codespan: { fontFamily: MONO, fontSize: 13, backgroundColor: C.line2, color: C.ink },
  link: { color: C.primary, textDecorationLine: "none" },
  li: { fontSize: F.body, lineHeight: 25, color: C.ink },
  list: { marginBottom: 10 },
  blockquote: { borderLeftWidth: 3, borderLeftColor: C.line, paddingLeft: 10, marginBottom: 10 },
  table: { borderWidth: 0, marginBottom: 12 },
  tableRow: { borderBottomWidth: StyleSheet.hairlineWidth, borderColor: C.line },
  tableCell: { paddingVertical: 8, paddingHorizontal: 10 },
  hr: { backgroundColor: C.line, height: StyleSheet.hairlineWidth, marginVertical: 12 },
};
const asideStyles: MarkedStyles = {
  ...styles,
  text: { ...styles.text, color: C.ink3, fontSize: F.md, lineHeight: 22 },
  li: { ...styles.li, color: C.ink3, fontSize: F.md, lineHeight: 22 },
};

export const Markdown = memo(function Markdown({ children, aside = false }: { children: string; aside?: boolean }) {
  const toast = useToast();
  const renderer = useMemo(
    () => new AtlasRenderer((text) => void Clipboard.setStringAsync(text).then(() => toast(t("common.copied")))),
    [toast],
  );
  const elements = useMarkdown(children, { renderer, styles: aside ? asideStyles : styles, colorScheme: "light" });
  return <View>{elements}</View>;
});

const s = StyleSheet.create({
  code: { backgroundColor: C.code, borderRadius: 12, marginBottom: 12, overflow: "hidden" },
  codeHead: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", backgroundColor: C.codeHead, paddingLeft: 12, height: 36 },
  codeLang: { fontSize: F.xs, color: C.ink4 },
  codeText: { fontFamily: MONO, fontSize: 12.5, lineHeight: 20, color: C.codeInk },
});
