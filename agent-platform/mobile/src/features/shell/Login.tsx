import { useEffect, useState } from "react";
import { Linking, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { KeyboardAvoidingView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { t } from "@/i18n";
import { Button, Icon } from "@/components/ui";
import { Rich } from "@/components/Rich";
import { locale } from "@atlas/web-core";
import { followPhone, switchLanguage, type LocaleOption } from "@/lib/language";
import { fetchLocales, fetchSignupOpen, fetchTenantRequired, signupPage, type TenantRequired, useSession } from "@/lib/session";
import { C, F, R } from "@/theme";

export function Login() {
  const insets = useSafeAreaInsets();
  const session = useSession();
  const [server, setServer] = useState(session.server);
  const [account, setAccount] = useState(session.account);
  const [tenant, setTenant] = useState(session.tenant);
  const [password, setPassword] = useState("");
  const [need, setNeed] = useState<TenantRequired | null>(null);
  const [signupOpen, setSignupOpen] = useState(false);
  const [locales, setLocales] = useState<LocaleOption[]>([]);
  const [showServer, setShowServer] = useState(!session.server);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const checkTenant = (target: string) => {
    if (!target.trim()) return;
    void fetchTenantRequired(target).then(setNeed);
    void fetchSignupOpen(target).then(setSignupOpen);
    void fetchLocales(target).then((opened) => {
      setLocales(opened);
      void followPhone(opened);
    });
  };
  useEffect(() => checkTenant(session.server), [session.server]);

  const needTenant = need?.required ?? false;
  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await session.login(server, account, password, need?.required === false ? undefined : tenant);
      if (r.mustChangePassword) setError(t("login.changePasswordFirst"));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <KeyboardAvoidingView behavior="padding" style={{ flex: 1, backgroundColor: C.surface }}>
      <ScrollView contentContainerStyle={[s.page, { paddingTop: insets.top + 64, paddingBottom: insets.bottom + 24 }]} keyboardShouldPersistTaps="handled">
        {locales.length > 1 ? (
          <View style={[s.languages, { top: insets.top + 16 }]}>
            {locales.map(({ code, name }) => (
              <Pressable key={code} hitSlop={8} onPress={() => void switchLanguage(code)}>
                <Text style={[s.language, code === locale() && s.languageOn]}>{name}</Text>
              </Pressable>
            ))}
          </View>
        ) : null}
        <View style={s.logo}>
          <Text style={s.logoText}>A</Text>
        </View>
        <Text style={s.title}>{t("login.title")}</Text>
        <Text style={s.sub}>{t("login.sameAccount")}</Text>

        {needTenant ? (
          <>
            <Text style={s.label}>{t("common.organizationCode")}</Text>
            <TextInput style={s.input} value={tenant} onChangeText={setTenant} autoCapitalize="none" autoCorrect={false} placeholder={t("common.organizationCode")} placeholderTextColor={C.ink4} />
          </>
        ) : need?.tenant ? (
          <>
            <Text style={s.label}>{t("common.organization")}</Text>
            <Text style={s.tenant}>{need.tenant.name}</Text>
          </>
        ) : null}
        <Text style={s.label}>{t("common.account")}</Text>
        <TextInput style={s.input} value={account} onChangeText={setAccount} autoCapitalize="none" autoCorrect={false} placeholder={t("common.account")} placeholderTextColor={C.ink4} />
        <Text style={s.label}>{t("common.password")}</Text>
        <TextInput
          style={s.input}
          value={password}
          onChangeText={setPassword}
          secureTextEntry
          placeholder={t("common.password")}
          placeholderTextColor={C.ink4}
          onSubmitEditing={() => void submit()}
        />

        {showServer ? (
          <>
            <Text style={s.label}>{t("login.server")}</Text>
            <TextInput
              style={s.input}
              value={server}
              onChangeText={setServer}
              onEndEditing={() => checkTenant(server)}
              autoCapitalize="none"
              autoCorrect={false}
              keyboardType="url"
              placeholder="https://atlas.example.com"
              placeholderTextColor={C.ink4}
            />
          </>
        ) : (
          <Pressable style={s.serverRow} onPress={() => setShowServer(true)} hitSlop={8}>
            <Icon name="server" size={15} color={C.ink3} />
            <Text style={s.serverText} numberOfLines={1}>
              {server.replace(/^https?:\/\//, "")}
            </Text>
            <Text style={s.change}>{t("common.replace")}</Text>
          </Pressable>
        )}

        {error ? <Text style={s.error}>{error}</Text> : null}
        <Button kind="primary" style={{ marginTop: 20 }} loading={busy} disabled={!account.trim() || !password || !server.trim() || (needTenant && !tenant.trim())} onPress={() => void submit()}>
          {t("login.signIn")}
        </Button>
        {signupOpen ? (
          <Pressable style={s.signupRow} onPress={() => void Linking.openURL(signupPage(server))} hitSlop={8}>
            <Text style={s.signupText}>
              <Rich>{t.rich("login.noOrganization", { text: (said) => <Text style={s.change}>{said}</Text> })}</Rich>
            </Text>
          </Pressable>
        ) : null}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const s = StyleSheet.create({
  page: { paddingHorizontal: 28 },
  languages: { position: "absolute", right: 24, flexDirection: "row", gap: 16 },
  language: { fontSize: F.sm, color: C.ink3 },
  languageOn: { color: C.primary, fontWeight: "600" },
  logo: { width: 56, height: 56, borderRadius: 16, backgroundColor: C.primary2, alignItems: "center", justifyContent: "center", marginBottom: 20 },
  logoText: { color: "#fff", fontSize: 26, fontWeight: "800" },
  title: { fontSize: F.h1, fontWeight: "700", color: C.ink },
  sub: { fontSize: F.body, color: C.ink3, marginTop: 4, marginBottom: 24 },
  label: { fontSize: F.sm, color: C.ink2, marginTop: 14, marginBottom: 6, fontWeight: "600" },
  tenant: { fontSize: F.input, color: C.ink, fontWeight: "600" },
  input: { height: 48, borderWidth: 1, borderColor: C.line, borderRadius: R.md, paddingHorizontal: 14, fontSize: F.input, color: C.ink },
  serverRow: { flexDirection: "row", alignItems: "center", gap: 6, marginTop: 16 },
  serverText: { flex: 1, fontSize: F.sm, color: C.ink3 },
  change: { fontSize: F.sm, color: C.primary, fontWeight: "600" },
  error: { color: C.danger, fontSize: F.sm, marginTop: 14, lineHeight: 20 },
  signupRow: { alignItems: "center", marginTop: 18 },
  signupText: { fontSize: F.sm, color: C.ink3 },
});
