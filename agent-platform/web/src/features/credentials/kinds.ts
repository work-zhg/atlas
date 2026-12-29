import { type IconName } from "@atlas/ui";
import { t } from "@/i18n";
import type { CredentialKind } from "@/api/credentials";

export const KIND_ORDER: CredentialKind[] = ["ssh", "token", "password", "env", "file"];

export const KINDS: Record<CredentialKind, { title: string; icon: IconName; desc: string }> = {
  ssh: { title: t("credentialKind.ssh"), icon: "key", desc: t("credentialKind.sshHint") },
  token: { title: t("credential.token"), icon: "shield", desc: t("credentialKind.tokenHint") },
  password: { title: t("credentialKind.password"), icon: "lock", desc: t("credentialKind.passwordHint") },
  env: { title: t("credentialKind.env"), icon: "terminal", desc: t("credentialKind.envHint") },
  file: { title: t("common.file"), icon: "file", desc: t("credentialKind.fileHint") },
};

export const SECRET_NAME = /TOKEN|SECRET|PASSWORD|PASSWD|APIKEY|API_KEY|_KEY$|CREDENTIAL/;

export const FILE_SUGGESTIONS = [
  "~/.npmrc",
  "~/.pypirc",
  "~/.netrc",
  "~/.kube/config",
  "~/.docker/config.json",
  "~/.m2/settings.xml",
];
