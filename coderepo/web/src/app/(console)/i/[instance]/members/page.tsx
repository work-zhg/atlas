"use client";

/**
 * 成员（实例只读以上）：用户中心里的人和数字员工，在当前实例上的账号。列表只查库里的对应关系，不调实例，服务端分页；
 * 「对不上的账号」点开时从实例一页页现取；「确认邮箱匹配」要拿全部账号比邮箱，也是点开才取。
 */
import {
  CountFilter,
  DataTable,
  errorText,
  ListToolbar,
  LoadMore,
  PAGE_SIZE,
  PageHead,
  RowActions,
  SearchInput,
  useDebounced,
  usePaging,
} from "@atlas/ui";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Result, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { CandidatesModal } from "@/components/CandidatesModal";
import { Who } from "@/components/common";
import { Icon } from "@/components/Icon";
import { PickMemberModal } from "@/components/PickMemberModal";
import { api } from "@/lib/api";
import { ACCOUNT_STATE } from "@/lib/format";
import { atLeast, can, cannotReason, guard, useCurrentInstance } from "@/lib/session";
import type { DirectoryPage, DirectoryRow, RemoteUser } from "@/lib/types";
import { useUnmatched } from "@/lib/unmatched";

type Filter = "all" | "human" | "digital" | "gap" | "unmatched";

export default function MembersView() {
  const router = useRouter();
  const { instance } = useCurrentInstance();
  const iid = instance?.instance_uuid;
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const [filter, setFilter] = useState<Filter>("all");
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 300);
  const { page, pagination } = usePaging(`${iid} ${filter} ${q}`);
  const [matching, setMatching] = useState(false);
  const [linking, setLinking] = useState<RemoteUser | null>(null);

  const readable = atLeast(instance?.level, "READ");
  const members = useQuery({
    queryKey: ["members", iid, filter, q, page],
    queryFn: () =>
      api.get<DirectoryPage>(`/instances/${iid}/members`, {
        q,
        kind: filter === "human" || filter === "digital" ? filter : undefined,
        without_account: filter === "gap" || undefined,
        page,
        size: PAGE_SIZE,
      }),
    enabled: !!iid && readable && filter !== "unmatched",
    placeholderData: keepPreviousData,
  });
  const { query: unmatched, users } = useUnmatched(iid, q, readable && filter === "unmatched");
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
    onError: (e) => message.error(errorText(e)),
  });

  if (!instance) return null;
  if (!readable) {
    return <Result status="403" title="看成员要这个实例的只读权限" subTitle="请到用户中心申请「代码仓库实例」的数据权限" />;
  }
  const write = guard(instance.level, "WRITE");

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
      <ListToolbar>
        <SearchInput
          placeholder={filter === "unmatched" ? "搜索账号、邮箱" : "搜索姓名、账号、邮箱"}
          value={typed}
          onChange={setTyped}
        />
        <CountFilter<Filter>
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: "全部" },
            { value: "human", label: "人" },
            { value: "digital", label: "数字员工" },
            { value: "gap", label: "没有账号", count: members.data?.without_account },
            { value: "unmatched", label: "对不上的账号" },
          ]}
        />
      </ListToolbar>
      {filter === "unmatched" ? (
        <>
          <DataTable<RemoteUser>
            rowKey="id"
            error={unmatched.error}
            onRetry={() => void unmatched.refetch()}
            loading={unmatched.isFetching && !unmatched.isFetchingNextPage}
            dataSource={users}
            empty={unmatched.hasNextPage ? "前面的账号都有对应，后面还有没看过的" : q ? "没有匹配的账号" : "没有对不上的账号"}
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
                title: "",
                align: "right",
                render: (_, u) => (
                  <RowActions
                    items={[
                      { key: "link", label: "关联到成员", primary: true, disabled: write.disabled, hint: write.title, onClick: () => setLinking(u) },
                      !u.blocked && {
                        key: "block",
                        label: "停用",
                        danger: true,
                        disabled: write.disabled || !can(instance, "block_user"),
                        hint: write.disabled ? write.title : cannotReason(instance, "block_user"),
                        onClick: () =>
                          modal.confirm({
                            title: `在 ${instance.kind_title} 上停用 @${u.username}？`,
                            content: "停用后不能再登录、拉代码。",
                            okText: "停用",
                            okButtonProps: { danger: true },
                            onOk: () => block.mutateAsync(u),
                          }),
                      },
                    ]}
                  />
                ),
              },
            ]}
          />
          <LoadMore query={unmatched} />
          <p className="cr-xs cr-muted" style={{ marginTop: 8 }}>
            从 {instance.kind_title} 现取账号，去掉有对应的；离职、外包、手工建的老账号通常在这里
          </p>
        </>
      ) : (
        <>
          <DataTable<DirectoryRow>
            rowKey={(r) => r.subject.uid}
            loading={members.isLoading}
            error={members.error}
            onRetry={() => void members.refetch()}
            dataSource={members.data?.items ?? []}
            pagination={pagination(members.data?.total)}
            onOpen={(r) => router.push(`/i/${instance.instance_uuid}/members/${r.subject.uid}`)}
            empty={q || filter !== "all" ? "没有匹配的成员" : "还没有成员：先在用户中心里建人"}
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
