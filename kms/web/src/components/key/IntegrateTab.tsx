"use client";

/**
 * 密钥详情 · 接入：给开发者看的。哪些调用方能加密、解密，接入几步，密文的样子，按这把密钥的编码生成的
 * 代码示例（接口以客户端库 atlas_kmsclient 为准）。不带加密上下文：encrypt 只要编码和明文，decrypt 只要密文。
 */
import { Icon } from "@atlas/ui";
import { Alert, App, Button, Card } from "antd";

import type { KeyDetail } from "@/lib/types";

import { CallerChip } from "../common";

export function IntegrateTab({ k }: { k: KeyDetail }) {
  const { message } = App.useApp();
  const callers = Object.entries(k.callers);
  const enc = callers.filter(([, ops]) => ops.includes("encrypt")).map(([c]) => c);
  const dec = callers.filter(([, ops]) => ops.includes("decrypt")).map(([c]) => c);
  const code = `from atlas_kmsclient import KmsClient, RewrapJob

kms = KmsClient.http(KMS_URL, caller="${enc[0] ?? dec[0] ?? "你的应用编码"}")

# 保存前：拿到一行密文，原样存；另存末四位给页面显示
row.secret_kms = await kms.encrypt("${k.code}", secret)
row.secret_tail = secret[-4:]

# 用之前：SecretStr，日志里是 ***；缓存 5 分钟，KMS 不可用时用旧值
token = (await kms.decrypt(row.secret_kms)).get_secret_value()

# 轮换后换新（每天跑一次；要勾「换新」）
await RewrapJob(kms).run(rows, save=repo.set_secret_kms)

# 测试里换成 LocalKms：不连 KMS
# kms = KmsClient(LocalKms())`;

  async function copy() {
    await navigator.clipboard.writeText(code).catch(() => undefined);
    message.success("已复制示例代码");
  }

  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) minmax(0,1.15fr)", gap: 16, alignItems: "start" }}>
      <Card size="small" title="接入这把密钥">
        <div className="kms-steps">
          <div className="kms-step">
            <span className="n" data-state="done">
              <Icon name="check" size={13} />
            </span>
            <div>
              <b>调用方已写在密钥上</b>
              <div className="kms-sm kms-muted">
                加密：{enc.length ? enc.map((c) => <CallerChip key={c} code={c} />) : "—"}　解密：
                {dec.length ? dec.map((c) => <CallerChip key={c} code={c} />) : "—"}
              </div>
              <div className="kms-xs kms-muted">编码就是应用出站写的 X-Caller-App；要加别的，在「调用方」页签里加</div>
            </div>
          </div>
          {[
            ["引用客户端库 atlas_kmsclient", "配好 KMS 地址；X-Caller-App 默认取应用已有的应用编码"],
            ["存之前加密、用之前解密", "加密只要密钥编码和明文，解密只要密文；不带加密上下文"],
            ["测试换成 LocalKms", "不连 KMS，格式和失败种类一样"],
            ["轮换后换新", "应用加一个每天跑的换新任务（库里有 RewrapJob）；要勾「换新」"],
          ].map(([t, d], i) => (
            <div className="kms-step" key={t}>
              <span className="n">{i + 2}</span>
              <div>
                <b>{t}</b>
                <div className="kms-sm kms-muted">{d}</div>
              </div>
            </div>
          ))}
        </div>
        <div className="kms-label" style={{ marginTop: 18 }}>
          密文的样子
        </div>
        <div className="kms-cipher">
          <span className="p1">kms:v1</span>:<span className="p2">{k.code}</span>:<span className="p3">{k.primary_version}</span>:
          <span className="p4">Xq2vK8pW3mLd…9mTg</span>
        </div>
        <div className="kms-xs kms-muted" style={{ marginTop: 6 }}>
          格式版本 · 密钥编码 · 版本号 · 正文（随机数 | 密文 | 校验码）。原样存进表，另存末四位给页面显示。
        </div>
      </Card>
      <Card
        size="small"
        title="代码示例"
        extra={
          <Button size="small" type="text" icon={<Icon name="copy" size={14} />} onClick={() => void copy()}>
            复制
          </Button>
        }
      >
        <pre className="kms-code">{code}</pre>
        <Alert
          style={{ marginTop: 10 }}
          type="info"
          showIcon={false}
          message="只需要校验、不需要取回原文的（密码、平台自己发出去只用来比对的 Key）不要进 KMS，存哈希就够。超过 32 KB 的数据用 kms.seal / kms.open。"
        />
      </Card>
    </div>
  );
}
