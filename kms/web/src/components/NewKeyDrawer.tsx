"use client";

/**
 * 新建密钥（右侧抽屉）：编码（校验格式和重名）、用途说明、调用方（输入编码 + 勾操作，至少一个）。
 * KMS 不认识应用：没有「所属系统」，也不登记调用方；接一个新应用只要建密钥、写上它的编码。
 * 建好同时生成 v1 当主版本；建的人在用户中心成为这把密钥的 Owner。
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Drawer, Input, Space } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { api } from "@/lib/api";
import { KEY_RE } from "@/lib/format";
import type { KeyDetail } from "@/lib/types";

import { CallersMatrix, cleanMatrix, type Matrix } from "./CallersMatrix";
import { ErrorBox, Hint } from "./common";

export function NewKeyDrawer({
  open,
  onClose,
  existing,
  rotationDays,
}: {
  open: boolean;
  onClose: () => void;
  existing: string[];
  rotationDays: number;
}) {
  const [code, setCode] = useState("");
  const [purpose, setPurpose] = useState("");
  const [callers, setCallers] = useState<Matrix>({});
  const router = useRouter();
  const qc = useQueryClient();
  const { message } = App.useApp();

  const c = code.trim();
  const codeProblem = !c
    ? ""
    : !KEY_RE.test(c) || c.length > 64
      ? "只能用小写字母、数字、点和连字符（最长 64）"
      : existing.includes(c)
        ? "已经有这把密钥了"
        : "";
  const ready = !!c && !codeProblem && Object.values(callers).some((ops) => ops.length);

  const create = useMutation({
    mutationFn: () => api.post<KeyDetail>("/keys", { code: c, purpose: purpose.trim(), callers: cleanMatrix(callers) }),
    onSuccess: (k) => {
      void qc.invalidateQueries({ queryKey: ["keys"] });
      // 建的人成了这把密钥的 Owner：重新取一次自己的级别
      void qc.invalidateQueries({ queryKey: ["me"] });
      message.success("已建好，v1 是主版本");
      setCode("");
      setPurpose("");
      setCallers({});
      onClose();
      router.push(`/keys/${k.id}?tab=integrate`);
    },
  });

  return (
    <Drawer
      open={open}
      onClose={onClose}
      width={620}
      title={
        <div>
          新建密钥
          <div className="kms-xs kms-muted" style={{ fontWeight: 400 }}>
            一个用途一把；建好时同时生成 v1 当主版本
          </div>
        </div>
      }
      footer={
        <Space style={{ float: "right" }}>
          <Button onClick={onClose}>取消</Button>
          <Button type="primary" disabled={!ready} loading={create.isPending} onClick={() => create.mutate()}>
            建密钥
          </Button>
        </Space>
      }
    >
      <ErrorBox error={create.error} />
      <div className="kms-label">编码</div>
      <Input className="kms-mono" value={code} placeholder="例如 teamflow.webhook" onChange={(e) => setCode(e.target.value)} />
      {codeProblem && (
        <div style={{ marginTop: 4 }}>
          <Hint tone="bad">{codeProblem}</Hint>
        </div>
      )}
      <div className="kms-xs kms-muted" style={{ marginTop: 4 }}>
        小写字母、数字、点和连字符。建好不能改：应用代码里按它引用，每条密文开头也写着它
      </div>

      <div className="kms-label" style={{ marginTop: 16 }}>
        用途说明
      </div>
      <Input value={purpose} maxLength={200} placeholder="例如：应用的 Webhook 签名密钥" onChange={(e) => setPurpose(e.target.value)} />

      <div className="kms-label" style={{ marginTop: 20 }}>
        调用方
      </div>
      <CallersMatrix
        value={callers}
        onChange={setCallers}
        defaultOps={["encrypt", "decrypt"]}
        emptyText="至少加一个调用方：不在列表里的调用方来加解密，一律 403"
      />
      <Alert
        style={{ marginTop: 14 }}
        type="info"
        showIcon
        message="调用方不用另外登记，写在这里就能用。只勾真正要用的：只写不读的一方不勾解密，做换新的后台任务勾「换新」就够。"
      />
      <Alert style={{ marginTop: 10 }} type="warning" showIcon={false} message={`建好后全平台统一每 ${rotationDays} 天自动轮换。`} />
    </Drawer>
  );
}
