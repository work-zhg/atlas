"use client";

import {
  CountFilter,
  DataTable,
  errorText,
  Icon,
  ListToolbar,
  LoadMore,
  PAGE_SIZE,
  PageHead,
  RowActions,
  SearchInput,
  useDebounced,
  usePaging,
} from "@atlas/ui";
import { atLeast } from "@atlas/web-core";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Result, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { CandidatesModal } from "@/components/CandidatesModal";
import { Who } from "@/components/common";
import { PickMemberModal } from "@/components/PickMemberModal";
import { api } from "@/lib/api";
import { ACCOUNT_STATE } from "@/lib/format";
import { can, cannotReason, guard, useCurrentInstance } from "@/lib/session";
import type { DirectoryRow, RemoteUser } from "@/lib/types";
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
      api.get(`/instances/${iid}/members`, {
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
      api.post(`/instances/${iid}/unmatched/${u.id}/link`, { subject_uid: uid }),
    onSuccess: async () => {
      setLinking(null);
      await reload();
      message.success(t("account.linked"));
    },
  });
  const block = useMutation({
    mutationFn: (u: RemoteUser) => api.post(`/instances/${iid}/unmatched/${u.id}/block`),
    onSuccess: async () => {
      await reload();
      message.success(t("account.disabledOn"));
    },
    onError: (e) => message.error(errorText(e)),
  });

  if (!instance) return null;
  if (!readable) {
    return <Result status="403" title={t("access.needRead")} subTitle={t("access.applyInstance")} />;
  }
  const write = guard(instance.level, "WRITE");

  return (
    <>
      <PageHead
        title={t("common.members")}
        sub={t("member.about", { name: instance.name })}
        extra={
          <Button icon={<Icon name="link" size={14} />} onClick={() => setMatching(true)}>
            {t("match.confirm")}
          </Button>
        }
      />
      <ListToolbar>
        <SearchInput
          placeholder={filter === "unmatched" ? t("account.search") : t("member.search")}
          value={typed}
          onChange={setTyped}
        />
        <CountFilter<Filter>
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: t("common.all") },
            { value: "human", label: t("member.people") },
            { value: "digital", label: t("common.digitalEmployees") },
            { value: "gap", label: t("member.noAccount"), count: members.data?.without_account },
            { value: "unmatched", label: t("account.unmatched") },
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
            empty={unmatched.hasNextPage ? t("account.moreBelow") : q ? t("account.noMatch") : t("account.noUnmatched")}
            columns={[
              { title: t("account.kindAccount", { kind: instance.kind_title }), render: (_, u) => <b style={{ fontWeight: 550 }}>@{u.username}</b> },
              {
                title: t("common.email"),
                render: (_, u) => <span className={`cr-sm ${u.email ? "" : "cr-muted"}`}>{u.email ?? t("account.noEmail")}</span>,
              },
              {
                title: t("common.status"),
                render: (_, u) =>
                  u.blocked ? <Tag>{t("common.disabled")}</Tag> : <Tag color="warning">{t("account.active")}</Tag>,
              },
              {
                title: "",
                align: "right",
                render: (_, u) => (
                  <RowActions
                    items={[
                      { key: "link", label: t("account.linkToMember"), primary: true, disabled: write.disabled, hint: write.title, onClick: () => setLinking(u) },
                      !u.blocked && {
                        key: "block",
                        label: t("common.disable"),
                        danger: true,
                        disabled: write.disabled || !can(instance, "block_user"),
                        hint: write.disabled ? write.title : cannotReason(instance, "block_user"),
                        onClick: () =>
                          modal.confirm({
                            title: t("account.confirmDisableOn", { kind: instance.kind_title, username: u.username }),
                            content: t("account.disableEffectShort"),
                            okText: t("common.disable"),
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
            {t("account.unmatchedNote", { kind: instance.kind_title })}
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
            empty={q || filter !== "all" ? t("member.noMatch") : t("member.none")}
            columns={[
              { title: t("common.member"), render: (_, r) => <Who s={r.subject} /> },
              {
                title: t("account.kindAccount", { kind: instance.kind_title }),
                render: (_, r) =>
                  r.account ? (
                    <span className="cr-row">
                      <span>@{r.account.username}</span>
                      {r.account.state !== "linked" && <Tag color={ACCOUNT_STATE[r.account.state].color}>{ACCOUNT_STATE[r.account.state].text}</Tag>}
                    </span>
                  ) : (
                    <Tag>{t("account.notLinked")}</Tag>
                  ),
              },
            ]}
          />
        </>
      )}
      <CandidatesModal open={matching} instance={instance} onClose={() => setMatching(false)} onChanged={reload} />
      <PickMemberModal
        open={!!linking}
        title={linking ? t("account.linkToTitle", { username: linking.username }) : ""}
        hint={t("account.linkToNote")}
        loading={link.isPending}
        error={link.error}
        onClose={() => setLinking(null)}
        onPick={(uid) => linking && link.mutate({ u: linking, uid })}
      />
    </>
  );
}
