"use client";

/**
 * 数字员工（数字员工设计 §3.4）：每个智能体一个，由接入应用自动创建和维护。不能登录、不在组织架构里，
 * 权限只来自直接授给它的角色和岗位 —— 授给部门的对它不生效。这里只能停用 / 启用（紧急止血）。
 */
import {
  CountFilter,
  DataTable,
  ListToolbar,
  PAGE_SIZE,
  PageHead,
  PersonAvatar,
  RowActions,
  SearchInput,
  useDebounced,
  usePaging,
} from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { PersonCell, StatusTag } from "@/components/common";
import { useUserActions } from "@/components/userActions";
import { api } from "@/lib/api";
import { useCan } from "@/lib/session";
import type { User } from "@/lib/types";

interface UserList {
  total: number;
  counts: Record<string, number>;
  items: User[];
}

export default function DigitalPage() {
  const can = useCan();
  const router = useRouter();
  const [status, setStatus] = useState("all");
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 300);
  const { page, pagination } = usePaging(`${status} ${q}`);
  const actions = useUserActions();
  const list = useQuery({
    queryKey: ["users", "digital", status, q, page],
    queryFn: () => api.get<UserList>("/users", { type: "digital", status, q, page, size: PAGE_SIZE }),
  });
  const counts = list.data?.counts ?? {};
  const tab = (key: string, label: string) => ({ value: key, label, count: counts[key] ?? 0 });
  return (
    <>
      <PageHead
        title="数字员工"
        sub="每个智能体一个数字员工，由来源应用自动创建和维护。不能登录、不在组织架构里；权限只来自直接授给它的角色和岗位，授给部门的对它不生效。"
      />
      <ListToolbar>
        <SearchInput placeholder="搜索名称、账号" value={typed} onChange={setTyped} />
        <CountFilter value={status} onChange={setStatus} options={[tab("all", "全部"), tab("active", "正常"), tab("disabled", "已停用")]} />
      </ListToolbar>
      <DataTable<User>
        rowKey="id"
        loading={list.isLoading}
        error={list.error}
        onRetry={() => void list.refetch()}
        dataSource={list.data?.items ?? []}
        onOpen={(u) => router.push(`/digital/${u.id}`)}
        pagination={pagination(list.data?.total)}
        columns={[
          { title: "数字员工", render: (_, u) => <PersonCell digital name={u.name} account={u.account} /> },
          {
            title: "负责人",
            render: (_, u) =>
              u.owner ? (
                <span className="uc-row">
                  <PersonAvatar name={u.owner.name} size={22} />
                  {u.owner.name}
                  {u.owner.status === "disabled" && <Tag color="warning">负责人已停用</Tag>}
                </span>
              ) : (
                "—"
              ),
          },
          { title: "来源应用", render: (_, u) => u.source_app?.name ?? "—" },
          { title: "岗位", render: (_, u) => u.positions?.join("、") || <span className="uc-muted">—</span> },
          { title: "状态", render: (_, u) => <StatusTag status={u.status} /> },
          {
            title: "",
            align: "right",
            render: (_, u) => (
              <RowActions
                items={[
                  can("user:disable") && u.status === "disabled" && { key: "enable", label: "启用", primary: true, onClick: () => void actions.enable(u) },
                  can("user:disable") && u.status !== "disabled" && { key: "disable", label: "停用", danger: true, onClick: () => actions.disable(u) },
                ]}
              />
            ),
          },
        ]}
      />
    </>
  );
}
