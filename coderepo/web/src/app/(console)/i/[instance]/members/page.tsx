"use client";

/**
 * 成员（实例只读以上）：用户中心里的人和数字员工，在当前实例上的账号。列表只查库里的对应关系，不调实例；
 * 「对不上的账号」「确认邮箱匹配」要现取实例的全部账号，点开时才取。
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Input, Popconfirm, Result, Segmented, Table, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { CandidatesModal } from "@/components/CandidatesModal";
import { ErrorBox, PageHead, Tip, Who } from "@/components/common";
import { Icon } from "@/components/Icon";
import { PickMemberModal } from "@/components/PickMemberModal";
import { api } from "@/lib/api";
import { ACCOUNT_STATE } from "@/lib/format";
import { atLeast, can, cannotReason, guard, useCurrentInstance } from "@/lib/session";
import type { DirectoryRow, RemoteUser } from "@/lib/types";

type Filter = "all" | "human" | "digital" | "gap" | "unmatched";

export default function MembersView() {
  const router = useRouter();
  const { instance } = useCurrentInstance();
  const iid = instance?.instance_uuid;
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [filter, setFilter] = useState<Filter>("all");
  const [q, setQ] = useState("");
  const [matching, setMatching] = useState(false);
  const [linking, setLinking] = useState<RemoteUser | null>(null);

  const readable = atLeast(instance?.level, "READ");
  const members = useQuery({
    queryKey: ["members", iid],
    queryFn: () => api.get<DirectoryRow[]>(`/instances/${iid}/members`),
    enabled: !!iid && readable,
  });
  const unmatched = useQuery({
    queryKey: ["unmatched", iid],
    queryFn: () => api.get<RemoteUser[]>(`/instances/${iid}/unmatched`),
    enabled: !!iid && readable && filter === "unmatched",
  });
  const reload = () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: ["members", iid] }),
      qc.invalidateQueries({ queryKey: ["unmatched", iid] }),
    ]);

  const link = useMutation({
    mutationFn: ({ u, uid }: { u: RemoteUser; uid: string }) =>
      api.post<void>(`/instances/${iid}/unmatched/${u.id}/link`, { subject_uid: uid }),
    onSuccess: async () => {
      setLinking(null);
      await reload();
      message.success("已关联");
    },
  });
  const block = useMutation({
    mutationFn: (u: RemoteUser) => api.post<void>(`/instances/${iid}/unmatched/${u.id}/block`),
    onSuccess: async () => {
      await reload();
      message.success("已在实例上停用");
    },
    onError: (e) => message.error((e as Error).message),
  });

  const rows = useMemo(() => {
    const want = q.trim().toLowerCase();
    return (members.data ?? []).filter((r) => {
      const s = r.subject;
      if (filter === "human" && s.kind !== "human") return false;
      if (filter === "digital" && s.kind !== "digital") return false;
      if (filter === "gap" && r.account?.state === "linked") return false;
      if (!want) return true;
      return [s.name, s.account, s.email ?? ""].some((x) => x.toLowerCase().includes(want));
    });
  }, [members.data, filter, q]);

  if (!instance) return null;
  if (!readable) {
    return <Result status="403" title="看成员要这个实例的只读权限" subTitle="请到用户中心申请「代码仓库实例」的数据权限" />;
  }
  const write = guard(instance.level, "WRITE");
  const gapN = (members.data ?? []).filter((r) => r.account?.state !== "linked").length;

  return (
    <>
      <PageHead
        title="成员"
        sub={`用户中心里的人和数字员工，在 ${instance.name} 上的账号`}
        extra={
          <Button icon={<Icon name="link" size={14} />} onClick={() => setMatching(true)}>
            确认邮箱匹配
          </Button>
        }
      />
      <div className="cr-toolbar">
        <Segmented
          value={filter}
          onChange={(v) => setFilter(v as Filter)}
          options={[
            { value: "all", label: "全部" },
            { value: "human", label: "人" },
            { value: "digital", label: "数字员工" },
            { value: "gap", label: `没有账号 ${members.data ? gapN : ""}` },
            { value: "unmatched", label: "对不上的账号" },
          ]}
        />
        <span className="cr-grow" />
        {filter !== "unmatched" && (
          <Input
            allowClear
            prefix={<Icon name="search" size={14} />}
            placeholder="搜索姓名、邮箱"
            style={{ width: 260 }}
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        )}
      </div>
      {filter === "unmatched" ? (
        <>
          <ErrorBox error={unmatched.error} />
          <Table<RemoteUser>
            rowKey="id"
            loading={unmatched.isFetching}
            dataSource={unmatched.data ?? []}
            pagination={{ pageSize: 50, hideOnSinglePage: true }}
            locale={{ emptyText: "没有对不上的账号" }}
            columns={[
              { title: `${instance.kind_title} 账号`, render: (_, u) => <b style={{ fontWeight: 550 }}>@{u.username}</b> },
              {
                title: "邮箱",
                render: (_, u) => <span className={`cr-sm ${u.email ? "" : "cr-muted"}`}>{u.email ?? "实例上没有邮箱"}</span>,
              },
              {
                title: "状态",
                render: (_, u) =>
                  u.blocked ? <Tag>已停用</Tag> : <Tag color="warning">能用</Tag>,
              },
              {
                width: 220,
                align: "right",
                render: (_, u) => (
                  <div className="cr-row" style={{ justifyContent: "flex-end" }}>
                    <Tip title={write.disabled ? write.title : undefined}>
                      <Button size="small" type="text" disabled={write.disabled} onClick={() => setLinking(u)}>
                        关联到成员
                      </Button>
                    </Tip>
                    {!u.blocked && (
                      <Tip title={write.disabled ? write.title : cannotReason(instance, "block_user")}>
                        <Popconfirm title={`在 ${instance.kind_title} 上停用 @${u.username}？`} description="停用后不能再登录、拉代码" onConfirm={() => block.mutate(u)}>
                          <Button size="small" type="text" danger disabled={write.disabled || !can(instance, "block_user")}>
                            停用
                          </Button>
                        </Popconfirm>
                      </Tip>
                    )}
                  </div>
                ),
              },
            ]}
          />
          <p className="cr-xs cr-muted" style={{ marginTop: 8 }}>
            打开时从 {instance.kind_title} 现取全部账号，去掉有对应的；离职、外包、手工建的老账号通常在这里
          </p>
        </>
      ) : (
        <>
          <ErrorBox error={members.error} />
          <Table<DirectoryRow>
            rowKey={(r) => r.subject.uid}
            loading={members.isFetching}
            dataSource={rows}
            pagination={{ pageSize: 50, hideOnSinglePage: true }}
            rowClassName={() => "cr-row-click"}
            onRow={(r) => ({ onClick: () => router.push(`/i/${instance.instance_uuid}/members/${r.subject.uid}`) })}
            locale={{ emptyText: "没有找到" }}
            columns={[
              { title: "成员", render: (_, r) => <Who s={r.subject} /> },
              {
                title: `${instance.kind_title} 账号`,
                render: (_, r) =>
                  r.account ? (
                    <span className="cr-row">
                      <span>@{r.account.username}</span>
                      {r.account.state !== "linked" && <Tag color={ACCOUNT_STATE[r.account.state].color}>{ACCOUNT_STATE[r.account.state].text}</Tag>}
                    </span>
                  ) : (
                    <Tag>未关联</Tag>
                  ),
              },
              { width: 36, render: () => <Icon name="right" style={{ color: "var(--fg-4)" }} /> },
            ]}
          />
        </>
      )}
      <CandidatesModal open={matching} instance={instance} onClose={() => setMatching(false)} onChanged={reload} />
      <PickMemberModal
        open={!!linking}
        title={linking ? `把 @${linking.username} 关联到平台成员` : ""}
        hint="写一条对应：这个实例账号就是他"
        loading={link.isPending}
        error={link.error}
        onClose={() => setLinking(null)}
        onPick={(uid) => linking && link.mutate({ u: linking, uid })}
      />
    </>
  );
}
