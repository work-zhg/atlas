"use client";

/**
 * 密钥详情 · 调用方：谁能对这把密钥做什么。直接输入编码（= X-Caller-App）加上、勾操作，改完底部出保存条。
 * 保存 = 按差异逐条加、去，每条记审计；去掉立刻生效（KMS 每次查库），应用缓存里已解出来的最多还能用 5 分钟。
 * 近 24 小时不在调用方里、来调被拒的（例如评测脚本 bench）：页签顶部一条红色横幅，给「看审计」入口。
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button } from "antd";
import Link from "next/link";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { ACTION_TEXT, ago, dateTime } from "@/lib/format";
import { guard } from "@/lib/session";
import type { KeyDetail, Level } from "@/lib/types";

import { CallersMatrix, cleanMatrix, sameMatrix, type Matrix } from "../CallersMatrix";
import { ErrorBox } from "../common";
import { Icon } from "../Icon";

export function CallersTab({ k, level, canAudit }: { k: KeyDetail; level: Level; canAudit: boolean }) {
  const [edit, setEdit] = useState<Matrix>(k.callers);
  useEffect(() => setEdit(k.callers), [k.callers]);
  const qc = useQueryClient();
  const { message } = App.useApp();
  const g = guard(level, "WRITE");
  const dirty = !sameMatrix(edit, k.callers);
  const lastCall = new Map(k.caller_stats.map((c) => [c.caller, c.last_call]));

  const save = useMutation({
    mutationFn: () => api.put<KeyDetail>(`/keys/${k.id}/callers`, { callers: cleanMatrix(edit) }),
    onSuccess: (d) => {
      qc.setQueryData(["key", k.id], d);
      void qc.invalidateQueries({ queryKey: ["keys"] });
      message.success("调用方已保存，每一条改动都记了审计");
    },
  });

  return (
    <>
      {k.denied_callers.map((u) => (
        <Alert
          key={u.caller}
          type="error"
          showIcon
          style={{ marginBottom: 10 }}
          message={
            <>
              近 24 小时 <b className="kms-mono">{u.caller}</b> 想{ACTION_TEXT[u.action ?? ""] ?? "调用"}这把密钥，被拒 {u.count} 次（最近{" "}
              {dateTime(u.last)}）：它不在调用方里。是该接入的应用就在下面加上；不是的话查一下是谁。
              {canAudit && (
                <Link href={`/audit?key=${encodeURIComponent(k.code)}&caller=${encodeURIComponent(u.caller)}`} style={{ marginLeft: 6 }}>
                  看审计 →
                </Link>
              )}
            </>
          }
        />
      ))}
      <ErrorBox error={save.error} />
      <div className="kms-label">谁能对 {k.code} 做什么</div>
      <CallersMatrix
        value={edit}
        onChange={setEdit}
        disabled={g.disabled}
        extraColumn={{
          title: "最近一次调用",
          render: (c) =>
            !(c in k.callers) ? (
              <span className="kms-xs" style={{ color: "var(--primary-text)" }}>
                新加的
              </span>
            ) : lastCall.get(c) ? (
              <span className="kms-sm">{ago(lastCall.get(c))}</span>
            ) : (
              <span className="kms-sm kms-muted">还没有调用</span>
            ),
        }}
      />
      {dirty && (
        <div className="kms-savebar">
          <Icon name="info" size={14} />
          <span className="kms-sm kms-grow">去掉、取消勾选立刻生效（KMS 每次查库）；应用缓存里已经解出来的明文，最多还能用 5 分钟</span>
          <Button size="small" onClick={() => setEdit(k.callers)}>
            放弃
          </Button>
          <Button size="small" type="primary" loading={save.isPending} onClick={() => save.mutate()}>
            保存
          </Button>
        </div>
      )}
      <Alert
        style={{ marginTop: 12 }}
        type="info"
        showIcon={false}
        message="调用方不用另外登记：编码就是应用出站写的 X-Caller-App（默认是它的应用编码），写在这里就能用，不在这里的一律拒。只勾真正要用的：只写不读的一方不勾解密；做换新的后台任务勾「换新」就够。gateway（人经 API 网关来的请求）是保留编码，不能加。"
      />
    </>
  );
}
