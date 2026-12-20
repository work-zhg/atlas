"use client";

/**
 * 模型市场（agent-platform/doc/design/model-market-design.html）：平台提供的模型，不用准备供应商账号和
 * Key，添加到本企业就能用。上游由平台维护，企业看不到地址和密钥；用量记在本企业名下。
 *
 * ★ 添加的是「使用权」（引用），不是拷贝：平台换上游企业无感知；平台下架后已添加的照常用，
 *   平台停用时马上不能用。
 * ★ 谁都能看；添加、移除要模型管理员。添加后在「模型」列表里和自己登记的模型放在一起管。
 */
import { Alert, App as AntdApp, Button, Empty, Input, Modal, Radio, Segmented, Skeleton, Space, Tag } from "antd";
import Link from "next/link";
import { useMemo, useState } from "react";

import {
  interfacesText,
  type MgKind,
  type MgMarketModel,
  type MgVisibility,
  marketLimitText,
  useMgMarket,
  useMgMarketActions,
} from "@/api/model-gateway";
import { Icon } from "@/components/Icon";
import pageStyles from "@/features/agents/agents.module.css";
import styles from "@/features/catalog/catalog.module.css";
import { MgGate } from "./ModelsPage";
import { fmtTokens, priceText } from "./shared";


export function MarketPage() {
  return <MgGate>{(me) => <Market manage={me.can_manage} />}</MgGate>;
}

function Market({ manage }: { manage: boolean }) {
  const marketQ = useMgMarket();
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("all");
  const [adding, setAdding] = useState<MgMarketModel>();

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (marketQ.data ?? []).filter(
      (m) =>
        (kind === "all" || m.caps.interfaces.includes(kind as MgKind)) &&
        (!needle || m.name.toLowerCase().includes(needle) || m.display_name.toLowerCase().includes(needle)),
    );
  }, [marketQ.data, q, kind]);

  return (
    <div className={pageStyles.page}>
      <header className={pageStyles.head}>
        <div className={pageStyles.titleRow}>
          <div>
            <h1 className={pageStyles.title}>模型市场</h1>
            <div className={styles.muted} style={{ marginTop: 4 }}>
              平台提供的模型：不用准备供应商账号和 Key，添加到本企业就能用。上游由平台维护，用量记在本企业名下
            </div>
          </div>
        </div>
        <div className={pageStyles.toolbar}>
          <Input
            allowClear
            style={{ width: 240 }}
            prefix={<Icon name="search" size={14} style={{ color: "var(--fg-4)" }} />}
            placeholder="搜索模型"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <Segmented
            value={kind}
            onChange={(v) => setKind(v as string)}
            options={[
              { value: "all", label: "全部" },
              { value: "chat", label: "对话" },
              { value: "embedding", label: "向量" },
            ]}
          />
        </div>
      </header>
      <div className={pageStyles.body}>
        {marketQ.error && <Alert type="error" showIcon style={{ marginBottom: 12 }} message={marketQ.error.message} />}
        {marketQ.isPending ? (
          <Skeleton active paragraph={{ rows: 6 }} />
        ) : rows.length === 0 ? (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={q ? "没有符合条件的模型" : "市场里还没有模型"} />
        ) : (
          <div className={pageStyles.grid}>
            {rows.map((m) => (
              <MarketCard key={m.id} model={m} manage={manage} onAdd={() => setAdding(m)} />
            ))}
          </div>
        )}
      </div>
      {adding && <AdoptModal model={adding} onClose={() => setAdding(undefined)} />}
    </div>
  );
}

function MarketCard({ model: m, manage, onAdd }: { model: MgMarketModel; manage: boolean; onAdd: () => void }) {
  const added = m.adoption;
  return (
    <div className={pageStyles.card}>
      <div className={pageStyles.cardHead}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className={pageStyles.cardName}>
            {m.display_name}
            {m.status !== "listed" && <Tag color={m.status === "disabled" ? "error" : "default"}>{m.status_text}</Tag>}
          </div>
          <div className={styles.desc2} style={{ fontFamily: "var(--mono)" }}>
            {m.name}
          </div>
        </div>
      </div>
      {m.description && <div className={pageStyles.cardDesc}>{m.description}</div>}
      <div className={pageStyles.cardTags}>
        <CapTags model={m} />
      </div>
      <div className={styles.muted} style={{ fontSize: 12.5 }}>
        {priceText(m.price)} · 本企业{marketLimitText(added?.limit ?? m.limit)}
      </div>
      {m.delist_reason && m.status === "delisted" && (
        <div className={styles.muted} style={{ fontSize: 12.5 }}>
          已下架：{m.delist_reason}
        </div>
      )}
      <div className={pageStyles.cardFoot}>
        {added ? (
          <>
            <Tag color="success">已添加</Tag>
            <Link href="/models">在「模型」里管理</Link>
          </>
        ) : manage ? (
          <Button size="small" type="primary" onClick={onAdd}>
            添加到本企业
          </Button>
        ) : (
          <span>找模型管理员添加</span>
        )}
      </div>
    </div>
  );
}

function CapTags({ model: m }: { model: MgMarketModel }) {
  const c = m.caps;
  return (
    <>
      <Tag>{interfacesText(c)}</Tag>
      {c.vision && <Tag color="blue">看图</Tag>}
      {c.interfaces.includes("chat") && c.tools && <Tag>工具</Tag>}
      {c.interfaces.includes("chat") && c.thinking !== "none" && <Tag>思考</Tag>}
      {c.context_window ? <Tag>上下文 {fmtTokens(c.context_window)}</Tag> : null}
    </>
  );
}

function AdoptModal({ model: m, onClose }: { model: MgMarketModel; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const { adopt } = useMgMarketActions();
  const [visibility, setVisibility] = useState<MgVisibility>("public");
  return (
    <Modal
      open
      title={`添加 ${m.display_name} 到本企业`}
      okText="添加"
      cancelText="取消"
      confirmLoading={adopt.isPending}
      onCancel={onClose}
      onOk={() =>
        adopt.mutate(
          { market_model_id: m.id, visibility },
          {
            onSuccess: () => {
              message.success(`已添加 ${m.display_name}`);
              onClose();
            },
            onError: (e) => message.error(e.message),
          },
        )
      }
    >
      <div style={{ fontWeight: 600, margin: "4px 0 8px" }}>谁能选它</div>
      <Radio.Group value={visibility} onChange={(e) => setVisibility(e.target.value as MgVisibility)}>
        <Space direction="vertical">
          <Radio value="public">
            全员可选（推荐）<span className={styles.muted}> · 每个人建 Key、每个智能体都能选</span>
          </Radio>
          <Radio value="private">
            授权后可选<span className={styles.muted}> · 添加后在「模型」里给人或部门授权</span>
          </Radio>
        </Space>
      </Radio.Group>
      <ul className={styles.muted} style={{ margin: "16px 0 0", paddingLeft: 18, lineHeight: 1.8 }}>
        <li>上游由平台维护：本企业看不到地址和密钥，平台换上游你不用做任何事</li>
        <li>
          {priceText(m.price)}，用量记在本企业名下；本企业{marketLimitText(m.limit)}，超了请稍后再试
        </li>
        <li>
          添加后本企业不能再登记同名的模型 <span style={{ fontFamily: "var(--mono)" }}>{m.name}</span>
        </li>
        <li>平台下架后还能继续用；平台停用时会马上不能用，到时可换成别的模型</li>
      </ul>
    </Modal>
  );
}
