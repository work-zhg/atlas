/**
 * 五种凭据的展示用常量（类型参照 Jenkins 凭据）。
 */
import type { IconName } from "@/components/Icon";
import type { CredentialKind } from "@/api/credentials";

export const KIND_ORDER: CredentialKind[] = ["ssh", "token", "password", "env", "file"];

export const KINDS: Record<CredentialKind, { title: string; icon: IconName; desc: string }> = {
  ssh: { title: "SSH 密钥", icon: "key", desc: "用 ssh、git 访问代码仓库或服务器" },
  token: { title: "令牌", icon: "shield", desc: "访问网站接口或 git clone https 时自动带上，智能体看不到" },
  password: { title: "账号密码", icon: "lock", desc: "访问需要登录的网站时自动带上，智能体看不到" },
  env: { title: "环境变量", icon: "terminal", desc: "智能体运行的每个命令都能读到，例如 GIT_AUTHOR_NAME" },
  file: { title: "文件", icon: "file", desc: "放到指定位置，例如 ~/.npmrc、~/.kube/config" },
};

/** 名字像机密的环境变量：默认勾上「机密」（和服务端 EnvRule 同一条规则） */
export const SECRET_NAME = /TOKEN|SECRET|PASSWORD|PASSWD|APIKEY|API_KEY|_KEY$|CREDENTIAL/;

export const FILE_SUGGESTIONS = [
  "~/.npmrc",
  "~/.pypirc",
  "~/.netrc",
  "~/.kube/config",
  "~/.docker/config.json",
  "~/.m2/settings.xml",
];
