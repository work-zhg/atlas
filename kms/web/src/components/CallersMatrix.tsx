"use client";

/**
 * 调用方矩阵：行是调用方（X-Caller-App 的值），列是四种操作。新建密钥的抽屉、详情的「调用方」页签都用它。
 * 调用方不用另外登记：输入编码加进来、勾操作就行；gateway 是保留编码，不能加。
 */
import { Button, Checkbox, Input, Table } from "antd";
import { useState, type ReactNode } from "react";

import { OP_ORDER, OP_TEXT, callerProblem } from "@/lib/format";
import type { Op } from "@/lib/types";

import { Hint } from "./common";
import { Icon } from "./Icon";

export type Matrix = Record<string, Op[]>;

export function CallersMatrix({
  value,
  onChange,
  disabled,
  extraColumn,
  defaultOps = ["decrypt"],
  emptyText = "还没有调用方：不在列表里的调用方来加解密，一律 403",
}: {
  value: Matrix;
  onChange: (m: Matrix) => void;
  disabled?: boolean;
  /** 右侧附加一列（详情页放「最近一次调用」） */
  extraColumn?: { title: string; render: (caller: string) => ReactNode };
  defaultOps?: Op[];
  emptyText?: string;
}) {
  const [input, setInput] = useState("");
  const code = input.trim();
  const problem = callerProblem(code, Object.keys(value));

  function add() {
    if (!code || problem) return;
    onChange({ ...value, [code]: [...defaultOps] });
    setInput("");
  }

  function toggle(caller: string, op: Op) {
    const cur = value[caller] ?? [];
    const next = cur.includes(op) ? cur.filter((o) => o !== op) : [...cur, op];
    onChange({ ...value, [caller]: OP_ORDER.filter((o) => next.includes(o)) });
  }

  function remove(caller: string) {
    const next = { ...value };
    delete next[caller];
    onChange(next);
  }

  return (
    <div>
      <div className="kms-row" style={{ marginBottom: 8 }}>
        <Input
          className="kms-mono"
          style={{ flex: 1 }}
          value={input}
          disabled={disabled}
          placeholder="调用方编码（它出站写的 X-Caller-App），例如 teamflow；回车添加"
          onChange={(e) => setInput(e.target.value)}
          onPressEnter={add}
        />
        <Button icon={<Icon name="plus" size={14} />} disabled={disabled || !code || !!problem} onClick={add}>
          添加
        </Button>
      </div>
      {problem && (
        <div style={{ marginBottom: 8 }}>
          <Hint tone="bad">{problem}</Hint>
        </div>
      )}
      <Table<{ caller: string }>
        size="small"
        rowKey="caller"
        pagination={false}
        dataSource={Object.keys(value).map((caller) => ({ caller }))}
        locale={{ emptyText }}
        columns={[
          {
            title: "调用方（X-Caller-App）",
            dataIndex: "caller",
            render: (c: string) => <b className="kms-mono">{c}</b>,
          },
          ...OP_ORDER.map((op) => ({
            title: OP_TEXT[op],
            key: op,
            align: "center" as const,
            width: 80,
            render: (_: unknown, r: { caller: string }) => (
              <Checkbox
                checked={(value[r.caller] ?? []).includes(op)}
                disabled={disabled}
                onChange={() => toggle(r.caller, op)}
                aria-label={`${r.caller} ${OP_TEXT[op]}`}
              />
            ),
          })),
          ...(extraColumn
            ? [{ title: extraColumn.title, key: "extra", render: (_: unknown, r: { caller: string }) => extraColumn.render(r.caller) }]
            : []),
          {
            title: "",
            key: "rm",
            width: 48,
            render: (_: unknown, r: { caller: string }) => (
              <Button
                type="text"
                size="small"
                aria-label={`去掉 ${r.caller}`}
                title="去掉这个调用方"
                icon={<Icon name="trash" size={14} />}
                disabled={disabled}
                onClick={() => remove(r.caller)}
              />
            ),
          },
        ]}
      />
    </div>
  );
}

/** 两个矩阵是否一样（只比勾了的） */
export function sameMatrix(a: Matrix, b: Matrix): boolean {
  const norm = (m: Matrix) =>
    JSON.stringify(
      Object.entries(m)
        .filter(([, ops]) => ops.length)
        .map(([c, ops]) => [c, OP_ORDER.filter((o) => ops.includes(o))])
        .sort(),
    );
  return norm(a) === norm(b);
}

export function cleanMatrix(m: Matrix): Matrix {
  return Object.fromEntries(Object.entries(m).filter(([, ops]) => ops.length));
}
