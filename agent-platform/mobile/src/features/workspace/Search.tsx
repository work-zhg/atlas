import { useRouter } from "expo-router";
import { useEffect, useState } from "react";
import { FlatList, Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { t } from "@/i18n";
import { useWorkspaceSearch } from "@/api/queries";
import { Empty, Icon, IconButton, Loading } from "@/components/ui";
import { FileIcon, fmtSize } from "@/features/files/look";
import { C, F, R } from "@/theme";

const recent: string[] = [];

export function Search() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);
  const searchQ = useWorkspaceSearch(debounced);
  const remember = () => {
    const k = debounced;
    if (!k) return;
    const i = recent.indexOf(k);
    if (i >= 0) recent.splice(i, 1);
    recent.unshift(k);
    recent.splice(8);
  };
  const results = [
    ...(searchQ.data?.dirs ?? []).map((d) => ({ key: `d:${d.path}`, name: d.name, path: d.path, isDir: true, meta: d.path })),
    ...(searchQ.data?.files ?? []).map((f) => ({ key: `f:${f.path}`, name: f.name, path: f.path, isDir: false, meta: `${f.path.includes("/") ? f.path.slice(0, f.path.lastIndexOf("/")) : t("workspace.title")} · ${fmtSize(f.size)}` })),
  ];

  return (
    <View style={{ flex: 1, backgroundColor: C.surface, paddingTop: insets.top }}>
      <View style={s.head}>
        <IconButton name="back" label={t("common.back")} onPress={() => router.back()} />
        <View style={s.box}>
          <Icon name="search" size={18} color={C.ink4} />
          <TextInput
            style={s.input}
            value={q}
            onChangeText={setQ}
            placeholder={t("search.placeholder")}
            placeholderTextColor={C.ink4}
            autoFocus
            returnKeyType="search"
          />
          {q ? <IconButton name="x" label={t("search.clear")} size={18} color={C.ink3} onPress={() => setQ("")} /> : null}
        </View>
      </View>
      {!debounced ? (
        <View style={{ padding: 16 }}>
          {recent.length > 0 && (
            <>
              <Text style={s.group}>{t("search.recent")}</Text>
              <View style={s.chips}>
                {recent.map((k) => (
                  <Text key={k} style={s.chip} onPress={() => setQ(k)}>
                    {k}
                  </Text>
                ))}
              </View>
            </>
          )}
          <Text style={[s.group, { marginTop: 16 }]}>{t("search.hint")}</Text>
        </View>
      ) : searchQ.isPending ? (
        <Loading />
      ) : results.length === 0 ? (
        <Empty icon="search" title={t("search.nothing", { query: debounced })}>{t("search.tryAnother")}</Empty>
      ) : (
        <FlatList
          data={results}
          keyExtractor={(r) => r.key}
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={{ paddingBottom: insets.bottom + 24 }}
          ListHeaderComponent={<Text style={[s.group, { paddingHorizontal: 16, paddingTop: 12 }]}>{t("search.results", { count: results.length, note: searchQ.data?.truncated ? t("search.partial") : "" })}</Text>}
          renderItem={({ item: r }) => (
            <Pressable
              style={({ pressed }) => [s.row, pressed && { backgroundColor: C.hover }]}
              onPress={() => {
                remember();
                router.push(r.isDir ? { pathname: "/folder", params: { dir: r.path } } : { pathname: "/preview", params: { src: "ws", path: r.path } });
              }}
            >
              <FileIcon path={r.path} dir={r.isDir} />
              <View style={{ flex: 1, minWidth: 0 }}>
                <Text style={s.name} numberOfLines={1}>
                  {r.name}
                </Text>
                <Text style={s.meta} numberOfLines={1}>
                  {r.meta}
                </Text>
              </View>
            </Pressable>
          )}
        />
      )}
    </View>
  );
}

const s = StyleSheet.create({
  head: { flexDirection: "row", alignItems: "center", paddingHorizontal: 6, paddingRight: 12, height: 56 },
  box: { flex: 1, height: 40, borderRadius: R.md, backgroundColor: C.hover, flexDirection: "row", alignItems: "center", paddingLeft: 12, gap: 8 },
  input: { flex: 1, fontSize: F.input, color: C.ink, paddingVertical: 0 },
  group: { fontSize: F.xs, color: C.ink4 },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 8 },
  chip: { height: 36, lineHeight: 34, paddingHorizontal: 14, borderRadius: 18, borderWidth: 1, borderColor: C.line, fontSize: F.md, color: C.ink2, overflow: "hidden" },
  row: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 64, paddingHorizontal: 16 },
  name: { fontSize: F.body, color: C.ink },
  meta: { fontSize: 12.5, color: C.ink3, marginTop: 1 },
});
