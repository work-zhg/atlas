"use client";

import { copyText } from "@atlas/ui";
import { App, Button, Drawer } from "antd";

import type { KeyDetail } from "@/lib/types";

const sample = (caller: string, key: string) => `from atlas_kmsclient import KmsClient, RewrapJob

kms = KmsClient.http(KMS_URL, caller="${caller}")

# 加密
row.secret_kms = await kms.encrypt("${key}", secret)

# 解密，返回 SecretStr
secret = (await kms.decrypt(row.secret_kms)).get_secret_value()

# 轮换后重新加密历史数据
await RewrapJob(kms).run(rows, save=repo.set_secret_kms)
`;

export function SampleDrawer({ k, onClose }: { k: KeyDetail; onClose: () => void }) {
  const { message } = App.useApp();
  const code = sample(Object.keys(k.callers)[0] ?? "your-app", k.code);
  const copy = async () => {
    if (await copyText(code)) message.success("已复制");
  };
  return (
    <Drawer open width={680} title="接入示例" onClose={onClose} extra={<Button onClick={() => void copy()}>复制</Button>}>
      <pre className="kms-code">{code}</pre>
    </Drawer>
  );
}
